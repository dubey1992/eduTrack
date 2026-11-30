"""Commission reports and statements, phase AG4 (docs/agents.md).

What this file guards: every report comes as CSV and as PDF from the same
rows; an agent downloads only their own, whatever they ask for; the Super
Admin reads any agent's and the report across agents; the statement carries
the agent, the period, the school-wise breakdown, every line and the
payouts; what cannot be read is refused; and the PDFs pass the house-style
check.
"""

import datetime as dt

from school import factories, pdf_design
from school.agents import portal, reports
from school.agents.assignments import platform_today
from school.enums import UserRole
from school.models import Agent

from .test_agent_commission_api import client_for
from .test_agent_portal_api import PortalTestCase


def csv_rows(response) -> list[list[str]]:
    import csv
    import io

    text = response.content.decode("utf-8").lstrip("﻿")
    return list(csv.reader(io.StringIO(text)))


class TheAgentsOwnReports(PortalTestCase):
    def get(self, kind, client=None, **params):
        return (client or self.ravi_portal).get(f"/api/v1/agent/reports/{kind}", params)

    def test_school_wise_as_csv(self):
        response = self.get("school-wise", format="csv")

        self.assertEqual(200, response.status_code)
        self.assertIn("text/csv", response["Content-Type"])
        rows = csv_rows(response)
        self.assertEqual(["School", "Rate", "Lines", "Earned", "Pending", "Available", "Requested", "Paid"], rows[0])
        self.assertEqual([self.school.name, "10.00%", "1", "INR 5,000.00", "INR 5,000.00", "INR 0.00",
                          "INR 0.00", "INR 0.00"], rows[1])

    def test_monthly_and_annual(self):
        month = csv_rows(self.get("monthly", format="csv"))
        year = csv_rows(self.get("annual", format="csv"))

        self.assertEqual(platform_today().strftime("%B %Y"), month[1][0])
        self.assertEqual(platform_today().strftime("%Y"), year[1][0])
        self.assertEqual("INR 5,000.00", year[1][1])

    def test_lines_by_status_and_by_date(self):
        pending = csv_rows(self.get("pending", format="csv"))
        paid = csv_rows(self.get("paid", format="csv"))
        tomorrow = (platform_today() + dt.timedelta(days=1)).isoformat()
        later = csv_rows(self.get("date-range", format="csv", **{"from": tomorrow}))

        self.assertEqual(2, len(pending))
        self.assertEqual("INR 50,000.00", pending[1][4])
        self.assertEqual("INR 5,000.00", pending[1][6])
        self.assertEqual(1, len(paid))
        self.assertEqual(1, len(later))

    def test_only_their_own_lines_whatever_is_asked(self):
        rows = csv_rows(self.get("date-range", format="csv", agent_id=self.meena["id"]))

        self.assertEqual({self.school.name}, {row[1] for row in rows[1:]})

    def test_the_statement_is_a_pdf_with_everything_in_it(self):
        response = self.get("statement")

        self.assertEqual(200, response.status_code)
        self.assertEqual("application/pdf", response["Content-Type"])
        self.assertTrue(response.content.startswith(b"%PDF"))

        agent = Agent.objects.select_related("user").get(pk=self.ravi["id"])
        page = reports.statement_html(agent, {})
        for expected in ("COMMISSION STATEMENT", agent.code, "Ravi Agent", "BY SCHOOL", "EVERY LINE", "PAYOUTS",
                         self.school.name, "INR 5,000.00", "All dates"):
            self.assertIn(expected, page)
        self.assertNotIn("West Academy", page)
        self.assertEqual(0, pdf_design.style_errors(page))

    def test_every_report_renders_and_passes_the_style_check(self):
        agent = Agent.objects.select_related("user").get(pk=self.ravi["id"])

        for kind in reports.KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(200, self.get(kind).status_code)
                page = reports.report_html(reports.build(kind, agent, {}), agent, agent.code)
                self.assertEqual(0, pdf_design.style_errors(page))

    def test_what_cannot_be_read_is_refused(self):
        self.assertEqual(404, self.get("everything").status_code)
        self.assertEqual(422, self.get("monthly", format="docx").status_code)
        self.assertEqual(422, self.get("monthly", **{"from": "yesterday"}).status_code)


class TheSuperAdminsReports(PortalTestCase):
    def test_any_agents_report_and_statement(self):
        rows = csv_rows(self.root.get(f"/api/v1/agents/{self.meena['id']}/reports/school-wise", {"format": "csv"}))
        statement = self.root.get(f"/api/v1/agents/{self.meena['id']}/reports/statement")

        self.assertEqual("West Academy", rows[1][0])
        self.assertEqual(200, statement.status_code)
        self.assertEqual(404, self.root.get("/api/v1/agents/999999/reports/monthly").status_code)

    def test_across_every_agent(self):
        response = self.root.get("/api/v1/agent-commission-report", {"format": "csv"})

        rows = csv_rows(response)
        self.assertEqual(["Agent", "Name", "Schools", "Earned", "Pending", "Available", "Requested", "Paid"], rows[0])
        self.assertEqual({self.ravi["code"]: "INR 5,000.00", self.meena["code"]: "INR 320.00"},
                         {row[0]: row[3] for row in rows[1:]})
        pdf = self.root.get("/api/v1/agent-commission-report")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        page = reports.report_html(reports.all_agents({}), None, "all-agents")
        self.assertEqual(0, pdf_design.style_errors(page))


class NobodyElse(PortalTestCase):
    def test_no_school_user_gets_any_and_no_agent_gets_the_super_admins(self):
        admin = client_for(factories.UserFactory(school=self.school, role=UserRole.SCHOOL_ADMIN))

        self.assertEqual(403, admin.get("/api/v1/agent/reports/monthly").status_code)
        self.assertEqual(403, self.root.get("/api/v1/agent/reports/monthly").status_code)
        for client in (admin, self.ravi_portal):
            with self.subTest(client=client):
                self.assertEqual(403, client.get(f"/api/v1/agents/{self.meena['id']}/reports/monthly").status_code)
                self.assertEqual(403, client.get("/api/v1/agent-commission-report").status_code)
