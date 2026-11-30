"""Payout requests (docs/agents.md, AG5).

An agent asks to be paid from their available commission in one currency;
the Super Admin approves or rejects it, then records it paid.

Asking reserves the money, in one transaction with the agent's row locked,
so two requests at the same instant queue and the second sees what the first
left. The commission it reserves is the agent's available lines in that
currency: any minus lines first (money owed back must be settled before
anything is paid out), then the oldest plus lines until the amount is
covered. When the last line is bigger than what is still needed it is split
- the requested part goes with the request, the rest stays available as a
new line linked to it - so the lines a request holds add up to exactly its
amount.

Rejecting or cancelling releases those lines to available again; paying
marks them paid. Approve, reject, cancel and pay each lock the request's
row and check where it stands, so a double click, or two Super Admins at
once, can never decide or pay it twice.
"""

from __future__ import annotations

import datetime as dt
import secrets
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from .. import audit
from ..enums import AgentCommissionStatus, AgentStatus, PayoutStatus
from ..errors import PayoutNotAllowed
from ..models import Agent, AgentCommission, AgentPayoutRequest, User
from .commission import ZERO, cents
from .service import AgentSettingsService

MODULE = "agents"


def code_for(request_id: int) -> str:
    return f"PR-{request_id:06d}"


def available(agent_id: int, currency: str) -> Decimal:
    """What the agent may ask for now, in `currency`."""
    return cents(
        AgentCommission.objects.filter(
            agent_id=agent_id, currency_code=currency, status=AgentCommissionStatus.AVAILABLE
        ).aggregate(total=Sum("amount"))["total"]
        or ZERO
    )


def available_by_currency(agent_id: int) -> dict[str, str]:
    rows = (
        AgentCommission.objects.filter(agent_id=agent_id, status=AgentCommissionStatus.AVAILABLE)
        .values("currency_code")
        .annotate(total=Sum("amount"))
        .order_by("currency_code")
    )
    return {row["currency_code"]: str(cents(row["total"] or ZERO)) for row in rows}


def refuse(field: str, message: str) -> None:
    raise serializers.ValidationError({field: [message]})


