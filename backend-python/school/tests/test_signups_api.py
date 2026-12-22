"""A school signing itself up on the website (docs/multi-tenant.md,
"Website sign-up", decided 2026-12-22).

What has to hold:

- **The form says the same thing whatever happens**, so it cannot be used to
  find out which addresses have accounts, and it is rate limited.
- **Nothing is trusted until the emailed link is used.** The link works once,
  for 24 hours, and is where the password is chosen; only the password's hash
  and the link's SHA-256 are ever stored.
- **A Super Admin approves each one.** Approving creates the school In Trial
  for 30 days with the person as its School Admin, signing in with the
  password they chose; rejecting creates nothing. Only a Super Admin sees
  or decides them.
"""

import datetime as dt
import re
from unittest import mock
from urllib.parse import unquote

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from school import factories, hashing, provisioning, queue, signups, tokens
from school.enums import SchoolCategory, SignupStatus, UserRole
from school.models import AuditLog, QueuedJob, School, SchoolProvisioningStep, SchoolSignup, User

SIGNUP = "/api/v1/signup"
VERIFY = "/api/v1/signup/verify"
SIGNUPS = "/api/v1/signups"
PASSWORD = "Greenfield!Trial2026"

FORM = {
    "school_name": "Greenfield Academy",
    "first_name": "Ada",
    "last_name": "Obi",
    "email": "Ada@Greenfield.invalid",
    "phone": "+234 8012345678",
    "address": "1 Test Road",
    "city": "Lagos",
    "state": "Lagos",
    "postal_code": "100001",
    "country": "Nigeria",
    "currency_code": "NGN",
    "timezone": "Africa/Lagos",
}


@override_settings(FRONTEND_URL="https://app.school365.invalid/")
class SignupTest(TestCase):
    def setUp(self):
        cache.clear()
        self.public = APIClient()
        self.root_user = factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN)
        self.root = self.as_user(self.root_user)

    def as_user(self, user) -> APIClient:
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens.issue(user))
        return client

    def sign_up(self, **overrides):
        body = dict(FORM)
        body.update(overrides)
        return self.public.post(SIGNUP, body, format="json")

    def link_token(self) -> str:
        queue.work()
        found = re.search(r"#/signup/verify\?token=(\S+)", mail.outbox[-1].body)
        return unquote(found.group(1))

    def verified(self, **overrides) -> SchoolSignup:
        """A sign-up whose email has been confirmed: awaiting approval."""
        self.sign_up(**overrides)
        token = self.link_token()
        self.assertEqual(200, self.public.post(VERIFY, {"token": token, "password": PASSWORD}, format="json").status_code)
        return SchoolSignup.objects.get(email=(overrides.get("email") or FORM["email"]).lower())


