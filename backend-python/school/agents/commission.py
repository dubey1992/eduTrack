"""Commission worked out from a school's payments (docs/agents.md, AG2).

Called whenever a payment is recorded or edited - cancelling is an edit -
inside the same transaction, so commission and payment commit together.

What a payment should have earned its agent by now:

    received share = amount received x (maintenance items / payment total)   - tax falls out
    target         = received share x the period's rate                       - 2 decimals, half up

Only Monthly and Annual Maintenance count (decision: setup fee, additional
services and SMS / WhatsApp never earn). The period is the one that held the
school when the payment was *recorded*; payments recorded before an agent's
start earn them nothing, and a later change of agent never moves commission.

The lines already written for the payment add up to what it has earned so
far. The difference is written as one more line: a top-up when the school
has paid more, a reversal (minus) when it paid less, was cancelled or
refunded. Running this twice changes nothing - the second time the
difference is nil - which is what stops a payment earning twice.

A reversal comes off pending commission first, released on the same day
that commission is, so the agent's balance never dips; whatever is left over
(already available, requested or paid) counts against their available
balance at once and is owed back. Nothing is ever deleted.
"""

from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Min, Sum
from django.utils import timezone

from .. import audit
from ..enums import AgentCommissionKind, AgentCommissionStatus, AgentStatus, PaymentStatus, PaymentType
from ..models import AgentCommission, AgentSchoolAssignment, Payment
from .assignments import covering, platform_today
from .service import AgentSettingsService

MODULE = "agents"
CENT = Decimal("0.01")
ZERO = Decimal("0.00")

# The only services that earn (docs/agents.md, decision 3 and the brief 4.1).
MAINTENANCE = (PaymentType.MONTHLY_MAINTENANCE, PaymentType.ANNUAL_MAINTENANCE)


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def maintenance_of(payment: Payment) -> tuple[Decimal, str]:
    """The maintenance part of the payment's services, and which kinds."""
    items = [item for item in payment.items.all() if item.service in MAINTENANCE]
    kinds = sorted({item.service for item in items}, key=lambda kind: MAINTENANCE.index(kind))

    return sum((item.amount for item in items), ZERO), ",".join(kinds)


def target_for(payment: Payment, rate: Decimal) -> tuple[Decimal, Decimal, str]:
    """(commission the payment should have earned, the received share, kinds)."""
    if payment.status == PaymentStatus.CANCELLED:
        return ZERO, ZERO, ""

    maintenance, kinds = maintenance_of(payment)
    total = Decimal(payment.amount)

    if maintenance <= 0 or total <= 0:
        return ZERO, ZERO, kinds

    share = cents(Decimal(payment.paid_amount) * maintenance / total)

    return cents(share * rate / Decimal("100")), share, kinds


