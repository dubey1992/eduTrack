"""What an agent sees of their own commission (docs/agents.md, AG3).

Everything here starts from the signed-in agent, never from an id in the
request: another agent's school or line is simply not in the set, so it
answers 404 rather than being refused, and nothing tells one agent anything
about another.

Filters, shared by the dashboard, the lines and the summaries:
- from / to: the day the commission was worked out (the platform's calendar)
- school_id: one of their schools
- billing_cycle: monthly | annual (as the school's cycle stood then)
- status: pending | available | requested | paid
"""

from __future__ import annotations

import datetime as dt
import zoneinfo

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth, TruncYear
from django.utils.dateparse import parse_date

from ..clock import SchoolClock
from ..enums import AgentCommissionStatus, BillingCycle
from ..fees.requests import raise_if
from ..models import Agent, AgentCommission, AgentSchoolAssignment
from ..validation import must_be_after, not_a_date, selected_is_invalid
from .commission import ZERO, cents, totals


def platform_zone() -> zoneinfo.ZoneInfo:
    return zoneinfo.ZoneInfo(SchoolClock.platform().timezone())


def start_of(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.min, tzinfo=platform_zone())


def filters_from(params) -> dict:
    """The filters, checked; refuses what it cannot read."""
    errors: dict[str, list[str]] = {}
    found: dict = {}

    for field in ("from", "to"):
        raw = params.get(field)
        if raw:
            day = parse_date(str(raw))
            if day is None:
                errors[field] = [not_a_date(field)]
            else:
                found[field] = day

    if "from" in found and "to" in found and found["to"] < found["from"]:
        errors["to"] = [must_be_after("to", "from")]

    school_id = params.get("school_id")
    if school_id:
        if not str(school_id).isdigit():
            errors["school_id"] = [selected_is_invalid("school_id")]
        else:
            found["school_id"] = int(school_id)

    cycle = params.get("billing_cycle")
    if cycle:
        if cycle not in BillingCycle.values:
            errors["billing_cycle"] = [selected_is_invalid("billing_cycle")]
        else:
            found["billing_cycle"] = cycle

    status = params.get("status")
    if status:
        if status not in AgentCommissionStatus.values:
            errors["status"] = [selected_is_invalid("status")]
        else:
            found["status"] = status

    raise_if(errors)
    return found


def lines_of(agent: Agent, filters: dict, *, with_status: bool = True):
    """The agent's commission lines, narrowed by the filters."""
    rows = AgentCommission.objects.filter(agent_id=agent.id)

    if "from" in filters:
        rows = rows.filter(created_at__gte=start_of(filters["from"]))
    if "to" in filters:
        rows = rows.filter(created_at__lt=start_of(filters["to"] + dt.timedelta(days=1)))
    if "school_id" in filters:
        rows = rows.filter(school_id=filters["school_id"])
    if "billing_cycle" in filters:
        rows = rows.filter(billing_cycle=filters["billing_cycle"])
    if with_status and "status" in filters:
        rows = rows.filter(status=filters["status"])

    return rows


def schools_of(agent: Agent):
    """Every period the agent has had a school in, the open ones first."""
    from django.db.models import F

    return (
        AgentSchoolAssignment.objects.select_related("school", "agent__user")
        .filter(agent_id=agent.id)
        .order_by(F("ends_at").desc(nulls_first=True), "-starts_at", "-id")
    )


def dashboard(agent: Agent, filters: dict) -> dict:
    """The cards: schools now, and the money per currency. The status filter
    is for the lines, not the cards - every card is a status of its own."""
    current = schools_of(agent).filter(ends_at__isnull=True).values("school_id").distinct().count()

    return {
        "schools_count": current,
        "by_currency": totals(lines_of(agent, filters, with_status=False)),
    }


def earned_by_school(agent: Agent) -> dict[int, dict[str, str]]:
    """{school id: {currency: net earned}} across everything the agent has had."""
    result: dict[int, dict[str, str]] = {}

    for row in (
        AgentCommission.objects.filter(agent_id=agent.id)
        .values("school_id", "currency_code")
        .annotate(total=Sum("amount"))
    ):
        result.setdefault(row["school_id"], {})[row["currency_code"]] = str(cents(row["total"] or ZERO))

    return result


def summary(agent: Agent, filters: dict, period: str) -> list[dict]:
    """Earned and each status, by month or by year and currency - newest
    first. Months and years are the platform's calendar."""
    trunc = TruncMonth if period == "month" else TruncYear
    rows = (
        lines_of(agent, filters, with_status=False)
        .annotate(period=trunc("created_at", tzinfo=platform_zone()))
        .values("period", "currency_code")
        .annotate(
            earned=Sum("amount"),
            pending=Sum("amount", filter=Q(status=AgentCommissionStatus.PENDING)),
            available=Sum("amount", filter=Q(status=AgentCommissionStatus.AVAILABLE)),
            requested=Sum("amount", filter=Q(status=AgentCommissionStatus.REQUESTED)),
            paid=Sum("amount", filter=Q(status=AgentCommissionStatus.PAID)),
            lines=Count("id"),
        )
        .order_by("-period", "currency_code")
    )

    def money(value) -> str:
        return str(cents(value or ZERO))

    return [
        {
            # "2026-11" for a month, "2026" for a year: a key, not a date to read.
            "period": row["period"].strftime("%Y-%m")[: 7 if period == "month" else 4],
            "currency_code": row["currency_code"],
            "earned": money(row["earned"]),
            "pending": money(row["pending"]),
            "available": money(row["available"]),
            "requested": money(row["requested"]),
            "paid": money(row["paid"]),
            "lines": row["lines"],
        }
        for row in rows
    ]