class TheForm(SignupTest):
    def test_a_sign_up_is_kept_and_a_link_emailed(self):
        response = self.sign_up()

        self.assertEqual(202, response.status_code, response.content)
        self.assertIn("sent a link", response.json()["message"])
        signup = SchoolSignup.objects.get()
        self.assertEqual("ada@greenfield.invalid", signup.email)
        self.assertEqual(SignupStatus.EMAIL_UNVERIFIED, signup.status)
        self.assertIsNone(signup.password)
        self.assertTrue(AuditLog.objects.filter(module="schools", entity_id=signup.id, user_id=None).exists())

        token = self.link_token()

        email = mail.outbox[0]
        self.assertEqual(["ada@greenfield.invalid"], email.to)
        self.assertIn("Greenfield Academy", email.subject)
        self.assertIn("https://app.school365.invalid/#/signup/verify?token=", email.body)
        signup.refresh_from_db()
        # Only its digest is kept, and the queue row never held it.
        self.assertEqual(signups.digest(token), signup.token_digest)
        self.assertNotIn(token, str(QueuedJob.objects.values_list("payload", flat=True)))

    def test_nothing_is_created_until_approved(self):
        self.sign_up()
        queue.work()

        self.assertFalse(School.objects.filter(email="ada@greenfield.invalid").exists())
        self.assertFalse(User.objects.filter(email="ada@greenfield.invalid").exists())

    def test_every_field_is_required_and_reported_together(self):
        response = self.public.post(SIGNUP, {}, format="json")

        self.assertEqual(422, response.status_code)
        errors = response.json()["details"]["errors"]
        for field in FORM:
            with self.subTest(field=field):
                self.assertIn(field, errors)
        self.assertFalse(SchoolSignup.objects.exists())

    def test_bad_values_are_refused_with_their_reasons(self):
        response = self.sign_up(email="not-an-email", currency_code="ngn", timezone="Mars/Olympus", phone="12")

        self.assertEqual(422, response.status_code)
        errors = response.json()["details"]["errors"]
        self.assertEqual({"email", "currency_code", "timezone", "phone"}, set(errors))

    def test_an_address_that_already_signs_in_gets_the_same_answer_and_no_email(self):
        factories.UserFactory(email="ada@greenfield.invalid")

        response = self.sign_up()
        queue.work()

        self.assertEqual(202, response.status_code)
        self.assertIn("sent a link", response.json()["message"])
        self.assertFalse(SchoolSignup.objects.exists())
        self.assertEqual([], mail.outbox)

    def test_a_schools_own_address_gets_the_same_answer_and_no_email(self):
        factories.SchoolFactory(email="ada@greenfield.invalid")

        self.assertEqual(202, self.sign_up().status_code)
        queue.work()

        self.assertFalse(SchoolSignup.objects.exists())
        self.assertEqual([], mail.outbox)

    def test_signing_up_again_before_using_the_link_keeps_one_row_and_a_new_link(self):
        self.sign_up()
        first = self.link_token()

        self.sign_up(school_name="Greenfield Academy Lagos")
        second = self.link_token()

        self.assertEqual(1, SchoolSignup.objects.count())
        self.assertEqual("Greenfield Academy Lagos", SchoolSignup.objects.get().school_name)
        self.assertNotEqual(first, second)
        self.assertEqual(410, self.public.get(VERIFY, {"token": first}).status_code)
        self.assertEqual(200, self.public.get(VERIFY, {"token": second}).status_code)

    def test_a_sign_up_already_awaiting_approval_is_not_replaced(self):
        self.verified()
        mail.outbox.clear()

        self.assertEqual(202, self.sign_up(school_name="Someone Else's Name").status_code)
        queue.work()

        signup = SchoolSignup.objects.get()
        self.assertEqual("Greenfield Academy", signup.school_name)
        self.assertEqual(SignupStatus.AWAITING_APPROVAL, signup.status)
        self.assertEqual([], mail.outbox)

    def test_the_form_is_rate_limited(self):
        for number in range(5):
            self.assertEqual(202, self.sign_up(email=f"a{number}@x.invalid").status_code)

        response = self.sign_up(email="sixth@x.invalid")

        self.assertEqual(429, response.status_code)
        self.assertFalse(SchoolSignup.objects.filter(email="sixth@x.invalid").exists())

    def test_the_time_zone_list_is_public_for_the_form(self):
        response = self.public.get("/api/v1/timezones", {"q": "lagos"})

        self.assertEqual(200, response.status_code)
        self.assertIn("Africa/Lagos", str(response.json()))


class TheLink(SignupTest):
    def test_opening_it_shows_whose_sign_up_it_is(self):
        self.sign_up()

        response = self.public.get(VERIFY, {"token": self.link_token()})

        self.assertEqual(200, response.status_code)
        self.assertEqual(
            {"school_name": "Greenfield Academy", "first_name": "Ada", "email": "ada@greenfield.invalid"},
            response.json(),
        )

    def test_choosing_a_password_confirms_the_email_and_waits_for_approval(self):
        self.sign_up()
        token = self.link_token()

        response = self.public.post(VERIFY, {"token": token, "password": PASSWORD}, format="json")

        self.assertEqual(200, response.status_code, response.content)
        self.assertIn("switched on", response.json()["message"])
        signup = SchoolSignup.objects.get()
        self.assertEqual(SignupStatus.AWAITING_APPROVAL, signup.status)
        self.assertIsNotNone(signup.verified_at)
        self.assertTrue(hashing.check(PASSWORD, signup.password))
        self.assertNotEqual(PASSWORD, signup.password)
        self.assertIsNone(signup.token_digest)
        self.assertTrue(AuditLog.objects.filter(action="signup.email_confirmed", entity_id=signup.id).exists())

    def test_the_link_works_once(self):
        self.sign_up()
        token = self.link_token()
        self.public.post(VERIFY, {"token": token, "password": PASSWORD}, format="json")

        again = self.public.post(VERIFY, {"token": token, "password": PASSWORD}, format="json")

        self.assertEqual(410, again.status_code)
        self.assertEqual("SIGNUP_LINK_INVALID", again.json()["code"])
        self.assertEqual(410, self.public.get(VERIFY, {"token": token}).status_code)

    def test_an_expired_link_does_not_work(self):
        self.sign_up()
        token = self.link_token()
        SchoolSignup.objects.update(token_expires_at=timezone.now() - dt.timedelta(minutes=1))

        self.assertEqual(410, self.public.get(VERIFY, {"token": token}).status_code)
        self.assertEqual(
            410, self.public.post(VERIFY, {"token": token, "password": PASSWORD}, format="json").status_code
        )
        self.assertEqual(SignupStatus.EMAIL_UNVERIFIED, SchoolSignup.objects.get().status)

    def test_a_made_up_or_missing_token_does_not_work(self):
        self.sign_up()
        queue.work()

        self.assertEqual(410, self.public.get(VERIFY, {"token": "made-up"}).status_code)
        self.assertEqual(410, self.public.get(VERIFY).status_code)

    def test_a_weak_password_is_refused_and_the_link_still_works(self):
        self.sign_up()
        token = self.link_token()

        response = self.public.post(VERIFY, {"token": token, "password": "short"}, format="json")

        self.assertEqual(422, response.status_code)
        self.assertIn("password", response.json()["details"]["errors"])
        self.assertEqual(200, self.public.get(VERIFY, {"token": token}).status_code)


