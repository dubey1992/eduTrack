"""Agents, phase AG1 (docs/agents.md).

What this file guards: only the Super Admin adds, edits and switches agents;
an agent signs in like anybody else but their session reaches the Agent
Portal's API and nothing else; a disabled or deactivated agent is signed out
at once and cannot sign in; deactivating is for good; agents never show up
in Admin Users; and the billing cycle and Monthly Maintenance arrive where
schools and payments already are.
"""

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from school import factories, hashing, tokens
from school.enums import UserRole, UserStatus
from school.models import Agent, AgentSettings, AuditLog, PersonalAccessToken, QueuedJob, School, User

AGENTS = "/api/v1/agents"
PASSWORD = "Agent-Pass-2026!"


def client_for(user) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens.issue(user))
    return client


class AgentsTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.root_user = factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN)
        self.root = client_for(self.root_user)
        self.school = factories.SchoolFactory()
        self.school_admin = factories.UserFactory(school=self.school, role=UserRole.SCHOOL_ADMIN)

    def payload(self, **overrides) -> dict:
        body = {
            "first_name": "Ravi",
            "last_name": "Sharma",
            "email": "Ravi.Sharma@Example.com",
            "mobile": "+91 98100 00001",
            "address": "12 MG Road, Pune",
            "joined_on": "2026-11-01",
            "default_commission_rate": "10.00",
            "notes": "Covers Pune west",
        }
        body.update(overrides)
        return body

    def add(self, client=None, **overrides):
        return (client or self.root).post(AGENTS, self.payload(**overrides), format="json")

    def added(self, **overrides) -> dict:
        response = self.add(**overrides)
        self.assertEqual(201, response.status_code, response.data)
        return response.data

    def agent_client(self, data) -> APIClient:
        return client_for(User.objects.get(email=data["email"]))

    def refused(self, response) -> dict:
        self.assertEqual(422, response.status_code, response.data)
        return response.data["details"]["errors"]


class AddingAnAgent(AgentsTestCase):
    def test_the_super_admin_adds_one_with_a_sign_in_and_a_number(self):
        data = self.added()

        self.assertRegex(data["code"], r"^AG-\d{4}$")
        self.assertEqual("ravi.sharma@example.com", data["email"])
        self.assertEqual("10.00", data["default_commission_rate"])
        self.assertEqual("active", data["status"])
        user = User.objects.get(email="ravi.sharma@example.com")
        self.assertEqual(UserRole.AGENT, user.role)
        self.assertIsNone(user.school_id)
        self.assertEqual(user.id, Agent.objects.get(pk=data["id"]).user_id)
        self.assertTrue(AuditLog.objects.filter(action="agent.created", entity_id=data["id"]).exists())

    def test_without_a_password_they_are_emailed_a_link_to_set_one(self):
        self.added()

        job = QueuedJob.objects.get(name="password_reset_link")
        self.assertTrue(job.payload["welcome"])

    def test_with_a_password_no_link_is_sent_and_they_can_sign_in(self):
        self.added(password=PASSWORD)

        self.assertFalse(QueuedJob.objects.filter(name="password_reset_link").exists())
        response = APIClient().post(
            "/api/v1/auth/login", {"email": "ravi.sharma@example.com", "password": PASSWORD}, format="json"
        )
        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual("AGENT", response.data["user"]["role"])

    def test_two_agents_get_different_numbers(self):
        first = self.added()
        second = self.added(email="meena@example.com", mobile="+91 98100 00002")

        self.assertNotEqual(first["code"], second["code"])

    def test_what_is_wrong_is_named(self):
        factories.UserFactory(email="taken@example.com", school=self.school, role=UserRole.TEACHER)

        for fields, field in (
            ({"first_name": None}, "first_name"),
            ({"email": "not-an-address"}, "email"),
            ({"email": "TAKEN@example.com"}, "email"),
            ({"mobile": None}, "mobile"),
            ({"mobile": "call me"}, "mobile"),
            ({"joined_on": "yesterday"}, "joined_on"),
            ({"default_commission_rate": None}, "default_commission_rate"),
            ({"default_commission_rate": "0"}, "default_commission_rate"),
            ({"default_commission_rate": "100.01"}, "default_commission_rate"),
            ({"default_commission_rate": "7.125"}, "default_commission_rate"),
            ({"password": "short"}, "password"),
            ({"notes": "x" * 1001}, "notes"),
        ):
            with self.subTest(fields=fields):
                self.assertIn(field, self.refused(self.add(**fields)))

        self.assertEqual(0, Agent.objects.count())

    def test_nobody_but_the_super_admin_may(self):
        agent_data = self.added(password=PASSWORD)
        others = [
            client_for(self.school_admin),
            client_for(factories.UserFactory(school=self.school, role=UserRole.ACCOUNTANT)),
            client_for(factories.UserFactory(school=self.school, role=UserRole.GROUP_ADMIN)),
            self.agent_client(agent_data),
        ]

        for client in others:
            with self.subTest(client=client):
                self.assertEqual(403, self.add(client, email="other@example.com").status_code)
                self.assertEqual(403, client.get(AGENTS).status_code)
                self.assertEqual(403, client.get(f"{AGENTS}/{agent_data['id']}").status_code)
                self.assertEqual(
                    403, client.post(f"{AGENTS}/{agent_data['id']}/status", {"status": "disabled"}).status_code
                )
                self.assertEqual(403, client.get("/api/v1/agent-settings").status_code)

        self.assertEqual(1, Agent.objects.count())


