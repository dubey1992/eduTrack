"""The tables.

Laravel's migrations built every one of these. Since 2026-12-13 Django owns
them: `school/migrations/0001_baseline` recreates that schema exactly (from a
dump, not from these classes), and every later change is a Django migration
generated from an edit here (docs/schema-to-python.md). So a change to a model
is a change to the database - run `makemigrations` and review what it writes.

Which is also why every relation is DO_NOTHING. The foreign keys carry their
own ON DELETE rules, set by the migrations and enforced by PostgreSQL;
restating them here would mean keeping the same decision in two places and
finding out they disagree on the day they do. Django is told not to
second-guess the database.

Generated from `manage.py inspectdb` against the real database and then
corrected: framework tables dropped, because Laravel owns its own queue, cache
and sessions and this backend will grow its own; classes named the way a person
would name them rather than after the table.

One correction is easy to undo by accident and worth naming here. Every
timestamp is a `UtcDateTimeField`, not a plain `DateTimeField`, because these
columns are `timestamp without time zone` holding UTC instants and Django
would otherwise hand back a naive datetime that the next `.astimezone()` reads
as machine-local. That cost five and a half hours on every instant the API
returned, with every test passing. See school/fields.py before changing one
back.

`manage.py check_models` is what proves this file still matches the tables. It
reads a row from each and touches every field, because the failure mode here is
a column that does not exist and is never selected.

The day this backend takes over is the day `managed` changes - deliberately, in
a commit of its own, not as a side effect of something else.
"""

from django.db import models

from . import week

from .enums import StudentStatus, UserStatus
from .fields import LaravelJSONField, UtcDateTimeField

