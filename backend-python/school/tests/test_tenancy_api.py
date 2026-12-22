"""A request made at a school's own address (docs/multi-tenant.md, T2).

What has to hold:

- **At abc.school365ai.com only abc's accounts get in** - abc's own, and its
  branches' (one tenant per group, D4). Anybody else's is refused, at sign-in
  and on every request after it, whatever their token or role. A Super Admin
  and an agent are platform accounts and use the main address.
- **The refusal teaches a guesser nothing.** Sign-in checks the address only
  once the password is right; a wrong one gets the same 401 as anywhere, and
  the refusal is never counted as a failed attempt.
- **The address only ever narrows.** No address - the main one, the phone
  apps - behaves exactly as before, for everybody.
- **An address nobody has is a 404**, before anything else runs.
"""

import re

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from config.cors import tenant_origin_patterns
from school import factories, tenancy, tokens
from school.enums import UserRole
from school.factories import TEST_PASSWORD
from school.models import PersonalAccessToken
from school.tests.test_attendants_api import LOGIN as CREW_LOGIN, MOBILE as CREW_MOBILE, AttendantTest
from school.tests.test_family_api import LOGIN as FAMILY_LOGIN, MOBILE as FAMILY_MOBILE, PASSCODE, FamilyTestCase

TENANT = "/api/v1/tenant"
SIGN_IN = "/api/v1/auth/login"
ME = "/api/v1/me"


class Hosts(SimpleTestCase):
    def test_one_label_under_the_base_domain_is_a_school_address(self):
        self.assertEqual("abc", tenancy.label_of_host("abc.school365ai.com"))
        self.assertEqual("abc", tenancy.label_of_host("ABC.School365AI.com:443"))
        self.assertEqual("abc", tenancy.label_of_host("abc.school365ai.com."))

    def test_anything_else_is_not(self):
        for host in ("school365ai.com", "x.abc.school365ai.com", "abc.school365ai.com.evil.test",
                     "abcschool365ai.com", "api.example.test", "127.0.0.1:8000", ""):
            with self.subTest(host=host):
                self.assertIsNone(tenancy.label_of_host(host))


class Origins(SimpleTestCase):
    def matches(self, origin, debug=False):
        return any(re.match(pattern, origin) for pattern in tenant_origin_patterns("school365ai.com", debug))

    def test_a_schools_address_over_https(self):
        self.assertTrue(self.matches("https://abc.school365ai.com"))
        self.assertTrue(self.matches("https://abc-2.school365ai.com"))

    def test_not_plain_http_deeper_labels_or_lookalikes(self):
        for origin in ("http://abc.school365ai.com", "https://a.b.school365ai.com", "https://abc.school365ai.com.evil.test",
                       "https://abcschool365ai.com", "https://-abc.school365ai.com", "https://abc.localhost:5000"):
            with self.subTest(origin=origin):
                self.assertFalse(self.matches(origin))

    def test_localhost_addresses_only_while_developing(self):
        self.assertTrue(self.matches("http://abc.localhost:5000", debug=True))
        self.assertFalse(self.matches("http://abc.localhost:5000", debug=False))


class TenancyTest(TestCase):
    def setUp(self):
        cache.clear()
        self.abc = factories.SchoolFactory(name="Abc School", subdomain="abc")
        self.abc_branch = factories.SchoolFactory(name="Abc North", parent_school=self.abc)
        self.xyz = factories.SchoolFactory(name="Xyz School", subdomain="xyz")

        self.abc_admin = factories.UserFactory(school=self.abc, role=UserRole.SCHOOL_ADMIN, email="admin@abc.invalid")
        self.abc_teacher = factories.UserFactory(school=self.abc, role=UserRole.TEACHER)
        self.branch_admin = factories.UserFactory(school=self.abc_branch, role=UserRole.SCHOOL_ADMIN)
        self.group_admin = factories.UserFactory(school=self.abc, role=UserRole.GROUP_ADMIN)
        self.xyz_admin = factories.UserFactory(school=self.xyz, role=UserRole.SCHOOL_ADMIN, email="admin@xyz.invalid")
        self.root = factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN, email="root@platform.invalid")
        self.agent = factories.UserFactory(school=None, role=UserRole.AGENT, email="agent@platform.invalid")

    def at(self, label=None, user=None) -> APIClient:
        client = APIClient()

        if label is not None:
            client.credentials(HTTP_X_SCHOOL_SUBDOMAIN=label)
        if user is not None:
            headers = {"HTTP_AUTHORIZATION": "Bearer " + tokens.issue(user)}
            if label is not None:
                headers["HTTP_X_SCHOOL_SUBDOMAIN"] = label
            client.credentials(**headers)

        return client

    def sign_in(self, email, label=None, password=TEST_PASSWORD):
        cache.clear()
        return self.at(label).post(SIGN_IN, {"email": email, "password": password}, format="json")