class TheList(AgentsTestCase):
    def test_searched_and_filtered_and_paged(self):
        ravi = self.added()
        meena = self.added(first_name="Meena", last_name="Iyer", email="meena@example.com", mobile="+91 98100 00002")
        self.root.post(f"{AGENTS}/{meena['id']}/status", {"status": "disabled"}, format="json")

        def codes(**params):
            return [row["code"] for row in self.root.get(AGENTS, params).data["data"]]

        self.assertEqual([ravi["code"], meena["code"]], codes())
        self.assertEqual([meena["code"]], codes(search="meena iyer"))
        self.assertEqual([ravi["code"]], codes(search="98100 00001"))
        self.assertEqual([ravi["code"]], codes(search=ravi["code"].lower()))
        self.assertEqual([meena["code"]], codes(status="disabled"))
        self.assertEqual([meena["code"]], codes(per_page=1, page=2))


class EditingAnAgent(AgentsTestCase):
    def test_details_change_and_only_what_changed_is_audited(self):
        data = self.added()

        response = self.root.patch(
            f"{AGENTS}/{data['id']}",
            {"default_commission_rate": "12.50", "email": data["email"], "last_name": "Verma"},
            format="json",
        )

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual("12.50", response.data["default_commission_rate"])
        self.assertEqual("Ravi Verma", response.data["name"])
        entry = AuditLog.objects.get(action="agent.updated")
        self.assertEqual({"default_commission_rate", "last_name"}, set(entry.new_values))

    def test_an_address_another_account_has_is_refused(self):
        data = self.added()
        factories.UserFactory(email="taken@example.com", school=self.school, role=UserRole.TEACHER)

        errors = self.refused(self.root.patch(f"{AGENTS}/{data['id']}", {"email": "taken@example.com"}, format="json"))

        self.assertIn("email", errors)

    def test_a_deactivated_agent_is_history_and_stays_as_it_was(self):
        data = self.added()
        self.root.post(f"{AGENTS}/{data['id']}/status", {"status": "deactivated"}, format="json")

        response = self.root.patch(f"{AGENTS}/{data['id']}", {"notes": "back"}, format="json")

        self.assertEqual(409, response.status_code)
        self.assertEqual("AGENT_DEACTIVATED", response.data["code"])

    def test_an_unknown_agent_is_404(self):
        self.assertEqual(404, self.root.get(f"{AGENTS}/999999").status_code)


class SwitchingAnAgentOnAndOff(AgentsTestCase):
    def setUp(self):
        super().setUp()
        self.data = self.added(password=PASSWORD)
        self.user = User.objects.get(email=self.data["email"])
        self.portal = client_for(self.user)

    def status(self, status, reason=None):
        return self.root.post(
            f"{AGENTS}/{self.data['id']}/status", {"status": status, "reason": reason}, format="json"
        )

    def sign_in(self):
        return APIClient().post("/api/v1/auth/login", {"email": self.data["email"], "password": PASSWORD}, format="json")

    def test_disabled_they_are_signed_out_at_once_and_cannot_sign_in(self):
        response = self.status("disabled", "Paused while the contract is renewed")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual("disabled", response.data["status"])
        self.assertEqual(UserStatus.INACTIVE, User.objects.get(pk=self.user.pk).status)
        self.assertFalse(PersonalAccessToken.objects.filter(tokenable_id=self.user.pk).exists())
        self.assertEqual(401, self.portal.get("/api/v1/agent/me").status_code)
        refused = self.sign_in()
        self.assertEqual(403, refused.status_code)
        self.assertEqual("This agent account is switched off. Contact School365AI.", refused.data["message"])
        entry = AuditLog.objects.get(action="agent.status_changed")
        self.assertEqual("Paused while the contract is renewed", entry.new_values["reason"])

    def test_switched_back_on_they_can_sign_in_again(self):
        self.status("disabled")

        self.assertEqual("active", self.status("active").data["status"])
        self.assertEqual(200, self.sign_in().status_code)

    def test_deactivated_is_for_good(self):
        self.status("deactivated")

        response = self.status("active")

        self.assertEqual(409, response.status_code)
        self.assertEqual("AGENT_DEACTIVATED", response.data["code"])
        self.assertEqual(403, self.sign_in().status_code)
        self.assertTrue(Agent.objects.filter(pk=self.data["id"]).exists())

    def test_an_unknown_status_is_named(self):
        self.assertIn("status", self.refused(self.status("paused")))