class PayoutService:
    WITH = ("agent__user", "decided_by", "paid_by")

    @classmethod
    def query(cls):
        return AgentPayoutRequest.objects.select_related(*cls.WITH)

    # -- the agent ------------------------------------------------------------

    @classmethod
    def request(cls, agent: Agent, currency: str, amount: Decimal, remarks: str | None) -> AgentPayoutRequest:
        minimum = AgentSettingsService.current().payout_minimum

        if amount < minimum:
            refuse("amount", f"The smallest payout you can ask for is {currency} {minimum:,.2f}.")

        with transaction.atomic():
            # One request at a time per agent: whoever comes second waits here,
            # then sees what the first left.
            agent = Agent.objects.select_for_update().get(pk=agent.pk)

            if agent.status != AgentStatus.ACTIVE:
                raise PayoutNotAllowed("This account is switched off, so it cannot ask for a payout.")

            balance = available(agent.id, currency)

            if amount > balance:
                refuse("amount", f"You have {currency} {balance:,.2f} available to ask for.")

            now = timezone.now()
            payout = AgentPayoutRequest.objects.create(
                code=f"NEW-{secrets.token_hex(6)}", agent_id=agent.id, amount=amount, currency_code=currency,
                balance_at_request=balance, remarks=remarks, status=PayoutStatus.REQUESTED,
                created_at=now, updated_at=now,
            )
            payout.code = code_for(payout.id)
            payout.save(update_fields=["code"])

            cls._reserve(agent.id, currency, amount, payout, now)

            from . import notices

            notices.payout_received(cls.query().get(pk=payout.pk))

            audit.record(
                action="agent_payout.requested", module=MODULE, entity_type="agent_payout_request",
                entity_id=payout.id, school_id=None,
                new={"code": payout.code, "agent_id": agent.id, "amount": str(amount), "currency_code": currency,
                     "balance_at_request": str(balance)},
            )

        return cls.query().get(pk=payout.pk)

    @staticmethod
    def _reserve(agent_id: int, currency: str, amount: Decimal, payout: AgentPayoutRequest, now) -> None:
        lines = list(
            AgentCommission.objects.select_for_update()
            .filter(agent_id=agent_id, currency_code=currency, status=AgentCommissionStatus.AVAILABLE)
            .order_by("available_on", "id")
        )
        # Money owed back is settled first, then the oldest commission.
        owed = [line for line in lines if line.amount < 0]
        earned = [line for line in lines if line.amount > 0]
        taken = list(owed)
        covered = sum((line.amount for line in owed), ZERO)

        for line in earned:
            if covered >= amount:
                break

            still_needed = amount - covered

            if line.amount > still_needed:
                # Split: the rest stays available, linked to this line.
                rest = line.amount - still_needed
                share = rest / line.amount
                AgentCommission.objects.create(
                    agent_id=line.agent_id, school_id=line.school_id, payment_id=line.payment_id,
                    assignment_id=line.assignment_id, kind=line.kind, billing_cycle=line.billing_cycle,
                    payment_type=line.payment_type, received_total=line.received_total,
                    base_amount=cents(line.base_amount * share), rate=line.rate, amount=rest,
                    currency_code=line.currency_code, status=AgentCommissionStatus.AVAILABLE,
                    available_on=line.available_on, split_from_id=line.id, created_at=now, updated_at=now,
                )
                line.base_amount = line.base_amount - cents(line.base_amount * share)
                line.amount = still_needed

            taken.append(line)
            covered += line.amount

        for line in taken:
            line.status = AgentCommissionStatus.REQUESTED
            line.payout_request_id = payout.id
            line.updated_at = now

        AgentCommission.objects.bulk_update(taken, ["status", "payout_request_id", "amount", "base_amount",
                                                    "updated_at"])

    @classmethod
    def cancel(cls, agent: Agent, payout: AgentPayoutRequest) -> AgentPayoutRequest:
        """The agent withdraws a request that has not been decided yet."""
        with transaction.atomic():
            payout = AgentPayoutRequest.objects.select_for_update().get(pk=payout.pk, agent_id=agent.id)

            if payout.status != PayoutStatus.REQUESTED:
                raise PayoutNotAllowed("Only a request that has not been decided yet can be cancelled.")

            cls._close(payout, PayoutStatus.CANCELLED, release=True)
            audit.record(action="agent_payout.cancelled", module=MODULE, entity_type="agent_payout_request",
                         entity_id=payout.id, school_id=None, old={"status": PayoutStatus.REQUESTED.value},
                         new={"status": PayoutStatus.CANCELLED.value})

        return cls.query().get(pk=payout.pk)

    # -- the Super Admin -----------------------------------------------------

    @classmethod
    def approve(cls, payout: AgentPayoutRequest, actor: User) -> AgentPayoutRequest:
        with transaction.atomic():
            payout = AgentPayoutRequest.objects.select_for_update().get(pk=payout.pk)

            if payout.status != PayoutStatus.REQUESTED:
                raise PayoutNotAllowed(f"This request is already {payout.status}.")

            payout.decided_by_id = actor.id
            payout.decided_at = timezone.now()
            cls._close(payout, PayoutStatus.APPROVED, release=False)
            audit.record(action="agent_payout.approved", module=MODULE, entity_type="agent_payout_request",
                         entity_id=payout.id, school_id=None, old={"status": PayoutStatus.REQUESTED.value},
                         new={"status": PayoutStatus.APPROVED.value})

        from . import notices

        notices.payout_decided(cls.query().get(pk=payout.pk))

        return cls.query().get(pk=payout.pk)

    @classmethod
    def reject(cls, payout: AgentPayoutRequest, reason: str, actor: User) -> AgentPayoutRequest:
        with transaction.atomic():
            payout = AgentPayoutRequest.objects.select_for_update().get(pk=payout.pk)

            if payout.status != PayoutStatus.REQUESTED:
                raise PayoutNotAllowed(f"This request is already {payout.status}.")

            payout.decided_by_id = actor.id
            payout.decided_at = timezone.now()
            payout.rejection_reason = reason
            cls._close(payout, PayoutStatus.REJECTED, release=True)
            audit.record(action="agent_payout.rejected", module=MODULE, entity_type="agent_payout_request",
                         entity_id=payout.id, school_id=None, old={"status": PayoutStatus.REQUESTED.value},
                         new={"status": PayoutStatus.REJECTED.value, "reason": reason})

        from . import notices

        notices.payout_decided(cls.query().get(pk=payout.pk))

        return cls.query().get(pk=payout.pk)

    @classmethod
    def pay(cls, payout: AgentPayoutRequest, data: dict, actor: User) -> AgentPayoutRequest:
        with transaction.atomic():
            payout = AgentPayoutRequest.objects.select_for_update().get(pk=payout.pk)

            if payout.status != PayoutStatus.APPROVED:
                raise PayoutNotAllowed(
                    "Only an approved request can be marked paid." if payout.status == PayoutStatus.REQUESTED
                    else f"This request is already {payout.status}."
                )

            payout.paid_on = data["paid_on"]
            payout.payment_mode = data["payment_mode"]
            payout.payment_reference = data["payment_reference"]
            payout.paid_by_id = actor.id
            payout.paid_at = timezone.now()
            cls._close(payout, PayoutStatus.PAID, release=False)
            AgentCommission.objects.filter(payout_request_id=payout.id).update(
                status=AgentCommissionStatus.PAID, updated_at=timezone.now()
            )
            audit.record(action="agent_payout.paid", module=MODULE, entity_type="agent_payout_request",
                         entity_id=payout.id, school_id=None, old={"status": PayoutStatus.APPROVED.value},
                         new={"status": PayoutStatus.PAID.value, "payment_mode": payout.payment_mode,
                              "payment_reference": payout.payment_reference,
                              "paid_on": payout.paid_on.isoformat()})

        from . import notices

        notices.payout_decided(cls.query().get(pk=payout.pk))

        return cls.query().get(pk=payout.pk)

    @staticmethod
    def _close(payout: AgentPayoutRequest, status: str, release: bool) -> None:
        payout.status = status
        payout.updated_at = timezone.now()
        payout.save()

        if release:
            AgentCommission.objects.filter(payout_request_id=payout.id).update(
                status=AgentCommissionStatus.AVAILABLE, payout_request_id=None, updated_at=timezone.now()
            )


def dashboard() -> dict:
    """The Super Admin's cards (the brief, section 9)."""
    from django.db.models import Count, Q

    from ..models import AgentSchoolAssignment
    from .commission import totals

    agents = Agent.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(status=AgentStatus.ACTIVE)),
        disabled=Count("id", filter=Q(status=AgentStatus.DISABLED)),
        deactivated=Count("id", filter=Q(status=AgentStatus.DEACTIVATED)),
    )
    requests = AgentPayoutRequest.objects.aggregate(
        total=Count("id"),
        waiting=Count("id", filter=Q(status=PayoutStatus.REQUESTED)),
        approved=Count("id", filter=Q(status=PayoutStatus.APPROVED)),
        paid=Count("id", filter=Q(status=PayoutStatus.PAID)),
    )

    return {
        "agents": agents,
        "schools_assigned": AgentSchoolAssignment.objects.filter(ends_at__isnull=True)
        .values("school_id").distinct().count(),
        "commission": totals(AgentCommission.objects.all()),
        "payout_requests": requests,
    }


def paid_on_from(raw) -> dt.date | None:
    from django.utils.dateparse import parse_date

    return parse_date(str(raw)) if raw else None
