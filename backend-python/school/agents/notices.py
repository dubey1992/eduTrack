"""Telling agents and the Super Admin what happened (docs/agents.md, AG6,
decision 8).

Every notice is written once - its event_key is unique, so the same event
never tells anybody twice however often the code that noticed it runs - and
emailed through the queue, written in the caller's transaction so the email
exists if and only if what it is about was committed. The email job marks
the notice emailed, so a retried job sends nothing more.

An agent's notices also show in the Agent Portal. The Super Admin's are
emailed to every active Super Admin.
"""

from __future__ import annotations

import html

from django.db import IntegrityError, transaction
from django.utils import timezone

from .. import queue
from ..enums import UserRole, UserStatus
from ..models import Agent, AgentNotice, User

EMAIL_JOB = "agent_notice_email"


def notify(agent: Agent | None, event: str, key: str, title: str, body: str, link: str | None = None) -> None:
    """Writes the notice and queues its email - unless `key` was told before.
    `agent` None is a notice for the Super Admin."""
    now = timezone.now()

    try:
        with transaction.atomic():
            notice = AgentNotice.objects.create(
                agent_id=agent.id if agent else None,
                recipient="agent" if agent else "super_admin",
                event=event, event_key=key[:120], title=title[:200], body=body[:1000], link=link,
                created_at=now, updated_at=now,
            )
    except IntegrityError:
        return

    queue.push(EMAIL_JOB, {"notice_id": notice.id})


def recipients(notice: AgentNotice) -> list[str]:
    if notice.agent_id:
        return [notice.agent.user.email]

    return list(
        User.objects.filter(role=UserRole.SUPER_ADMIN, status=UserStatus.ACTIVE).values_list("email", flat=True)
    )


@queue.handler(EMAIL_JOB)
def send(notice_id: int) -> None:
    from django.conf import settings

    from .. import mailer

    notice = AgentNotice.objects.select_related("agent__user").filter(pk=notice_id).first()

    if notice is None or notice.emailed_at is not None:
        return

    to = recipients(notice)

    if to:
        name = settings.APP_NAME
        link = f"{settings.FRONTEND_URL.rstrip('/')}/#{notice.link}" if notice.link else None
        greeting = f"Hello {notice.agent.user.first_name}," if notice.agent_id else "Hello,"
        text = "\n\n".join(filter(None, [greeting, notice.body, f"Open: {link}" if link else None,
                                         f"Regards,\n{name}"]))
        button = (
            f'<p><a href="{html.escape(link)}" style="background-color:#2563eb;border:8px solid #2563eb;'
            'border-left-width:18px;border-right-width:18px;color:#ffffff;text-decoration:none;'
            f'border-radius:4px;display:inline-block">Open School365AI</a></p>'
            if link else ""
        )
        body = (
            '<div style="font-family:Arial,sans-serif;color:#1f2937;max-width:570px;margin:0 auto">'
            f'<p style="font-size:19px;font-weight:bold">{html.escape(name)}</p>'
            f"<p>{html.escape(greeting)}</p>"
            f'<p style="font-size:16px;font-weight:bold">{html.escape(notice.title)}</p>'
            f"<p>{html.escape(notice.body)}</p>"
            f"{button}"
            f"<p>Regards,<br>{html.escape(name)}</p>"
            "</div>"
        )
        mailer.message(subject=notice.title, body=text, to=to, html=body).send()

    AgentNotice.objects.filter(pk=notice.pk, emailed_at__isnull=True).update(emailed_at=timezone.now())


# -- the events -------------------------------------------------------------------


def money(amount, currency: str) -> str:
    return f"{currency} {amount:,.2f}"


def school_assigned(period) -> None:
    from .. import dates
    from .portal import platform_zone

    starts = dates.us(period.starts_at.astimezone(platform_zone()).date())
    notify(
        period.agent, "school_assigned", f"school_assigned:{period.id}",
        f"{period.school.name} is now yours",
        f"School365AI has given you {period.school.name} at {period.commission_rate}% commission, from "
        f"{starts}. You earn on its maintenance payments recorded from then.",
        "/agent/schools",
    )


def commission_available(agent: Agent, currency: str, amount, day) -> None:
    notify(
        agent, "commission_available", f"commission_available:{agent.id}:{currency}:{day.isoformat()}",
        f"{money(amount, currency)} is now available",
        f"{money(amount, currency)} of your commission has passed its holding period. You can ask for it to be "
        "paid from Payouts.",
        "/agent/payouts",
    )


def payout_received(payout) -> None:
    notify(
        payout.agent, "payout_received", f"payout_received:{payout.id}",
        f"We have your payout request {payout.code}",
        f"You asked for {money(payout.amount, payout.currency_code)}. School365AI will approve it, then pay it.",
        "/agent/payouts",
    )
    notify(
        None, "payout_requested", f"payout_requested:{payout.id}",
        f"New payout request {payout.code} from {payout.agent.user.name}",
        f"{payout.agent.user.name} ({payout.agent.code}) asked for {money(payout.amount, payout.currency_code)}.",
        "/agent-payouts",
    )


def payout_decided(payout) -> None:
    amount = money(payout.amount, payout.currency_code)

    if payout.status == "approved":
        title, body = f"Payout {payout.code} approved", f"Your request for {amount} is approved and will be paid."
    elif payout.status == "rejected":
        title = f"Payout {payout.code} rejected"
        body = (f"Your request for {amount} was not approved: {payout.rejection_reason}. The amount is available "
                "to ask for again.")
    elif payout.status == "paid":
        title = f"Payout {payout.code} paid"
        from .. import dates

        body = f"{amount} was paid on {dates.us(payout.paid_on)}, reference {payout.payment_reference}."
    else:
        return

    notify(payout.agent, f"payout_{payout.status}", f"payout_{payout.status}:{payout.id}", title, body,
           "/agent/payouts")


def account_changed(agent: Agent, status: str, change_id: int) -> None:
    if status == "disabled":
        title = "Your School365AI agent account is paused"
        body = ("You cannot sign in to the Agent Portal for now. Your schools stay with you and you keep earning "
                "commission. Contact School365AI to switch it back on.")
    elif status == "deactivated":
        title = "Your School365AI agent account has been closed"
        body = ("You can no longer sign in to the Agent Portal. Commission you already earned is kept and can still "
                "be paid. Contact School365AI with any question.")
    else:
        return

    notify(agent, f"account_{status}", f"account_{status}:{change_id}", title, body)


def payouts_waiting(count: int, day) -> None:
    if count:
        notify(
            None, "payouts_waiting", f"payouts_waiting:{day.isoformat()}",
            f"{count} payout request{'s' if count != 1 else ''} awaiting approval",
            f"{count} agent payout request{'s are' if count != 1 else ' is'} waiting for a decision.",
            "/agent-payouts",
        )
