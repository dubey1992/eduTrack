"""The Agent Portal's API, phase AG3 (docs/agents.md).

What this file guards: an agent sees their own schools, figures, lines and
summaries and nothing of anybody else's - another agent's school is "not
found", and an agent id in the request changes nothing; a school they had
before stays in their history with what it earned them; the filters narrow
what they see and refuse what they cannot read; they never see a school's
whole payment, only the maintenance their commission was worked from.
"""

import datetime as dt

from school import factories
from school.agents.assignments import platform_today
from school.enums import UserRole
from school.models import Agent, AgentCommission

from .test_agent_commission_api import CommissionTestCase, client_for


class PortalTestCase(CommissionTestCase):
    def setUp(self):
        super().setUp()
        self.assigned()
        self.west = factories.SchoolFactory(currency_code="INR", billing_cycle="monthly", name="West Academy")
        self.assign(self.meena, school=self.west)
        self.ravi_portal = client_for(Agent.objects.get(pk=self.ravi["id"]).user)
        self.meena_portal = client_for(Agent.objects.get(pk=self.meena["id"]).user)

        self.ravis_payment = self.pay(self.ANNUAL)
        self.meenas_payment = self.pay([{"service": "monthly_maintenance", "amount": "4000"}], school=self.west)


class TheDashboard(PortalTestCase):
    def test_their_schools_and_their_money_per_currency(self):
        response = self.ravi_portal.get("/api/v1/agent/dashboard")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual(1, response.data["schools_count"])
        self.assertEqual("5000.00", response.data["by_currency"]["INR"]["pending"])
        self.assertEqual("5000.00", response.data["by_currency"]["INR"]["earned"])
        self.assertEqual("0.00", response.data["by_currency"]["INR"]["available"])

    def test_nothing_of_another_agent_is_counted(self):
        data = self.meena_portal.get("/api/v1/agent/dashboard").data

        self.assertEqual("320.00", data["by_currency"]["INR"]["earned"])

    def test_filters_narrow_the_figures(self):
        def earned(**params):
            figures = self.ravi_portal.get("/api/v1/agent/dashboard", params).data["by_currency"]
            return figures.get("INR", {}).get("earned")

        tomorrow = (platform_today() + dt.timedelta(days=1)).isoformat()
        self.assertEqual("5000.00", earned(billing_cycle="annual"))
        self.assertIsNone(earned(billing_cycle="monthly"))
        self.assertIsNone(earned(**{"from": tomorrow}))
        self.assertEqual("5000.00", earned(to=platform_today().isoformat()))
        self.assertEqual("5000.00", earned(school_id=self.school.id))


class TheirSchools(PortalTestCase):
    def test_their_schools_with_their_periods_and_what_each_earned(self):
        rows = self.ravi_portal.get("/api/v1/agent/schools").data["data"]

        self.assertEqual([self.school.id], [row["id"] for row in rows])
        self.assertTrue(rows[0]["is_current"])
        self.assertEqual("10.00", rows[0]["periods"][0]["commission_rate"])
        self.assertEqual({"INR": "5000.00"}, rows[0]["earned"])
        self.assertNotIn("created_by", rows[0]["periods"][0])

    def test_a_school_they_had_stays_in_their_history(self):
        self.assign(self.meena)

        rows = self.ravi_portal.get("/api/v1/agent/schools").data["data"]

        self.assertEqual([self.school.id], [row["id"] for row in rows])
        self.assertFalse(rows[0]["is_current"])
        self.assertEqual({"INR": "5000.00"}, rows[0]["earned"])
        self.assertEqual(0, self.ravi_portal.get("/api/v1/agent/dashboard").data["schools_count"])

    def test_one_school_and_never_anybody_elses(self):
        self.assertEqual(self.school.id, self.ravi_portal.get(f"/api/v1/agent/schools/{self.school.id}").data["id"])
        self.assertEqual(404, self.ravi_portal.get(f"/api/v1/agent/schools/{self.west.id}").status_code)
        self.assertEqual(404, self.ravi_portal.get("/api/v1/agent/schools/999999").status_code)


class TheirLines(PortalTestCase):
    def lines(self, client=None, **params):
        response = (client or self.ravi_portal).get("/api/v1/agent/commissions", params)
        self.assertEqual(200, response.status_code, response.data)
        return response.data["data"]

    def test_only_their_own_and_an_agent_id_in_the_request_changes_nothing(self):
        mine = self.lines(agent_id=self.meena["id"])

        self.assertEqual([self.ravis_payment["id"]], [
            AgentCommission.objects.get(pk=row["id"]).payment_id for row in mine
        ])

    def test_the_maintenance_it_was_worked_from_never_the_whole_payment(self):
        row = self.lines()[0]

        self.assertEqual("50000.00", row["eligible_amount"])
        self.assertEqual("5000.00", row["amount"])
        self.assertNotIn("payment", row)
        self.assertNotIn("received_total", row)

    def test_filters_and_what_cannot_be_read(self):
        self.assertEqual(1, len(self.lines(status="pending")))
        self.assertEqual(0, len(self.lines(status="paid")))
        self.assertEqual(0, len(self.lines(school_id=self.west.id)))

        for params, field in (
            ({"status": "lost"}, "status"),
            ({"billing_cycle": "weekly"}, "billing_cycle"),
            ({"from": "yesterday"}, "from"),
            ({"from": "2026-12-10", "to": "2026-12-01"}, "to"),
            ({"school_id": "x"}, "school_id"),
        ):
            with self.subTest(params=params):
                response = self.ravi_portal.get("/api/v1/agent/commissions", params)
                self.assertEqual(422, response.status_code)
                self.assertIn(field, response.data["details"]["errors"])


class TheSummaries(PortalTestCase):
    def test_by_month_and_by_year(self):
        self.edit(self.ravis_payment, status="cancelled")
        self.pay(self.ANNUAL, paid="20000")

        month = self.ravi_portal.get("/api/v1/agent/summary").data
        year = self.ravi_portal.get("/api/v1/agent/summary", {"period": "year"}).data

        this_month = platform_today().strftime("%Y-%m")
        self.assertEqual("month", month["period"])
        self.assertEqual([(this_month, "INR", "2000.00", 3)],
                         [(r["period"], r["currency_code"], r["earned"], r["lines"]) for r in month["data"]])
        self.assertEqual(platform_today().strftime("%Y"), year["data"][0]["period"])
        self.assertEqual("2000.00", year["data"][0]["pending"])
        self.assertEqual(422, self.ravi_portal.get("/api/v1/agent/summary", {"period": "week"}).status_code)


class OnlyForAgents(PortalTestCase):
    def test_nobody_else_has_a_portal(self):
        admin = client_for(factories.UserFactory(school=self.school, role=UserRole.SCHOOL_ADMIN))

        for client in (self.root, admin):
            for path in (
                "/api/v1/agent/dashboard",
                "/api/v1/agent/schools",
                f"/api/v1/agent/schools/{self.school.id}",
                "/api/v1/agent/commissions",
                "/api/v1/agent/summary",
            ):
                with self.subTest(path=path):
                    self.assertEqual(403, client.get(path).status_code)
