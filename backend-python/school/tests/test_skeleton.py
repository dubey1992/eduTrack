"""What M7 claims, asserted.

The skeleton's job is narrow: describe the tables Laravel owns, and be able to
build enough of a school to test against. Endpoints come at M8. So these tests
ask only whether that groundwork holds - and they are deliberately about the
shapes the rest of the migration will lean on rather than about Django.

See ../../../docs/python-migration.md.
"""

from django.test import TestCase

from school import factories, models


class TheSchemaIsDescribed(TestCase):
    def test_every_domain_table_has_a_model(self):
        # 32 domain models, matching the 32 Eloquent ones exactly, plus three
        # that are not domain tables:
        #
        #   personal_access_tokens - added at M8 so both backends can read the
        #   same signed-in session (school/tokens.py).
        #   queued_jobs - added at M9 for the work this backend defers, which
        #   Laravel's own `jobs` table cannot hold (see its migration).
        #   password_reset_tokens - added at M11 so a reset link either backend
        #   sends is one either backend honours (PasswordResetService).
        #
        # And six that exist only on this backend, added with Phase 19 after
        # the port: audit_logs, salary_profiles, salary_components,
        # payroll_runs, payslips and payslip_lines (docs/payroll.md). Laravel's
        # migrations still create them; Laravel has no models for them.
        #
        # And, from 2026-10-01, the assessments work (docs/assessments.md):
        # academic_terms, then grade_scales and grade_bands, then
        # student_enrollments (docs/promotion.md), then assessments and
        # assessment_marks.
        #
        # And from 2026-10-20, biometric_devices (docs/biometric.md, B1) -
        # the fingerprint readers a school has - then biometric_punches with
        # B2, which is what they record.
        #
        # And from 2026-10-27, site_pages (docs/site-pages.md) - the public
        # website's own pages.
        #
        # And from 2026-10-28, fee_heads, fee_structures and fee_installments
        # (docs/fees.md, F1 "Fee Set-up"), then student_fee_dues with F2
        # "Dues" - what each student owes - then fee_receipts,
        # fee_receipt_allocations and fee_receipt_sequences with F3
        # "Collection & receipts", then fee_concessions with F4 "Discounts,
        # waivers and late fines", then fee_reminder_logs with F5 "Reminders,
        # reports and dashboard", then student_fee_credits with F6 "Credit
        # balance". And student_term_remarks, the class teacher's remark on
        # the progress report, and company_profiles, School365ai's own details
        # for its receipts (docs/pdf-design.md). Then analytics_school_days
        # and analytics_school_fee_days, the nightly snapshots behind the
        # analytics charts (docs/analytics.md, A1). Then demo_requests, the
        # marketing page's "Request a Demo" form (2026-10-29). Then
        # platform_messaging and platform_whatsapp_templates, School365ai's
        # own SMS and WhatsApp account (docs/platform-messaging.md, M1).
        #
        # Then absence_notes, a parent's note that their child will be away
        # (docs/parent-student-app.md, F5, 2026-11-17), then call_requests and
        # announcement_replies, a parent's call request and their answers to a
        # notice that asks.
        #
        # Then attendance_warnings and guardian_invites (docs/mobile-apps-
        # review.md, M8): a child's drop below the attendance line, and a
        # parent's request for a second guardian. Then announcement_attachments,
        # the files a notice carries (M9, 8.3), and teaching_report_photos
        # (M9, 6.6). Then ptm_meetings, ptm_meeting_sections, ptm_slots and
        # ptm_bookings, parent-teacher meetings booked from the Family app
        # (M12, 8.4). Then gallery_events and gallery_photos, events with
        # photos for the Family app (M12, 8.6).
        #
        # Then school_provisioning_steps, a school's set-up step by step
        # (docs/multi-tenant.md, T3, 2026-12-22) - the first table made after
        # the baseline, by migration 0005. Then school_signups, a school
        # signing itself up on the website (0006).
        #
        # If this number moves again, either a table arrived without a model
        # or a model was invented for a table that is not there. Changing the
        # number is how that gets noticed; it should never be done to make a
        # test pass.
        from django.apps import apps

        self.assertEqual(112, len(list(apps.get_app_config("school").get_models())))

    def test_django_owns_every_table_and_the_baseline_builds_them_all(self):
        # Since docs/schema-to-python.md S1 the migrations in school/migrations
        # own the schema. Every model is managed, and every model's table is
        # one the baseline creates or a later migration adds (listed here) - a
        # model with no table behind it would only fail at the first query that
        # touched it.
        import re
        from pathlib import Path

        from django.apps import apps

        found = list(apps.get_app_config("school").get_models())
        baseline = (Path(models.__file__).parent / "migrations" / "0001_baseline.sql").read_text(encoding="utf-8")
        created = set(re.findall(r"^CREATE TABLE public\.(\w+) \(", baseline, re.M))

        self.assertTrue(all(model._meta.managed for model in found))
        self.assertEqual(110, len(created))
        since_the_baseline = {
            "school_provisioning_steps",  # 0005 (docs/multi-tenant.md, T3)
            "school_signups",  # 0006 (docs/multi-tenant.md, "Website sign-up")
        }
        self.assertEqual(set(), {model._meta.db_table for model in found} - created - since_the_baseline)


