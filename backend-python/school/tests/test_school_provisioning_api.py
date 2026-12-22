"""A school's set-up, step by step (docs/multi-tenant.md, T3).

What has to hold:

- **Every new tenant gets its steps** - address, database, first School
  Admin - queued the moment Add School saves. A branch gets none: it is set up
  with its group.
- **The steps run in order and can be run again.** A step that is done is
  never redone; a failure stops the steps after it and says why, in words for
  the Super Admin, never a stack trace; a retry runs only what failed.
- **Only a Super Admin sees or retries it.** It is the platform's business,
  not the school's.
"""

import importlib
from datetime import timedelta
from unittest import mock

from django.apps import apps
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from school import factories, provisioning, queue, tokens
from school.enums import ProvisioningStatus, UserRole, UserStatus
from school.models import AuditLog, QueuedJob, School, SchoolProvisioningStep
from school.tests.test_schools_api import a_payload

SCHOOLS = "/api/v1/schools"


def steps(school) -> dict[str, str]:
    return dict(SchoolProvisioningStep.objects.filter(school=school).values_list("step", "status"))


class ProvisioningTest(TestCase):
    def setUp(self):
        cache.clear()
        self.root = self.as_user(factories.UserFactory(school=None, role=UserRole.SUPER_ADMIN))

    def as_user(self, user) -> APIClient:
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + tokens.issue(user))
        return client

    def add_school(self, **overrides) -> School:
        body = a_payload(admin_first_name="Ada", admin_last_name="Obi", admin_email="ada@greenfield.invalid")
        body.update(overrides)
        response = self.root.post(SCHOOLS, body, format="json")
        self.assertEqual(201, response.status_code, response.content)
        return School.objects.get(pk=response.json()["id"])

    def a_tenant(self, **fields) -> School:
        """A school as one is before its set-up runs: steps waiting."""
        school = factories.SchoolFactory(**fields)
        provisioning.start(school)
        return school

    def an_admin_for(self, school):
        return factories.UserFactory(school=school, role=UserRole.SCHOOL_ADMIN, status=UserStatus.ACTIVE)


class AddingASchool(ProvisioningTest):
    def test_add_school_queues_every_step(self):
        school = self.add_school()

        self.assertEqual({step: ProvisioningStatus.PENDING for step in provisioning.STEPS}, steps(school))
        self.assertTrue(QueuedJob.objects.filter(name=provisioning.PROVISION_SCHOOL).exists())

    def test_the_worker_sets_it_up(self):
        school = self.add_school()

        queue.work()

        self.assertEqual(
            {
                provisioning.ADDRESS: ProvisioningStatus.DONE,
                provisioning.DATABASE: ProvisioningStatus.SKIPPED,
                provisioning.FIRST_ADMIN: ProvisioningStatus.DONE,
            },
            steps(school),
        )
        body = self.root.get(f"{SCHOOLS}/{school.id}/provisioning").json()
        self.assertEqual(provisioning.READY, body["status"])
        details = {row["step"]: row["detail"] for row in body["steps"]}
        self.assertEqual("greenfield-academy.school365ai.com", details["address"])
        self.assertEqual(provisioning.SHARED_DATABASE, details["database"])
        self.assertEqual("ada@greenfield.invalid", details["first_admin"])

    def test_the_steps_come_in_the_order_they_run(self):
        school = self.add_school()

        body = self.root.get(f"{SCHOOLS}/{school.id}/provisioning").json()

        self.assertEqual(list(provisioning.STEPS), [row["step"] for row in body["steps"]])
        self.assertEqual(provisioning.IN_PROGRESS, body["status"])
        self.assertEqual("First School Admin", body["steps"][2]["label"])

    def test_a_branch_gets_no_steps(self):
        group = factories.SchoolFactory(subdomain="the-group")

        branch = self.add_school(parent_school_id=group.id, email="north@greenfield.invalid", admin_email="n@x.invalid")

        self.assertEqual({}, steps(branch))
        body = self.root.get(f"{SCHOOLS}/{branch.id}/provisioning").json()
        self.assertEqual({"status": provisioning.BRANCH, "steps": []}, body)

    def test_a_branch_that_leaves_its_group_is_set_up_as_a_tenant(self):
        group = factories.SchoolFactory(subdomain="the-group")
        branch = factories.SchoolFactory(name="North Branch", parent_school=group)

        response = self.root.patch(f"{SCHOOLS}/{branch.id}", {"parent_school_id": None}, format="json")

        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(set(provisioning.STEPS), set(steps(branch)))