class TheAgentsOwnSession(AgentsTestCase):
    def setUp(self):
        super().setUp()
        self.data = self.added(password=PASSWORD)
        self.portal = self.agent_client(self.data)

    def test_they_see_their_own_record_without_the_super_admins_notes(self):
        response = self.portal.get("/api/v1/agent/me")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual(self.data["code"], response.data["code"])
        self.assertNotIn("notes", response.data)
        self.assertEqual(200, self.portal.get("/api/v1/me").status_code)
        self.assertEqual(200, self.portal.get("/api/v1/auth/sessions").status_code)

    def test_nothing_of_a_school_or_the_platform_is_reachable(self):
        for path in (
            "/api/v1/students",
            "/api/v1/schools",
            "/api/v1/payments",
            "/api/v1/dashboard",
            "/api/v1/users",
            AGENTS,
        ):
            with self.subTest(path=path):
                response = self.portal.get(path)
                self.assertEqual(403, response.status_code)
                self.assertEqual("AGENT_PORTAL_ONLY", response.data["code"])

    def test_me_is_matched_exactly_not_as_a_prefix(self):
        from school.authentication import agent_may_reach

        self.assertTrue(agent_may_reach("/api/v1/me"))
        self.assertTrue(agent_may_reach("/api/v1/agent/me"))
        self.assertTrue(agent_may_reach("/api/v1/profile/photo"))
        self.assertFalse(agent_may_reach("/api/v1/meetings"))
        self.assertFalse(agent_may_reach("/api/v1/messages"))
        self.assertFalse(agent_may_reach("/api/v1/agents"))

    def test_signing_out_works(self):
        self.assertIn(self.portal.post("/api/v1/auth/logout").status_code, (200, 204))

    def test_nobody_else_has_an_agent_record_to_read(self):
        self.assertEqual(403, client_for(self.school_admin).get("/api/v1/agent/me").status_code)
        self.assertEqual(403, self.root.get("/api/v1/agent/me").status_code)


class KeptOutOfAdminUsers(AgentsTestCase):
    def test_agents_are_not_listed_or_editable_there(self):
        data = self.added()
        user = User.objects.get(email=data["email"])

        listed = [row["id"] for row in self.root.get("/api/v1/users", {"per_page": 100}).data["data"]]
        self.assertNotIn(user.id, listed)
        self.assertEqual(404, self.root.patch(f"/api/v1/users/{user.id}", {"status": "inactive"}, format="json").status_code)
        self.assertEqual(UserRole.AGENT, User.objects.get(pk=user.id).role)


class TheSettings(AgentsTestCase):
    def test_thirty_days_and_one_hundred_until_changed(self):
        self.assertEqual({"commission_hold_days": 30, "payout_minimum": "100.00"}, self.root.get("/api/v1/agent-settings").data)

        response = self.root.patch("/api/v1/agent-settings", {"commission_hold_days": 15}, format="json")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual(15, response.data["commission_hold_days"])
        self.assertEqual("100.00", response.data["payout_minimum"])
        self.assertEqual(1, AgentSettings.objects.count())
        self.assertTrue(AuditLog.objects.filter(action="agent_settings.updated").exists())

    def test_what_is_wrong_is_named(self):
        for body, field in (
            ({"commission_hold_days": 366}, "commission_hold_days"),
            ({"commission_hold_days": -1}, "commission_hold_days"),
            ({"payout_minimum": "0.50"}, "payout_minimum"),
            ({"payout_minimum": None}, "payout_minimum"),
        ):
            with self.subTest(body=body):
                self.assertIn(field, self.refused(self.root.patch("/api/v1/agent-settings", body, format="json")))


class BillingCycleAndMonthlyMaintenance(AgentsTestCase):
    def test_a_school_carries_its_billing_cycle(self):
        response = self.root.patch(f"/api/v1/schools/{self.school.id}", {"billing_cycle": "monthly"}, format="json")

        self.assertEqual(200, response.status_code, response.data)
        self.assertEqual("monthly", response.data["billing_cycle"])
        self.assertEqual("monthly", School.objects.get(pk=self.school.id).billing_cycle)
        self.assertIn(
            "billing_cycle",
            self.refused(self.root.patch(f"/api/v1/schools/{self.school.id}", {"billing_cycle": "weekly"}, format="json")),
        )

    def test_monthly_maintenance_can_be_recorded_and_prints_its_name(self):
        response = self.root.post(
            "/api/v1/payments",
            {
                "school_id": self.school.id,
                "items": [{"service": "monthly_maintenance", "amount": "4000"}],
                "payment_date": "2026-11-01",
                "payment_mode": "upi",
                "status": "paid",
            },
            format="json",
        )

        self.assertEqual(201, response.status_code, response.data)
        self.assertEqual("Monthly Maintenance", response.data["items"][0]["label"])