class WhichSchool(TenancyTest):
    def test_no_address_is_no_school(self):
        self.assertEqual({"school": None}, self.at().get(TENANT).data)

    def test_a_schools_address_names_it(self):
        response = self.at("abc").get(TENANT)

        self.assertEqual(200, response.status_code)
        self.assertEqual(
            {"school": {"name": "Abc School", "subdomain": "abc", "portal_url": "https://abc.school365ai.com"}},
            response.data,
        )

    def test_the_header_is_read_in_any_case(self):
        self.assertEqual("Abc School", self.at(" ABC ").get(TENANT).data["school"]["name"])

    def test_an_address_nobody_has_is_a_404_before_anything_else(self):
        for client in (self.at("nobody"), self.at("nobody", user=self.abc_admin)):
            with self.subTest():
                response = client.get(ME)

                self.assertEqual(404, response.status_code)
                self.assertEqual("SCHOOL_NOT_FOUND", response.json()["code"])
                self.assertIn("nobody.school365ai.com", response.json()["message"])

    def test_the_platforms_own_labels_are_no_school(self):
        for label in ("www", "api", "app"):
            with self.subTest(label=label):
                self.assertEqual({"school": None}, self.at(label).get(TENANT).data)

    def test_another_schools_token_does_not_turn_the_question_into_a_refusal(self):
        self.assertEqual("Abc School", self.at("abc", user=self.xyz_admin).get(TENANT).data["school"]["name"])

    @override_settings(ALLOWED_HOSTS=[".school365ai.com", "testserver"])
    def test_the_host_names_the_school_and_wins_over_the_header(self):
        response = APIClient().get(TENANT, HTTP_HOST="abc.school365ai.com", HTTP_X_SCHOOL_SUBDOMAIN="xyz")

        self.assertEqual("Abc School", response.data["school"]["name"])

    @override_settings(ALLOWED_HOSTS=[".school365ai.com", "testserver"])
    def test_on_the_shared_api_host_the_header_is_read(self):
        response = APIClient().get(TENANT, HTTP_HOST="api.school365ai.com", HTTP_X_SCHOOL_SUBDOMAIN="xyz")

        self.assertEqual("Xyz School", response.data["school"]["name"])


class SigningIn(TenancyTest):
    def test_a_schools_own_account_signs_in_at_its_address(self):
        response = self.sign_in("admin@abc.invalid", "abc")

        self.assertEqual(200, response.status_code, response.data)
        self.assertIn("token", response.data)

    def test_a_branch_account_signs_in_at_its_groups_address(self):
        response = self.sign_in(self.branch_admin.email, "abc")

        self.assertEqual(200, response.status_code, response.data)

    def test_another_schools_account_is_sent_to_its_own_address_and_gets_no_session(self):
        before = PersonalAccessToken.objects.count()

        response = self.sign_in("admin@xyz.invalid", "abc")

        self.assertEqual(403, response.status_code)
        self.assertEqual("WRONG_SCHOOL_ADDRESS", response.data["code"])
        self.assertEqual("This account belongs to another school. Sign in at xyz.school365ai.com.", response.data["message"])
        self.assertEqual("https://xyz.school365ai.com", response.data["details"]["portal_url"])
        self.assertEqual(before, PersonalAccessToken.objects.count())

    def test_a_branch_of_another_group_is_sent_to_its_groups_address(self):
        xyz_branch = factories.SchoolFactory(parent_school=self.xyz)
        user = factories.UserFactory(school=xyz_branch, role=UserRole.TEACHER)

        response = self.sign_in(user.email, "abc")

        self.assertEqual("https://xyz.school365ai.com", response.data["details"]["portal_url"])

    def test_a_wrong_password_is_the_same_401_as_anywhere_and_names_no_school(self):
        response = self.sign_in("admin@xyz.invalid", "abc", password="not-the-password")

        self.assertEqual(401, response.status_code)
        self.assertNotIn("xyz", str(response.data))

    def test_the_refusal_is_not_counted_as_a_failed_attempt(self):
        for _ in range(6):
            self.sign_in("admin@xyz.invalid", "abc")

        self.xyz_admin.refresh_from_db()
        self.assertEqual(0, self.xyz_admin.failed_login_attempts or 0)
        self.assertEqual(200, self.sign_in("admin@xyz.invalid", "xyz").status_code)

    def test_platform_accounts_use_the_main_address(self):
        for email in ("root@platform.invalid", "agent@platform.invalid"):
            with self.subTest(email=email):
                response = self.sign_in(email, "abc")

                self.assertEqual(403, response.status_code)
                self.assertEqual("WRONG_SCHOOL_ADDRESS", response.data["code"])
                self.assertIn("main School365AI address", response.data["message"])
                self.assertIsNone(response.data["details"]["portal_url"])

    def test_at_the_main_address_everybody_signs_in_as_before(self):
        for email in ("admin@abc.invalid", "admin@xyz.invalid", "root@platform.invalid"):
            with self.subTest(email=email):
                self.assertEqual(200, self.sign_in(email).status_code)


