"""Payout requests, phase AG5 (docs/agents.md).

What this file guards: an agent asks only for what is available, at least
the minimum; asking reserves exactly that amount - minus lines first, the
oldest commission next, the last line split when it is bigger than what is
left - and two requests at once can never reserve the same money; the agent
may cancel only an undecided request of their own; only the Super Admin
approves, rejects (with a reason, which releases the money) and pays (with a
reference, only once approved, only once); the figures, the dashboard and the
reports follow.
"""

import datetime as dt
import threading
from decimal import Decimal

from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from school import factories
from school.agents.assignments import platform_today
from school.agents.commission import CommissionService
from school.agents.payouts import PayoutService, available
from school.enums import UserRole
from school.models import (
    Agent,
    AgentCommission,
    AgentNotice,
    AgentPayoutRequest,
    AgentSchoolAssignment,
    AgentSettings,
    AuditLog,
    Payment,
    School,
    User,
)

from .test_agent_commission_api import client_for
from .test_agent_portal_api import PortalTestCase
from .test_agent_reports_api import csv_rows


class PayoutTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        # Ravi's 5,000 and Meena's 320 are past their holding period.
        CommissionService.release_due(platform_today() + dt.timedelta(days=30))

    def ask(self, amount="3000", currency="INR", client=None, **extra):
        return (client or self.ravi_portal).post(
            "/api/v1/agent/payouts", {"currency_code": currency, "amount": amount, **extra}, format="json"
        )

    def asked(self, amount="3000", **extra) -> dict:
        response = self.ask(amount, **extra)
        self.assertEqual(201, response.status_code, response.data)
        return response.data

    def decide(self, payout, action, client=None, **body):
        return (client or self.root).post(f"/api/v1/agent-payouts/{payout['id']}/{action}", body, format="json")

    def available_inr(self, agent=None) -> Decimal:
        return available((agent or self.ravi)["id"], "INR")

    PAY = {"paid_on": None, "payment_mode": "bank_transfer", "payment_reference": "UTR-88121"}

    def pay_body(self):
        return {**self.PAY, "paid_on": platform_today().isoformat()}


class Asking(PayoutTestCase):
    def test_it_reserves_exactly_what_was_asked_and_splits_the_rest_off(self):
        payout = self.asked("3000", remarks="For November")

        self.assertRegex(payout["code"], r"^PR-\d{6}$")
        self.assertEqual("requested", payout["status"])
        self.assertEqual("5000.00", payout["balance_at_request"])
        self.assertEqual(["3000.00"], [line["amount"] for line in payout["lines"]])
        self.assertEqual(Decimal("2000.00"), self.available_inr())
        rest = AgentCommission.objects.get(status="available", agent_id=self.ravi["id"])
        self.assertEqual(Decimal("2000.00"), rest.amount)
        self.assertIsNotNone(rest.split_from_id)
        self.assertTrue(AuditLog.objects.filter(action="agent_payout.requested").exists())

    def test_money_owed_back_is_settled_first(self):
        payment = self.pay(self.ANNUAL, paid="10000")
        CommissionService.release_due(platform_today() + dt.timedelta(days=30))
        self.edit(payment, status="cancelled")
        self.assertEqual(Decimal("5000.00"), self.available_inr())

        payout = self.asked("5000")

        held = AgentCommission.objects.filter(payout_request_id=payout["id"])
        self.assertEqual(Decimal("5000.00"), sum(line.amount for line in held))
        self.assertTrue(any(line.amount < 0 for line in held))
        self.assertEqual(Decimal("0.00"), self.available_inr())

    def test_too_little_too_much_or_unreadable_is_refused(self):
        for body, field in (
            ({"amount": "99.99"}, "amount"),
            ({"amount": "5000.01"}, "amount"),
            ({"amount": None}, "amount"),
            ({"amount": "-5"}, "amount"),
            ({"currency": "RUPEES"}, "currency_code"),
        ):
            with self.subTest(body=body):
                response = self.ask(**body)
                self.assertEqual(422, response.status_code, response.data)
                self.assertIn(field, response.data["details"]["errors"])

        self.assertEqual(0, AgentPayoutRequest.objects.count())

    def test_the_minimum_follows_the_settings(self):
        self.root.patch("/api/v1/agent-settings", {"payout_minimum": "1000"}, format="json")

        self.assertEqual(422, self.ask("500").status_code)
        self.assertEqual(201, self.ask("1000").status_code)

    def test_nothing_requested_can_be_requested_again(self):
        self.asked("5000")

        self.assertEqual(422, self.ask("100").status_code)

    def test_their_list_shows_what_they_may_ask_for(self):
        self.asked("3000")

        data = self.ravi_portal.get("/api/v1/agent/payouts").data

        self.assertEqual({"INR": "2000.00"}, data["available"])
        self.assertEqual("100.00", data["minimum"])
        self.assertEqual(1, len(data["data"]))
        self.assertNotIn("decided_by", data["data"][0])


