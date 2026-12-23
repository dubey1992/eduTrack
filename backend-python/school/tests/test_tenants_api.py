"""The Super Admin's Tenants list, and switching a school off
(docs/multi-tenant.md, T4).

What has to hold:

- **A switched-off school is shut.** Nobody whose account belongs to it -
  staff, bus crew, families - can sign in, and whoever was signed in is
  signed out at once. The refusal comes only after the right password, so it
  tells a guesser nothing. Super Admin and agents have no school and are
  never stopped by it.
- **One row per address.** The list shows standalone schools and groups;
  a group's branches are counted into it, never listed on their own. Figures
  only - no student, staff or fee record.
- **Switching a tenant covers the whole group**, in one save, audited with
  the reason and how many sessions ended. A branch cannot be switched on its
  own from here.
- **Only a Super Admin** sees the list or switches anything.
"""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from school import factories, provisioning, tokens
from school.enums import ProvisioningStatus, SchoolStatus, UserRole, UserStatus
from school.factories import TEST_PASSWORD
from school.models import AuditLog, PersonalAccessToken, School, SchoolProvisioningStep
from school.tests.test_attendants_api import LOGIN as CREW_LOGIN, MOBILE as CREW_MOBILE, SETUP as CREW_SETUP
from school.tests.test_attendants_api import AttendantTest
from school.tests.test_family_api import LOGIN as FAMILY_LOGIN, MOBILE as FAMILY_MOBILE, PASSCODE, FamilyTestCase

TENANTS = "/api/v1/tenants"
SIGN_IN = "/api/v1/auth/login"
ME = "/api/v1/me"


def as_user(user) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens.issue(user))
    return client


def sessions_of(user) -> int:
    return PersonalAccessToken.objects.filter(tokenable_type=tokens.TOKENABLE_TYPE, tokenable_id=user.id).count()


class TenantsTest(TestCase):
    def setUp(self):
        cache.clear()
        self.super_admin = factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN)
        self.root = as_user(self.super_admin)
        self.school = factories.SchoolFactory(name="Greenfield", subdomain="greenfield")
        self.admin = factories.UserFactory(school=self.school, role=UserRole.SCHOOL_ADMIN)

    def sign_in(self, email):
        cache.clear()
        return APIClient().post(SIGN_IN, {"email": email, "password": TEST_PASSWORD}, format="json")

    def switch_off(self, school, **body):
        return self.root.post(f"{TENANTS}/{school.id}/deactivate", body, format="json")

    def switch_on(self, school, **body):
        return self.root.post(f"{TENANTS}/{school.id}/activate", body, format="json")


class ASwitchedOffSchool(TenantsTest):
    def test_its_staff_cannot_sign_in(self):
        self.switch_off(self.school)

        response = self.sign_in(self.admin.email)

        self.assertEqual(403, response.status_code)
        self.assertEqual("SCHOOL_INACTIVE", response.data["code"])
        self.assertIn("switched off", response.data["message"])

    def test_a_wrong_password_is_the_same_401_as_anywhere(self):
        self.switch_off(self.school)
        cache.clear()

        response = APIClient().post(SIGN_IN, {"email": self.admin.email, "password": "not-it"}, format="json")

        self.assertEqual(401, response.status_code)

    def test_whoever_was_signed_in_is_signed_out(self):
        teacher = factories.UserFactory(school=self.school, role=UserRole.TEACHER)
        session = as_user(teacher)
        self.assertEqual(200, session.get(ME).status_code)

        self.switch_off(self.school)

        self.assertEqual(0, sessions_of(teacher))
        self.assertEqual(401, session.get(ME).status_code)

    def test_a_session_that_slipped_past_is_refused_on_every_request(self):
        teacher = factories.UserFactory(school=self.school, role=UserRole.TEACHER)
        session = as_user(teacher)
        School.objects.filter(pk=self.school.pk).update(status=SchoolStatus.INACTIVE)

        self.assertEqual(401, session.get(ME).status_code)

    def test_the_schools_own_deactivate_does_the_same(self):
        session = as_user(self.admin)

        response = self.root.patch(f"/api/v1/schools/{self.school.id}/deactivate")

        self.assertEqual(200, response.status_code)
        self.assertEqual(0, sessions_of(self.admin))
        self.assertEqual(401, session.get(ME).status_code)
        self.assertEqual("SCHOOL_INACTIVE", self.sign_in(self.admin.email).data["code"])

    def test_other_schools_are_untouched(self):
        elsewhere = factories.UserFactory(school=factories.SchoolFactory(subdomain="elsewhere"))
        session = as_user(elsewhere)

        self.switch_off(self.school)

        self.assertEqual(200, session.get(ME).status_code)
        self.assertEqual(200, self.sign_in(elsewhere.email).status_code)

    def test_the_super_admin_is_never_stopped(self):
        self.switch_off(self.school)

        self.assertEqual(200, self.root.get(ME).status_code)
        self.assertEqual(200, self.sign_in(self.super_admin.email).status_code)

    def test_switched_back_on_they_sign_in_again(self):
        self.switch_off(self.school)
        self.switch_on(self.school)

        self.assertEqual(200, self.sign_in(self.admin.email).status_code)


