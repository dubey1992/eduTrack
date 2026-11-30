"""Which agent has which school (docs/agents.md, AG2).

A school has one agent at a time. Assigning, changing the agent or changing
the rate all end the current period and start the next, so history is never
rewritten - which is what keeps commission honest: a payment always earns for
the period that covered the moment it was recorded.

Periods start today or later, never in the past (decision 5: commission only
on payments recorded after an agent is assigned). Today means now; a later
day means the start of that day on the platform's calendar.
"""

from __future__ import annotations

import datetime as dt
import zoneinfo
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers

from .. import audit
from ..clock import SchoolClock
from ..enums import AgentStatus
from ..errors import AgentNotActive
from ..models import Agent, AgentSchoolAssignment, School, User

MODULE = "agents"


def platform_today() -> dt.date:
    return SchoolClock.platform().now().date()


def moment_for(day: dt.date | None) -> dt.datetime:
    """Now for today (or no day); the start of a later day otherwise."""
    clock = SchoolClock.platform()

    if day is None or day <= clock.now().date():
        return timezone.now()

    return dt.datetime.combine(day, dt.time.min, tzinfo=zoneinfo.ZoneInfo(clock.timezone()))


def open_periods(school_id: int):
    """The school's period that has not ended - current, or one starting later."""
    return AgentSchoolAssignment.objects.filter(school_id=school_id, ends_at__isnull=True)


def covering(school_id: int, moment: dt.datetime) -> AgentSchoolAssignment | None:
    """The period that held the school at `moment` - what a payment recorded
    then earns for."""
    return (
        AgentSchoolAssignment.objects.select_related("agent")
        .filter(school_id=school_id, starts_at__lte=moment)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=moment))
        .order_by("-starts_at", "-id")
        .first()
    )


def schools_held(agent_id: int):
    """The agent's periods that have not ended."""
    return AgentSchoolAssignment.objects.filter(agent_id=agent_id, ends_at__isnull=True)


def refuse(field: str, message: str) -> None:
    raise serializers.ValidationError({field: [message]})


class AssignmentService:
    WITH = ("agent__user", "school", "created_by", "ended_by")

    @classmethod
    def history(cls, school_id: int):
        return AgentSchoolAssignment.objects.select_related(*cls.WITH).filter(school_id=school_id).order_by(
            "-starts_at", "-id"
        )

    @classmethod
    def assign(
        cls, school: School, agent: Agent, rate: Decimal | None, starts_on: dt.date | None, reason: str | None,
        actor: User,
    ) -> AgentSchoolAssignment:
        """Gives the school to `agent` from `starts_on` (today if none), at
        `rate` (the agent's default if none). Whatever period is open ends
        where the new one starts."""
        if agent.status != AgentStatus.ACTIVE:
            raise AgentNotActive(f"{agent.user.name} is {agent.status}, so can't be given a school.")

        if starts_on is not None and starts_on < platform_today():
            refuse("starts_on", "The start can't be in the past: an agent earns only on payments recorded after it.")

        rate = rate if rate is not None else agent.default_commission_rate
        starts_at = moment_for(starts_on)
        now = timezone.now()

        with transaction.atomic():
            # One open period per school: whoever comes second waits here.
            School.objects.select_for_update().filter(pk=school.pk).first()
            open_now = list(open_periods(school.id).select_related("agent__user"))

            for period in open_now:
                # Nothing changes - the same agent at the same rate already.
                if period.agent_id == agent.id and period.commission_rate == rate and period.starts_at <= starts_at:
                    return cls.history(school.id).get(pk=period.pk)

            for period in open_now:
                # A period that had not started yet simply never starts.
                period.ends_at = max(starts_at, period.starts_at)
                period.end_reason = reason or "Replaced by a new assignment"
                period.ended_by_id = actor.id
                period.updated_at = now
                period.save(update_fields=["ends_at", "end_reason", "ended_by_id", "updated_at"])

            period = AgentSchoolAssignment.objects.create(
                agent_id=agent.id, school_id=school.id, commission_rate=rate, starts_at=starts_at,
                created_by_id=actor.id, created_at=now, updated_at=now,
            )

            audit.record(
                action="agent_assignment.started", module=MODULE, entity_type="agent_school_assignment",
                entity_id=period.id, school_id=None,
                old=None if not open_now else {
                    "agent_id": open_now[0].agent_id, "commission_rate": str(open_now[0].commission_rate),
                },
                new={
                    "school_id": school.id,
                    "agent_id": agent.id,
                    "agent_code": agent.code,
                    "commission_rate": str(rate),
                    "starts_at": starts_at.isoformat(),
                    "reason": reason,
                },
            )

            # Told once the period is committed with it (docs/agents.md, AG6).
            from . import notices

            notices.school_assigned(cls.history(school.id).get(pk=period.pk))

        return cls.history(school.id).get(pk=period.pk)

    @classmethod
    def end(cls, school: School, ends_on: dt.date | None, reason: str | None, actor: User) -> AgentSchoolAssignment:
        """The school has no agent from `ends_on` (today if none)."""
        if ends_on is not None and ends_on < platform_today():
            refuse("ends_on", "The end can't be in the past.")

        ends_at = moment_for(ends_on)

        with transaction.atomic():
            School.objects.select_for_update().filter(pk=school.pk).first()
            period = open_periods(school.id).order_by("-starts_at").first()

            if period is None:
                refuse("school", "This school has no agent to end.")

            period.ends_at = max(ends_at, period.starts_at)
            period.end_reason = reason
            period.ended_by_id = actor.id
            period.updated_at = timezone.now()
            period.save(update_fields=["ends_at", "end_reason", "ended_by_id", "updated_at"])

            audit.record(
                action="agent_assignment.ended", module=MODULE, entity_type="agent_school_assignment",
                entity_id=period.id, school_id=None, old={"ends_at": None},
                new={"school_id": school.id, "agent_id": period.agent_id, "ends_at": period.ends_at.isoformat(),
                     "reason": reason},
            )

        return cls.history(school.id).get(pk=period.pk)
