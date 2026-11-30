"""How agents look over the API (docs/agents.md)."""

from __future__ import annotations

from ..models import Agent, AgentSettings


def agent_resource(agent: Agent, *, for_agent: bool = False) -> dict:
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
