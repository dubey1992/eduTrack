"""Pending agent commission whose holding period is over becomes available
to ask for (docs/agents.md, AG2).

    python manage.py release_agent_commission

Run daily from cron (hourly is harmless too). Each agent is told what became
available, and the Super Admin how many payout requests are waiting - once a
day each. Idempotent: a line is released
once, and a run that finds nothing due changes nothing. "Today" is the
platform's calendar day.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from school.agents.commission import CommissionService


class Command(BaseCommand):
    help = "Make pending agent commission available once its holding period is over."

    def handle(self, *args, **options) -> None:
        released = CommissionService.release_due()
        self.stdout.write(f"Released {released} commission line{'s' if released != 1 else ''}.")

        # The Super Admin hears, once a day, about requests still waiting.
        from school.agents import notices
        from school.agents.assignments import platform_today
        from school.enums import PayoutStatus
        from school.models import AgentPayoutRequest

        notices.payouts_waiting(AgentPayoutRequest.objects.filter(status=PayoutStatus.REQUESTED).count(),
                                platform_today())