class AcademicYear(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'academic_years'
        unique_together = (('school', 'name'),)

class AcademicTerm(models.Model):
    """A named, dated slice of one academic year (docs/assessments.md).

    A result belongs to a term rather than to the whole year, so "Term 1
    average" is a question the product can answer and a trend has a period to
    compare against.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='terms')
    name = models.CharField(max_length=50)
    sequence_number = models.SmallIntegerField()
    start_date = models.DateField()
    end_date = models.DateField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'academic_terms'
        unique_together = (('academic_year', 'name'), ('academic_year', 'sequence_number'))


class AuditLog(models.Model):
    """Who changed what, and what it was before (CLAUDE.md §13). Append-only:
    there is no updated_at, and nothing here edits a row. See school/audit.py."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING, blank=True, null=True)
    user = models.ForeignKey('User', models.DO_NOTHING, blank=True, null=True)
    action = models.CharField(max_length=64)
    module = models.CharField(max_length=32)
    entity_type = models.CharField(max_length=64)
    entity_id = models.BigIntegerField(blank=True, null=True)
    old_values = LaravelJSONField(blank=True, null=True)
    new_values = LaravelJSONField(blank=True, null=True)
    ip = models.CharField(max_length=45, blank=True, null=True)
    created_at = UtcDateTimeField()

    class Meta:
        db_table = 'audit_logs'


class Announcement(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    title = models.CharField(max_length=150)
    body = models.TextField()
    audience_type = models.CharField(max_length=30)
    audience_id = models.BigIntegerField(blank=True, null=True)
    audience_label = models.CharField(max_length=120)
    channels = models.CharField(max_length=20)
    expires_at = models.DateField(blank=True, null=True)
    published_by = models.ForeignKey('User', models.DO_NOTHING, db_column='published_by', blank=True, null=True)
    published_at = UtcDateTimeField()
    recipients_count = models.IntegerField()
    sms_count = models.IntegerField()
    in_app_count = models.IntegerField()
    # A notice that asks parents for a Yes/No (Family app, F5): the question,
    # and the last day answers are taken.
    reply_question = models.CharField(max_length=200, blank=True, null=True)
    reply_by = models.DateField(blank=True, null=True)
    deleted_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'announcements'

class Assessment(models.Model):
    """A class test: one subject, one section, one term (docs/assessments.md).

    Marks hang off this in the next slice. `status` is already meaningful:
    everything starts as a draft, and only a draft may be deleted.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING)
    academic_term = models.ForeignKey('AcademicTerm', models.DO_NOTHING)
    class_section = models.ForeignKey('ClassSection', models.DO_NOTHING)
    subject = models.ForeignKey('Subject', models.DO_NOTHING)
    syllabus_topic = models.ForeignKey('SyllabusTopic', models.DO_NOTHING, blank=True, null=True)
    grade_scale = models.ForeignKey('GradeScale', models.DO_NOTHING, blank=True, null=True)
    type = models.CharField(max_length=20)
    title = models.CharField(max_length=150)
    max_marks = models.DecimalField(max_digits=6, decimal_places=2)
    pass_marks = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    weightage = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    assessment_date = models.DateField()
    status = models.CharField(max_length=16)
    created_by = models.ForeignKey('User', models.DO_NOTHING, db_column='created_by', related_name='+')
    published_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='published_by', blank=True, null=True, related_name='+'
    )
    published_at = UtcDateTimeField(blank=True, null=True)
    # When the guardians were told. Set once and never cleared by a reopen,
    # so republishing a corrected result does not tell them twice.
    results_announced_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'assessments'

    def is_draft(self) -> bool:
        return self.status == 'draft'


class AssessmentMark(models.Model):
    """One student's mark in one class test (docs/assessments.md).

    Absent is not zero: `marks_obtained` is null and `is_absent` says why,
    so an absentee leaves the average's denominator instead of dragging it
    down. `grade` is written at publish and frozen there.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    assessment = models.ForeignKey('Assessment', models.DO_NOTHING, related_name='marks')
    student = models.ForeignKey('Student', models.DO_NOTHING)
    marks_obtained = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    is_absent = models.BooleanField()
    grade = models.CharField(max_length=10, blank=True, null=True)
    remarks = models.CharField(max_length=255, blank=True, null=True)
    entered_by = models.ForeignKey('User', models.DO_NOTHING, db_column='entered_by', related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'assessment_marks'
        unique_together = (('assessment', 'student'),)


class Attendance(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    academic_year = models.ForeignKey(AcademicYear, models.DO_NOTHING)
    class_section = models.ForeignKey('ClassSection', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING)
    attendance_date = models.DateField()
    status = models.CharField(max_length=255)
    remarks = models.CharField(max_length=255, blank=True, null=True)
    marked_by = models.ForeignKey('User', models.DO_NOTHING, db_column='marked_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'attendances'
        unique_together = (('class_section', 'student', 'attendance_date'),)

class ClassSection(models.Model):
    id = models.BigAutoField(primary_key=True)
    school_class = models.ForeignKey('SchoolClass', models.DO_NOTHING)
    name = models.CharField(max_length=10)
    room_number = models.CharField(max_length=20, blank=True, null=True)
    class_teacher = models.ForeignKey('User', models.DO_NOTHING, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'class_sections'
        unique_together = (('school_class', 'name'),)

class CommunicationSetting(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.OneToOneField('School', models.DO_NOTHING)
    sms_enabled = models.BooleanField()
    attendance_alerts = models.CharField(max_length=20)
    transport_alerts_enabled = models.BooleanField()
    leave_alerts_enabled = models.BooleanField()
    # Whether a published result reaches the guardians (docs/assessments.md).
    result_alerts_enabled = models.BooleanField(default=True)
    provider = models.CharField(max_length=50)
    sender_id = models.CharField(max_length=20, blank=True, null=True)
    # WhatsApp and email as channels, and the school's own provider accounts
    # (encrypted JSON keyed by provider - see school/crypto.py). Both channels
    # are off until the school turns them on.
    whatsapp_enabled = models.BooleanField(default=False)
    whatsapp_provider = models.CharField(max_length=50, default="log")
    email_enabled = models.BooleanField(default=False)
    credentials = models.TextField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'communication_settings'

class DailyTeachingReport(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    timetable_entry = models.ForeignKey('TimetableEntry', models.DO_NOTHING)
    teacher = models.ForeignKey('User', models.DO_NOTHING)
    report_date = models.DateField()
    topic_taught = models.CharField(max_length=255)
    # The syllabus topic the lesson was about, where it was one. Null for a
    # revision period, a test, or any of the reports filed before the column
    # existed - `topic_taught` still says what happened (docs/insights.md).
    syllabus_topic = models.ForeignKey('SyllabusTopic', models.DO_NOTHING, blank=True, null=True)
    homework = models.CharField(max_length=500, blank=True, null=True)
    remarks = models.CharField(max_length=500, blank=True, null=True)
    # The HOD's note: required when a report is sent back, optional when it
    # is reviewed (docs/teacher-app.md, T7).
    review_note = models.CharField(max_length=500, blank=True, null=True)
    reviewed_by = models.ForeignKey('User', models.DO_NOTHING, db_column='reviewed_by', related_name='dailyteachingreports_reviewed_by_set', blank=True, null=True)
    reviewed_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    # Sent back to the teacher for changes and not yet sent again; cleared
    # when they resubmit. Read with reviewed_by for the report's state.
    returned_at = UtcDateTimeField(blank=True, null=True)
    returned_by = models.ForeignKey('User', models.DO_NOTHING, db_column='returned_by', related_name='dailyteachingreports_returned_by_set', blank=True, null=True)

    class Meta:
        db_table = 'daily_teaching_reports'
        unique_together = (('timetable_entry', 'report_date'),)

class Department(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    name = models.CharField(max_length=100)
    hod_user = models.ForeignKey('User', models.DO_NOTHING, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'departments'
        unique_together = (('school', 'name'),)

class Driver(models.Model):
    """A driver, and their licence. Where [staff_profile] is set, the record
    is also a person who can sign in to the app (docs/driver-app.md)."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=20, blank=True, null=True)
    # Nullable: a school records a driver long before that driver has a
    # login, often before they have started. One each way - one person is
    # one driver - so two records cannot claim the same employee.
    staff_profile = models.OneToOneField('StaffProfile', models.DO_NOTHING, blank=True, null=True)
    licence_number = models.CharField(max_length=50)
    licence_expiry = models.DateField(blank=True, null=True)
    status = models.CharField(max_length=20)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'drivers'
        unique_together = (('school', 'licence_number'),)

class EarlyAccessRequest(models.Model):
    id = models.BigAutoField(primary_key=True)
    school_name = models.CharField(max_length=150)
    contact_name = models.CharField(max_length=150)
    contact_role = models.CharField(max_length=100, blank=True, null=True)
    email = models.CharField(max_length=255)
    phone = models.CharField(max_length=20)
    city = models.CharField(max_length=100)
    country = models.CharField(max_length=100)
    expected_students = models.IntegerField(blank=True, null=True)
    current_software = models.CharField(max_length=150, blank=True, null=True)
    message = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=20)
    notes = models.TextField(blank=True, null=True)
    converted_school = models.ForeignKey('School', models.DO_NOTHING, blank=True, null=True)
    reviewed_by = models.ForeignKey('User', models.DO_NOTHING, db_column='reviewed_by', blank=True, null=True)
    reviewed_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'early_access_requests'


class FeeHead(models.Model):
    """A school's fee type - Tuition, Exam, Library... (docs/fees.md, F1).

    One head per school is Transport (`is_transport`): bus route fees hang
    off it, so it is created by the application and never renamed, retired
    or deleted. Names are unique per school without regard to case, which the
    application checks - the unique key is case-sensitive on PostgreSQL.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    name = models.CharField(max_length=100)
    is_transport = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_heads'
        unique_together = (('school', 'name'),)


class FeeStructure(models.Model):
    """One fee for one academic year: a class's fee for one head, or a bus
    route's Transport fee - exactly one of the two. A draft until published
    (docs/fees.md, F1)."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING)
    school_class = models.ForeignKey('SchoolClass', models.DO_NOTHING, blank=True, null=True)
    transport_route = models.ForeignKey('TransportRoute', models.DO_NOTHING, blank=True, null=True)
    fee_head = models.ForeignKey('FeeHead', models.DO_NOTHING, related_name='structures')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    frequency = models.CharField(max_length=20)
    status = models.CharField(max_length=20, default='draft')
    published_at = UtcDateTimeField(blank=True, null=True)
    published_by = models.ForeignKey('User', models.DO_NOTHING, db_column='published_by', blank=True, null=True, related_name='+')
    created_by = models.ForeignKey('User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_structures'
        unique_together = (
            ('academic_year', 'school_class', 'fee_head'),
            ('academic_year', 'transport_route', 'fee_head'),
        )


class FeeInstallment(models.Model):
    """One slice of a fee structure, with its own due date. A structure's
    installments add up to its amount exactly."""

    id = models.BigAutoField(primary_key=True)
    fee_structure = models.ForeignKey('FeeStructure', models.DO_NOTHING, related_name='installments')
    sequence = models.SmallIntegerField()
    label = models.CharField(max_length=60)
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_installments'
        unique_together = (('fee_structure', 'sequence'),)


class StudentFeeDue(models.Model):
    """One line on a student's fee account: one installment of one published
    fee (docs/fees.md, F2). Created, revived, re-priced and cancelled only by
    school/fees/dues.py - never typed - and never deleted. `paid_amount` moves
    with receipts (F3, school/fees/receipts.py); `discount_amount` follows the
    student's active concessions (F4).

    `kind` is `installment`, or `late_fine` for a fine added by
    school/fees/fines.py: a fine has no structure or installment, and points
    at the installment due it is for (`fine_for_due`, unique - one fine per
    installment, ever)."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='fee_dues')
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='+')
    fee_structure = models.ForeignKey('FeeStructure', models.DO_NOTHING, blank=True, null=True, related_name='dues')
    fee_installment = models.ForeignKey(
        'FeeInstallment', models.DO_NOTHING, blank=True, null=True, related_name='dues'
    )
    fee_head = models.ForeignKey('FeeHead', models.DO_NOTHING, related_name='+')
    kind = models.CharField(max_length=20, default='installment')
    fine_for_due = models.OneToOneField(
        'self', models.DO_NOTHING, blank=True, null=True, related_name='late_fine'
    )
    label = models.CharField(max_length=130)
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency_code = models.CharField(max_length=3)
    status = models.CharField(max_length=20, default='pending')
    cancelled_reason = models.CharField(max_length=30, blank=True, null=True)
    cancelled_at = UtcDateTimeField(blank=True, null=True)
    waived_at = UtcDateTimeField(blank=True, null=True)
    waived_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='waived_by', blank=True, null=True, related_name='+'
    )
    waive_reason = models.CharField(max_length=255, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'student_fee_dues'
        unique_together = (('student', 'fee_installment'),)


class FeeConcession(models.Model):
    """A discount one student gets for one academic year (docs/fees.md, F4):
    a fixed amount or a percentage off each installment of one fee type, or
    of every fee type when `fee_head` is null - late fines never. Revoked,
    never deleted; school/fees/dues.py keeps the dues in line with the active
    ones."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='fee_concessions')
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='+')
    fee_head = models.ForeignKey('FeeHead', models.DO_NOTHING, blank=True, null=True, related_name='+')
    kind = models.CharField(max_length=10)
    value = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=255)
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    revoked_at = UtcDateTimeField(blank=True, null=True)
    revoked_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='revoked_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_concessions'


class FeeReceipt(models.Model):
    """Money taken from one student at the office (docs/fees.md, F3), with
    its number - sequential per school and academic year, never reused. A
    wrong one is cancelled with a reason, never deleted; its allocations stay
    so the record shows what it had paid."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='fee_receipts')
    # The year whose dates contain receipt_date: the number belongs to it.
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='+')
    receipt_number = models.CharField(max_length=40)
    receipt_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    # Owed in this currency just before the payment, frozen for reprints.
    balance_before = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_mode = models.CharField(max_length=20)
    reference = models.CharField(max_length=100, blank=True, null=True)
    note = models.CharField(max_length=500, blank=True, null=True)
    received_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='received_by', blank=True, null=True, related_name='+'
    )
    status = models.CharField(max_length=20, default='valid')
    cancelled_at = UtcDateTimeField(blank=True, null=True)
    cancelled_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='cancelled_by', blank=True, null=True, related_name='+'
    )
    cancel_reason = models.CharField(max_length=500, blank=True, null=True)
    # The part held as credit (F6): the allocations add up to amount less this.
    credit_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # The classic printed receipt's summary, frozen at the payment
    # (fees/receipt_summary.py, docs/document-styles.md). Null on receipts
    # recorded before it existed.
    summary_total = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    summary_discount = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    summary_late_fee = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    summary_paid_earlier = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    summary_back_dues = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    summary_old_fee = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    summary_net = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    summary_till = models.CharField(max_length=80, blank=True, null=True)
    emailed_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_receipts'
        unique_together = (('school', 'receipt_number'),)


class FeeReceiptAllocation(models.Model):
    """How much of a receipt went to which due. A receipt's allocations add
    up to its amount."""

    id = models.BigAutoField(primary_key=True)
    fee_receipt = models.ForeignKey('FeeReceipt', models.DO_NOTHING, related_name='allocations')
    student_fee_due = models.ForeignKey('StudentFeeDue', models.DO_NOTHING, related_name='allocations')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # The fee line's full charge at the payment, for the classic receipt.
    charge_amount = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_receipt_allocations'
        unique_together = (('fee_receipt', 'student_fee_due'),)


class OfflineFeePayment(models.Model):
    """Fees taken at the counter while the internet was down
    (docs/offline-web.md, O4): sent by the trusted computer when the line is
    back, made into the real receipt when the dues are still owed and the
    day is open, otherwise kept here to settle. Written only by
    school/fees/offline_payments.py, never deleted."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='+')
    client_id = models.CharField(max_length=64)
    provisional_number = models.CharField(max_length=40)
    receipt_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    payment_mode = models.CharField(max_length=20)
    reference = models.CharField(max_length=100, blank=True, null=True)
    note = models.CharField(max_length=500, blank=True, null=True)
    allocations = LaravelJSONField(blank=True, null=True)
    taken_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='taken_by', blank=True, null=True, related_name='+'
    )
    taken_at = UtcDateTimeField(blank=True, null=True)
    status = models.CharField(max_length=20, default='to_settle')
    problem = models.CharField(max_length=1000, blank=True, null=True)
    fee_receipt = models.ForeignKey('FeeReceipt', models.DO_NOTHING, blank=True, null=True, related_name='+')
    settled_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='settled_by', blank=True, null=True, related_name='+'
    )
    settled_at = UtcDateTimeField(blank=True, null=True)
    settle_note = models.CharField(max_length=500, blank=True, null=True)
    refund_mode = models.CharField(max_length=20, blank=True, null=True)
    refund_reference = models.CharField(max_length=100, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'offline_fee_payments'


class Agent(models.Model):
    """Somebody who signs schools up for School365AI (docs/agents.md). Signs
    in as `user` (role AGENT): name, email and mobile are that user's. Never
    deleted - an agent who leaves is deactivated, and their history stays."""

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField('User', models.DO_NOTHING, related_name='agent')
    code = models.CharField(unique=True, max_length=20)
    address = models.CharField(max_length=500, blank=True, null=True)
    joined_on = models.DateField()
    default_commission_rate = models.DecimalField(max_digits=5, decimal_places=2)
    status = models.CharField(max_length=20, default='active')
    notes = models.CharField(max_length=1000, blank=True, null=True)
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'agents'


class AgentSchoolAssignment(models.Model):
    """Which agent has a school, at what rate, from when until when
    (docs/agents.md, AG2). ends_at null is the current period. Never edited
    after the fact except to end it; a change starts a new period."""

    id = models.BigAutoField(primary_key=True)
    agent = models.ForeignKey('Agent', models.DO_NOTHING, related_name='assignments')
    school = models.ForeignKey('School', models.DO_NOTHING, related_name='+')
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2)
    starts_at = UtcDateTimeField()
    ends_at = UtcDateTimeField(blank=True, null=True)
    end_reason = models.CharField(max_length=500, blank=True, null=True)
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    ended_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='ended_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'agent_school_assignments'


class AgentCommission(models.Model):
    """One change in what a payment earns its agent (docs/agents.md, AG2):
    signed, so an agent's figures are sums. Written only by
    school/agents/commission.py; never deleted."""

    id = models.BigAutoField(primary_key=True)
    agent = models.ForeignKey('Agent', models.DO_NOTHING, related_name='commissions')
    school = models.ForeignKey('School', models.DO_NOTHING, related_name='+')
    payment = models.ForeignKey('Payment', models.DO_NOTHING, related_name='agent_commissions')
    assignment = models.ForeignKey('AgentSchoolAssignment', models.DO_NOTHING, related_name='commissions')
    kind = models.CharField(max_length=20)
    billing_cycle = models.CharField(max_length=10, blank=True, null=True)
    payment_type = models.CharField(max_length=40)
    received_total = models.DecimalField(max_digits=12, decimal_places=2)
    base_amount = models.DecimalField(max_digits=12, decimal_places=2)
    rate = models.DecimalField(max_digits=5, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    status = models.CharField(max_length=20)
    available_on = models.DateField()
    payout_request = models.ForeignKey(
        'AgentPayoutRequest', models.DO_NOTHING, blank=True, null=True, related_name='lines'
    )
    split_from = models.ForeignKey('self', models.DO_NOTHING, blank=True, null=True, related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'agent_commissions'


class AgentPayoutRequest(models.Model):
    """An agent asking to be paid from their available commission in one
    currency (docs/agents.md, AG5). Holds the commission lines that point to
    it. Written only by school/agents/payouts.py; never deleted."""

    id = models.BigAutoField(primary_key=True)
    code = models.CharField(unique=True, max_length=20)
    agent = models.ForeignKey('Agent', models.DO_NOTHING, related_name='payout_requests')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    balance_at_request = models.DecimalField(max_digits=12, decimal_places=2)
    remarks = models.CharField(max_length=500, blank=True, null=True)
    status = models.CharField(max_length=20, default='requested')
    decided_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='decided_by', blank=True, null=True, related_name='+'
    )
    decided_at = UtcDateTimeField(blank=True, null=True)
    rejection_reason = models.CharField(max_length=500, blank=True, null=True)
    paid_on = models.DateField(blank=True, null=True)
    payment_mode = models.CharField(max_length=20, blank=True, null=True)
    payment_reference = models.CharField(max_length=100, blank=True, null=True)
    paid_by = models.ForeignKey('User', models.DO_NOTHING, db_column='paid_by', blank=True, null=True, related_name='+')
    paid_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'agent_payout_requests'


class AgentNotice(models.Model):
    """What an agent - or the Super Admin - is told, once per event
    (docs/agents.md, AG6). Written only by school/agents/notices.py."""

    id = models.BigAutoField(primary_key=True)
    agent = models.ForeignKey('Agent', models.DO_NOTHING, blank=True, null=True, related_name='notices')
    recipient = models.CharField(max_length=20, default='agent')
    event = models.CharField(max_length=40)
    event_key = models.CharField(unique=True, max_length=120)
    title = models.CharField(max_length=200)
    body = models.CharField(max_length=1000)
    link = models.CharField(max_length=200, blank=True, null=True)
    read_at = UtcDateTimeField(blank=True, null=True)
    emailed_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'agent_notices'


class AgentSettings(models.Model):
    """The platform's commission rules - one row (docs/agents.md)."""

    id = models.BigAutoField(primary_key=True)
    commission_hold_days = models.PositiveSmallIntegerField(default=30)
    payout_minimum = models.DecimalField(max_digits=12, decimal_places=2, default=100)
    updated_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'agent_settings'


class StudentFeeCredit(models.Model):
    """One movement of a student's fee credit (docs/fees.md, F6): money paid
    that nothing is owed against yet. `amount` is signed - released,
    overpaid and returned add to the credit; applied, refunded and reversed
    take from it - so a student's credit in a currency is the sum of their
    rows in it. Written only by school/fees/credit.py, never edited or
    deleted."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='fee_credits')
    currency_code = models.CharField(max_length=3)
    kind = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    student_fee_due = models.ForeignKey(
        'StudentFeeDue', models.DO_NOTHING, blank=True, null=True, related_name='credits'
    )
    fee_receipt = models.ForeignKey('FeeReceipt', models.DO_NOTHING, blank=True, null=True, related_name='credits')
    entry_date = models.DateField()
    payment_mode = models.CharField(max_length=20, blank=True, null=True)
    reference = models.CharField(max_length=100, blank=True, null=True)
    note = models.CharField(max_length=500, blank=True, null=True)
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'student_fee_credits'


class StudentTermRemark(models.Model):
    """The class teacher's remark on a student for one term, printed on the
    progress report (docs/pdf-design.md). One per student per term; written
    by the class teacher or a School / Group Admin."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='term_remarks')
    academic_term = models.ForeignKey('AcademicTerm', models.DO_NOTHING, related_name='+')
    remark = models.CharField(max_length=1000)
    written_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='written_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'student_term_remarks'
        unique_together = (('student', 'academic_term'),)


class CompanyProfile(models.Model):
    """School365ai as a business - the issuer on the receipt a school gets
    for paying the platform (docs/pdf-design.md, phase 5). One row at most;
    Super Admin only."""

    id = models.BigAutoField(primary_key=True)
    legal_name = models.CharField(max_length=150)
    trading_name = models.CharField(max_length=100, blank=True, null=True)
    address = models.CharField(max_length=255, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    state = models.CharField(max_length=100, blank=True, null=True)
    postal_code = models.CharField(max_length=20, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)
    phone = models.CharField(max_length=30, blank=True, null=True)
    email = models.CharField(max_length=150, blank=True, null=True)
    website = models.CharField(max_length=150, blank=True, null=True)
    tax_number = models.CharField(max_length=30, blank=True, null=True)
    registration_number = models.CharField(max_length=30, blank=True, null=True)
    logo_url = models.CharField(max_length=255, blank=True, null=True)
    updated_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'company_profiles'


class FeeReceiptSequence(models.Model):
    """The last receipt number used per school and academic year - the row
    locked inside a payment's transaction so numbers never collide or skip."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='+')
    last_number = models.PositiveIntegerField(default=0)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_receipt_sequences'
        unique_together = (('school', 'academic_year'),)


class FeeReminderLog(models.Model):
    """One automatic fee reminder sent to one guardian (docs/fees.md, F5): of
    one kind (`upcoming` | `overdue`) on one school-local day. The unique key
    is what makes the hourly job send each guardian one reminder per kind per
    day. `guardian_key` groups siblings - `m:<digits of the mobile>`, else
    `e:<email>`, else `s:<student id>`; `student_ids` is a comma-separated
    record of whom the message named."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    guardian_key = models.CharField(max_length=120)
    kind = models.CharField(max_length=20)
    reminder_date = models.DateField()
    student_ids = models.TextField(blank=True, null=True)
    dues_count = models.PositiveIntegerField(default=0)
    created_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'fee_reminder_logs'
        unique_together = (('school', 'guardian_key', 'kind', 'reminder_date'),)


class GradeScale(models.Model):
    """A school's way of turning a percentage into a grade (docs/assessments.md).

    A school may keep more than one - a primary scale and a secondary one -
    and exactly one of them is the default an assessment gets when nobody
    chooses.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    name = models.CharField(max_length=50)
    is_default = models.BooleanField()
    # How the school grades with it (GradeScaleKind): by percentage, by
    # grade points, or by grades alone (docs/document-styles.md).
    kind = models.CharField(max_length=20, default='percentage')
    # The school's own "percentage = GPA x 9.5", printed only when set.
    gpa_multiplier = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'grade_scales'
        unique_together = (('school', 'name'),)


class GradeBand(models.Model):
    """One band of a scale: a label, and the percentages it covers.

    Both ends are inclusive, and the bands of a scale cover 0 to 100 with no
    gap and no overlap - checked in the service, which can see the whole set
    at once (see GradeScaleService).
    """

    id = models.BigAutoField(primary_key=True)
    grade_scale = models.ForeignKey('GradeScale', models.DO_NOTHING, related_name='bands')
    label = models.CharField(max_length=10)
    min_percentage = models.DecimalField(max_digits=5, decimal_places=2)
    max_percentage = models.DecimalField(max_digits=5, decimal_places=2)
    is_failing = models.BooleanField()
    # A GPA scale's points for the band (A1 = 10.0, A = 4.0); null elsewhere.
    grade_point = models.DecimalField(max_digits=4, decimal_places=2, blank=True, null=True)
    # What the grade means in words, for the report card's key.
    description = models.CharField(max_length=60, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'grade_bands'
        unique_together = (('grade_scale', 'label'),)


class Holiday(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    name = models.CharField(max_length=100)
    type = models.CharField(max_length=20)
    start_date = models.DateField()
    end_date = models.DateField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'holidays'

class Message(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    event = models.CharField(max_length=50)
    category = models.CharField(max_length=30)
    channel = models.CharField(max_length=20)
    recipient_name = models.CharField(max_length=150)
    recipient_mobile = models.CharField(max_length=20, blank=True, null=True)
    recipient_email = models.CharField(max_length=255, blank=True, null=True)
    user = models.ForeignKey('User', models.DO_NOTHING, blank=True, null=True)
    student = models.ForeignKey('Student', models.DO_NOTHING, blank=True, null=True)
    student_name = models.CharField(max_length=150, blank=True, null=True)
    body = models.TextField()
    # The ordered values a WhatsApp template is filled with, fixed when the
    # message is recorded so the worker never rebuilds them from changed data.
    template_parameters = LaravelJSONField(blank=True, null=True)
    status = models.CharField(max_length=20)
    provider = models.CharField(max_length=50, blank=True, null=True)
    provider_message_id = models.CharField(max_length=100, blank=True, null=True)
    failure_reason = models.CharField(max_length=255, blank=True, null=True)
    # What the provider reported after taking it (docs/dashboard.md, D2):
    # delivered, read or undelivered; null until a report arrives.
    delivery_status = models.CharField(max_length=20, blank=True, null=True)
    delivered_at = UtcDateTimeField(blank=True, null=True)
    delivery_error = models.CharField(max_length=255, blank=True, null=True)
    created_by = models.ForeignKey('User', models.DO_NOTHING, db_column='created_by', related_name='messages_created_by_set', blank=True, null=True)
    sent_at = UtcDateTimeField(blank=True, null=True)
    read_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)
    announcement = models.ForeignKey(Announcement, models.DO_NOTHING, blank=True, null=True)
    subject = models.CharField(max_length=150, blank=True, null=True)

    class Meta:
        db_table = 'messages'

    def event_label(self) -> str:
        from .enums import MessageEvent

        return MessageEvent(self.event).label if self.event in MessageEvent.values else self.event

class AttendantCredential(models.Model):
    """How a Bus Attendant signs in (school/attendants.py): their mobile
    number, passcode hash, wrong-guess count and lock, and the current
    one-time setup code (hashed) with its expiry."""

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField('User', models.DO_NOTHING, related_name='attendant_credential')
    school = models.ForeignKey('School', models.DO_NOTHING)
    login_mobile = models.CharField(unique=True, max_length=20)
    passcode = models.CharField(max_length=255, blank=True, null=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_at = UtcDateTimeField(blank=True, null=True)
    setup_code = models.CharField(max_length=255, blank=True, null=True)
    setup_code_expires_at = UtcDateTimeField(blank=True, null=True)
    setup_code_issued_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='setup_code_issued_by', related_name='+', blank=True, null=True
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'attendant_credentials'


class AttendantDevice(models.Model):
    """A phone or browser registered to an attendant. Only a SHA-256 of its
    secret is kept; the secret lives on the device."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey('User', models.DO_NOTHING, related_name='attendant_devices')
    name = models.CharField(max_length=120)
    secret = models.CharField(unique=True, max_length=64)
    last_used_at = UtcDateTimeField(blank=True, null=True)
    revoked_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'attendant_devices'


class Guardian(models.Model):
    """A parent or guardian of one or more students in a school
    (docs/parent-student-app.md, F0). The sign-in account, once there is one,
    is `user`; consent to the Family app is recorded with who noted it."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    user = models.OneToOneField('User', models.DO_NOTHING, related_name='guardian', blank=True, null=True)
    name = models.CharField(max_length=150)
    login_mobile = models.CharField(max_length=20, blank=True, null=True)
    email = models.CharField(max_length=255, blank=True, null=True)
    consent_at = UtcDateTimeField(blank=True, null=True)
    consent_recorded_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='consent_recorded_by', related_name='+', blank=True, null=True
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'guardians'
        unique_together = (('school', 'login_mobile'),)


class GuardianStudent(models.Model):
    """Which guardians belong to which students, and how. `is_primary` marks
    the contact the student's own guardian columns describe."""

    id = models.BigAutoField(primary_key=True)
    guardian = models.ForeignKey(Guardian, models.DO_NOTHING, related_name='links')
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='guardian_links')
    relationship = models.CharField(max_length=20, default='guardian')
    is_primary = models.BooleanField(default=False)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'guardian_student'
        unique_together = (('guardian', 'student'),)


class FamilyCredential(models.Model):
    """How a family account signs in (school/family.py): mobile, passcode
    hash, wrong guesses and the time of the lock, and the current one-time
    setup code (hashed) with its expiry."""

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField('User', models.DO_NOTHING, related_name='family_credential')
    school = models.ForeignKey('School', models.DO_NOTHING)
    login_mobile = models.CharField(max_length=20)
    passcode = models.CharField(max_length=255, blank=True, null=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_at = UtcDateTimeField(blank=True, null=True)
    setup_code = models.CharField(max_length=255, blank=True, null=True)
    setup_code_expires_at = UtcDateTimeField(blank=True, null=True)
    setup_code_issued_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='setup_code_issued_by', related_name='+', blank=True, null=True
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'family_credentials'
        unique_together = (('school', 'login_mobile'),)


class FamilyDevice(models.Model):
    """A phone registered to a family account. Only a SHA-256 of its secret
    is kept; the secret lives on the phone."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey('User', models.DO_NOTHING, related_name='family_devices')
    name = models.CharField(max_length=120)
    secret = models.CharField(unique=True, max_length=64)
    last_used_at = UtcDateTimeField(blank=True, null=True)
    revoked_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'family_devices'


class AbsenceNote(models.Model):
    """A parent telling the school their child will be away, from the Family
    app (docs/parent-student-app.md, F5). Never marks the register: the class
    teacher acknowledges it."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='absence_notes')
    submitted_by = models.ForeignKey('User', models.DO_NOTHING, db_column='submitted_by', related_name='+')
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=500)
    photo_path = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=20, default='sent')
    acknowledged_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='acknowledged_by', blank=True, null=True, related_name='+'
    )
    acknowledged_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'absence_notes'


class CallRequest(models.Model):
    """A parent's "please call me" from the Family app, to the class teacher or
    the office (docs/parent-student-app.md, F5)."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='call_requests')
    requested_by = models.ForeignKey('User', models.DO_NOTHING, db_column='requested_by', related_name='+')
    recipient = models.CharField(max_length=20)
    teacher_user = models.ForeignKey('User', models.DO_NOTHING, blank=True, null=True, related_name='+')
    reason = models.CharField(max_length=300)
    preferred_time = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(max_length=20, default='open')
    called_by = models.ForeignKey('User', models.DO_NOTHING, db_column='called_by', blank=True, null=True,
                                  related_name='+')
    called_at = UtcDateTimeField(blank=True, null=True)
    outcome_note = models.CharField(max_length=500, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'call_requests'


class AnnouncementReply(models.Model):
    """A parent's Yes/No for one child to a notice that asks (F5)."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    announcement = models.ForeignKey('Announcement', models.DO_NOTHING, related_name='replies')
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='+')
    answered_by = models.ForeignKey('User', models.DO_NOTHING, db_column='answered_by', related_name='+')
    answer = models.BooleanField()
    note = models.CharField(max_length=300, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'announcement_replies'
        unique_together = (('announcement', 'student'),)


class FamilyNotificationSetting(models.Model):
    """Which kinds of message a parent wants on the Family app. No row means
    every kind on (docs/parent-student-app.md, F1)."""

    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField('User', models.DO_NOTHING, related_name='family_notification_setting')
    attendance = models.BooleanField(default=True)
    transport = models.BooleanField(default=True)
    fee = models.BooleanField(default=True)
    result = models.BooleanField(default=True)
    notices = models.BooleanField(default=True)
    # The evening "homework for today" message (M8, 8.1).
    homework = models.BooleanField(default=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'family_notification_settings'


class TransportTripLocation(models.Model):
    """A position reported by the phone of whoever runs a trip, while it is
    in progress. Kept 30 days (manage.py purge_trip_locations)."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    trip = models.ForeignKey('TransportTrip', models.DO_NOTHING)
    latitude = models.DecimalField(max_digits=10, decimal_places=7)
    longitude = models.DecimalField(max_digits=10, decimal_places=7)
    accuracy_m = models.DecimalField(max_digits=7, decimal_places=2, blank=True, null=True)
    speed_mps = models.DecimalField(max_digits=6, decimal_places=2, blank=True, null=True)
    heading = models.DecimalField(max_digits=5, decimal_places=2, blank=True, null=True)
    recorded_at = UtcDateTimeField()
    recorded_by = models.ForeignKey('User', models.DO_NOTHING, db_column='recorded_by', related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'transport_trip_locations'


class ModuleSetting(models.Model):
    """Which modules a school has on, and each module's own settings
    (school/modules.py). No row means every module on with its defaults."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    module = models.CharField(max_length=40)
    platform_enabled = models.BooleanField(default=True)
    school_enabled = models.BooleanField(default=True)
    settings = LaravelJSONField(blank=True, null=True)
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'module_settings'
        unique_together = (('school', 'module'),)


class RolePermission(models.Model):
    """One cell of the roles and permissions matrix that differs from its
    default (school/permissions.py)."""

    id = models.BigAutoField(primary_key=True)
    role = models.CharField(max_length=30)
    module = models.CharField(max_length=40)
    level = models.CharField(max_length=10)
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'role_permissions'
        unique_together = (('role', 'module'),)


class MailSetting(models.Model):
    """The SMTP server the platform sends through - one row, set by the Super
    Admin in the app. `password` is encrypted before it is written (see
    school/crypto.py) and never returned by the API. When there is no row or
    it is switched off, the MAIL_* environment applies (school/mailer.py)."""

    id = models.BigAutoField(primary_key=True)
    is_active = models.BooleanField(default=True)
    host = models.CharField(max_length=255)
    port = models.PositiveSmallIntegerField(default=587)
    encryption = models.CharField(max_length=10, default="tls")
    username = models.CharField(max_length=255, blank=True, null=True)
    password = models.TextField(blank=True, null=True)
    from_address = models.CharField(max_length=255)
    from_name = models.CharField(max_length=120)
    last_tested_at = UtcDateTimeField(blank=True, null=True)
    last_test_error = models.CharField(max_length=255, blank=True, null=True)
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'mail_settings'

class MarketingContent(models.Model):
    """The words on the public homepage (docs/marketing-content.md).

    One row, like MailSetting: the platform's own page belongs to no
    school, so there is nothing to scope it by.

    `document` holds only what somebody has changed. The page's own copy is
    the client's defaults, which is what lets the homepage render correctly
    when this table is empty, when the request fails, and before the first
    byte of it arrives.
    """

    id = models.BigAutoField(primary_key=True)
    document = LaravelJSONField(blank=True, null=True)
    # What the Super Admin is working on. Separate from `document` because
    # the point is that both exist at once: somebody rewrites the hero over
    # a morning while visitors read the version that was signed off.
    draft = LaravelJSONField(blank=True, null=True)
    published_at = UtcDateTimeField(blank=True, null=True)
    published_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='published_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'marketing_content'


class SitePage(models.Model):
    """A page of the public website - About Us, a privacy policy, a help
    centre (docs/site-pages.md).

    Platform-owned like MarketingContent, so no school. `title` and `body`
    are the draft; the `published_*` pair is what visitors read, and is
    null until the page is first published. The built-in pages exist
    without a row (school/site_pages.py) until somebody saves one.
    """

    id = models.BigAutoField(primary_key=True)
    slug = models.CharField(unique=True, max_length=60)
    title = models.CharField(max_length=120)
    body = models.TextField(default='')
    published_title = models.CharField(max_length=120, blank=True, null=True)
    published_body = models.TextField(blank=True, null=True)
    published_at = UtcDateTimeField(blank=True, null=True)
    published_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='published_by', blank=True, null=True, related_name='+'
    )
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)
    # A page, a blog post or a help article (docs/seo.md, S5). Each detail
    # below has a draft and a published copy, like the title and body.
    kind = models.CharField(max_length=10, default='page')
    summary = models.CharField(max_length=300, blank=True, null=True)
    published_summary = models.CharField(max_length=300, blank=True, null=True)
    author = models.CharField(max_length=100, blank=True, null=True)
    published_author = models.CharField(max_length=100, blank=True, null=True)
    topic = models.CharField(max_length=40, blank=True, null=True)
    published_topic = models.CharField(max_length=40, blank=True, null=True)
    cover_path = models.CharField(max_length=255, blank=True, null=True)
    published_cover_path = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        db_table = 'site_pages'


class MessageTemplate(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    event = models.CharField(max_length=50)
    body = models.TextField()
    is_active = models.BooleanField()
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'message_templates'
        unique_together = (('school', 'event'),)

class WhatsappTemplate(models.Model):
    """Which registered WhatsApp template carries one event for one school,
    and which of the event's tokens fill its numbered parameters, in order.
    An event without a row is skipped on the WhatsApp channel."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    event = models.CharField(max_length=50)
    template_name = models.CharField(max_length=120)
    language = models.CharField(max_length=10, default="en")
    parameters = models.CharField(max_length=255, blank=True, null=True)
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'whatsapp_templates'
        unique_together = (('school', 'event'),)

    def parameter_names(self) -> list[str]:
        return [name.strip() for name in (self.parameters or "").split(",") if name.strip()]

class PasswordResetToken(models.Model):
    """Laravel's password broker table: one row per email, holding a bcrypt
    hash of the token - never the token - and when it was issued."""

    email = models.CharField(primary_key=True, max_length=255)
    token = models.CharField(max_length=255)
    created_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'password_reset_tokens'

class Payment(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    payment_type = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    # Tax as a percentage of the services, and what it came to. `amount` is
    # the services plus this tax: what the school owes.
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    currency_code = models.CharField(max_length=3)
    payment_date = models.DateField()
    payment_mode = models.CharField(max_length=255)
    reference_number = models.CharField(max_length=255, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=255)
    created_by = models.ForeignKey('User', models.DO_NOTHING, db_column='created_by')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2)
    receipt_sent_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'payments'


class PaymentItem(models.Model):
    """One service on a Super Admin payment, with its own amount.

    The payment's `amount` is the sum of these, written by the same save.
    """

    id = models.BigAutoField(primary_key=True)
    payment = models.ForeignKey('Payment', models.CASCADE, related_name='items')
    service = models.CharField(max_length=50)
    # What an "other" fee is for, as the Super Admin typed it.
    name = models.CharField(max_length=100, blank=True, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    position = models.PositiveSmallIntegerField(default=0)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'payment_items'
        ordering = ('position', 'id')

class PayrollRun(models.Model):
    """One school's payroll for one month. See docs/payroll.md."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    year = models.SmallIntegerField()
    month = models.SmallIntegerField()
    status = models.CharField(max_length=16)
    currency_code = models.CharField(max_length=3)
    working_days = models.SmallIntegerField()
    generated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='generated_by', blank=True, null=True, related_name='+')
    finalized_by = models.ForeignKey('User', models.DO_NOTHING, db_column='finalized_by', blank=True, null=True, related_name='+')
    finalized_at = UtcDateTimeField(blank=True, null=True)
    paid_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'payroll_runs'
        unique_together = (('school', 'year', 'month'),)


class Payslip(models.Model):
    """A snapshot: nothing on it is re-derived once its run is finalized."""

    id = models.BigAutoField(primary_key=True)
    payroll_run = models.ForeignKey('PayrollRun', models.DO_NOTHING, related_name='payslips')
    school = models.ForeignKey('School', models.DO_NOTHING)
    staff_profile = models.ForeignKey('StaffProfile', models.DO_NOTHING)
    employee_name = models.CharField(max_length=255)
    employee_code = models.CharField(max_length=30)
    designation = models.CharField(max_length=100, blank=True, null=True)
    department_name = models.CharField(max_length=255, blank=True, null=True)
    currency_code = models.CharField(max_length=3)
    working_days = models.DecimalField(max_digits=5, decimal_places=1)
    paid_days = models.DecimalField(max_digits=5, decimal_places=1)
    absent_days = models.DecimalField(max_digits=5, decimal_places=1)
    half_days = models.SmallIntegerField()
    unmarked_days = models.SmallIntegerField()
    gross_earnings = models.DecimalField(max_digits=12, decimal_places=2)
    total_deductions = models.DecimalField(max_digits=12, decimal_places=2)
    net_pay = models.DecimalField(max_digits=12, decimal_places=2)
    shortfall = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=16)
    paid_on = models.DateField(blank=True, null=True)
    payment_mode = models.CharField(max_length=32, blank=True, null=True)
    payment_reference = models.CharField(max_length=100, blank=True, null=True)
    emailed_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'payslips'
        unique_together = (('payroll_run', 'staff_profile'),)


class PayslipLine(models.Model):
    id = models.BigAutoField(primary_key=True)
    payslip = models.ForeignKey('Payslip', models.DO_NOTHING, related_name='lines')
    type = models.CharField(max_length=16)
    source = models.CharField(max_length=16)
    name = models.CharField(max_length=100)
    full_amount = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=255, blank=True, null=True)
    sort_order = models.SmallIntegerField()
    created_by = models.ForeignKey('User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+')
    # The advance this line recovers, on an "advance" line (D4).
    staff_advance = models.ForeignKey(
        'StaffAdvance', models.DO_NOTHING, blank=True, null=True, related_name='recovery_lines'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'payslip_lines'


class StaffAdvance(models.Model):
    """Money paid to an employee ahead of their pay, taken back from their
    payslips month by month (docs/dashboard.md, D4). Never deleted: a
    mistaken one is cancelled, with a reason, while nothing is recovered."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    staff_profile = models.ForeignKey('StaffProfile', models.DO_NOTHING, related_name='advances')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    paid_on = models.DateField()
    payment_mode = models.CharField(max_length=32)
    reference = models.CharField(max_length=100, blank=True, null=True)
    monthly_recovery = models.DecimalField(max_digits=12, decimal_places=2)
    # The first payroll month that recovers it: the 1st of that month.
    recovery_starts = models.DateField()
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=20, default='active')
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    cancelled_at = UtcDateTimeField(blank=True, null=True)
    cancelled_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='cancelled_by', blank=True, null=True, related_name='+'
    )
    cancel_reason = models.CharField(max_length=500, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'staff_advances'


class Period(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    period_number = models.SmallIntegerField()
    # Which shape of day this period belongs to - `full` or `half`. A school
    # that runs a Saturday morning rings shorter bells on it and fewer of
    # them (school/week.py, docs/holidays.md).
    day_shape = models.CharField(max_length=8, default=week.FULL_DAY)
    start_time = models.TimeField()
    end_time = models.TimeField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'periods'
        unique_together = (('school', 'day_shape', 'period_number'),)

class SchoolBreak(models.Model):
    """A break in the school day - lunch, a short break - shown in its place
    in the timetable. Never a period: nothing that counts periods sees it."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.CASCADE)
    day_shape = models.CharField(max_length=8, default=week.FULL_DAY)
    name = models.CharField(max_length=50)
    start_time = models.TimeField()
    end_time = models.TimeField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'school_breaks'


class SchoolProvisioningStep(models.Model):
    """One step of setting a school up as a tenant - its address, its
    database, its first School Admin (docs/multi-tenant.md, T3). One row per
    school and step, so the Super Admin sees where a new school stands and
    what failed. Only schools with an address of their own have rows; a
    branch is set up with its group."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.CASCADE)
    step = models.CharField(max_length=30)
    status = models.CharField(max_length=20)
    attempts = models.IntegerField(default=0)
    # What happened, in words for the Super Admin - the address made, or why
    # the step failed. Never a stack trace.
    detail = models.CharField(max_length=500, blank=True, null=True)
    started_at = UtcDateTimeField(blank=True, null=True)
    finished_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'school_provisioning_steps'
        constraints = [
            models.UniqueConstraint(fields=['school', 'step'], name='school_provisioning_steps_school_step_unique'),
        ]


class SchoolSignup(models.Model):
    """A school signing itself up on the website (docs/multi-tenant.md,
    "Website sign-up", decided 2026-12-22).

    The form makes a row; the emailed link proves the address and sets the
    password; a Super Admin then approves it - which creates the school as In
    Trial for 30 days, with this person as its School Admin - or rejects it.
    Nothing here is trusted until the email is confirmed.
    """

    id = models.BigAutoField(primary_key=True)
    school_name = models.CharField(max_length=150)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.CharField(max_length=255)
    phone = models.CharField(max_length=30)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100)
    currency_code = models.CharField(max_length=3)
    timezone = models.CharField(max_length=64)
    status = models.CharField(max_length=30)
    # SHA-256 of the emailed link's token; the token itself is never stored.
    # Cleared once used, so a link works once.
    token_digest = models.CharField(max_length=64, unique=True, blank=True, null=True)
    token_expires_at = UtcDateTimeField(blank=True, null=True)
    # The password chosen through the link, already hashed; becomes the School
    # Admin's on approval.
    password = models.CharField(max_length=255, blank=True, null=True)
    verified_at = UtcDateTimeField(blank=True, null=True)
    school = models.ForeignKey('School', models.SET_NULL, blank=True, null=True)
    reviewed_by = models.ForeignKey('User', models.SET_NULL, db_column='reviewed_by', blank=True, null=True)
    reviewed_at = UtcDateTimeField(blank=True, null=True)
    rejection_reason = models.CharField(max_length=500, blank=True, null=True)
    ip = models.CharField(max_length=45, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'school_signups'
        indexes = [
            models.Index(fields=['status', 'created_at'], name='school_signups_status_index'),
            models.Index(fields=['email'], name='school_signups_email_index'),
        ]


class PersonalAccessToken(models.Model):
    """The one framework table this backend describes.

    M7 dropped every table Laravel's framework owns - queue, cache, sessions -
    because this backend will grow its own. This one is the exception, and on
    purpose: it is where a signed-in session lives, and both backends have to
    be able to read the same one or a cutover signs everybody out. See
    school/tokens.py, which issues rows Sanctum accepts and accepts rows
    Sanctum issued.

    `tokenable` is a Laravel polymorphic relation, not a foreign key, so it
    stays as the two plain columns the database actually has rather than
    being dressed up as a Django GenericForeignKey that nothing would use.
    """

    id = models.BigAutoField(primary_key=True)
    tokenable_type = models.CharField(max_length=255)
    tokenable_id = models.BigIntegerField()
    name = models.TextField()
    token = models.CharField(unique=True, max_length=64)
    abilities = models.TextField(blank=True, null=True)
    last_used_at = UtcDateTimeField(blank=True, null=True)
    expires_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'personal_access_tokens'

class QueuedJob(models.Model):
    """Work the API defers so a request does not wait for it.

    Not Laravel's `jobs` table: that one holds a serialized PHP object, which
    only PHP can unserialize. This one holds a job *name* and a JSON payload,
    which anything can read. See the migration for why they are separate.

    `payload` is a JSONField rather than the TextField inspectdb guessed -
    the column is `json`, and reading it as text would hand every caller a
    string to parse for itself.
    """

    id = models.BigAutoField(primary_key=True)
    queue = models.CharField(max_length=64)
    name = models.CharField(max_length=100)
    payload = LaravelJSONField()
    attempts = models.SmallIntegerField()
    last_error = models.TextField(blank=True, null=True)
    available_at = UtcDateTimeField()
    reserved_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'queued_jobs'

class SalaryComponent(models.Model):
    id = models.BigAutoField(primary_key=True)
    salary_profile = models.ForeignKey('SalaryProfile', models.DO_NOTHING, related_name='components')
    type = models.CharField(max_length=16)
    name = models.CharField(max_length=100)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    sort_order = models.SmallIntegerField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'salary_components'
        unique_together = (('salary_profile', 'type', 'name'),)


class SalaryProfile(models.Model):
    """What one employee is paid each month. See docs/payroll.md."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    staff_profile = models.OneToOneField('StaffProfile', models.DO_NOTHING, related_name='salary')
    basic_salary = models.DecimalField(max_digits=12, decimal_places=2)
    currency_code = models.CharField(max_length=3)
    # Where the pay goes, for the payslip (docs/pdf-design.md). The account
    # number is encrypted (school/crypto.py); only its last four digits are
    # ever shown - school/payroll/bank.py.
    bank_name = models.CharField(max_length=100, blank=True, null=True)
    bank_account_number = models.TextField(blank=True, null=True)
    bank_branch_code = models.CharField(max_length=30, blank=True, null=True)
    tax_id = models.CharField(max_length=30, blank=True, null=True)
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True, related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'salary_profiles'


class School(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField(max_length=255)
    registration_number = models.CharField(max_length=255, blank=True, null=True)
    email = models.CharField(unique=True, max_length=255)
    phone = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=255)
    state = models.CharField(max_length=255)
    country = models.CharField(max_length=255)
    postal_code = models.CharField(max_length=255)
    currency_code = models.CharField(max_length=3)
    # An address typed in before uploads existed; read only by the PDFs.
    logo_url = models.CharField(max_length=255, blank=True, null=True)
    # The uploaded logo in the app's storage (school/school_logo.py). A
    # school's profile is complete once it has one.
    logo_path = models.CharField(max_length=255, blank=True, null=True)
    # The fee books' date lock (docs/dashboard.md, D3): nothing dated on or
    # before it can be recorded. Null is nothing locked.
    fees_locked_until = models.DateField(blank=True, null=True)
    status = models.CharField(max_length=255)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)
    timezone = models.CharField(max_length=64)
    # Seven characters of '1' and '0', Monday first - the order of
    # date.weekday(). See WorkingWeek in school/week.py, which is the only
    # thing that should read it.
    working_days = models.CharField(max_length=7, default=week.DEFAULT)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, blank=True, null=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, blank=True, null=True)
    parent_school = models.ForeignKey('self', models.DO_NOTHING, blank=True, null=True)
    # Demo, trial, live or testing (docs/school-categories.md); a trial
    # carries the day it ends, which only ever warns.
    category = models.CharField(max_length=20, default="live")
    # monthly | annual, null until the Super Admin sets it (docs/agents.md).
    billing_cycle = models.CharField(max_length=10, blank=True, null=True)
    trial_ends_on = models.DateField(blank=True, null=True)
    # The setup guide was finished or hidden (docs/onboarding.md, O4).
    setup_guide_closed_at = UtcDateTimeField(blank=True, null=True)
    # <subdomain>.school365ai.com, lower case (school/subdomains.py). Null on
    # a branch, which is reached through its group's (docs/multi-tenant.md).
    subdomain = models.CharField(max_length=30, unique=True, blank=True, null=True)

    class Meta:
        db_table = 'schools'

    def is_branch(self) -> bool:
        return self.parent_school_id is not None