class CancellingTheirOwn(PayoutTestCase):
    def test_an_undecided_request_is_withdrawn_and_the_money_comes_back(self):
        payout = self.asked("3000")

        response = self.ravi_portal.post(f"/api/v1/agent/payouts/{payout['id']}/cancel")

        self.assertEqual("cancelled", response.data["status"])
        self.assertEqual(Decimal("5000.00"), self.available_inr())

    def test_not_once_decided_and_never_somebody_elses(self):
        payout = self.asked("3000")
        self.decide(payout, "approve")

        self.assertEqual(409, self.ravi_portal.post(f"/api/v1/agent/payouts/{payout['id']}/cancel").status_code)
        self.assertEqual(404, self.meena_portal.post(f"/api/v1/agent/payouts/{payout['id']}/cancel").status_code)
        self.assertEqual(404, self.meena_portal.get(f"/api/v1/agent/payouts/{payout['id']}").status_code)


class TheSuperAdminDecides(PayoutTestCase):
    def test_approve_then_pay(self):
        payout = self.asked("3000")

        approved = self.decide(payout, "approve")
        self.assertEqual("approved", approved.data["status"])
        self.assertIsNotNone(approved.data["decided_by"])

        paid = self.decide(payout, "pay", **self.pay_body())
        self.assertEqual("paid", paid.data["status"])
        self.assertEqual("UTR-88121", paid.data["payment_reference"])
        self.assertEqual({"paid"}, set(AgentCommission.objects.filter(payout_request_id=payout["id"])
                                       .values_list("status", flat=True)))
        self.assertEqual("3000.00", self.ravi_portal.get("/api/v1/agent/dashboard").data["by_currency"]["INR"]["paid"])

    def test_nothing_is_decided_or_paid_twice_or_out_of_turn(self):
        payout = self.asked("3000")

        self.assertEqual(409, self.decide(payout, "pay", **self.pay_body()).status_code)
        self.decide(payout, "approve")
        self.assertEqual(409, self.decide(payout, "approve").status_code)
        self.assertEqual(409, self.decide(payout, "reject", reason="Changed my mind").status_code)
        self.decide(payout, "pay", **self.pay_body())
        response = self.decide(payout, "pay", **self.pay_body())
        self.assertEqual(409, response.status_code)
        self.assertEqual("PAYOUT_NOT_ALLOWED", response.data["code"])

    def test_rejecting_needs_a_reason_and_releases_the_money(self):
        payout = self.asked("3000")

        self.assertIn("reason", self.decide(payout, "reject").data["details"]["errors"])
        rejected = self.decide(payout, "reject", reason="Bank details missing")

        self.assertEqual("rejected", rejected.data["status"])
        self.assertEqual(Decimal("5000.00"), self.available_inr())
        mine = self.ravi_portal.get("/api/v1/agent/payouts").data["data"][0]
        self.assertEqual("Bank details missing", mine["rejection_reason"])

    def test_paying_needs_a_reference_a_mode_and_no_future_date(self):
        payout = self.asked("3000")
        self.decide(payout, "approve")

        for body, field in (
            ({**self.pay_body(), "payment_reference": None}, "payment_reference"),
            ({**self.pay_body(), "payment_mode": "barter"}, "payment_mode"),
            ({**self.pay_body(), "paid_on": (platform_today() + dt.timedelta(days=1)).isoformat()}, "paid_on"),
        ):
            with self.subTest(body=body):
                self.assertIn(field, self.decide(payout, "pay", **body).data["details"]["errors"])

    def test_the_queue_puts_waiting_requests_first_with_the_balance_now(self):
        first = self.asked("1000")
        self.decide(first, "approve")
        self.decide(first, "pay", **self.pay_body())
        waiting = self.asked("1000")

        rows = self.root.get("/api/v1/agent-payouts").data["data"]

        self.assertEqual([waiting["id"], first["id"]], [row["id"] for row in rows])
        self.assertEqual("3000.00", rows[0]["available_now"])
        self.assertEqual([waiting["id"]], [r["id"] for r in self.root.get("/api/v1/agent-payouts",
                                                                          {"status": "requested"}).data["data"]])
        detail = self.root.get(f"/api/v1/agent-payouts/{waiting['id']}").data
        self.assertEqual(["1000.00"], [line["amount"] for line in detail["lines"]])

    def test_the_dashboard_cards(self):
        self.asked("1000")

        data = self.root.get("/api/v1/agents/dashboard").data

        self.assertEqual(2, data["agents"]["total"])
        self.assertEqual(2, data["agents"]["active"])
        self.assertEqual(2, data["schools_assigned"])
        self.assertEqual("5320.00", data["commission"]["INR"]["earned"])
        self.assertEqual(1, data["payout_requests"]["waiting"])


