"""Agents: adding them, editing them, and switching their accounts on and
off (docs/agents.md, AG1). The Super Admin's alone - the views check that.

An agent signs in as an ordinary user with the AGENT role, so name, email and
mobile live on that user and the agents row keeps the rest. The two are
written together, in one transaction, and never deleted.
"""

from __future__ import annotations

import secrets

from django.db import transaction
from django.db.models import Q, Value
from django.db.models.functions import Concat
from django.utils import timezone

from .. import audit, hashing, queue, tokens
from ..enums import AgentStatus, UserRole, UserStatus
from ..errors import AgentDeactivated, AgentHasSchools
from ..models import Agent, AgentSettings, User

MODULE = "agents"

# The user's columns an agent form may change; everything else is the agent's.
USER_FIELDS = ("first_name", "last_name", "email", "mobile")
AGENT_FIELDS = ("address", "joined_on", "default_commission_rate", "notes")


def code_for(agent_id: int) -> str:
    """"AG-0007" - the agent's number for every statement and request."""
    return f"AG-{agent_id:04d}"


class AgentService:
    WITH = ("user", "created_by")

    @classmethod
    def query(cls):
        return Agent.objects.select_related(*cls.WITH)

    @classmethod
    def listed(cls, filters: dict):
        """Every agent, the active first then by number; searched by name,
        number, email or mobile."""
        rows = cls.query()
        search = (filters.get("search") or "").strip()

        if search:
            rows = rows.annotate(
                full_name=Concat("user__first_name", Value(" "), "user__last_name")
            ).filter(
                Q(full_name__icontains=search)
                | Q(code__icontains=search)
                | Q(user__email__icontains=search)
                | Q(user__mobile__icontains=search)
            )

        if filters.get("status") in AgentStatus.values:
            rows = rows.filter(status=filters["status"])

        return rows.order_by("code", "id")

    @classmethod
    def create(cls, data: dict, actor: User) -> Agent:
        """Adds the agent and their sign-in. Without a password they are
        emailed a link to choose their own."""
        chosen = bool(data.get("password"))
        password = data["password"] if chosen else secrets.token_urlsafe(32)
        now = timezone.now()

        with transaction.atomic():
            user = User.objects.create(
                first_name=data["first_name"],
                last_name=data["last_name"],
                email=data["email"],
                mobile=data["mobile"],
                password=hashing.make(password),
                role=UserRole.AGENT,
                school_id=None,
                is_sub_admin=False,
                must_change_password=False,
                status=UserStatus.ACTIVE,
                created_at=now,
                updated_at=now,
            )
            # The number comes from the row's own id, so two agents added at
            # once can never be given the same one.
            agent = Agent.objects.create(
                user_id=user.id,
                code=f"NEW-{secrets.token_hex(6)}",
                address=data.get("address"),
                joined_on=data["joined_on"],
                default_commission_rate=data["default_commission_rate"],
                status=AgentStatus.ACTIVE,
                notes=data.get("notes"),
                created_by_id=actor.id,
                created_at=now,
                updated_at=now,
            )
            agent.code = code_for(agent.id)
            agent.save(update_fields=["code"])

            if not chosen:
                from ..services import SEND_PASSWORD_RESET

                queue.push(SEND_PASSWORD_RESET, {"user_id": user.id, "welcome": True})

            audit.record(
                action="agent.created", module=MODULE, entity_type="agent", entity_id=agent.id, school_id=None,
                new={
                    "code": agent.code,
                    "name": user.name,
                    "email": user.email,
                    "mobile": user.mobile,
                    "joined_on": agent.joined_on.isoformat(),
                    "default_commission_rate": str(agent.default_commission_rate),
                },
            )

        return cls.query().get(pk=agent.pk)

    @classmethod
    def update(cls, agent: Agent, data: dict) -> Agent:
        """Changes the agent's details. A deactivated agent's record is
        history, and stays as it was."""
        if agent.status == AgentStatus.DEACTIVATED:
            raise AgentDeactivated("A deactivated agent's details can't be changed.")

        with transaction.atomic():
            agent = Agent.objects.select_for_update().select_related("user").get(pk=agent.pk)
            user = agent.user
            before = {**{f: getattr(user, f) for f in USER_FIELDS}, **cls._agent_values(agent)}
            now = timezone.now()

            user_changes = [f for f in USER_FIELDS if f in data]
            for field in user_changes:
                setattr(user, field, data[field])

            if user_changes:
                user.updated_at = now
                user.save(update_fields=[*user_changes, "updated_at"])

            agent_changes = [f for f in AGENT_FIELDS if f in data]
            for field in agent_changes:
                setattr(agent, field, data[field])

            agent.updated_at = now
            agent.save(update_fields=[*agent_changes, "updated_at"])

            after = {**{f: getattr(user, f) for f in USER_FIELDS}, **cls._agent_values(agent)}
            changed = [key for key in after if after[key] != before[key]]

            if changed:
                audit.record(
                    action="agent.updated", module=MODULE, entity_type="agent", entity_id=agent.id, school_id=None,
                    old={key: before[key] for key in changed}, new={key: after[key] for key in changed},
                )

        return cls.query().get(pk=agent.pk)

    @classmethod
    def change_status(cls, agent: Agent, status: str, reason: str | None) -> Agent:
        """Active, disabled or deactivated (docs/agents.md, decision 7).
        Anything but active ends every session the agent has, at once."""
        with transaction.atomic():
            agent = Agent.objects.select_for_update().select_related("user").get(pk=agent.pk)
            before = agent.status

            if status == before:
                return cls.query().get(pk=agent.pk)

            if before == AgentStatus.DEACTIVATED:
                raise AgentDeactivated("A deactivated agent can't be switched back on. Add them again if they return.")

            # Their schools go to somebody else first (decision 7), so no
            # school is left earning for an agent who can never be paid again.
            if status == AgentStatus.DEACTIVATED:
                from .assignments import schools_held

                held = schools_held(agent.id).count()

                if held:
                    raise AgentHasSchools(
                        f"{agent.user.name} still has {held} school{'s' if held != 1 else ''}. "
                        "Give them to another agent, or end them, first."
                    )

            now = timezone.now()
            agent.status = status
            agent.updated_at = now
            agent.save(update_fields=["status", "updated_at"])

            user = agent.user
            user.status = UserStatus.ACTIVE if status == AgentStatus.ACTIVE else UserStatus.INACTIVE
            user.updated_at = now
            user.save(update_fields=["status", "updated_at"])

            ended = 0 if status == AgentStatus.ACTIVE else tokens.revoke_all(user)

            entry = audit.record(
                action="agent.status_changed", module=MODULE, entity_type="agent", entity_id=agent.id,
                school_id=None, old={"status": before},
                new={"status": status, "reason": reason, "sessions_ended": ended},
            )

            from . import notices

            notices.account_changed(agent, status, entry.id)

        return cls.query().get(pk=agent.pk)

    @staticmethod
    def _agent_values(agent: Agent) -> dict:
        return {
            "address": agent.address,
            "joined_on": agent.joined_on.isoformat() if agent.joined_on else None,
            "default_commission_rate": str(agent.default_commission_rate),
            "notes": agent.notes,
        }


class AgentSettingsService:
    """The platform's commission rules: one row, made on first read."""

    @staticmethod
    def current() -> AgentSettings:
        row = AgentSettings.objects.order_by("id").first()

        if row is None:
            now = timezone.now()
            row = AgentSettings.objects.create(created_at=now, updated_at=now)
            row.refresh_from_db()

        return row

    @classmethod
    def update(cls, data: dict, actor: User) -> AgentSettings:
        with transaction.atomic():
            row = AgentSettings.objects.select_for_update().get(pk=cls.current().pk)
            before = {"commission_hold_days": row.commission_hold_days, "payout_minimum": str(row.payout_minimum)}

            for field in ("commission_hold_days", "payout_minimum"):
                if field in data:
                    setattr(row, field, data[field])

            row.updated_by_id = actor.id
            row.updated_at = timezone.now()
            row.save()

            after = {"commission_hold_days": row.commission_hold_days, "payout_minimum": str(row.payout_minimum)}
            changed = [key for key in after if after[key] != before[key]]

            if changed:
                audit.record(
                    action="agent_settings.updated", module=MODULE, entity_type="agent_settings", entity_id=row.id,
                    school_id=None, old={k: before[k] for k in changed}, new={k: after[k] for k in changed},
                )

        return row