class EveryRequest(TenancyTest):
    def test_own_school_branch_and_group_accounts_are_let_in(self):
        for user in (self.abc_admin, self.abc_teacher, self.branch_admin, self.group_admin):
            with self.subTest(user=user.role):
                self.assertEqual(200, self.at("abc", user=user).get(ME).status_code)

    def test_another_schools_session_is_refused_at_this_address(self):
        response = self.at("abc", user=self.xyz_admin).get(ME)

        self.assertEqual(403, response.status_code)
        self.assertEqual("WRONG_SCHOOL_ADDRESS", response.data["code"])

    def test_a_branch_cannot_be_reached_through_another_groups_address(self):
        self.assertEqual(403, self.at("xyz", user=self.branch_admin).get(ME).status_code)

    def test_platform_sessions_are_refused_at_a_schools_address(self):
        for user in (self.root, self.agent):
            with self.subTest(role=user.role):
                self.assertEqual(403, self.at("abc", user=user).get(ME).status_code)

    def test_the_refusal_covers_writes_too(self):
        response = self.at("abc", user=self.xyz_admin).post("/api/v1/departments", {"name": "Stolen"}, format="json")

        self.assertEqual(403, response.status_code)
        self.assertEqual("WRONG_SCHOOL_ADDRESS", response.data["code"])

    def test_no_address_changes_nothing(self):
        for user in (self.abc_admin, self.xyz_admin, self.root):
            with self.subTest(role=user.role):
                self.assertEqual(200, self.at(user=user).get(ME).status_code)

    def test_the_address_never_widens_what_an_account_may_see(self):
        # Abc's teacher at Abc's address still cannot open Xyz's school record.
        response = self.at("abc", user=self.abc_teacher).get(f"/api/v1/schools/{self.xyz.id}")

        self.assertEqual(403, response.status_code)


class Cors(TenancyTest):
    def preflight(self, origin):
        return APIClient().options(
            ME,
            HTTP_ORIGIN=origin,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,x-school-subdomain",
        )

    def test_a_schools_address_may_call_the_api_and_say_where_it_is(self):
        response = self.preflight("https://abc.school365ai.com")

        self.assertEqual("https://abc.school365ai.com", response.headers.get("Access-Control-Allow-Origin"))
        self.assertIn("x-school-subdomain", response.headers.get("Access-Control-Allow-Headers", ""))

    def test_a_lookalike_may_not(self):
        for origin in ("https://abc.school365ai.com.evil.test", "http://abc.school365ai.com"):
            with self.subTest(origin=origin):
                self.assertIsNone(self.preflight(origin).headers.get("Access-Control-Allow-Origin"))


class CrewSigningIn(AttendantTest):
    def setUp(self):
        super().setUp()
        self.f["school"].subdomain = "crew-school"
        self.f["school"].save(update_fields=["subdomain"])
        self.elsewhere = factories.SchoolFactory(subdomain="elsewhere")
        _, self.secret = self.register()

    def crew_login(self, label):
        return self.anon().post(
            CREW_LOGIN, {"mobile": CREW_MOBILE, "passcode": "4827", "device_secret": self.secret},
            format="json", HTTP_X_SCHOOL_SUBDOMAIN=label,
        )

    def test_at_their_schools_address(self):
        self.assertEqual(200, self.crew_login("crew-school").status_code)

    def test_at_another_schools_address_after_the_right_passcode(self):
        response = self.crew_login("elsewhere")

        self.assertEqual(403, response.status_code)
        self.assertEqual("WRONG_SCHOOL_ADDRESS", response.data["code"])
        self.assertEqual("https://crew-school.school365ai.com", response.data["details"]["portal_url"])


class FamilySigningIn(FamilyTestCase):
    def setUp(self):
        super().setUp()
        self.school.subdomain = "family-school"
        self.school.save(update_fields=["subdomain"])
        factories.SchoolFactory(subdomain="elsewhere")
        _, self.secret = self.register()

    def family_login(self, label):
        cache.clear()
        return APIClient().post(
            FAMILY_LOGIN, {"mobile": FAMILY_MOBILE, "passcode": PASSCODE, "device_secret": self.secret},
            format="json", HTTP_X_SCHOOL_SUBDOMAIN=label,
        )

    def test_at_their_schools_address(self):
        self.assertEqual(200, self.family_login("family-school").status_code)

    def test_at_another_schools_address(self):
        response = self.family_login("elsewhere")

        self.assertEqual(403, response.status_code)
        self.assertEqual("WRONG_SCHOOL_ADDRESS", response.data["code"])
