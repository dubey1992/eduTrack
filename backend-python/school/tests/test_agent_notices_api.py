"""Notifications, phase AG6 (docs/agents.md, decision 8).

What this file guards: an agent is told - in the portal and by email - when
a school is given to them, when commission becomes available, when a payout
request is received, approved, rejected or paid, and when their account is
switched off; the Super Admin is emailed about each new payout request and,
once a day, about requests still waiting; the same event never tells anybody
twice, even when its job runs again; an agent reads only their own notices.
"""

import datetime as dt
from io import StringIO

from django.core import mail
from django.core.management import call_command

from school import queue
from school.agents import notices
from school.agents.assignments import platform_today
from school.agents.commission import CommissionService
from school.models import Agent, AgentNotice

from .test_agent_payouts_api import PayoutTestCase


class NoticesTestCase(PayoutTestCase):
    def setUp(self):
        super().setUp()
        queue.work()
        mail.outbox = []

    def events(self, agent=None) -> list[str]:
        rows = AgentNotice.objects.order_by("id")
        rows = rows.filter(agent_id=agent["id"]) if agent else rows.filter(agent__isnull=True)
        return [row.event for row in rows]

    def emailed(self) -> list[tuple[list[str], str]]:
        queue.work()
        return [(message.to, message.subject) for message in mail.outbox]


class WhatAnAgentIsTold(NoticesTestCase):
    def test_a_school_given_to_them(self):
        AgentNotice.objects.all().delete()
        other = __import__("school.factories", fromlist=["SchoolFactory"]).SchoolFactory(name="North Academy")

        self.assign(school=other)

        self.assertEqual(["school_assigned"], self.events(self.ravi))
        self.assertEqual([(["ravi@agents.example.com"], "North Academy is now yours")], self.emailed())

    def test_commission_becoming_available_once_a_day(self):
        AgentNotice.objects.all().delete()
        self.pay(self.ANNUAL)

        CommissionService.release_due(platform_today() + dt.timedelta(days=30))
        notices.commission_available(Agent.objects.get(pk=self.ravi["id"]), "INR", 5000,
                                     platform_today() + dt.timedelta(days=30))

        self.assertEqual(["commission_available"], self.events(self.ravi))
        self.assertEqual([(["ravi@agents.example.com"], "INR 5,000.00 is now available")], self.emailed())

    def test_a_payout_request_from_asking_to_paid(self):
        payout = self.asked("3000")
        self.decide(payout, "approve")
        self.decide(payout, "pay", **self.pay_body())

        self.assertEqual(["payout_received", "payout_approved", "payout_paid"], self.events(self.ravi)[-3:])
        subjects = [subject for _, subject in self.emailed()]
        self.assertIn(f"Payout {payout['code']} paid", subjects)
        paid = AgentNotice.objects.get(event="payout_paid")
        self.assertIn("UTR-88121", paid.body)

    def test_a_rejection_carries_the_reason(self):
        payout = self.asked("3000")
        self.decide(payout, "reject", reason="Bank details missing")

        rejected = AgentNotice.objects.get(event="payout_rejected")
        self.assertIn("Bank details missing", rejected.body)

    def test_their_account_switched_off_is_still_emailed(self):
        self.root.post(f"/api/v1/agents/{self.ravi['id']}/status", {"status": "disabled"}, format="json")

        self.assertEqual(["account_disabled"], self.events(self.ravi)[-1:])
        self.assertIn((["ravi@agents.example.com"], "Your School365AI agent account is paused"), self.emailed())


class WhatTheSuperAdminIsTold(NoticesTestCase):
    def test_each_new_payout_request(self):
        payout = self.asked("3000")

        self.assertEqual(["payout_requested"], self.events())
        to = [addresses for addresses, subject in self.emailed() if subject.startswith("New payout request")]
        self.assertEqual(1, len(to))
        self.assertIn(payout["code"], AgentNotice.objects.get(event="payout_requested").title)

    def test_requests_still_waiting_once_a_day(self):
        self.asked("3000")

        for _ in range(2):
            call_command("release_agent_commission", stdout=StringIO())

        self.assertEqual(1, AgentNotice.objects.filter(event="payouts_waiting").count())
        self.assertEqual("1 payout request awaiting approval",
                         AgentNotice.objects.get(event="payouts_waiting").title)


class NeverTwice(NoticesTestCase):
    def test_the_same_event_makes_one_notice_and_one_email(self):
        agent = Agent.objects.get(pk=self.ravi["id"])
        AgentNotice.objects.all().delete()

        for _ in range(3):
            notices.commission_available(agent, "INR", 100, platform_today())

        self.assertEqual(1, AgentNotice.objects.count())
        self.assertEqual(1, len(self.emailed()))

        # The job run again after it sent: nothing more goes out.
        notices.send(AgentNotice.objects.get().id)
        self.assertEqual(1, len(mail.outbox))


class TheirNoticesInThePortal(NoticesTestCase):
    def test_newest_first_with_the_unread_count_and_read_all(self):
        self.asked("3000")

        data = self.ravi_portal.get("/api/v1/agent/notices").data
        self.assertEqual("payout_received", data["data"][0]["event"])
        self.assertGreaterEqual(data["unread"], 1)

        self.ravi_portal.post("/api/v1/agent/notices/read")

        self.assertEqual(0, self.ravi_portal.get("/api/v1/agent/notices").data["unread"])

    def test_only_their_own(self):
        self.asked("3000")

        theirs = self.meena_portal.get("/api/v1/agent/notices").data["data"]

        self.assertNotIn("payout_received", [row["event"] for row in theirs])
        self.assertEqual(403, self.root.get("/api/v1/agent/notices").status_code)
