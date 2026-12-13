"""Agents, phase AG2 (docs/agents.md): which agent has which school, and the
commission their maintenance payments earn.

What this file guards: one agent per school at a time, with every change kept
as history and no period starting in the past; commission only on Monthly and
Annual Maintenance, on what was received, tax left out; only payments
recorded inside the agent's period earn, and a later change of agent or rate
never moves or rewrites what was earned; top-ups and reversals follow the
payment, and running the sums twice changes nothing; commission waits out
the holding period; an agent with schools cannot be deactivated.
"""

import datetime as dt
from decimal import Decimal

from django.core.cache import cache
from django.db.models import F
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from school import factories, tokens
from school.agents.assignments import platform_today
from school.agents.commission import CommissionService
from school.enums import UserRole
from school.models import Agent, AgentCommission, AgentSchoolAssignment, AuditLog, Payment, School

PAYMENTS = "/api/v1/payments"


def client_for(user) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens.issue(user))
    return client


class CommissionTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.root = client_for(factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN))
        self.school = factories.SchoolFactory(currency_code="INR", billing_cycle="annual")
        self.ravi = self.agent("Ravi", rate="10.00")
        self.meena = self.agent("Meena", rate="8.00")

    def agent(self, name, rate="10.00") -> dict:
        response = self.root.post("/api/v1/agents", {
            "first_name": name, "last_name": "Agent", "email": f"{name.lower()}@agents.example.com",
            "mobile": "+91 98100 00001", "joined_on": "2026-11-01", "default_commission_rate": rate,
        }, format="json")
        self.assertEqual(201, response.status_code, response.data)
        return response.data

    def assign(self, agent=None, school=None, **body):
        return self.root.post(
            f"/api/v1/schools/{(school or self.school).id}/agent",
            {"agent_id": (agent or self.ravi)["id"], **body}, format="json",
        )

    def assigned(self, agent=None, **body) -> list:
        response = self.assign(agent, **body)
        self.assertEqual(200, response.status_code, response.data)
        return response.data["data"]

    def pay(self, items, paid=None, status="paid", tax_rate=None, school=None) -> dict:
        body = {
            "school_id": (school or self.school).id, "items": items, "payment_date": "2026-11-30",
            "payment_mode": "bank_transfer", "status": status,
        }
        if paid is not None:
            body["paid_amount"] = paid
            body["status"] = "partial"
        if tax_rate is not None:
            body["tax_rate"] = tax_rate
        response = self.root.post(PAYMENTS, body, format="json")
        self.assertEqual(201, response.status_code, response.data)
        return response.data

    def edit(self, payment, **body):
        response = self.root.patch(f"{PAYMENTS}/{payment['id']}", body, format="json")
        self.assertEqual(200, response.status_code, response.data)
        return response.data

    def lines(self, payment=None):
        rows = AgentCommission.objects.order_by("id")
        if payment is not None:
            rows = rows.filter(payment_id=payment["id"])
        return list(rows)

    def amounts(self, payment=None):
        return [str(line.amount) for line in self.lines(payment)]

    ANNUAL = [{"service": "annual_maintenance", "amount": "50000"}]