class CrewAtASwitchedOffSchool(AttendantTest):
    def setUp(self):
        super().setUp()
        _, self.secret = self.register()
        # A fresh code from the office, issued before the school is switched off.
        self.code = self.code_for(None)
        School.objects.filter(pk=self.f["school"].pk).update(status=SchoolStatus.INACTIVE)

    def test_the_passcode_sign_in_is_refused(self):
        response = self.anon().post(
            CREW_LOGIN, {"mobile": CREW_MOBILE, "passcode": "4827", "device_secret": self.secret}, format="json"
        )

        self.assertEqual(403, response.status_code)
        self.assertEqual("SCHOOL_INACTIVE", response.data["code"])

    def test_setting_up_a_phone_is_refused(self):
        response = self.anon().post(CREW_SETUP, {
            "mobile": CREW_MOBILE, "setup_code": self.code, "passcode": "4827", "device_name": "Phone",
        }, format="json")

        self.assertEqual(403, response.status_code)
        self.assertEqual("SCHOOL_INACTIVE", response.data["code"])


class FamilyAtASwitchedOffSchool(FamilyTestCase):
    def setUp(self):
        super().setUp()
        _, self.secret = self.register()
        School.objects.filter(pk=self.school.pk).update(status=SchoolStatus.INACTIVE)

    def test_the_passcode_sign_in_is_refused(self):
        cache.clear()
        response = APIClient().post(
            FAMILY_LOGIN, {"mobile": FAMILY_MOBILE, "passcode": PASSCODE, "device_secret": self.secret}, format="json"
        )

        self.assertEqual(403, response.status_code)
        self.assertEqual("SCHOOL_INACTIVE", response.data["code"])


class TheList(TenantsTest):
    def setUp(self):
        super().setUp()
        self.group = factories.SchoolFactory(name="Hill Group", subdomain="hill-group", category="trial",
                                             trial_ends_on=timezone.now().date() + timedelta(days=10))
        self.branch = factories.SchoolFactory(name="Hill Branch", parent_school=self.group)

    def rows(self, **params) -> list[dict]:
        response = self.root.get(TENANTS, params)
        self.assertEqual(200, response.status_code, response.content)
        return response.json()["data"]

    def names(self, **params) -> list[str]:
        return [row["name"] for row in self.rows(**params)]

    def test_one_row_per_address_and_no_branch_rows(self):
        names = self.names()

        self.assertIn("Greenfield", names)
        self.assertIn("Hill Group", names)
        self.assertNotIn("Hill Branch", names)

    def test_a_row_carries_figures_only(self):
        factories.StudentFactory(class_section__school_class__school=self.group)
        factories.StudentFactory(class_section__school_class__school=self.branch)
        factories.StudentFactory(class_section__school_class__school=self.branch, status="inactive")
        factories.StaffProfileFactory(user__school=self.branch)

        [row] = [row for row in self.rows() if row["name"] == "Hill Group"]

        self.assertEqual("hill-group", row["subdomain"])
        self.assertEqual("https://hill-group.school365ai.com", row["portal_url"])
        self.assertEqual(1, row["branches"])
        self.assertEqual(2, row["students"])
        self.assertEqual(1, row["staff"])
        self.assertEqual("trial", row["category"])
        self.assertEqual(10, row["trial_days_left"])
        self.assertEqual("shared", row["database"])
        self.assertEqual(
            {"id", "name", "subdomain", "portal_url", "city", "country", "status", "category", "category_label",
             "trial_ends_on", "trial_ends_label", "trial_days_left", "setup", "branches", "students", "staff",
             "last_sign_in_at", "database", "created_at"},
            set(row),
        )

    def test_the_last_sign_in_counts_the_branches(self):
        branch_teacher = factories.UserFactory(school=self.branch, role=UserRole.TEACHER)
        self.sign_in(branch_teacher.email)

        [row] = [row for row in self.rows() if row["name"] == "Hill Group"]

        self.assertIsNotNone(row["last_sign_in_at"])
        self.assertIsNone([row for row in self.rows() if row["name"] == "Greenfield"][0]["last_sign_in_at"])

    def test_the_set_up_state_and_its_filter(self):
        provisioning.start(self.school)
        provisioning.start(self.group)
        SchoolProvisioningStep.objects.filter(school=self.group).update(status=ProvisioningStatus.DONE)
        SchoolProvisioningStep.objects.filter(school=self.school, step=provisioning.FIRST_ADMIN).update(
            status=ProvisioningStatus.FAILED
        )
        quiet = factories.SchoolFactory(name="No Steps", subdomain="no-steps")

        setups = {row["name"]: row["setup"] for row in self.rows()}

        self.assertEqual("failed", setups["Greenfield"])
        self.assertEqual("ready", setups["Hill Group"])
        self.assertEqual("in_progress", setups[quiet.name])
        self.assertEqual(["Greenfield"], self.names(setup="failed"))
        self.assertEqual(["Hill Group"], self.names(setup="ready"))
        self.assertEqual(["No Steps"], self.names(setup="in_progress"))

    def test_filters_by_status_category_and_search(self):
        self.switch_off(self.school)

        self.assertEqual(["Greenfield"], self.names(status="inactive"))
        self.assertEqual(["Hill Group"], self.names(category="trial"))
        self.assertEqual(["Hill Group"], self.names(search="hill-gr"))
        self.assertEqual([], self.names(search="Hill Branch"))

    def test_an_unknown_filter_value_is_ignored(self):
        self.assertEqual(2, len(self.rows(status="sleeping", setup="whatever")))

    def test_it_is_paginated(self):
        response = self.root.get(TENANTS, {"per_page": 1})

        self.assertEqual(1, len(response.json()["data"]))
        self.assertEqual(2, response.json()["meta"]["total"])