class RunningTheSteps(ProvisioningTest):
    def test_no_school_admin_fails_that_step_and_says_what_to_do(self):
        school = self.a_tenant(subdomain="no-admin")

        provisioning.provision(school.id)

        row = SchoolProvisioningStep.objects.get(school=school, step=provisioning.FIRST_ADMIN)
        self.assertEqual(ProvisioningStatus.FAILED, row.status)
        self.assertEqual(provisioning.NO_ADMIN, row.detail)
        self.assertEqual(1, row.attempts)
        self.assertIsNotNone(row.finished_at)

    def test_an_inactive_school_admin_does_not_count(self):
        school = self.a_tenant(subdomain="gone-admin")
        factories.UserFactory(school=school, role=UserRole.SCHOOL_ADMIN, status=UserStatus.INACTIVE)

        provisioning.provision(school.id)

        self.assertEqual(ProvisioningStatus.FAILED, steps(school)[provisioning.FIRST_ADMIN])

    def test_a_failure_stops_the_steps_after_it(self):
        school = self.a_tenant(subdomain="www")  # reserved, so the address fails
        self.an_admin_for(school)

        provisioning.provision(school.id)

        self.assertEqual(ProvisioningStatus.FAILED, steps(school)[provisioning.ADDRESS])
        self.assertEqual(ProvisioningStatus.PENDING, steps(school)[provisioning.DATABASE])
        self.assertEqual(ProvisioningStatus.PENDING, steps(school)[provisioning.FIRST_ADMIN])

    def test_a_school_without_an_address_gets_one_made_from_its_name(self):
        school = self.a_tenant(name="Riverside Primary", subdomain=None)
        self.an_admin_for(school)

        provisioning.provision(school.id)

        school.refresh_from_db()
        self.assertEqual("riverside-primary", school.subdomain)
        self.assertEqual(ProvisioningStatus.DONE, steps(school)[provisioning.ADDRESS])

    def test_an_unexpected_error_is_recorded_in_plain_words(self):
        school = self.a_tenant(subdomain="boom")

        with mock.patch.dict(provisioning.RUNNERS, {provisioning.DATABASE: mock.Mock(side_effect=RuntimeError("pg"))}):
            with self.assertLogs("school.provisioning", level="ERROR"):
                provisioning.provision(school.id)

        row = SchoolProvisioningStep.objects.get(school=school, step=provisioning.DATABASE)
        self.assertEqual(ProvisioningStatus.FAILED, row.status)
        self.assertNotIn("pg", row.detail)
        self.assertNotIn("Traceback", row.detail)

    def test_a_step_that_is_done_is_never_run_again(self):
        school = self.a_tenant(subdomain="twice")
        self.an_admin_for(school)
        provisioning.provision(school.id)

        runner = mock.Mock(return_value=(ProvisioningStatus.DONE, "again"))
        with mock.patch.dict(provisioning.RUNNERS, {provisioning.ADDRESS: runner}):
            provisioning.provision(school.id)

        runner.assert_not_called()

    def test_a_step_another_worker_holds_is_left_alone(self):
        school = self.a_tenant(subdomain="busy")
        SchoolProvisioningStep.objects.filter(school=school, step=provisioning.ADDRESS).update(
            status=ProvisioningStatus.RUNNING, started_at=timezone.now()
        )

        provisioning.provision(school.id)

        self.assertEqual(ProvisioningStatus.RUNNING, steps(school)[provisioning.ADDRESS])
        self.assertEqual(ProvisioningStatus.PENDING, steps(school)[provisioning.DATABASE])

    def test_a_school_deleted_or_turned_branch_before_the_job_runs_is_skipped(self):
        group = factories.SchoolFactory(subdomain="the-group")
        school = self.a_tenant(subdomain="soon-a-branch")
        School.objects.filter(pk=school.id).update(parent_school=group)

        provisioning.provision(school.id)
        provisioning.provision(999999)

        self.assertEqual(ProvisioningStatus.PENDING, steps(school)[provisioning.ADDRESS])

    def test_starting_twice_adds_no_second_set_of_steps(self):
        school = self.a_tenant(subdomain="once")

        provisioning.start(school)

        self.assertEqual(len(provisioning.STEPS), SchoolProvisioningStep.objects.filter(school=school).count())