class GivingASchoolToAnAgent(CommissionTestCase):
    def test_at_the_agents_rate_unless_another_is_given(self):
        history = self.assigned()

        self.assertEqual(1, len(history))
        self.assertEqual("10.00", history[0]["commission_rate"])
        self.assertTrue(history[0]["is_current"])
        self.assertEqual(self.ravi["code"], history[0]["agent"]["code"])
        self.assertTrue(AuditLog.objects.filter(action="agent_assignment.started").exists())

        other = factories.SchoolFactory()
        self.assertEqual("12.50", self.assigned(school=other, commission_rate="12.50")[0]["commission_rate"])

    def assigned(self, agent=None, school=None, **body):
        response = self.assign(agent, school, **body)
        self.assertEqual(200, response.status_code, response.data)
        return response.data["data"]

    def test_changing_the_agent_ends_one_period_and_starts_the_next(self):
        self.assigned()

        history = self.assigned(self.meena, reason="Moved to the west team")

        self.assertEqual(2, len(history))
        self.assertEqual(self.meena["id"], history[0]["agent"]["id"])
        self.assertTrue(history[0]["is_current"])
        self.assertIsNotNone(history[1]["ends_at"])
        self.assertEqual("Moved to the west team", history[1]["end_reason"])
        self.assertEqual(1, AgentSchoolAssignment.objects.filter(school_id=self.school.id, ends_at__isnull=True).count())

    def test_the_same_agent_at_the_same_rate_changes_nothing(self):
        self.assigned()

        self.assertEqual(1, len(self.assigned()))

    def test_a_start_in_the_past_is_refused_and_a_later_one_waits(self):
        response = self.assign(starts_on=(platform_today() - dt.timedelta(days=1)).isoformat())
        self.assertEqual(422, response.status_code)
        self.assertIn("starts_on", response.data["details"]["errors"])

        later = self.assigned(starts_on=(platform_today() + dt.timedelta(days=5)).isoformat())

        self.assertTrue(later[0]["is_upcoming"])
        self.assertFalse(later[0]["is_current"])

    def test_ending_leaves_the_school_without_an_agent(self):
        self.assigned()

        response = self.root.post(f"/api/v1/schools/{self.school.id}/agent/end", {"reason": "Contract over"},
                                  format="json")

        self.assertEqual(200, response.status_code, response.data)
        self.assertFalse(response.data["data"][0]["is_current"])
        self.assertEqual(422, self.root.post(f"/api/v1/schools/{self.school.id}/agent/end", {},
                                             format="json").status_code)

    def test_only_an_active_agent_is_given_a_school(self):
        self.root.post(f"/api/v1/agents/{self.ravi['id']}/status", {"status": "disabled"}, format="json")

        response = self.assign()

        self.assertEqual(409, response.status_code)
        self.assertEqual("AGENT_NOT_ACTIVE", response.data["code"])
        self.assertIn("agent_id", self.assign({"id": 999999}).data["details"]["errors"])

    def test_an_agent_with_schools_is_not_deactivated_until_they_go(self):
        self.assigned()

        refused = self.root.post(f"/api/v1/agents/{self.ravi['id']}/status", {"status": "deactivated"}, format="json")
        self.assertEqual(409, refused.status_code)
        self.assertEqual("AGENT_HAS_SCHOOLS", refused.data["code"])

        self.assigned(self.meena)
        done = self.root.post(f"/api/v1/agents/{self.ravi['id']}/status", {"status": "deactivated"}, format="json")
        self.assertEqual("deactivated", done.data["status"])

    def test_the_agent_list_counts_their_schools_and_their_page_lists_them(self):
        self.assigned()

        row = next(r for r in self.root.get("/api/v1/agents").data["data"] if r["id"] == self.ravi["id"])
        self.assertEqual(1, row["schools_count"])
        schools = self.root.get(f"/api/v1/agents/{self.ravi['id']}/schools").data["data"]
        self.assertEqual([self.school.id], [period["school"]["id"] for period in schools])