class OnlyTheRightPeople(PayoutTestCase):
    def test_agents_cannot_decide_and_nobody_else_touches_any_of_it(self):
        payout = self.asked("3000")
        admin = client_for(factories.UserFactory(school=self.school, role=UserRole.SCHOOL_ADMIN))

        for client in (self.ravi_portal, admin):
            with self.subTest(client=client):
                self.assertEqual(403, client.get("/api/v1/agent-payouts").status_code)
                self.assertEqual(403, self.decide(payout, "approve", client=client).status_code)
                self.assertEqual(403, self.decide(payout, "pay", client=client, **self.pay_body()).status_code)
                self.assertEqual(403, client.get("/api/v1/agents/dashboard").status_code)

        self.assertEqual(403, self.ask(client=self.root).status_code)
        self.assertEqual(403, self.ask(client=admin).status_code)
        self.assertEqual(404, self.decide(payout, "explode").status_code)


class TheReports(PayoutTestCase):
    def test_approved_and_payout_history(self):
        payout = self.asked("3000")
        self.decide(payout, "approve")

        approved = csv_rows(self.ravi_portal.get("/api/v1/agent/reports/approved", {"format": "csv"}))
        history = csv_rows(self.ravi_portal.get("/api/v1/agent/reports/payouts", {"format": "csv"}))

        self.assertEqual("INR 3,000.00", approved[1][6])
        self.assertEqual([payout["code"], "INR 3,000.00", "Approved"], [history[1][0], history[1][2], history[1][3]])

        from school.agents import reports
        page = reports.statement_html(Agent.objects.select_related("user").get(pk=self.ravi["id"]), {})
        self.assertIn(payout["code"], page)


class TwoRequestsAtOnce(TransactionTestCase):
    """Real transactions on real connections, so the lock is really taken:
    two requests for 3,000 against 5,000 - one is reserved, the other is
    refused, and nothing is reserved twice."""

    def setUp(self):
        now = timezone.now()
        self.school = factories.SchoolFactory(currency_code="INR")
        self.root = factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN)
        user = factories.UserFactory(school=None, role=UserRole.AGENT)
        self.agent = Agent.objects.create(user_id=user.id, code=f"AG-T{user.id}", joined_on=platform_today(),
                                          default_commission_rate=Decimal("10"), status="active",
                                          created_at=now, updated_at=now)
        period = AgentSchoolAssignment.objects.create(agent_id=self.agent.id, school_id=self.school.id,
                                                      commission_rate=Decimal("10"), starts_at=now,
                                                      created_at=now, updated_at=now)
        payment = Payment.objects.create(
            school_id=self.school.id, payment_type="annual_maintenance", amount=Decimal("50000"),
            paid_amount=Decimal("50000"), currency_code="INR", payment_date=platform_today(),
            payment_mode="upi", status="paid", created_by_id=self.root.id, created_at=now, updated_at=now,
        )
        AgentCommission.objects.create(
            agent_id=self.agent.id, school_id=self.school.id, payment_id=payment.id, assignment_id=period.id,
            kind="earned", billing_cycle=None, payment_type="annual_maintenance", received_total=Decimal("50000"),
            base_amount=Decimal("50000"), rate=Decimal("10"), amount=Decimal("5000"), currency_code="INR",
            status="available", available_on=platform_today(), created_at=now, updated_at=now,
        )
        self.users = [self.root.id, user.id]

    def tearDown(self):
        # By hand: in a --parallel worker the flush after a TransactionTestCase
        # skips these unmanaged tables, and the rows would outlive the test.
        AgentNotice.objects.filter(agent_id=self.agent.id).delete()
        AgentNotice.objects.filter(agent__isnull=True).delete()
        AgentCommission.objects.filter(agent_id=self.agent.id).delete()
        AgentPayoutRequest.objects.filter(agent_id=self.agent.id).delete()
        AgentSchoolAssignment.objects.filter(agent_id=self.agent.id).delete()
        Payment.objects.filter(school_id=self.school.id).delete()
        Agent.objects.filter(pk=self.agent.pk).delete()
        AuditLog.objects.filter(user_id__in=self.users).delete()
        AuditLog.objects.filter(entity_type="agent_payout_request").delete()
        AgentSettings.objects.all().delete()
        User.objects.filter(pk__in=self.users).delete()
        School.objects.filter(pk=self.school.pk).delete()

    def test_only_one_is_reserved(self):
        outcomes: list[str] = []
        start = threading.Barrier(2)

        def ask() -> None:
            try:
                start.wait(5)
                PayoutService.request(Agent.objects.get(pk=self.agent.pk), "INR", Decimal("3000"), None)
                outcomes.append("reserved")
            except Exception as failure:  # noqa: BLE001 - the refusal is what is being counted
                outcomes.append(type(failure).__name__)
            finally:
                connection.close()

        threads = [threading.Thread(target=ask) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)

        self.assertEqual(["ValidationError", "reserved"], sorted(outcomes))
        self.assertEqual(1, AgentPayoutRequest.objects.filter(agent_id=self.agent.id).count())
        held = AgentCommission.objects.filter(agent_id=self.agent.id, status="requested")
        self.assertEqual(Decimal("3000.00"), sum(line.amount for line in held))
        self.assertEqual(Decimal("2000.00"), available(self.agent.id, "INR"))