class CommissionService:
    @classmethod
    def sync(cls, payment: Payment) -> list[AgentCommission]:
        """Brings the payment's commission in line with the payment. Returns
        the lines written (none when nothing changed)."""
        lines = AgentCommission.objects.filter(payment_id=payment.id)
        first = lines.select_related("assignment__agent").order_by("id").first()
        period = first.assignment if first is not None else covering(payment.school_id, payment.created_at)

        if period is None:
            return []

        earned_so_far = lines.aggregate(total=Sum("amount"))["total"] or ZERO
        target, share, kinds = target_for(payment, period.commission_rate)

        # A deactivated agent earns nothing new; what they had may still be
        # taken back (decision 7).
        if period.agent.status == AgentStatus.DEACTIVATED:
            target = min(target, earned_so_far)

        difference = target - earned_so_far

        if abs(difference) < CENT:
            return []

        common = {
            "agent_id": period.agent_id,
            "school_id": payment.school_id,
            "payment_id": payment.id,
            "assignment_id": period.id,
            "billing_cycle": payment.school.billing_cycle,
            "payment_type": kinds or (first.payment_type if first else ""),
            "received_total": payment.paid_amount if payment.status != PaymentStatus.CANCELLED else ZERO,
            "rate": period.commission_rate,
            "currency_code": payment.currency_code,
        }

        if difference > 0:
            written = [cls._earned(common, difference, period)]
        else:
            written = cls._reversals(common, -difference, lines, period)

        for line in written:
            audit.record(
                action=f"agent_commission.{line.kind}", module=MODULE, entity_type="agent_commission",
                entity_id=line.id, school_id=None,
                new={
                    "agent_id": line.agent_id,
                    "payment_id": line.payment_id,
                    "amount": str(line.amount),
                    "currency_code": line.currency_code,
                    "rate": str(line.rate),
                    "status": line.status,
                    "available_on": line.available_on.isoformat(),
                },
            )

        return written

    @staticmethod
    def _earned(common: dict, amount: Decimal, period: AgentSchoolAssignment) -> AgentCommission:
        hold = AgentSettingsService.current().commission_hold_days
        now = timezone.now()

        return AgentCommission.objects.create(
            **common,
            kind=AgentCommissionKind.EARNED,
            base_amount=cents(amount * Decimal("100") / period.commission_rate),
            amount=amount,
            status=AgentCommissionStatus.PENDING,
            available_on=platform_today() + dt.timedelta(days=hold),
            created_at=now,
            updated_at=now,
        )

    @staticmethod
    def _reversals(common: dict, owed: Decimal, lines, period: AgentSchoolAssignment) -> list[AgentCommission]:
        """Takes `owed` back: from pending commission first, then from what
        is available now."""
        pending = lines.filter(status=AgentCommissionStatus.PENDING)
        still_pending = pending.aggregate(total=Sum("amount"))["total"] or ZERO
        release_day = pending.filter(kind=AgentCommissionKind.EARNED).aggregate(day=Min("available_on"))["day"]
        now = timezone.now()
        written = []

        parts = []
        from_pending = min(owed, max(still_pending, ZERO))

        if from_pending > 0:
            parts.append((from_pending, AgentCommissionStatus.PENDING, release_day or platform_today()))

        if owed - from_pending > 0:
            parts.append((owed - from_pending, AgentCommissionStatus.AVAILABLE, platform_today()))

        for amount, status, day in parts:
            written.append(AgentCommission.objects.create(
                **common,
                kind=AgentCommissionKind.REVERSAL,
                base_amount=-cents(amount * Decimal("100") / period.commission_rate),
                amount=-amount,
                status=status,
                available_on=day,
                created_at=now,
                updated_at=now,
            ))

        return written

    @staticmethod
    def release_due(today: dt.date | None = None) -> int:
        """Pending commission whose holding period is over becomes available,
        and each agent is told how much, per currency, once a day. Run daily
        (manage.py release_agent_commission). Returns how many lines."""
        from django.db import transaction

        from ..models import Agent
        from . import notices

        today = today or platform_today()

        with transaction.atomic():
            # Locked first, then added up: PostgreSQL takes no row locks on a
            # grouped query.
            ids = list(
                AgentCommission.objects.select_for_update()
                .filter(status=AgentCommissionStatus.PENDING, available_on__lte=today)
                .values_list("id", flat=True)
            )
            due = AgentCommission.objects.filter(pk__in=ids)
            amounts = list(
                due.values("agent_id", "currency_code").annotate(total=Sum("amount")).order_by("agent_id")
            )
            released = due.update(status=AgentCommissionStatus.AVAILABLE, updated_at=timezone.now())
            agents = Agent.objects.select_related("user").in_bulk([row["agent_id"] for row in amounts])

            for row in amounts:
                if (row["total"] or ZERO) > 0:
                    notices.commission_available(agents[row["agent_id"]], row["currency_code"], row["total"], today)

        return released


def totals(rows) -> dict:
    """{currency: {status: amount}} for a set of commission lines - never
    summed across currencies (CLAUDE.md rule 5)."""
    result: dict[str, dict[str, str]] = {}

    for row in rows.values("currency_code", "status").annotate(total=Sum("amount")).order_by("currency_code"):
        result.setdefault(row["currency_code"], {status: "0.00" for status in AgentCommissionStatus.values})
        result[row["currency_code"]][row["status"]] = str(cents(row["total"] or ZERO))

    for figures in result.values():
        figures["earned"] = str(cents(sum((Decimal(figures[s]) for s in AgentCommissionStatus.values), ZERO)))

    return result