class Approving(SignupTest):
    def test_approving_creates_the_school_in_trial_with_its_admin(self):
        signup = self.verified()

        with mock.patch.object(timezone, "now", return_value=dt.datetime(2026, 12, 22, 12, tzinfo=dt.timezone.utc)):
            response = self.root.post(f"{SIGNUPS}/{signup.id}/approve")

        self.assertEqual(200, response.status_code, response.content)
        body = response.json()
        self.assertEqual(SignupStatus.APPROVED, body["status"])
        school = School.objects.get(pk=body["school"]["id"])
        self.assertEqual("Greenfield Academy", school.name)
        self.assertEqual(SchoolCategory.TRIAL, school.category)
        self.assertEqual(dt.date(2027, 1, 21), school.trial_ends_on)
        self.assertEqual("NGN", school.currency_code)
        self.assertEqual("Africa/Lagos", school.timezone)
        self.assertEqual("greenfield-academy", school.subdomain)

        admin = User.objects.get(email="ada@greenfield.invalid")
        self.assertEqual(UserRole.SCHOOL_ADMIN, admin.role)
        self.assertEqual(school.id, admin.school_id)
        self.assertTrue(hashing.check(PASSWORD, admin.password))

        signup.refresh_from_db()
        self.assertIsNone(signup.password)
        self.assertEqual(self.root_user.id, signup.reviewed_by_id)
        self.assertTrue(AuditLog.objects.filter(action="signup.approved", entity_id=signup.id).exists())

    def test_the_new_admin_signs_in_with_the_password_they_chose(self):
        signup = self.verified()
        self.root.post(f"{SIGNUPS}/{signup.id}/approve")
        cache.clear()

        response = APIClient().post(
            "/api/v1/auth/login", {"email": "ada@greenfield.invalid", "password": PASSWORD}, format="json"
        )

        self.assertEqual(200, response.status_code, response.content)

    def test_the_welcome_says_sign_in_rather_than_set_a_password(self):
        signup = self.verified()
        mail.outbox.clear()
        self.root.post(f"{SIGNUPS}/{signup.id}/approve")

        queue.work()

        welcome = next(m for m in mail.outbox if m.to == ["ada@greenfield.invalid"] and "Welcome" in m.subject)
        self.assertIn("your password", welcome.body)
        self.assertNotIn("reset-password", welcome.body)

    def test_the_new_school_is_set_up_like_any_other(self):
        signup = self.verified()
        school_id = self.root.post(f"{SIGNUPS}/{signup.id}/approve").json()["school"]["id"]

        queue.work()

        statuses = dict(SchoolProvisioningStep.objects.filter(school_id=school_id).values_list("step", "status"))
        self.assertEqual("done", statuses[provisioning.FIRST_ADMIN])

    def test_only_one_awaiting_approval_can_be_approved(self):
        signup = self.verified()
        self.root.post(f"{SIGNUPS}/{signup.id}/approve")

        again = self.root.post(f"{SIGNUPS}/{signup.id}/approve")

        self.assertEqual(409, again.status_code)
        self.assertEqual("SIGNUP_NOT_AWAITING", again.json()["code"])
        self.assertEqual(1, School.objects.filter(email="ada@greenfield.invalid").count())

    def test_one_not_yet_confirmed_cannot_be_approved(self):
        self.sign_up()
        signup = SchoolSignup.objects.get()

        self.assertEqual(409, self.root.post(f"{SIGNUPS}/{signup.id}/approve").status_code)

    def test_an_email_taken_meanwhile_stops_the_approval_and_creates_nothing(self):
        signup = self.verified()
        factories.UserFactory(email="ada@greenfield.invalid")

        response = self.root.post(f"{SIGNUPS}/{signup.id}/approve")

        self.assertEqual(409, response.status_code)
        self.assertEqual("SIGNUP_EMAIL_TAKEN", response.json()["code"])
        self.assertFalse(School.objects.filter(name="Greenfield Academy").exists())
        signup.refresh_from_db()
        self.assertEqual(SignupStatus.AWAITING_APPROVAL, signup.status)