class TheFactoriesBuildASchool(TestCase):
    def test_a_standalone_school_has_no_parent(self):
        school = factories.SchoolFactory()

        self.assertIsNone(school.parent_school, "most schools are standalone")
        self.assertEqual("active", school.status)

    def test_a_group_is_a_parent_and_its_branches(self):
        # A branch is a school row with a parent and nothing else - the whole
        # multi-branch feature rests on that (docs/branches.md), so the
        # factories have to be able to say it in one line.
        group = factories.SchoolFactory(name="St Mary's Group")
        north = factories.SchoolFactory(name="St Mary's North", parent_school=group)
        south = factories.SchoolFactory(name="St Mary's South", parent_school=group)

        branches = models.School.objects.filter(parent_school=group).order_by("id")

        self.assertEqual([north.id, south.id], [b.id for b in branches])
        self.assertEqual(group.id, north.parent_school_id)

    def test_an_employee_gets_a_login_and_a_profile_in_the_same_school(self):
        staff = factories.StaffProfileFactory()

        self.assertEqual("TEACHER", staff.user.role)
        self.assertEqual(
            staff.school_id,
            staff.user.school_id,
            "the employment record and the login must agree about which school",
        )

    def test_a_student_lands_in_the_school_that_owns_their_section(self):
        # The relationship a rewrite is most likely to get subtly wrong: a
        # student's school_id has to follow the section, not be set separately.
        student = factories.StudentFactory()

        self.assertEqual(
            student.class_section.school_class.school_id,
            student.school_id,
            "a student's school must be the one that owns their class",
        )

    def test_a_whole_school_can_be_built_from_the_factories(self):
        group = factories.SchoolFactory(name="Group")
        branch = factories.SchoolFactory(name="Branch", parent_school=group)

        department = factories.DepartmentFactory(school=branch)
        factories.StaffProfileFactory(
            user=factories.UserFactory(school=branch, role="TEACHER"),
            school=branch,
            department=department,
        )

        year = factories.AcademicYearFactory(school=branch)
        school_class = factories.SchoolClassFactory(academic_year=year, school=branch)
        section = factories.ClassSectionFactory(school_class=school_class)

        students = [factories.StudentFactory(class_section=section, school=branch) for _ in range(3)]

        self.assertEqual(3, models.Student.objects.filter(school=branch).count())
        self.assertEqual(1, models.StaffProfile.objects.filter(school=branch).count())
        self.assertEqual(branch.id, students[0].school_id)
        self.assertEqual(group.id, branch.parent_school_id)


class TheStoredShapesAreRight(TestCase):
    def test_a_decimal_column_keeps_its_scale(self):
        # Money and coordinates are the two places a float would be wrong, and
        # the wrongness would not show up until somebody reconciled a ledger.
        school = factories.SchoolFactory(latitude="28.6139000", longitude="77.2090000")
        school.refresh_from_db()

        self.assertEqual("28.6139000", str(school.latitude))

    def test_timestamps_come_back_in_utc(self):
        # eduTrack stores instants in UTC and resolves each school's local day
        # in application code. A backend that localised on read would move
        # attendance across a day boundary (docs/timezones.md).
        school = factories.SchoolFactory()
        school.refresh_from_db()

        self.assertEqual("UTC", str(school.created_at.tzinfo))