class WhatEarns(CommissionTestCase):
    def setUp(self):
        super().setUp()
        self.assigned()

    def test_maintenance_received_earns_tax_left_out(self):
        payment = self.pay(self.ANNUAL, paid="29500.00", tax_rate="18")

        line = self.lines(payment)[0]
        self.assertEqual(Decimal("2500.00"), line.amount)
        self.assertEqual(Decimal("25000.00"), line.base_amount)
        self.assertEqual("pending", line.status)
        self.assertEqual(platform_today() + dt.timedelta(days=30), line.available_on)
        self.assertEqual("INR", line.currency_code)
        self.assertEqual("annual", line.billing_cycle)

    def test_monthly_maintenance_earns_too(self):
        self.assertEqual(["400.00"], self.amounts(self.pay([{"service": "monthly_maintenance", "amount": "4000"}])))

    def test_setup_fee_additional_service_and_other_never_earn(self):
        payment = self.pay([
            {"service": "setup_fee", "amount": "25000"},
            {"service": "additional_service", "amount": "3000"},
            {"service": "other", "name": "SMS usage", "amount": "1200"},
        ])

        self.assertEqual([], self.lines(payment))

    def test_only_the_maintenance_share_of_a_mixed_payment_earns(self):
        payment = self.pay([{"service": "setup_fee", "amount": "50000"}, *self.ANNUAL])

        self.assertEqual(["5000.00"], self.amounts(payment))

    def test_nothing_received_earns_nothing_yet(self):
        self.assertEqual([], self.lines(self.pay(self.ANNUAL, status="pending")))

    def test_a_payment_recorded_before_the_agent_earns_them_nothing(self):
        other = factories.SchoolFactory(currency_code="INR")
        before = self.pay(self.ANNUAL, school=other)
        # Recorded a second earlier: timestamps are whole seconds, and a
        # period covers everything from the second it starts, so a payment and
        # an assignment in the same second would count as covered.
        Payment.objects.filter(pk=before["id"]).update(created_at=F("created_at") - dt.timedelta(seconds=1))
        self.assign(school=other)

        self.edit(before, notes="Corrected")

        self.assertEqual([], self.lines(before))


class FollowingThePayment(CommissionTestCase):
    def setUp(self):
        super().setUp()
        self.assigned()

    def test_paid_in_two_parts_earns_in_two_lines(self):
        payment = self.pay(self.ANNUAL, paid="20000")
        self.edit(payment, paid_amount="50000")

        self.assertEqual(["2000.00", "3000.00"], self.amounts(payment))
        self.assertEqual(Decimal("50000.00"), self.lines(payment)[1].received_total)

    def test_saving_it_again_changes_nothing(self):
        payment = self.pay(self.ANNUAL)
        self.edit(payment, notes="Reference added", reference_number="UTR-1")
        CommissionService.sync(Payment.objects.get(pk=payment["id"]))

        self.assertEqual(["5000.00"], self.amounts(payment))

    def test_cancelled_while_pending_the_reversal_waits_for_the_same_day(self):
        payment = self.pay(self.ANNUAL)

        self.edit(payment, status="cancelled")

        earned, reversal = self.lines(payment)
        self.assertEqual(Decimal("-5000.00"), reversal.amount)
        self.assertEqual("reversal", reversal.kind)
        self.assertEqual("pending", reversal.status)
        self.assertEqual(earned.available_on, reversal.available_on)

    def test_cancelled_after_it_was_released_it_comes_off_what_is_available(self):
        payment = self.pay(self.ANNUAL)
        CommissionService.release_due(platform_today() + dt.timedelta(days=30))

        self.edit(payment, status="cancelled")

        reversal = self.lines(payment)[-1]
        self.assertEqual("available", reversal.status)
        self.assertEqual(platform_today(), reversal.available_on)

    def test_partly_released_partly_pending_is_split(self):
        payment = self.pay(self.ANNUAL, paid="20000")
        CommissionService.release_due(platform_today() + dt.timedelta(days=30))
        self.edit(payment, paid_amount="50000")

        self.edit(payment, status="cancelled")

        reversals = [line for line in self.lines(payment) if line.kind == "reversal"]
        self.assertEqual({("pending", Decimal("-3000.00")), ("available", Decimal("-2000.00"))},
                         {(line.status, line.amount) for line in reversals})

    def test_a_later_change_of_agent_leaves_the_payment_with_its_agent(self):
        payment = self.pay(self.ANNUAL, paid="20000")
        self.assign(self.meena)

        self.edit(payment, paid_amount="50000")

        self.assertEqual({self.ravi["id"]}, {line.agent_id for line in self.lines(payment)})
        newer = self.pay(self.ANNUAL)
        self.assertEqual([("4000.00", self.meena["id"])],
                         [(str(line.amount), line.agent_id) for line in self.lines(newer)])

    def test_a_new_rate_is_for_payments_recorded_after_it(self):
        first = self.pay(self.ANNUAL)
        self.assign(commission_rate="15")

        second = self.pay(self.ANNUAL)

        self.assertEqual(["5000.00"], self.amounts(first))
        self.assertEqual(["7500.00"], self.amounts(second))

    def test_a_deactivated_agent_earns_nothing_new_but_reversals_still_follow(self):
        payment = self.pay(self.ANNUAL, paid="20000")
        self.root.post(f"/api/v1/schools/{self.school.id}/agent/end", {}, format="json")
        self.root.post(f"/api/v1/agents/{self.ravi['id']}/status", {"status": "deactivated"}, format="json")

        self.edit(payment, paid_amount="50000")
        self.assertEqual(["2000.00"], self.amounts(payment))

        self.edit(payment, status="cancelled")
        self.assertEqual(["2000.00", "-2000.00"], self.amounts(payment))

    def test_commission_is_audited(self):
        self.pay(self.ANNUAL)

        entry = AuditLog.objects.get(action="agent_commission.earned")
        self.assertEqual("5000.00", entry.new_values["amount"])