class Rejecting(SignupTest):
    def test_rejecting_creates_nothing_and_drops_the_password(self):
        signup = self.verified()

        response = self.root.post(f"{SIGNUPS}/{signup.id}/reject", {"reason": "Not a school."}, format="json")

        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(SignupStatus.REJECTED, response.json()["status"])
        self.assertEqual("Not a school.", response.json()["rejection_reason"])
        signup.refresh_from_db()
        self.assertIsNone(signup.password)
        self.assertFalse(School.objects.filter(email="ada@greenfield.invalid").exists())
        self.assertTrue(AuditLog.objects.filter(action="signup.rejected", entity_id=signup.id).exists())

    def test_a_reason_is_optional_but_not_endless(self):
        signup = self.verified()

        self.assertEqual(
            422, self.root.post(f"{SIGNUPS}/{signup.id}/reject", {"reason": "x" * 501}, format="json").status_code
        )
        self.assertEqual(200, self.root.post(f"{SIGNUPS}/{signup.id}/reject", {}, format="json").status_code)

    def test_a_decided_sign_up_cannot_be_rejected(self):
        signup = self.verified()
        self.root.post(f"{SIGNUPS}/{signup.id}/approve")

        self.assertEqual(409, self.root.post(f"{SIGNUPS}/{signup.id}/reject", {}, format="json").status_code)


class TheList(SignupTest):
    def test_the_list_shows_confirmed_sign_ups_newest_first_without_secrets(self):
        self.verified(email="first@x.invalid", school_name="First School")
        self.verified(email="second@x.invalid", school_name="Second School")
        self.sign_up(email="unconfirmed@x.invalid")

        response = self.root.get(SIGNUPS)

        self.assertEqual(200, response.status_code)
        rows = response.json()["data"]
        self.assertEqual(["Second School", "First School"], [row["school_name"] for row in rows])
        self.assertEqual("Awaiting approval", rows[0]["status_label"])
        for row in rows:
            self.assertNotIn("password", row)
            self.assertNotIn("token_digest", row)

    def test_it_filters_by_status_and_searches(self):
        first = self.verified(email="first@x.invalid", school_name="First School")
        self.verified(email="second@x.invalid", school_name="Second School")
        self.root.post(f"{SIGNUPS}/{first.id}/reject", {}, format="json")
        self.sign_up(email="unconfirmed@x.invalid")

        rejected = self.root.get(SIGNUPS, {"status": "rejected"}).json()["data"]
        unconfirmed = self.root.get(SIGNUPS, {"status": "email_unverified"}).json()["data"]
        found = self.root.get(SIGNUPS, {"search": "second"}).json()["data"]

        self.assertEqual(["First School"], [row["school_name"] for row in rejected])
        self.assertEqual(["unconfirmed@x.invalid"], [row["email"] for row in unconfirmed])
        self.assertEqual(["Second School"], [row["school_name"] for row in found])

    def test_the_list_is_paginated(self):
        self.verified()

        body = self.root.get(SIGNUPS, {"per_page": 1}).json()

        self.assertIn("meta", body)
        self.assertEqual(1, len(body["data"]))

    def test_one_sign_up_can_be_read(self):
        signup = self.verified()

        response = self.root.get(f"{SIGNUPS}/{signup.id}")

        self.assertEqual(200, response.status_code)
        self.assertEqual("ada@greenfield.invalid", response.json()["email"])
        self.assertEqual(404, self.root.get(f"{SIGNUPS}/999999").status_code)


class WhoMay(SignupTest):
    def test_only_a_super_admin_sees_or_decides_sign_ups(self):
        signup = self.verified()
        school = factories.SchoolFactory()

        for role in (UserRole.GROUP_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.TEACHER, UserRole.ACCOUNTANT):
            with self.subTest(role=role):
                client = self.as_user(factories.UserFactory(school=school, role=role))
                self.assertEqual(403, client.get(SIGNUPS).status_code)
                self.assertEqual(403, client.get(f"{SIGNUPS}/{signup.id}").status_code)
                self.assertEqual(403, client.post(f"{SIGNUPS}/{signup.id}/approve").status_code)
                self.assertEqual(403, client.post(f"{SIGNUPS}/{signup.id}/reject", {}, format="json").status_code)

        signup.refresh_from_db()
        self.assertEqual(SignupStatus.AWAITING_APPROVAL, signup.status)

    def test_signed_out_is_refused_the_review(self):
        signup = self.verified()

        self.assertEqual(401, APIClient().get(SIGNUPS).status_code)
        self.assertEqual(401, APIClient().post(f"{SIGNUPS}/{signup.id}/approve").status_code)