class Retrying(ProvisioningTest):
    def failed_school(self) -> School:
        school = self.a_tenant(subdomain="retry-me")
        provisioning.provision(school.id)
        return school

    def test_a_retry_runs_what_failed_once_the_cause_is_fixed(self):
        school = self.failed_school()
        self.an_admin_for(school)

        response = self.root.post(f"{SCHOOLS}/{school.id}/provisioning/retry")

        self.assertEqual(202, response.status_code, response.content)
        self.assertEqual(ProvisioningStatus.PENDING, steps(school)[provisioning.FIRST_ADMIN])
        queue.work()
        self.assertEqual(ProvisioningStatus.DONE, steps(school)[provisioning.FIRST_ADMIN])
        row = SchoolProvisioningStep.objects.get(school=school, step=provisioning.FIRST_ADMIN)
        self.assertEqual(2, row.attempts)

    def test_a_retry_is_audited(self):
        school = self.failed_school()

        self.root.post(f"{SCHOOLS}/{school.id}/provisioning/retry")

        log = AuditLog.objects.get(action="school.provisioning_retried")
        self.assertEqual("schools", log.module)
        self.assertEqual(school.id, log.entity_id)
        self.assertEqual({"steps": [provisioning.FIRST_ADMIN]}, log.new_values)

    def test_nothing_failed_is_nothing_to_retry(self):
        school = self.a_tenant(subdomain="all-good")
        self.an_admin_for(school)
        provisioning.provision(school.id)

        response = self.root.post(f"{SCHOOLS}/{school.id}/provisioning/retry")

        self.assertEqual(409, response.status_code)
        self.assertEqual("NOTHING_TO_RETRY", response.json()["code"])

    def test_a_step_stuck_running_may_be_retried_but_not_one_still_running(self):
        school = self.a_tenant(subdomain="stuck")
        SchoolProvisioningStep.objects.filter(school=school, step=provisioning.ADDRESS).update(
            status=ProvisioningStatus.RUNNING, started_at=timezone.now()
        )
        SchoolProvisioningStep.objects.filter(school=school).exclude(step=provisioning.ADDRESS).update(
            status=ProvisioningStatus.DONE
        )

        self.assertEqual(409, self.root.post(f"{SCHOOLS}/{school.id}/provisioning/retry").status_code)

        SchoolProvisioningStep.objects.filter(school=school, step=provisioning.ADDRESS).update(
            started_at=timezone.now() - provisioning.STUCK_AFTER - timedelta(minutes=1)
        )
        self.assertEqual(202, self.root.post(f"{SCHOOLS}/{school.id}/provisioning/retry").status_code)
        self.assertEqual(ProvisioningStatus.PENDING, steps(school)[provisioning.ADDRESS])

    def test_a_school_from_before_the_steps_gets_them_on_retry(self):
        school = factories.SchoolFactory(subdomain="older")
        self.an_admin_for(school)

        self.assertEqual(202, self.root.post(f"{SCHOOLS}/{school.id}/provisioning/retry").status_code)
        queue.work()

        body = self.root.get(f"{SCHOOLS}/{school.id}/provisioning").json()
        self.assertEqual(provisioning.READY, body["status"])

    def test_a_branch_has_nothing_to_retry(self):
        group = factories.SchoolFactory(subdomain="the-group")
        branch = factories.SchoolFactory(parent_school=group)

        response = self.root.post(f"{SCHOOLS}/{branch.id}/provisioning/retry")

        self.assertEqual(409, response.status_code)
        self.assertEqual("NOT_A_TENANT", response.json()["code"])


class WhoMay(ProvisioningTest):
    def test_only_a_super_admin_sees_or_retries_a_schools_set_up(self):
        school = self.a_tenant(subdomain="private")
        others = [
            UserRole.GROUP_ADMIN, UserRole.SCHOOL_ADMIN, UserRole.HOD, UserRole.TEACHER,
            UserRole.STAFF, UserRole.ACCOUNTANT, UserRole.TRANSPORT_MANAGER,
        ]

        for role in others:
            with self.subTest(role=role):
                client = self.as_user(factories.UserFactory(school=school, role=role))
                self.assertEqual(403, client.get(f"{SCHOOLS}/{school.id}/provisioning").status_code)
                self.assertEqual(403, client.post(f"{SCHOOLS}/{school.id}/provisioning/retry").status_code)

        self.assertEqual(200, self.root.get(f"{SCHOOLS}/{school.id}/provisioning").status_code)

    def test_signed_out_is_refused(self):
        school = self.a_tenant(subdomain="private")

        self.assertEqual(401, APIClient().get(f"{SCHOOLS}/{school.id}/provisioning").status_code)
        self.assertEqual(401, APIClient().post(f"{SCHOOLS}/{school.id}/provisioning/retry").status_code)

    def test_an_unknown_school_is_not_found(self):
        self.assertEqual(404, self.root.get(f"{SCHOOLS}/999999/provisioning").status_code)
        self.assertEqual(404, self.root.post(f"{SCHOOLS}/999999/provisioning/retry").status_code)

    def test_only_get_and_post(self):
        school = self.a_tenant(subdomain="verbs")

        self.assertEqual(405, self.root.post(f"{SCHOOLS}/{school.id}/provisioning").status_code)
        self.assertEqual(405, self.root.get(f"{SCHOOLS}/{school.id}/provisioning/retry").status_code)


class RecordingExistingSchools(TestCase):
    """The migration's record of the schools there before T3, run again."""

    def record(self):
        migration = importlib.import_module("school.migrations.0005_school_provisioning_steps")
        migration.record_existing(apps, None)

    def test_existing_tenants_are_recorded_as_set_up_and_branches_not_at_all(self):
        ready = factories.SchoolFactory(subdomain="ready")
        admin = factories.UserFactory(school=ready, role=UserRole.SCHOOL_ADMIN, status=UserStatus.ACTIVE)
        no_admin = factories.SchoolFactory(subdomain="no-admin")
        branch = factories.SchoolFactory(parent_school=ready)

        self.record()

        self.assertEqual(
            {"address": "done", "database": "skipped", "first_admin": "done"}, steps(ready)
        )
        self.assertEqual(
            admin.email,
            SchoolProvisioningStep.objects.get(school=ready, step="first_admin").detail,
        )
        self.assertEqual("failed", steps(no_admin)["first_admin"])
        self.assertEqual({}, steps(branch))