class TheHoldingPeriod(CommissionTestCase):
    def test_only_what_is_due_is_released(self):
        self.assigned()
        payment = self.pay(self.ANNUAL)
        AgentCommission.objects.filter(payment_id=payment["id"]).update(available_on=platform_today())
        later = self.pay(self.ANNUAL)

        from django.core.management import call_command
        from io import StringIO
        out = StringIO()
        call_command("release_agent_commission", stdout=out)

        self.assertEqual("available", self.lines(payment)[0].status)
        self.assertEqual("pending", self.lines(later)[0].status)
        self.assertIn("Released 1 commission line.", out.getvalue())


class WhatTheSuperAdminSees(CommissionTestCase):
    def setUp(self):
        super().setUp()
        self.assigned()

    def test_lines_and_figures_per_currency(self):
        self.pay(self.ANNUAL)
        dollars = factories.SchoolFactory(currency_code="USD", billing_cycle="monthly")
        self.assign(school=dollars)
        self.pay(self.ANNUAL, school=dollars)

        lines = self.root.get(f"/api/v1/agents/{self.ravi['id']}/commissions").data["data"]
        summary = self.root.get(f"/api/v1/agents/{self.ravi['id']}/commission-summary").data["by_currency"]

        self.assertEqual(2, len(lines))
        self.assertEqual("Annual maintenance from a school billed monthly.", lines[0]["cycle_note"])
        self.assertIsNone(lines[1]["cycle_note"])
        self.assertEqual("5000.00", summary["INR"]["pending"])
        self.assertEqual("5000.00", summary["USD"]["earned"])
        self.assertEqual("0.00", summary["INR"]["available"])

    def test_filters(self):
        self.pay(self.ANNUAL)

        base = f"/api/v1/agents/{self.ravi['id']}/commissions"
        self.assertEqual(1, len(self.root.get(base, {"status": "pending"}).data["data"]))
        self.assertEqual(0, len(self.root.get(base, {"status": "paid"}).data["data"]))
        self.assertEqual(422, self.root.get(base, {"status": "lost"}).status_code)

    def test_nobody_else_sees_or_changes_any_of_it(self):
        admin = client_for(factories.UserFactory(school=self.school, role=UserRole.SCHOOL_ADMIN))
        agent = client_for(Agent.objects.get(pk=self.ravi["id"]).user)

        for client in (admin, agent):
            for path in (
                f"/api/v1/schools/{self.school.id}/agent",
                f"/api/v1/agents/{self.ravi['id']}/schools",
                f"/api/v1/agents/{self.ravi['id']}/commissions",
                f"/api/v1/agents/{self.ravi['id']}/commission-summary",
            ):
                with self.subTest(path=path):
                    self.assertEqual(403, client.get(path).status_code)

            self.assertEqual(403, client.post(f"/api/v1/schools/{self.school.id}/agent",
                                              {"agent_id": self.meena["id"]}, format="json").status_code)
            self.assertEqual(403, client.post(f"/api/v1/schools/{self.school.id}/agent/end", {},
                                              format="json").status_code)

        self.assertEqual(1, AgentSchoolAssignment.objects.count())