class SchoolClass(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    academic_year = models.ForeignKey(AcademicYear, models.DO_NOTHING)
    name = models.CharField(max_length=50)
    level = models.SmallIntegerField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'school_classes'
        unique_together = (('academic_year', 'name'),)

class StaffAttendance(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    staff_profile = models.ForeignKey('StaffProfile', models.DO_NOTHING)
    attendance_date = models.DateField()
    status = models.CharField(max_length=255)
    check_in = models.TimeField(blank=True, null=True)
    check_out = models.TimeField(blank=True, null=True)
    remarks = models.CharField(max_length=255, blank=True, null=True)
    marked_by = models.ForeignKey('User', models.DO_NOTHING, db_column='marked_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'staff_attendances'
        unique_together = (('staff_profile', 'attendance_date'),)

class StaffLeave(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    staff_profile = models.ForeignKey('StaffProfile', models.DO_NOTHING)
    leave_type = models.CharField(max_length=255)
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=255)
    applied_by = models.ForeignKey('User', models.DO_NOTHING, db_column='applied_by')
    reviewed_by = models.ForeignKey('User', models.DO_NOTHING, db_column='reviewed_by', related_name='staffleaves_reviewed_by_set', blank=True, null=True)
    review_remarks = models.CharField(max_length=500, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'staff_leaves'

class BiometricDevice(models.Model):
    """A fingerprint reader at a school (docs/biometric.md, B1).

    The serial number is unique across the platform rather than per school:
    it is how an unauthenticated device says who it is, so two schools
    claiming one would make that question unanswerable.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    serial_number = models.CharField(max_length=64, unique=True)
    # A shared secret the device sends with its punches, where the firmware
    # can send one (B4). Null means none is required - older boxes cannot,
    # and refusing them would leave a school worse off than the CSV upload.
    push_key = models.CharField(max_length=64, blank=True, null=True)
    name = models.CharField(max_length=100)
    location = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(max_length=255)
    # Null until a device actually speaks (B4). One registered this morning
    # and never heard from is a different thing from one that stopped
    # talking on Tuesday, and only this column tells them apart.
    last_seen_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'biometric_devices'


class BiometricPunch(models.Model):
    """One punch a device recorded (docs/biometric.md, B2).

    Kept raw rather than folded straight into the staff register: an admin
    asking why check-in says 09:02 needs to see the punch, an unmapped id
    needs somewhere to sit until somebody fixes the enrolment, and knowing
    what has already been seen is what makes a re-upload safe.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    # Null for an uploaded file: the export names the person and the time,
    # not which reader they used.
    device = models.ForeignKey('BiometricDevice', models.DO_NOTHING, blank=True, null=True)
    biometric_user_id = models.CharField(max_length=32)
    # Null when nobody has mapped that id to a person - and that is the
    # point. Dropping the punch would mean the first anybody knew of a
    # missing enrolment was a register with nothing in it.
    staff_profile = models.ForeignKey('StaffProfile', models.DO_NOTHING, blank=True, null=True)
    punched_at = UtcDateTimeField()
    # The school's own day, worked out with its timezone. The register is
    # kept per local day; the instant above orders punches within it.
    local_date = models.DateField()
    source = models.CharField(max_length=255)
    raw = models.CharField(max_length=255, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'biometric_punches'
        unique_together = (('school', 'biometric_user_id', 'punched_at'),)


class StaffProfile(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField('User', models.DO_NOTHING)
    school = models.ForeignKey(School, models.DO_NOTHING)
    employee_id = models.CharField(max_length=30)
    # The id this person has on the school's fingerprint devices, or null
    # for the many who are not enrolled on one (docs/biometric.md).
    biometric_user_id = models.CharField(max_length=32, blank=True, null=True)
    department = models.ForeignKey(Department, models.DO_NOTHING, blank=True, null=True)
    designation = models.CharField(max_length=100, blank=True, null=True)
    joining_date = models.DateField()
    address = models.TextField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'staff_profiles'
        unique_together = (('school', 'employee_id'), ('school', 'biometric_user_id'))

class Student(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    class_section = models.ForeignKey(ClassSection, models.DO_NOTHING, blank=True, null=True)
    admission_number = models.CharField(max_length=30)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    roll_number = models.CharField(max_length=20, blank=True, null=True)
    guardian_name = models.CharField(max_length=150)
    guardian_mobile = models.CharField(max_length=20, blank=True, null=True)
    guardian_email = models.CharField(max_length=255, blank=True, null=True)
    # An older student the school can reach directly; blank means it cannot.
    student_mobile = models.CharField(max_length=20, blank=True, null=True)
    student_email = models.CharField(max_length=255, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=255)
    # The day the student joined (docs/fees.md, F2): fees due before it are
    # not charged. Null means the day the record was created.
    admission_date = models.DateField(blank=True, null=True)
    # male, female or other; null is "not given" (docs/dashboard.md).
    gender = models.CharField(max_length=10, blank=True, null=True)
    # Where the photo is stored (docs/student-photos.md) - a storage path,
    # never a URL. Null means no photo.
    photo_path = models.CharField(max_length=255, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'students'
        unique_together = (('school', 'admission_number'),)

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def is_active(self) -> bool:
        return self.status == StudentStatus.ACTIVE

class StudentEnrollment(models.Model):
    """Which class a student was in, for one academic year (docs/promotion.md).

    One row per student per year. `students.class_section_id` stays the
    pointer to the current year; this is the history behind it, and the two
    are written together by one service.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='enrollments')
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING)
    school_class = models.ForeignKey('SchoolClass', models.DO_NOTHING)
    class_section = models.ForeignKey('ClassSection', models.DO_NOTHING, blank=True, null=True)
    roll_number = models.CharField(max_length=20, blank=True, null=True)
    status = models.CharField(max_length=16)
    # The run that closed this year or opened the next one, and - on a row a
    # promotion created - the year it came from (docs/promotion.md).
    promotion_batch = models.ForeignKey('PromotionBatch', models.DO_NOTHING, blank=True, null=True)
    promoted_from_enrollment = models.ForeignKey('self', models.DO_NOTHING, blank=True, null=True)
    # The school-local day the student moved into this class mid-year; null
    # when the enrollment began with the year (docs/fees.md, F2).
    class_since = models.DateField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'student_enrollments'
        unique_together = (('student', 'academic_year'),)


class PromotionBatch(models.Model):
    """One run of a class promotion (docs/promotion.md).

    The counts are what the batch was when it ran, stored rather than
    derived: a figure worked out later would drift the moment somebody moves
    a child by hand afterwards, which is the correction the product expects.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    from_academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='+')
    to_academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='+')
    from_class_section = models.ForeignKey('ClassSection', models.DO_NOTHING, related_name='+')
    # Null when every student graduated: there was nowhere to land.
    to_class_section = models.ForeignKey(
        'ClassSection', models.DO_NOTHING, blank=True, null=True, related_name='+'
    )
    promoted_count = models.PositiveIntegerField(default=0)
    retained_count = models.PositiveIntegerField(default=0)
    graduated_count = models.PositiveIntegerField(default=0)
    left_count = models.PositiveIntegerField(default=0)
    run_by = models.ForeignKey('User', models.DO_NOTHING, db_column='run_by', related_name='+')
    run_at = UtcDateTimeField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'promotion_batches'


class StudentTransportAssignment(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    student = models.OneToOneField('Student', models.DO_NOTHING)
    route = models.ForeignKey('TransportRoute', models.DO_NOTHING)
    transport_stop = models.ForeignKey('TransportStop', models.DO_NOTHING)
    # The school-local day the student changed to this route; null for their
    # first route (docs/fees.md, F2).
    route_since = models.DateField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'student_transport_assignments'

class Subject(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    department = models.ForeignKey(Department, models.DO_NOTHING)
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)
    min_class_level = models.SmallIntegerField()
    max_class_level = models.SmallIntegerField()
    lead_teacher = models.ForeignKey('User', models.DO_NOTHING, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'subjects'
        unique_together = (('school', 'code'),)

class SyllabusTopic(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    subject = models.ForeignKey(Subject, models.DO_NOTHING)
    # The class it is for (school/syllabus_scope.py); null is every class.
    class_level = models.SmallIntegerField(blank=True, null=True)
    title = models.CharField(max_length=255)
    sequence_number = models.IntegerField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'syllabus_topics'
        unique_together = (('subject', 'class_level', 'sequence_number'),)

class SyllabusTopicProgress(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    syllabus_topic = models.ForeignKey('SyllabusTopic', models.DO_NOTHING)
    class_section = models.ForeignKey(ClassSection, models.DO_NOTHING)
    completed_by = models.ForeignKey('User', models.DO_NOTHING, db_column='completed_by')
    completed_at = UtcDateTimeField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'syllabus_topic_progress'
        unique_together = (('syllabus_topic', 'class_section'),)

class TimetableEntry(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    class_section = models.ForeignKey(ClassSection, models.DO_NOTHING)
    period = models.ForeignKey(Period, models.DO_NOTHING)
    day_of_week = models.CharField(max_length=255)
    subject = models.ForeignKey(Subject, models.DO_NOTHING)
    teacher = models.ForeignKey('User', models.DO_NOTHING)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'timetable_entries'
        unique_together = (('class_section', 'period', 'day_of_week'),)

class TransportRoute(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    name = models.CharField(max_length=100)
    vehicle = models.OneToOneField('Vehicle', models.DO_NOTHING, blank=True, null=True)
    driver = models.OneToOneField(Driver, models.DO_NOTHING, blank=True, null=True)
    # The Bus Attendant who runs this route's trips. One may cover several.
    attendant_user = models.ForeignKey(
        'User', models.DO_NOTHING, blank=True, null=True, related_name='attended_routes'
    )
    status = models.CharField(max_length=20)
    # The road the route follows, asked of Google once when the stops change
    # (docs/maps.md, M2). A column rather than a request because a map that
    # computed its own line would bill a call per administrator who opened it.
    path_polyline = models.TextField(blank=True, null=True)
    path_distance_m = models.PositiveIntegerField(blank=True, null=True)
    path_duration_s = models.PositiveIntegerField(blank=True, null=True)
    # Each leg in order, which is what M3's "how far to the next stop" reads
    # instead of asking Google again.
    #
    # Text that the application encodes and decodes, not a JSONField: that
    # one assumes PostgreSQL's `jsonb`, and every json column in this schema
    # was built by Laravel as `json`. `json` has no equality operator, so a
    # route list counting with distinct fails outright. See the migration
    # 2026_10_20_100100 for the whole of it.
    path_legs = models.TextField(blank=True, null=True)
    path_status = models.CharField(max_length=20, default="none")
    path_failure_reason = models.CharField(max_length=255, blank=True, null=True)
    path_computed_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'transport_routes'
        unique_together = (('school', 'name'),)

class BusStop(models.Model):
    """One place a bus stops at, in the school's own list (docs/maps.md).

    The place, not the call. `TransportStop` below is a route stopping here
    fourth at 07:15; this is the corner by the post office, which several
    routes may call at and which somebody can fix the position of once.

    A position is required - these are picked on a map, and a stop nobody
    can point to is not a stop.
    """

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    name = models.CharField(max_length=100)
    latitude = models.DecimalField(max_digits=10, decimal_places=7)
    longitude = models.DecimalField(max_digits=10, decimal_places=7)
    landmark = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(max_length=255)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'bus_stops'
        unique_together = (('school', 'name'),)


class TransportStop(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    route = models.ForeignKey(TransportRoute, models.DO_NOTHING)
    # Which place in the school's list this is a call at (docs/maps.md).
    # Null for the one-offs made before there was a list to pick from.
    bus_stop = models.ForeignKey(BusStop, models.DO_NOTHING, blank=True, null=True)
    name = models.CharField(max_length=100)
    sequence_number = models.SmallIntegerField()
    pickup_time = models.TimeField(blank=True, null=True)
    drop_time = models.TimeField(blank=True, null=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, blank=True, null=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'transport_stops'
        unique_together = (('route', 'sequence_number'), ('route', 'name'),)

class TransportTrip(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    route = models.ForeignKey(TransportRoute, models.DO_NOTHING)
    vehicle = models.ForeignKey('Vehicle', models.DO_NOTHING)
    driver = models.ForeignKey(Driver, models.DO_NOTHING)
    trip_date = models.DateField()
    direction = models.CharField(max_length=10)
    status = models.CharField(max_length=20)
    current_stop = models.ForeignKey(TransportStop, models.DO_NOTHING, blank=True, null=True)
    started_by = models.ForeignKey('User', models.DO_NOTHING, db_column='started_by')
    started_at = UtcDateTimeField()
    ended_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'transport_trips'

class TransportTripEvent(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    trip = models.ForeignKey('TransportTrip', models.DO_NOTHING)
    type = models.CharField(max_length=20)
    stop = models.ForeignKey(TransportStop, models.DO_NOTHING, blank=True, null=True)
    stop_name = models.CharField(max_length=100, blank=True, null=True)
    student = models.ForeignKey(Student, models.DO_NOTHING, blank=True, null=True)
    student_name = models.CharField(max_length=150, blank=True, null=True)
    recorded_by = models.ForeignKey('User', models.DO_NOTHING, db_column='recorded_by')
    recorded_at = UtcDateTimeField()
    note = models.CharField(max_length=255, blank=True, null=True)
    # The id the attendant's phone gave a mark it made offline, so a mark
    # sent twice is recognised and recorded once. Null for marks made online
    # from the admin screens.
    client_id = models.CharField(max_length=64, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'transport_trip_events'

class TransportTripRider(models.Model):
    id = models.BigAutoField(primary_key=True)
    trip = models.ForeignKey('TransportTrip', models.DO_NOTHING)
    student = models.ForeignKey(Student, models.DO_NOTHING)
    stop = models.ForeignKey(TransportStop, models.DO_NOTHING, blank=True, null=True)
    stop_name = models.CharField(max_length=100)
    stop_sequence_number = models.SmallIntegerField()
    status = models.CharField(max_length=20)
    boarded_at = UtcDateTimeField(blank=True, null=True)
    dropped_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'transport_trip_riders'
        unique_together = (('trip', 'student'),)

class User(models.Model):
    id = models.BigAutoField(primary_key=True)
    email = models.CharField(unique=True, max_length=255)
    email_verified_at = UtcDateTimeField(blank=True, null=True)
    password = models.CharField(max_length=255)
    remember_token = models.CharField(max_length=100, blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)
    first_name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255)
    mobile = models.CharField(max_length=255, blank=True, null=True)
    # Where the profile photo is stored (school/photos.py) - a storage path,
    # never a public URL. Null means no photo.
    photo_path = models.CharField(max_length=255, blank=True, null=True)
    role = models.CharField(max_length=255)
    status = models.CharField(max_length=255)
    school = models.ForeignKey(School, models.DO_NOTHING, blank=True, null=True)
    is_sub_admin = models.BooleanField()
    must_change_password = models.BooleanField()
    # Account lockout (Phase 21): wrong passwords since the last good sign-in,
    # and when sign-in is allowed again. See docs/security.md.
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'users'

    # -- behaviour, ported from the Eloquent User model --------------------
    #
    # Kept on the model for the reason Eloquent keeps it there: every caller
    # that has a User has these, and a helper module would let one place
    # answer "is this account active?" differently from another.

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def is_active(self) -> bool:
        return self.status == UserStatus.ACTIVE

    @property
    def is_authenticated(self) -> bool:
        """What DRF's permission classes ask of request.user.

        Always True, and that is not a shortcut: an instance of this model
        only ever reaches a view because authentication.py produced it from a
        valid token. An unauthenticated request carries None instead - see
        UNAUTHENTICATED_USER in the REST_FRAMEWORK settings.
        """
        return True

    @property
    def is_anonymous(self) -> bool:
        return False

    def save(self, *args, **kwargs):
        """Addresses are stored lowercase, always - Laravel's email mutator.

        One address is one person, and PostgreSQL compares case-sensitively:
        without this, Head@school.test and head@school.test would be two
        accounts, and sign-in (which lowercases what is typed) could reach
        neither of a mixed-case one. On the model rather than in the forms, so
        a bulk import cannot route around it.
        """
        if self.email is not None:
            self.email = self.email.strip().lower()

        super().save(*args, **kwargs)

    @property
    def staff_profile(self):
        """The employment record behind this login, or None.

        Eloquent's `$user->staffProfile` yields null when there is none and
        Django's reverse one-to-one *raises*, so every `?->staffProfile` in
        the PHP would be a crash if ported literally. Answered here once, in
        the same place Eloquent answers it, rather than in each caller.
        """
        try:
            return self.staffprofile
        except StaffProfile.DoesNotExist:
            return None


class Vehicle(models.Model):
    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey(School, models.DO_NOTHING)
    name = models.CharField(max_length=50)
    registration_number = models.CharField(max_length=30)
    capacity = models.SmallIntegerField()
    status = models.CharField(max_length=20)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'vehicles'
        unique_together = (('school', 'registration_number'),)


class DeviceToken(models.Model):
    """A phone somebody is signed in on, for push notifications
    (docs/teacher-app.md, T6). The token is Firebase's name for one install
    of the app, so it is unique across everybody: a shared phone belongs to
    whoever signed in on it last."""

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey('User', models.DO_NOTHING)
    token = models.CharField(unique=True, max_length=255)
    platform = models.CharField(max_length=16)
    app = models.CharField(max_length=20)
    last_seen_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'device_tokens'


class AnalyticsSchoolDay(models.Model):
    """One school's roll on one of its own days, recorded nightly by
    `record_analytics_snapshots` (docs/analytics.md, A1): the figures the
    database cannot count again for a past day, since nobody's leaving date
    is kept."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    snapshot_date = models.DateField()
    active_students = models.IntegerField()
    active_staff = models.IntegerField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'analytics_school_days'
        unique_together = (('school', 'snapshot_date'),)


class AnalyticsSchoolFeeDay(models.Model):
    """What one school was owed on one of its days, in one currency
    (docs/analytics.md, A1). Recorded because each due keeps only what has
    been paid so far, which cannot be wound back to a past day."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    snapshot_date = models.DateField()
    currency_code = models.CharField(max_length=3)
    outstanding = models.DecimalField(max_digits=12, decimal_places=2)
    overdue = models.DecimalField(max_digits=12, decimal_places=2)
    # How old the overdue part is (A5). `ages_recorded` is False on rows
    # written before the ages were, which read 0 and must not be charted.
    overdue_0_30 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    overdue_31_60 = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    overdue_61_plus = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    ages_recorded = models.BooleanField(default=False)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'analytics_school_fee_days'
        unique_together = (('school', 'snapshot_date', 'currency_code'),)


class DemoRequest(models.Model):
    """A school asking to be shown the product (docs/marketing-content.md,
    decided 2026-10-29). Kept apart from early access: this wants a person's
    time on a day, not an account."""

    id = models.BigAutoField(primary_key=True)
    contact_name = models.CharField(max_length=150)
    school_name = models.CharField(max_length=150)
    email = models.CharField(max_length=255)
    phone = models.CharField(max_length=20)
    city = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100)
    expected_students = models.IntegerField(blank=True, null=True)
    preferred_date = models.DateField()
    preferred_time = models.CharField(max_length=20, blank=True, null=True)
    timezone = models.CharField(max_length=64, blank=True, null=True)
    message = models.TextField(blank=True, null=True)
    status = models.CharField(max_length=20)
    notes = models.TextField(blank=True, null=True)
    reviewed_by = models.ForeignKey('User', models.DO_NOTHING, db_column='reviewed_by', blank=True, null=True)
    reviewed_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'demo_requests'


class PlatformMessaging(models.Model):
    """School365ai's own SMS and WhatsApp account - one row, set by the Super
    Admin (docs/platform-messaging.md, M1). Every school sends through it.
    `credentials` is encrypted JSON (school/crypto.py), never returned by
    the API. No row means the Demo Gateway: messages recorded, none sent."""

    id = models.BigAutoField(primary_key=True)
    provider = models.CharField(max_length=50, default="log")
    credentials = models.TextField(blank=True, null=True)
    last_tested_at = UtcDateTimeField(blank=True, null=True)
    last_test_error = models.CharField(max_length=255, blank=True, null=True)
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'platform_messaging'


class PlatformWhatsappTemplate(models.Model):
    """Which of School365ai's approved WhatsApp templates carries an event,
    and which of the event's tokens fill its numbered parameters, in order.
    An event without a row is skipped on WhatsApp, for every school."""

    id = models.BigAutoField(primary_key=True)
    event = models.CharField(max_length=50, unique=True)
    template_name = models.CharField(max_length=120)
    language = models.CharField(max_length=10, default="en")
    parameters = models.CharField(max_length=255, blank=True, null=True)
    updated_by = models.ForeignKey('User', models.DO_NOTHING, db_column='updated_by', blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'platform_whatsapp_templates'

    def parameter_names(self) -> list[str]:
        return [name.strip() for name in (self.parameters or "").split(",") if name.strip()]


class Examination(models.Model):
    """One exam of one school's year - "Half-Yearly 2026" - with its centre,
    reporting time, card instructions and look (docs/examinations.md).

    A draft until the school publishes it; each publish freezes what was
    issued as an ExaminationVersion, and every admit card prints from one."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    academic_year = models.ForeignKey('AcademicYear', models.DO_NOTHING, related_name='+')
    academic_term = models.ForeignKey('AcademicTerm', models.DO_NOTHING, blank=True, null=True, related_name='+')
    name = models.CharField(max_length=100)
    centre = models.CharField(max_length=150, blank=True, null=True)
    reporting_time = models.TimeField(blank=True, null=True)
    instructions = models.TextField(blank=True, null=True)
    card_style = models.CharField(max_length=20, default='classic')
    block_on_fee_dues = models.BooleanField(default=False)
    status = models.CharField(max_length=20, default='draft')
    version = models.PositiveIntegerField(default=0)
    published_at = UtcDateTimeField(blank=True, null=True)
    published_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='published_by', blank=True, null=True, related_name='+'
    )
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'examinations'
        unique_together = (('school', 'academic_year', 'name'),)


class ExaminationPaper(models.Model):
    """One line of an exam's date sheet: a subject for a class on a day, in
    the school's own wall-clock time."""

    id = models.BigAutoField(primary_key=True)
    examination = models.ForeignKey('Examination', models.DO_NOTHING, related_name='papers')
    school_class = models.ForeignKey('SchoolClass', models.DO_NOTHING, related_name='+')
    subject = models.ForeignKey('Subject', models.DO_NOTHING, related_name='+')
    exam_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'examination_papers'
        unique_together = (('examination', 'school_class', 'subject'),)


class ExaminationVersion(models.Model):
    """What one publish of an exam issued, frozen: the cards print from here,
    so a later change never rewrites a card already handed out."""

    id = models.BigAutoField(primary_key=True)
    examination = models.ForeignKey('Examination', models.DO_NOTHING, related_name='versions')
    version = models.PositiveIntegerField()
    snapshot = LaravelJSONField()
    published_at = UtcDateTimeField()
    published_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='published_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'examination_versions'
        unique_together = (('examination', 'version'),)


class ExaminationException(models.Model):
    """One student's card held back ("withhold", with a reason staff read),
    or let through an overdue-fees hold ("allow")."""

    id = models.BigAutoField(primary_key=True)
    examination = models.ForeignKey('Examination', models.DO_NOTHING, related_name='exceptions')
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='+')
    kind = models.CharField(max_length=20)
    reason = models.CharField(max_length=255, blank=True, null=True)
    created_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='created_by', blank=True, null=True, related_name='+'
    )
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'examination_exceptions'
        unique_together = (('examination', 'student'),)


class AttendanceWarning(models.Model):
    """A child's attendance fell below the school's early-warning line and the
    family was told (docs/mobile-apps-review.md, M8, 5.4). Open until
    attendance is back up to the line; while open, nothing more is sent."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='attendance_warnings')
    rate = models.DecimalField(max_digits=5, decimal_places=1)
    line = models.PositiveSmallIntegerField()
    warned_at = UtcDateTimeField()
    cleared_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'attendance_warnings'


class AnnouncementAttachment(models.Model):
    """A file a notice carries (docs/mobile-apps-review.md, M9, 8.3): PDF,
    JPEG or PNG. Pending - no announcement yet - between its upload and the
    publish that names it."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    announcement = models.ForeignKey(
        Announcement, models.DO_NOTHING, blank=True, null=True, related_name='attachments'
    )
    uploaded_by = models.ForeignKey('User', models.DO_NOTHING, db_column='uploaded_by', related_name='+')
    file_path = models.CharField(max_length=255)
    original_name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=50)
    size_bytes = models.PositiveIntegerField()
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'announcement_attachments'


class TeachingReportPhoto(models.Model):
    """A photo on a teaching report (docs/mobile-apps-review.md, M9, 6.6):
    the board or the children's work. Staff only."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    daily_teaching_report = models.ForeignKey('DailyTeachingReport', models.DO_NOTHING, related_name='photos')
    file_path = models.CharField(max_length=255)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'teaching_report_photos'


class GuardianInvite(models.Model):
    """A parent's request that the school add another guardian of their child
    (docs/mobile-apps-review.md, M8, 8.5). Pending until the office approves
    (the guardian is then linked, `guardian_student`) or declines."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='guardian_invites')
    requested_by = models.ForeignKey('User', models.DO_NOTHING, db_column='requested_by', related_name='+')
    name = models.CharField(max_length=150)
    mobile = models.CharField(max_length=20)
    relationship = models.CharField(max_length=20)
    status = models.CharField(max_length=20, default='pending')
    decided_by = models.ForeignKey(
        'User', models.DO_NOTHING, db_column='decided_by', blank=True, null=True, related_name='+'
    )
    decided_at = UtcDateTimeField(blank=True, null=True)
    guardian_student = models.ForeignKey('GuardianStudent', models.DO_NOTHING, blank=True, null=True, related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'guardian_invites'


class PtmMeeting(models.Model):
    """A parent-teacher meeting day (docs/mobile-apps-review.md, M12, 8.4)."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    title = models.CharField(max_length=120)
    meeting_date = models.DateField()
    note = models.CharField(max_length=300, blank=True, null=True)
    status = models.CharField(max_length=20, default='scheduled')
    created_by = models.ForeignKey('User', models.DO_NOTHING, db_column='created_by', blank=True, null=True,
                                   related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'ptm_meetings'


class PtmMeetingSection(models.Model):
    """A class taking part in a meeting day; when its slots first opened."""

    id = models.BigAutoField(primary_key=True)
    ptm_meeting = models.ForeignKey('PtmMeeting', models.CASCADE, related_name='sections')
    class_section = models.ForeignKey('ClassSection', models.DO_NOTHING, related_name='+')
    slots_opened_at = UtcDateTimeField(blank=True, null=True)
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'ptm_meeting_sections'
        unique_together = (('ptm_meeting', 'class_section'),)


class PtmSlot(models.Model):
    """One meeting time with a class's teacher, in the school's own wall-clock time."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    ptm_meeting = models.ForeignKey('PtmMeeting', models.CASCADE, related_name='slots')
    class_section = models.ForeignKey('ClassSection', models.DO_NOTHING, related_name='+')
    teacher_user = models.ForeignKey('User', models.DO_NOTHING, blank=True, null=True, related_name='+')
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'ptm_slots'
        unique_together = (('ptm_meeting', 'class_section', 'starts_at'),)


class PtmBooking(models.Model):
    """A parent's booking of one slot for one child."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    ptm_meeting = models.ForeignKey('PtmMeeting', models.CASCADE, related_name='bookings')
    ptm_slot = models.OneToOneField('PtmSlot', models.CASCADE, related_name='booking')
    student = models.ForeignKey('Student', models.DO_NOTHING, related_name='+')
    booked_by = models.ForeignKey('User', models.DO_NOTHING, db_column='booked_by', related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'ptm_bookings'
        unique_together = (('ptm_meeting', 'student'),)


class GalleryEvent(models.Model):
    """An event with photos for the Family app (docs/mobile-apps-review.md,
    M12, 8.6): the whole school's when class_section is empty."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    class_section = models.ForeignKey('ClassSection', models.DO_NOTHING, blank=True, null=True, related_name='+')
    title = models.CharField(max_length=120)
    event_date = models.DateField()
    description = models.CharField(max_length=500, blank=True, null=True)
    posted_by = models.ForeignKey('User', models.DO_NOTHING, db_column='posted_by', blank=True, null=True,
                                  related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'gallery_events'


class GalleryPhoto(models.Model):
    """One photo of an event, with its small copy for the grid."""

    id = models.BigAutoField(primary_key=True)
    school = models.ForeignKey('School', models.DO_NOTHING)
    gallery_event = models.ForeignKey('GalleryEvent', models.CASCADE, related_name='photos')
    file_path = models.CharField(max_length=255)
    thumb_path = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey('User', models.DO_NOTHING, db_column='uploaded_by', blank=True, null=True,
                                    related_name='+')
    created_at = UtcDateTimeField(blank=True, null=True)
    updated_at = UtcDateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'gallery_photos'
