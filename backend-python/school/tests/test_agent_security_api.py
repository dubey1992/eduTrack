"""The agents module's security sweep, phase AG7 (docs/agents.md).

Rather than trusting each view to remember its own check, this walks every
agent route the API has - so a route added later is swept too - and tries
it four ways: signed out, as a School Admin, as the Super Admin and as an
agent. Nobody may reach what is not theirs: the portal's routes are the
agent's alone, everything else is the Super Admin's alone, and nothing ever
answers a refused caller with a 2xx.

Then the ways an agent might reach another agent's records by changing an
id, and the rate limits on the two costly or noisy actions.
"""

import re

from config import urls
from school import factories
from school.enums import UserRole
from school.throttling import AgentReportThrottle
from school.views import agents as agent_views

from .test_agent_commission_api import client_for
from .test_agent_payouts_api import PayoutTestCase

PORTAL = "api/v1/agent/"


def agent_routes() -> list[str]:
    """Every route of the agents module, as written in config/urls.py."""
    found = []
    for pattern in urls.urlpatterns:
        route = str(pattern.pattern)
        if re.search(r"(^|/)agent|/agent($|/)", route) and route.startswith("api/v1/"):
            found.append(route)
    return found


class TheSweep(PayoutTestCase):
    def setUp(self):
        super().setUp()
        self.payout = self.asked("1000")
        self.admin = client_for(factories.UserFactory(school=self.school, role=UserRole.SCHOOL_ADMIN))
        self.anonymous = __import__("rest_framework.test", fromlist=["APIClient"]).APIClient()

    def concrete(self, route: str) -> str:
        values = {
            "agent_id": self.ravi["id"],
            "school_id": self.school.id,
            "payout_id": self.payout["id"],
            "kind": "monthly",
            "action": "approve",
        }
        path = re.sub(r"<(?:\w+:)?(\w+)>", lambda m: str(values[m.group(1)]), route)
        return "/" + path

    def test_every_agent_route_is_found(self):
        routes = agent_routes()

        self.assertGreaterEqual(len(routes), 25, routes)
        self.assertIn("api/v1/agent-payouts/<int:payout_id>/<slug:action>", routes)

    def test_nobody_reaches_what_is_not_theirs(self):
        problems = []

        for route in agent_routes():
            path = self.concrete(route)
            portal = route.startswith(PORTAL)
            refused = [("signed out", self.anonymous, {401}), ("a School Admin", self.admin, {403, 405})]
            refused.append(("the Super Admin", self.root, {403, 405}) if portal
                           else ("an agent", self.ravi_portal, {403}))

            for who, client, allowed in refused:
                for method in ("get", "post", "patch"):
                    status = getattr(client, method)(path, {}, format="json").status_code
                    if status not in allowed:
                        problems.append(f"{method.upper()} {path} as {who}: {status}")

        self.assertEqual([], problems)

    def test_an_agent_is_kept_out_of_every_school_and_platform_route(self):
        for path in ("/api/v1/students", "/api/v1/payments", "/api/v1/schools", "/api/v1/users",
                     "/api/v1/agents", "/api/v1/agent-payouts", "/api/v1/agents/dashboard"):
            with self.subTest(path=path):
                response = self.ravi_portal.get(path)
                self.assertEqual(403, response.status_code)
                self.assertEqual("AGENT_PORTAL_ONLY", response.data["code"])


class AnotherAgentsRecords(PayoutTestCase):
    """Meena tries Ravi's records by their ids: each is "not found", never
    refused - nothing tells her whether it exists."""

    def test_by_changing_an_id(self):
        ravis = self.asked("1000")
        notice_id = self.ravi_portal.get("/api/v1/agent/notices").data["data"][0]["id"]

        self.assertEqual(404, self.meena_portal.get(f"/api/v1/agent/payouts/{ravis['id']}").status_code)
        self.assertEqual(404, self.meena_portal.post(f"/api/v1/agent/payouts/{ravis['id']}/cancel").status_code)
        self.assertEqual(404, self.meena_portal.get(f"/api/v1/agent/schools/{self.school.id}").status_code)
        self.assertNotIn(notice_id, [row["id"] for row in self.meena_portal.get("/api/v1/agent/notices").data["data"]])

        # Marking "her" notices read leaves his unread.
        self.meena_portal.post("/api/v1/agent/notices/read")
        self.assertGreaterEqual(self.ravi_portal.get("/api/v1/agent/notices").data["unread"], 1)

    def test_query_parameters_never_widen_what_they_see(self):
        for path in ("/api/v1/agent/commissions", "/api/v1/agent/dashboard", "/api/v1/agent/summary"):
            with self.subTest(path=path):
                mine = self.meena_portal.get(path).data
                widened = self.meena_portal.get(path, {"agent_id": self.ravi["id"]}).data
                self.assertEqual(mine, widened)


class TheRateLimits(PayoutTestCase):
    def test_reports_and_payout_requests_are_limited(self):
        for view in (agent_views.my_report, agent_views.agent_report, agent_views.all_agents_report):
            self.assertIn(AgentReportThrottle, view.cls.throttle_classes)

        self.assertIn(agent_views.PayoutPostThrottle, agent_views.my_payouts.cls.throttle_classes)

    def test_asking_more_than_twenty_times_an_hour_is_refused(self):
        statuses = [self.ask("100").status_code for _ in range(21)]

        # Twenty asks pass the limit (most are refused for want of money);
        # the twenty-first is stopped before it is even read.
        self.assertNotIn(429, statuses[:20])
        self.assertEqual(429, statuses[20])
        self.assertEqual(200, self.ravi_portal.get("/api/v1/agent/payouts").status_code)