class SwitchingATenant(TenantsTest):
    def setUp(self):
        super().setUp()
        self.branch = factories.SchoolFactory(parent_school=self.school)
        self.branch_teacher = factories.UserFactory(school=self.branch, role=UserRole.TEACHER)

    def test_off_covers_the_branches_and_ends_their_sessions(self):
        as_user(self.branch_teacher)

        response = self.switch_off(self.school, reason="Trial misuse")

        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(2, response.data["schools"])
        self.assertEqual(1, response.data["sessions_ended"])
        self.assertIn("1 branch", response.data["message"])
        self.assertEqual({SchoolStatus.INACTIVE}, set(School.objects.filter(
            pk__in=[self.school.pk, self.branch.pk]).values_list("status", flat=True)))
        self.assertEqual("SCHOOL_INACTIVE", self.sign_in(self.branch_teacher.email).data["code"])

    def test_on_covers_the_branches_too(self):
        self.switch_off(self.school)

        response = self.switch_on(self.school)

        self.assertEqual(200, response.status_code)
        self.assertEqual(0, response.data["sessions_ended"])
        self.assertEqual({SchoolStatus.ACTIVE}, set(School.objects.filter(
            pk__in=[self.school.pk, self.branch.pk]).values_list("status", flat=True)))

    def test_it_is_audited_with_the_reason(self):
        as_user(self.admin)

        self.switch_off(self.school, reason="Trial misuse")

        entry = AuditLog.objects.get(action="school.deactivated", entity_id=self.school.id)
        self.assertEqual("Trial misuse", entry.new_values["reason"])
        self.assertEqual([self.branch.id], entry.new_values["branches"])
        self.assertEqual(1, entry.new_values["sessions_ended"])
        self.assertEqual(self.super_admin.id, entry.user_id)

    def test_switching_to_the_state_it_is_in_is_a_409(self):
        response = self.switch_on(self.school)

        self.assertEqual(409, response.status_code)
        self.assertEqual("TENANT_STATUS_UNCHANGED", response.data["code"])

    def test_a_branch_is_switched_with_its_group(self):
        response = self.switch_off(self.branch)

        self.assertEqual(409, response.status_code)
        self.assertEqual("NOT_A_TENANT", response.data["code"])
        self.assertEqual(SchoolStatus.ACTIVE, School.objects.get(pk=self.branch.pk).status)

    def test_a_reason_over_500_characters_is_refused(self):
        response = self.switch_off(self.school, reason="x" * 501)

        self.assertEqual(422, response.status_code)
        self.assertIn("reason", response.data["details"]["errors"])

    def test_an_unknown_school_is_a_404(self):
        self.assertEqual(404, self.root.post(f"{TENANTS}/999999/deactivate", {}, format="json").status_code)


class OnlyTheSuperAdmin(TenantsTest):
    def test_every_other_role_is_refused(self):
        for role in (UserRole.SCHOOL_ADMIN, UserRole.HOD, UserRole.TEACHER, UserRole.STAFF, UserRole.ACCOUNTANT,
                     UserRole.TRANSPORT_MANAGER):
            client = as_user(factories.UserFactory(school=self.school, role=role, status=UserStatus.ACTIVE))
            with self.subTest(role=role):
                self.assertEqual(403, client.get(TENANTS).status_code)
                self.assertEqual(403, client.post(f"{TENANTS}/{self.school.id}/deactivate", {}, format="json").status_code)
                self.assertEqual(403, client.post(f"{TENANTS}/{self.school.id}/activate", {}, format="json").status_code)

        self.assertEqual(SchoolStatus.ACTIVE, School.objects.get(pk=self.school.pk).status)

    def test_signed_out_is_a_401(self):
        self.assertEqual(401, APIClient().get(TENANTS).status_code)
