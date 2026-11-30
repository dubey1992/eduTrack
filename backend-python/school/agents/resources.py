"""How agents look over the API (docs/agents.md)."""

from __future__ import annotations

from ..models import Agent, AgentSettings


def agent_resource(agent: Agent, *, for_agent: bool = False, schools_count: int | None = None) -> dict:
    """An agent as the Super Admin sees them. `for_agent` is the agent's own
    view of themselves: the Super Admin's notes and who added them stay out."""
    user = agent.user
    row = {
        "id": agent.id,
        "code": agent.code,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "name": user.name,
        "email": user.email,
        "mobile": user.mobile,
        "address": agent.address,
        "joined_on": agent.joined_on.isoformat(),
        "default_commission_rate": str(agent.default_commission_rate),
        "status": agent.status,
    }

    if schools_count is not None:
        row["schools_count"] = schools_count

    if not for_agent:
        row.update({
            "notes": agent.notes,
            "created_by": agent.created_by.name if agent.created_by else None,
            "created_at": agent.created_at.isoformat() if agent.created_at else None,
        })

    return row


def agent_settings_resource(row: AgentSettings) -> dict:
    return {
        "commission_hold_days": row.commission_hold_days,
        "payout_minimum": str(row.payout_minimum),
    }


def assignment_resource(period) -> dict:
    """A period of a school with an agent."""
    from django.utils import timezone

    now = timezone.now()
    agent = period.agent

    return {
        "id": period.id,
        "agent": {"id": agent.id, "code": agent.code, "name": agent.user.name, "status": agent.status},
        "school": {"id": period.school_id, "name": period.school.name},
        "commission_rate": str(period.commission_rate),
        "starts_at": period.starts_at.isoformat(),
        "ends_at": period.ends_at.isoformat() if period.ends_at else None,
        "end_reason": period.end_reason,
        "is_current": period.starts_at <= now and (period.ends_at is None or period.ends_at > now),
        "is_upcoming": period.starts_at > now and (period.ends_at is None or period.ends_at > period.starts_at),
        "created_by": period.created_by.name if period.created_by else None,
        "ended_by": period.ended_by.name if period.ended_by else None,
    }


def cycle_note(line) -> str | None:
    """Says so when a payment's maintenance does not match the school's
    billing cycle, so a wrong cycle or service gets noticed. It still earns."""
    kinds = set(filter(None, (line.payment_type or "").split(",")))

    if not kinds:
        return None

    if line.billing_cycle is None:
        return "The school's billing cycle is not set."

    if line.billing_cycle == "monthly" and "annual_maintenance" in kinds:
        return "Annual maintenance from a school billed monthly."

    if line.billing_cycle == "annual" and "monthly_maintenance" in kinds:
        return "Monthly maintenance from a school billed annually."

    return None


def commission_resource(line) -> dict:
    payment = line.payment

    return {
        "id": line.id,
        "kind": line.kind,
        "status": line.status,
        "school": {"id": line.school_id, "name": line.school.name},
        "payment": {
            "id": payment.id,
            "payment_date": payment.payment_date.isoformat(),
            "amount": str(payment.amount),
            "paid_amount": str(payment.paid_amount),
            "status": payment.status,
        },
        "billing_cycle": line.billing_cycle,
        "payment_type": line.payment_type,
        "received_total": str(line.received_total),
        "base_amount": str(line.base_amount),
        "rate": str(line.rate),
        "amount": str(line.amount),
        "currency_code": line.currency_code,
        "available_on": line.available_on.isoformat(),
        "created_at": line.created_at.isoformat() if line.created_at else None,
        "cycle_note": cycle_note(line),
    }


# -- the agent's own view (AG3) -----------------------------------------------


def own_line_resource(line) -> dict:
    """A commission line as its agent sees it: the maintenance amount it was
    worked from, never the school's whole payment (setup fees, tax and other
    services are the school's business)."""
    return {
        "id": line.id,
        "kind": line.kind,
        "status": line.status,
        "school": {"id": line.school_id, "name": line.school.name},
        "payment_date": line.payment.payment_date.isoformat(),
        "billing_cycle": line.billing_cycle,
        "payment_type": line.payment_type,
        "eligible_amount": str(line.base_amount),
        "rate": str(line.rate),
        "amount": str(line.amount),
        "currency_code": line.currency_code,
        "available_on": line.available_on.isoformat(),
        "created_at": line.created_at.isoformat() if line.created_at else None,
    }


def own_period_resource(period) -> dict:
    """One period of the agent with a school, without who set it up."""
    from django.utils import timezone

    now = timezone.now()

    return {
        "id": period.id,
        "commission_rate": str(period.commission_rate),
        "starts_at": period.starts_at.isoformat(),
        "ends_at": period.ends_at.isoformat() if period.ends_at else None,
        "is_current": period.starts_at <= now and (period.ends_at is None or period.ends_at > now),
        "is_upcoming": period.starts_at > now and (period.ends_at is None or period.ends_at > period.starts_at),
    }


def own_school_resource(school, periods: list, earned: dict) -> dict:
    """A school the agent has, or had: what it is, its cycle, their periods
    with it and what it has earned them per currency."""
    return {
        "id": school.id,
        "name": school.name,
        "city": school.city,
        "billing_cycle": school.billing_cycle,
        "periods": [own_period_resource(period) for period in periods],
        "is_current": any(own_period_resource(period)["is_current"] for period in periods),
        "earned": earned,
    }


# -- payout requests (AG5) ----------------------------------------------------


def payout_resource(payout, *, with_lines: bool = False, for_agent: bool = False) -> dict:
    agent = payout.agent
    row = {
        "id": payout.id,
        "code": payout.code,
        "agent": {"id": agent.id, "code": agent.code, "name": agent.user.name},
        "amount": str(payout.amount),
        "currency_code": payout.currency_code,
        "balance_at_request": str(payout.balance_at_request),
        "remarks": payout.remarks,
        "status": payout.status,
        "requested_at": payout.created_at.isoformat() if payout.created_at else None,
        "decided_at": payout.decided_at.isoformat() if payout.decided_at else None,
        "rejection_reason": payout.rejection_reason,
        "paid_on": payout.paid_on.isoformat() if payout.paid_on else None,
        "payment_mode": payout.payment_mode,
        "payment_reference": payout.payment_reference,
    }

    if not for_agent:
        row["decided_by"] = payout.decided_by.name if payout.decided_by else None
        row["paid_by"] = payout.paid_by.name if payout.paid_by else None

    if with_lines:
        lines = payout.lines.select_related("school", "payment").order_by("available_on", "id")
        row["lines"] = [own_line_resource(line) for line in lines]

    return row
