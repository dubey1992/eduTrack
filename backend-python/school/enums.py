r"""The enums, as the API spells them.

Every one of these is a string the Flutter apps compare against - "SCHOOL_ADMIN",
"active" - so the stored value is contract, not an implementation detail. They
mirror App\Enums one for one; where a PHP enum carries a method, the method
comes with it rather than being re-derived at the call site.

`TextChoices` rather than a bare constant class so a serializer can validate
against `.choices` and get the same answer the database's own check would.
"""

from __future__ import annotations

from django.db import models


class UserRole(models.TextChoices):
    SUPER_ADMIN = "SUPER_ADMIN"
    # Attached to a parent school: reads every branch in its group, and writes
    # into whichever branch it names. Not a platform role - schools and
    # payments stay SUPER_ADMIN. See docs/branches.md.
    GROUP_ADMIN = "GROUP_ADMIN"
    # Attached to any one school. Where that school is part of a group, the
    # same group reach as a Group Admin - the head office looks down at its
    # branches and a branch looks up and across at its sisters. Where it is
    # standalone, which is most schools, exactly one school as always.
    SCHOOL_ADMIN = "SCHOOL_ADMIN"
    HOD = "HOD"
    TEACHER = "TEACHER"
    STAFF = "STAFF"
    TRANSPORT_MANAGER = "TRANSPORT_MANAGER"
    # Runs payroll for their own school - salaries, a month's run, payslips.
    # Otherwise an ordinary employee with a staff profile. See docs/payroll.md.
    ACCOUNTANT = "ACCOUNTANT"
    # The person on the bus - attendant or conductor - who runs the trips of
    # the routes they are assigned to, from a phone, signing in with a mobile
    # number and passcode on a registered device. See docs/maps.md.
    BUS_ATTENDANT = "BUS_ATTENDANT"
    # Drives the bus. An employee exactly like the attendant - same sign-in,
    # same app, same reach - with a licence record (drivers) beside the
    # employment one. Added so a driver is a person who signs in rather than
    # a record the office keeps (docs/driver-app.md, D10).
    DRIVER = "DRIVER"

    # The Family app's people (docs/parent-student-app.md): not staff, and
    # kept out of every staff screen and API (school/authentication.py).
    # A parent signs in with a mobile number and passcode on a registered
    # phone; students sign in from Phase F6.
    PARENT = "PARENT"
    STUDENT = "STUDENT"

    # Signs schools up for School365AI and earns commission on their
    # maintenance payments (docs/agents.md). Belongs to no school, and is
    # kept out of every school screen and API (school/authentication.py):
    # an agent's session reaches the Agent Portal's own API and nothing else.
    AGENT = "AGENT"

    @classmethod
    def is_family(cls, role) -> bool:
        return role in FAMILY_ROLES

    @classmethod
    def is_agent(cls, role) -> bool:
        return role == cls.AGENT

    @classmethod
    def is_crew(cls, role) -> bool:
        """Works on the bus - driver or attendant - and signs in with a mobile
        number and a passcode on a registered phone, never a password."""
        return role in (cls.DRIVER, cls.BUS_ATTENDANT)

    @classmethod
    def administers_school(cls, role: str) -> bool:
        """Administers schools' own affairs - their own school, and every
        branch in its group where there is one.

        Says nothing about *which* schools: that is SchoolScope's question, and
        asking it here instead is how the two would drift apart.

        Deliberately not "is an admin": onboarding a school and recording the
        payments it makes are platform actions and stay SUPER_ADMIN.
        """
        return role in (cls.SCHOOL_ADMIN, cls.GROUP_ADMIN)



# The Family app's roles (see UserRole.PARENT). Outside the enum, where a
# tuple is a tuple rather than one more member.
FAMILY_ROLES = (UserRole.PARENT, UserRole.STUDENT)

class AgentStatus(models.TextChoices):
    """An agent's account (docs/agents.md, decision 7). Disabled is a pause:
    no sign-in, but commission keeps being earned and the agent can be
    switched back on. Deactivated is the end: no sign-in, nothing new earned,
    and no way back - what was already earned can still be paid out."""

    ACTIVE = "active", "Active"
    DISABLED = "disabled", "Disabled"
    DEACTIVATED = "deactivated", "Deactivated"


class ProvisioningStatus(models.TextChoices):
    """Where one step of setting a school up stands (docs/multi-tenant.md, T3).
    Skipped is a step this host has nothing to do for - today, the database,
    which is shared until each school has its own (T5)."""

    PENDING = "pending", "Waiting"
    RUNNING = "running", "Running"
    DONE = "done", "Done"
    SKIPPED = "skipped", "Not needed"
    FAILED = "failed", "Failed"


class SignupStatus(models.TextChoices):
    """A website sign-up (docs/multi-tenant.md, "Website sign-up"): the email
    is checked first, then a Super Admin approves or rejects it. Approving it
    creates the school."""

    EMAIL_UNVERIFIED = "email_unverified", "Email not confirmed"
    AWAITING_APPROVAL = "awaiting_approval", "Awaiting approval"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class AgentCommissionKind(models.TextChoices):
    EARNED = "earned", "Earned"
    REVERSAL = "reversal", "Reversed"


class AgentCommissionStatus(models.TextChoices):
    """Where a commission line stands (docs/agents.md). Pending until the
    holding period is over, then available to ask for; requested once a
    payout request holds it, paid once that request is paid."""

    PENDING = "pending", "Pending"
    AVAILABLE = "available", "Available"
    REQUESTED = "requested", "Requested"
    PAID = "paid", "Paid"


class PayoutStatus(models.TextChoices):
    """An agent's payout request (docs/agents.md, AG5)."""

    REQUESTED = "requested", "Requested"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    PAID = "paid", "Paid"
    CANCELLED = "cancelled", "Cancelled"


class BillingCycle(models.TextChoices):
    """How often a school pays School365AI its maintenance (docs/agents.md,
    decision 1). A label only: it never decides whether a school can use the
    product (CLAUDE.md rule 4)."""

    MONTHLY = "monthly", "Monthly"
    ANNUAL = "annual", "Annual"


class UserStatus(models.TextChoices):
    ACTIVE = "active"
    INACTIVE = "inactive"


class AssessmentType(models.TextChoices):
    """What kind of test this is. The school's own word for it, from a short
    list rather than free text, so a report can group by it."""

    CLASS_TEST = "class_test"
    UNIT_TEST = "unit_test"
    ASSIGNMENT = "assignment"
    QUIZ = "quiz"
    PRACTICAL = "practical"


class GradeScaleKind(models.TextChoices):
    """How a school grades (docs/document-styles.md, decided 2026-11-17).
    Every scale made before then is a percentage scale."""

    PERCENTAGE = "percentage", "Marks & percentage"
    GPA = "gpa", "Grade points (GPA)"
    GRADES = "grades", "Grades only"


class AssessmentStatus(models.TextChoices):
    """A draft is the school's own business; a published result is not.

    Publishing freezes each mark's grade and tells the guardian, so the two
    states are worth keeping apart from the first day (docs/assessments.md).
    """

    DRAFT = "draft"
    PUBLISHED = "published"


class EnrollmentStatus(models.TextChoices):
    """How a student's year ended (docs/promotion.md).

    STUDYING is the only one this slice writes: it is what a year looks like
    while it is being lived. The rest are outcomes a promotion records, and
    they are listed here because the value is contract - the Flutter app
    compares against these strings.
    """

    STUDYING = "studying"
    PROMOTED = "promoted"
    RETAINED = "retained"
    GRADUATED = "graduated"
    LEFT = "left"


class PromotionOutcome(models.TextChoices):
    """What an administrator asks for one student in a promotion batch.

    Present tense on purpose: these are instructions, and what a run records
    afterwards is [EnrollmentStatus] - promoted, retained. The two lists look
    alike and are not the same thing, so they stay apart.
    """

    PROMOTE = "promote"
    RETAIN = "retain"
    GRADUATE = "graduate"
    LEAVE = "leave"


class StudentGender(models.TextChoices):
    """What the school records about a student's gender (docs/dashboard.md).
    Unset - null - is a value too: "not given", counted beside "other"."""

    MALE = "male", "Male"
    FEMALE = "female", "Female"
    OTHER = "other", "Other"

    @classmethod
    def from_text(cls, text: str | None) -> str | None:
        """A spreadsheet's spelling - "Male", "F", "girl" - as the stored
        value, or None when it is blank; raises ValueError for anything else."""
        if text is None or not text.strip():
            return None

        spelled = {
            "male": cls.MALE, "m": cls.MALE, "boy": cls.MALE,
            "female": cls.FEMALE, "f": cls.FEMALE, "girl": cls.FEMALE,
            "other": cls.OTHER, "o": cls.OTHER,
        }.get(text.strip().lower())

        if spelled is None:
            raise ValueError(text)

        return spelled.value


class StudentStatus(models.TextChoices):
    """Where a student stands today.

    GRADUATED is written by a promotion and by nothing else: a child who
    finished the school's last class has not left and is not inactive, and
    the difference matters to every list that offers to mark them present.
    The promotion preview already reads it - it is why a graduated student is
    not offered a fifth year - and the run that writes it is the next slice.
    """

    ACTIVE = "active"
    INACTIVE = "inactive"
    GRADUATED = "graduated"


class SchoolStatus(models.TextChoices):
    ACTIVE = "active"
    INACTIVE = "inactive"


class SchoolCategory(models.TextChoices):
    """What kind of account a school is (docs/school-categories.md) - beside
    its status, never instead of it."""

    DEMO = "demo", "Demo"
    TRIAL = "trial", "In Trial"
    LIVE = "live", "Live"
    TESTING = "testing", "Testing"

    @classmethod
    def counted(cls) -> tuple[str, ...]:
        """The schools platform figures are made of: real customers, paying
        or about to. Demo and testing schools would only inflate them."""
        return (cls.LIVE, cls.TRIAL)


class AttendanceStatus(models.TextChoices):
    PRESENT = "present"
    ABSENT = "absent"
    LEAVE = "leave"


class StaffAttendanceStatus(models.TextChoices):
    PRESENT = "present"
    ABSENT = "absent"
    LEAVE = "leave"
    # A staff-only status. Students are present, absent or on leave; a member
    # of staff can also work half a day.
    HALF_DAY = "half_day"


def ucfirst(value: str) -> str:
    """PHP's ucfirst: the first letter up, the rest untouched - not Python's
    capitalize(), which also lowers everything after it."""
    return value[:1].upper() + value[1:]


class MessageChannel(models.TextChoices):
    SMS = "sms", "SMS"
    IN_APP = "in_app", "In-app"
    WHATSAPP = "whatsapp", "WhatsApp"
    EMAIL = "email", "Email"

    @classmethod
    def external(cls) -> list[str]:
        """The channels that leave the building - everything but the inbox."""
        return [cls.SMS, cls.WHATSAPP, cls.EMAIL]


class MessageStatus(models.TextChoices):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"

    @classmethod
    def label_for(cls, status: str) -> str:
        return ucfirst(status)


class MessageDeliveryStatus(models.TextChoices):
    """What the phone network reported back once the provider took a message
    (docs/dashboard.md, D2). Null until a report arrives."""

    DELIVERED = "delivered", "Delivered"
    # WhatsApp says when the message was opened; it was delivered first.
    READ = "read", "Read"
    UNDELIVERED = "undelivered", "Not delivered"

    @classmethod
    def reached_the_phone(cls) -> list[str]:
        return [cls.DELIVERED, cls.READ]


class MessageCategory(models.TextChoices):
    ATTENDANCE = "attendance"
    TRANSPORT = "transport"
    LEAVE = "leave"
    ANNOUNCEMENT = "announcement"
    # A published class test result, which reaches the guardian the same way
    # an absence does (docs/assessments.md).
    RESULT = "result"
    # Written by hand in the Communication Center rather than by a module:
    # a message to one person or group, an emergency to everyone, a fee
    # reminder to a guardian (docs/communication.md).
    GENERAL = "general"
    EMERGENCY = "emergency"
    FEE = "fee"
    # About a teacher's own teaching - a report their HOD has reviewed. Only
    # ever to that teacher's inbox (docs/teacher-app.md, T6).
    TEACHING = "teaching"

    @classmethod
    def label_for(cls, category: str) -> str:
        return ucfirst(category)


class AttendanceAlertMode(models.TextChoices):
    OFF = "off", "No attendance alerts"
    ABSENT_ONLY = "absent", "Absent only"
    PRESENT_AND_ABSENT = "both", "Present + Absent"


class MessageEvent(models.TextChoices):
    """Every automatic message the product can send.

    Each event owns its default wording, the tokens that wording may use, the
    log category and the channels it goes out on. A school can override the
    wording but not the token list, so a reworded template can never reference
    data the sender does not have.
    """

    ATTENDANCE_PRESENT = "attendance.present", "Marked present"
    ATTENDANCE_ABSENT = "attendance.absent", "Marked absent"
    # M8 (docs/mobile-apps-review.md, 5.4): the child's attendance fell below
    # the school's early-warning line - once per drop, the Family app only.
    ATTENDANCE_BELOW_LINE = "attendance.below_line", "Attendance below the line"
    TRANSPORT_BOARDED = "transport.boarded", "Boarded the bus"
    TRANSPORT_DROPPED = "transport.dropped", "Dropped off"
    TRANSPORT_ABSENT = "transport.absent", "Did not board"
    # The Family app only (docs/parent-student-app.md, F4): the bus is close
    # to the child's stop. Never an SMS - it is a nicety, not worth the cost.
    TRANSPORT_NEAR_STOP = "transport.near_stop", "Bus near the stop"
    # M7 (docs/mobile-apps-review.md): the bus has reached the child's stop,
    # tapped or detected. Off until the school turns it on in Transport
    # settings; then on the school's transport channels.
    TRANSPORT_AT_STOP = "transport.at_stop", "Bus at the stop"
    # M7: the crew pressed "Running late" - 10, 15 or 30 minutes.
    TRANSPORT_DELAY = "transport.delay", "Bus running late"
    # The one transport alert addressed to the school rather than a
    # guardian: a trip nobody ended, closed by the nightly job
    # (docs/driver-app.md).
    TRIP_LEFT_OPEN = "transport.trip_left_open", "Trip left open overnight"
    # The other one addressed to the school: the crew pressed SOS on a
    # running trip (docs/driver-app.md, D5.2).
    TRIP_SOS = "transport.trip_sos", "SOS from a bus"
    LEAVE_APPROVED = "leave.approved", "Leave approved"
    LEAVE_REJECTED = "leave.rejected", "Leave rejected"
    RESULT_PUBLISHED = "result.published", "Result published"
    PROGRESS_REPORT = "result.progress_report", "Progress report"
    ANNOUNCEMENT_PUBLISHED = "announcement.published", "Announcement"
    GENERAL_MESSAGE = "general.message", "Message"
    EMERGENCY_ALERT = "emergency.alert", "Emergency alert"
    FEE_REMINDER = "fee.reminder", "Fee reminder"
    REPORT_REVIEWED = "teaching.report_reviewed", "Teaching report reviewed"
    REPORT_RETURNED = "teaching.report_returned", "Teaching report returned"
    # A parent's absence note, to the class teacher's inbox (Family app, F5).
    # Teaching: between colleagues about the day's work, so the inbox and its
    # push, never an SMS.
    ABSENCE_NOTE = "teaching.absence_note", "Absence note from a parent"
    # A parent's "please call me" (Family app, F5): the inbox only.
    CALL_REQUEST = "teaching.call_request", "Call request from a parent"
    # M8 (docs/mobile-apps-review.md, 8.1): the evening push to a family -
    # today's homework for the child's class. The Family app only.
    HOMEWORK_FOR_FAMILY = "teaching.homework_for_family", "Homework for today"
    # Reminders from the school's own day (staff_reminders.py, decided
    # 2026-11-18): teaching events, so the inbox and its push, never an SMS.
    REGISTER_REMINDER = "teaching.register_reminder", "Register not taken"
    CHECK_IN_REMINDER = "teaching.check_in_reminder", "Not checked in"
    REPORTS_REMINDER = "teaching.reports_reminder", "Teaching reports still owed"
    # M12 (docs/mobile-apps-review.md, 8.4): parent-teacher meetings. Teaching
    # events, so never an SMS: the Family app for parents, the inbox for staff.
    PTM_SLOTS_OPEN = "teaching.ptm_slots_open", "Meeting slots open"
    PTM_REMINDER = "teaching.ptm_reminder", "Meeting tomorrow"
    PTM_BOOKING_CANCELLED = "teaching.ptm_booking_cancelled", "Meeting booking cancelled"
    PTM_TEACHER_REMINDER = "teaching.ptm_teacher_reminder", "Your meetings tomorrow"

    @classmethod
    def category(cls, event: str) -> str:
        prefix = event.split(".", 1)[0]

        return prefix if prefix in MessageCategory.values else MessageCategory.ANNOUNCEMENT

    @classmethod
    def channels(cls, event: str) -> list[str]:
        """Every channel the event can go out on. Which of them a copy is
        actually recorded on is the school's settings' decision, per channel,
        and the recipient's: a guardian has no login, so no inbox.

        Alerts about a student go to whoever is told about that student and
        never into an inbox; everything else reaches staff, who have one.
        """
        # A progress report *is* its attachment, and only one carrier takes
        # one. An SMS saying "your child's report is attached" with nothing
        # attached would be a lie the school did not tell (docs/insights.md).
        if event == cls.PROGRESS_REPORT:
            return [MessageChannel.EMAIL]

        # Addressed to the transport manager, who has an inbox - unlike
        # every other transport alert, which goes to a guardian who does not.
        if event in (cls.TRIP_LEFT_OPEN, cls.TRIP_SOS):
            return [MessageChannel.IN_APP, *MessageChannel.external()]

        # The Family app's own alert: its inbox and the push riding on it.
        if event == cls.TRANSPORT_NEAR_STOP:
            return [MessageChannel.IN_APP]

        category = cls.category(event)

        # Between colleagues, about the day's work: the inbox, and the push
        # that rides on it. Not worth an SMS.
        if category == MessageCategory.TEACHING:
            return [MessageChannel.IN_APP]

        if category in (
            MessageCategory.ATTENDANCE, MessageCategory.TRANSPORT, MessageCategory.FEE, MessageCategory.RESULT
        ):
            return MessageChannel.external()

        return [MessageChannel.IN_APP, *MessageChannel.external()]

    @classmethod
    def is_manual(cls, event: str) -> bool:
        """Written in the Communication Center rather than raised by a module."""
        return cls.category(event) in (MessageCategory.GENERAL, MessageCategory.EMERGENCY, MessageCategory.FEE)

    @classmethod
    def default_body(cls, event: str) -> str:
        return DEFAULT_BODIES[event]

    @classmethod
    def tokens(cls, event: str) -> list[str]:
        if event in PER_EVENT_TOKENS:
            return PER_EVENT_TOKENS[event]

        return TOKENS[cls.category(event)]


DEFAULT_BODIES = {
    MessageEvent.ATTENDANCE_PRESENT: "{student_name} was marked PRESENT on {date}. - {school_name}",
    MessageEvent.ATTENDANCE_ABSENT: (
        "{student_name} was marked ABSENT on {date}. "
        "Please contact the school office if this is unexpected. - {school_name}"
    ),
    MessageEvent.TRANSPORT_BOARDED: (
        "{student_name} boarded {vehicle_name} at {stop_name} at {time}. - {school_name}"
    ),
    MessageEvent.TRANSPORT_DROPPED: (
        "{student_name} was dropped off at {stop_name} at {time}. - {school_name}"
    ),
    MessageEvent.TRANSPORT_ABSENT: (
        "{student_name} did not board {vehicle_name} for the {direction} trip today. - {school_name}"
    ),
    MessageEvent.CALL_REQUEST: (
        "{guardian_name} asks to be called on {mobile} about {student_name}: {reason} Good time: {preferred_time}."
    ),
    MessageEvent.ABSENCE_NOTE: (
        "{guardian_name} says {student_name} will be away {dates}: {reason}"
    ),
    MessageEvent.ATTENDANCE_BELOW_LINE: (
        "{student_name}'s attendance is {rate} over the last {days} school days, below the school's {line} line. "
        "Please talk to the class teacher if something is keeping them away. - {school_name}"
    ),
    MessageEvent.HOMEWORK_FOR_FAMILY: (
        "{student_name} has {count} {items} for today: {subjects}. Open Homework to read them."
    ),
    MessageEvent.TRANSPORT_NEAR_STOP: (
        "The {route_name} bus is about {distance} from {stop_name}. Please be ready at the stop."
    ),
    MessageEvent.TRANSPORT_AT_STOP: (
        "The {route_name} bus has reached {stop_name} at {time}. - {school_name}"
    ),
    MessageEvent.TRANSPORT_DELAY: (
        "The {route_name} bus is running about {minutes} minutes late today. - {school_name}"
    ),
    MessageEvent.LEAVE_APPROVED: (
        "Your {leave_type} leave from {start_date} to {end_date} has been approved."
    ),
    MessageEvent.LEAVE_REJECTED: (
        "Your {leave_type} leave from {start_date} to {end_date} was not approved."
    ),
    # The grade sits where a blank one disappears cleanly: a school with no
    # grade scale sends "scored 17.5/20 in Unit Test 1 (Mathematics)".
    MessageEvent.RESULT_PUBLISHED: (
        "{student_name} scored {marks}/{max_marks} {grade} in {assessment_title} ({subject_name}). - {school_name}"
    ),
    # The report itself is the attachment; the wording only has to say what
    # has arrived and who it is about (docs/insights.md).
    MessageEvent.PROGRESS_REPORT: (
        "Dear {guardian_name}, the progress report for {student_name} in {term_name} is attached. - {school_name}"
    ),
    MessageEvent.TRIP_LEFT_OPEN: (
        "The {direction} trip on {route_name} ({vehicle_name}) was still running at the end of {date} "
        "and has been closed. {started_by} started it; {on_board} still showed as on board. "
        "Please check what happened. - {school_name}"
    ),
    MessageEvent.TRIP_SOS: (
        "SOS from {route_name} ({vehicle_name}): {crew_name} asked for help at {time} "
        "on the {direction} run, with {on_board} on board. Call {crew_mobile}. - {school_name}"
    ),
    MessageEvent.REPORT_REVIEWED: (
        "{reviewer_name} reviewed your report for {subject_name}, {class_name}, period {period} on {date}."
    ),
    MessageEvent.REPORT_RETURNED: (
        "{reviewer_name} sent back your report for {subject_name}, {class_name}, period {period} on {date}: {note}"
    ),
    MessageEvent.PTM_SLOTS_OPEN: (
        "{title} is on {date}. Book a time to meet {teacher_name} about {student_name} in the app."
    ),
    MessageEvent.PTM_REMINDER: (
        "Reminder: {title} tomorrow, {date}, at {time} with {teacher_name} about {student_name}."
    ),
    MessageEvent.PTM_BOOKING_CANCELLED: (
        "Your {time} meeting on {date} about {student_name} was cancelled by the school: {reason}"
    ),
    MessageEvent.PTM_TEACHER_REMINDER: (
        "{title} tomorrow, {date}: {count} booked to meet you, from {time}."
    ),
    MessageEvent.REGISTER_REMINDER: "Today's register for {classes} is not taken yet.",
    MessageEvent.CHECK_IN_REMINDER: "You have not checked in today. Check in when you reach school.",
    MessageEvent.REPORTS_REMINDER: "You have {reports} to file for today.",
    MessageEvent.ANNOUNCEMENT_PUBLISHED: "{school_name}: {title} - {body}",
    MessageEvent.GENERAL_MESSAGE: "{school_name}: {subject} - {body}",
    MessageEvent.EMERGENCY_ALERT: "EMERGENCY - {school_name}: {body}",
    # {fee_details} is filled only by the automatic reminders (docs/fees.md,
    # F5) - each student, each due and what is left on it; a reminder written
    # by hand leaves it blank, and the blank closes up.
    MessageEvent.FEE_REMINDER: (
        "Dear {guardian_name}, a fee of {amount} for {student_name} is due on {due_date}. "
        "{fee_details} Please pay at the school office. - {school_name}"
    ),
}

TOKENS = {
    MessageCategory.ATTENDANCE: [
        "student_name", "class_name", "date", "school_name", "guardian_name",
    ],
    MessageCategory.TRANSPORT: [
        "student_name", "stop_name", "vehicle_name", "route_name", "time", "date",
        "school_name", "guardian_name",
    ],
    MessageCategory.LEAVE: [
        "staff_name", "leave_type", "start_date", "end_date", "days", "remarks", "school_name",
    ],
    MessageCategory.RESULT: [
        "student_name", "guardian_name", "class_name", "subject_name", "assessment_title", "assessment_type",
        "term_name", "marks", "max_marks", "percentage", "grade", "test_date", "date", "school_name",
    ],
    MessageCategory.ANNOUNCEMENT: ["title", "body", "school_name", "audience"],
    MessageCategory.GENERAL: ["recipient_name", "subject", "body", "school_name"],
    MessageCategory.EMERGENCY: ["subject", "body", "school_name"],
    MessageCategory.FEE: ["student_name", "guardian_name", "amount", "due_date", "fee_details", "school_name"],
    MessageCategory.TEACHING: [
        "staff_name", "reviewer_name", "subject_name", "class_name", "period", "date", "note", "school_name",
    ],
}

# The one event whose tokens differ from its category's: it names a direction
# rather than a time, because nothing was boarded.
TRANSPORT_ABSENT_TOKENS = [
    "student_name", "stop_name", "vehicle_name", "route_name", "direction", "date",
    "school_name", "guardian_name",
]

# The bus near the child's stop (Family app, F4): how far, in words.
TRANSPORT_NEAR_STOP_TOKENS = [
    "student_name", "stop_name", "route_name", "vehicle_name", "distance", "direction", "time", "school_name",
    "guardian_name",
]

# The bus running late (M7): by how much, in minutes.
TRANSPORT_DELAY_TOKENS = [
    "student_name", "stop_name", "route_name", "vehicle_name", "minutes", "direction", "time", "date",
    "school_name", "guardian_name",
]

CALL_REQUEST_TOKENS = [
    "staff_name", "student_name", "guardian_name", "mobile", "reason", "preferred_time", "school_name",
]

ABSENCE_NOTE_TOKENS = ["staff_name", "student_name", "guardian_name", "dates", "reason", "school_name"]

# Attendance below the school's line (M8, 5.4): the figure and the line.
ATTENDANCE_BELOW_LINE_TOKENS = ["student_name", "rate", "line", "days", "school_name", "guardian_name"]

# Today's homework for a child (M8, 8.1): how many, and in which subjects.
HOMEWORK_FOR_FAMILY_TOKENS = ["student_name", "count", "items", "subjects", "date", "school_name", "guardian_name"]

TRIP_LEFT_OPEN_TOKENS = [
    "staff_name", "route_name", "vehicle_name", "direction", "date", "started_by", "on_board", "school_name",
]

TRIP_SOS_TOKENS = [
    "staff_name", "route_name", "vehicle_name", "direction", "time", "crew_name", "crew_mobile", "on_board",
    "school_name",
]

# Events whose wording needs something its category's list does not carry.
# The reminders say how many, and nothing a school could not word itself.
REMINDER_TOKENS = ["staff_name", "count", "classes", "reports", "date", "school_name"]

# Parent-teacher meetings (M12, 8.4).
PTM_FAMILY_TOKENS = ["student_name", "title", "date", "time", "teacher_name", "reason", "school_name", "guardian_name"]
PTM_TEACHER_TOKENS = ["staff_name", "title", "date", "time", "count", "school_name"]

PER_EVENT_TOKENS = {
    MessageEvent.REGISTER_REMINDER: REMINDER_TOKENS,
    MessageEvent.PTM_SLOTS_OPEN: PTM_FAMILY_TOKENS,
    MessageEvent.PTM_REMINDER: PTM_FAMILY_TOKENS,
    MessageEvent.PTM_BOOKING_CANCELLED: PTM_FAMILY_TOKENS,
    MessageEvent.PTM_TEACHER_REMINDER: PTM_TEACHER_TOKENS,
    MessageEvent.CHECK_IN_REMINDER: REMINDER_TOKENS,
    MessageEvent.REPORTS_REMINDER: REMINDER_TOKENS,
    MessageEvent.TRANSPORT_ABSENT: TRANSPORT_ABSENT_TOKENS,
    MessageEvent.TRANSPORT_NEAR_STOP: TRANSPORT_NEAR_STOP_TOKENS,
    MessageEvent.TRANSPORT_DELAY: TRANSPORT_DELAY_TOKENS,
    MessageEvent.ABSENCE_NOTE: ABSENCE_NOTE_TOKENS,
    MessageEvent.HOMEWORK_FOR_FAMILY: HOMEWORK_FOR_FAMILY_TOKENS,
    MessageEvent.ATTENDANCE_BELOW_LINE: ATTENDANCE_BELOW_LINE_TOKENS,
    MessageEvent.CALL_REQUEST: CALL_REQUEST_TOKENS,
    MessageEvent.TRIP_LEFT_OPEN: TRIP_LEFT_OPEN_TOKENS,
    MessageEvent.TRIP_SOS: TRIP_SOS_TOKENS,
}


class PaymentType(models.TextChoices):
    # The labels are what a receipt prints, so they are part of a document a
    # school files rather than a display detail.
    SETUP_FEE = "setup_fee", "Setup Fee"
    # For a school that pays maintenance every month (docs/agents.md, AG1).
    MONTHLY_MAINTENANCE = "monthly_maintenance", "Monthly Maintenance"
    ANNUAL_MAINTENANCE = "annual_maintenance", "Annual Maintenance"
    ADDITIONAL_SERVICE = "additional_service", "Additional Service"
    OTHER = "other", "Other"


class PaymentMode(models.TextChoices):
    CASH = "cash", "Cash"
    BANK_TRANSFER = "bank_transfer", "Bank Transfer"
    UPI = "upi", "UPI"
    CHEQUE = "cheque", "Cheque"
    ONLINE = "online", "Online Transfer"


class PayComponentType(models.TextChoices):
    """A salary component or payslip line: added to pay, or taken from it."""

    EARNING = "earning", "Earning"
    DEDUCTION = "deduction", "Deduction"


class PayslipLineSource(models.TextChoices):
    """Where a payslip line came from. Only an adjustment can be removed."""

    BASIC = "basic", "Basic"
    COMPONENT = "component", "Component"
    ADJUSTMENT = "adjustment", "Adjustment"
    # The month's recovery of an advance paid to the employee
    # (docs/dashboard.md, D4) - rebuilt with the draft, like basic pay.
    ADVANCE = "advance", "Advance recovery"


class StaffAdvanceStatus(models.TextChoices):
    """An advance as the screen shows it. Only active and cancelled are
    stored; repaid is worked out from the payslips that recovered it."""

    ACTIVE = "active", "Being recovered"
    REPAID = "repaid", "Repaid"
    CANCELLED = "cancelled", "Cancelled"


class PayrollRunStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    FINALIZED = "finalized", "Finalized"
    PAID = "paid", "Paid"


class FeeFrequency(models.TextChoices):
    """How a fee is split into installments (docs/fees.md)."""

    MONTHLY = "monthly", "Monthly"
    QUARTERLY = "quarterly", "Quarterly"
    TERM = "term", "Per term"
    YEARLY = "yearly", "Yearly"
    ONE_TIME = "one_time", "One-time"


class FeeStructureStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"


class FeeDueStatus(models.TextChoices):
    """One line on a student's fee account (docs/fees.md, F2). PARTIAL and
    PAID are written by receipts (F3), WAIVED by waivers (F4); the reconcile
    (F2) writes only PENDING and CANCELLED, but reads all five."""

    PENDING = "pending", "Pending"
    PARTIAL = "partial", "Partly paid"
    PAID = "paid", "Paid"
    WAIVED = "waived", "Waived"
    CANCELLED = "cancelled", "Cancelled"


class FeePaymentMode(models.TextChoices):
    """How a family paid at the office (docs/fees.md, F3). No gateway: these
    are records of money already received."""

    CASH = "cash", "Cash"
    BANK_TRANSFER = "bank_transfer", "Bank Transfer"
    UPI = "upi", "UPI"
    CHEQUE = "cheque", "Cheque"
    CARD = "card", "Card"
    ONLINE_TRANSFER = "online_transfer", "Online Transfer"


class FeeReceiptStatus(models.TextChoices):
    VALID = "valid", "Valid"
    CANCELLED = "cancelled", "Cancelled"


class OfflineFeePaymentStatus(models.TextChoices):
    """A fee payment taken offline (docs/offline-web.md, O4)."""

    RECEIPTED = "receipted", "Made into a receipt when it arrived"
    TO_SETTLE = "to_settle", "Waiting for the office to settle"
    CREDITED = "credited", "Settled: kept on the student's account"
    REFUNDED = "refunded", "Settled: handed back to the family"


class FeeCreditKind(models.TextChoices):
    """One movement of a student's fee credit (docs/fees.md, F6). The first
    three add to it; the last three take from it."""

    RELEASED = "released", "Released from an installment that stopped applying"
    OVERPAID = "overpaid", "Paid more than was owed"
    RETURNED = "returned", "Taken back off an installment"
    APPLIED = "applied", "Paid an installment"
    REFUNDED = "refunded", "Refunded to the family"
    REVERSED = "reversed", "Receipt cancelled"


class FeeDueKind(models.TextChoices):
    """What a due is for (docs/fees.md, F4): one installment of a published
    fee, or the late fine on one such installment."""

    INSTALLMENT = "installment", "Installment"
    LATE_FINE = "late_fine", "Late fine"


class FeeConcessionKind(models.TextChoices):
    """A discount: a fixed amount or a percentage off each installment."""

    FIXED = "fixed", "Fixed amount"
    PERCENT = "percent", "Percentage"


class FeeDueCancelReason(models.TextChoices):
    """Why a due stopped applying. Only a due falling due after today is ever
    cancelled - the rest stay owed - and whatever had been paid on it goes
    to the student's credit (F6)."""

    CLASS_CHANGED = "class_changed", "Moved to another class"
    ROUTE_CHANGED = "route_changed", "Moved off the bus route"
    LEFT = "left", "Left the school"
    FEE_CHANGED = "fee_changed", "The fee changed"


class PayslipStatus(models.TextChoices):
    UNPAID = "unpaid", "Unpaid"
    PAID = "paid", "Paid"


class PaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PAID = "paid", "Paid"
    PARTIAL = "partial", "Partially Paid"
    CANCELLED = "cancelled", "Cancelled"


class HolidayType(models.TextChoices):
    NATIONAL = "national"
    RELIGIOUS = "religious"
    SCHOOL_EVENT = "school_event"
    VACATION = "vacation"


class LeaveStatus(models.TextChoices):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    # Taken back by the person who applied, while it was still pending
    # (docs/mobile-apps-review.md, 1.9). Kept, not deleted: the reviewer
    # may already have seen it, and the history should say what happened.
    WITHDRAWN = "withdrawn"


class LeaveType(models.TextChoices):
    CASUAL = "casual"
    MEDICAL = "medical"
    EARNED = "earned"
    HALF_DAY = "half_day"

    @classmethod
    def label_for(cls, leave_type: str) -> str:
        """How the type reads inside a message to the applicant.

        Lower case and hyphenated rather than the stored value, because it is
        dropped mid-sentence: "Your half-day leave from ... has been
        approved." Not TextChoices' own `.label`, which title-cases.
        """
        return "half-day" if leave_type == cls.HALF_DAY else leave_type


class DayOfWeek(models.TextChoices):
    """A day a timetable can have a period on.

    All seven, because the week a school keeps is the school's own
    (school/week.py, docs/holidays.md). Which of these any particular school
    may use is decided by its `working_days`, not by this list - a timetable
    entry on a day the school does not run is refused, and a grid column
    nobody can mark is still furniture."""

    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


class AnnouncementAudience(models.TextChoices):
    ALL_SCHOOL = "all_school", "All School"
    TEACHERS = "teachers", "Teachers"
    PARENTS = "parents", "Parents"
    CLASS_SECTION = "class_section", "A class section"
    DEPARTMENT = "department", "A department"

    @classmethod
    def needs_target(cls, audience: str) -> bool:
        return audience in (cls.CLASS_SECTION, cls.DEPARTMENT)

    @classmethod
    def reaches_guardians(cls, audience: str) -> bool:
        return audience in (cls.ALL_SCHOOL, cls.PARENTS, cls.CLASS_SECTION)

    @classmethod
    def reaches_staff(cls, audience: str) -> bool:
        return audience in (cls.ALL_SCHOOL, cls.TEACHERS, cls.DEPARTMENT)


class AnnouncementChannels(models.TextChoices):
    """The three choices the prototype offered, kept as they are stored. An
    announcement can now go out on any mix of the four channels, written as a
    comma-separated list ("in_app,sms,whatsapp"); the three names below still
    read as the lists they always meant, so old rows and old clients work."""

    SMS_AND_IN_APP = "sms_in_app", "SMS + In-app"
    SMS_ONLY = "sms", "SMS Only"
    IN_APP_ONLY = "in_app", "In-app Only"

    @classmethod
    def legacy(cls) -> dict[str, list[str]]:
        return {
            cls.SMS_AND_IN_APP: [MessageChannel.IN_APP, MessageChannel.SMS],
            cls.SMS_ONLY: [MessageChannel.SMS],
            cls.IN_APP_ONLY: [MessageChannel.IN_APP],
        }

    @classmethod
    def parse(cls, channels) -> list[str] | None:
        """The channel list a stored or submitted value means, in the order
        MessageChannel declares them, or None when it means nothing."""
        if not isinstance(channels, str):
            return None

        if channels in cls.legacy():
            return list(cls.legacy()[channels])

        wanted = {part.strip() for part in channels.split(",") if part.strip()}

        if not wanted or not wanted <= set(MessageChannel.values):
            return None

        return [channel for channel in MessageChannel.values if channel in wanted]

    @classmethod
    def is_valid(cls, channels) -> bool:
        return cls.parse(channels) is not None

    @classmethod
    def normalise(cls, channels: str) -> str:
        """Stored as the caller wrote it when it is one of the three names, so
        the Laravel contract is unchanged; otherwise as an ordered list."""
        return channels if channels in cls.legacy() else ",".join(cls.parse(channels))

    @classmethod
    def label_for(cls, channels: str) -> str:
        if channels in cls.legacy():
            return cls(channels).label

        return " + ".join(MessageChannel(channel).label for channel in cls.parse(channels) or [])

    @classmethod
    def includes(cls, channels: str, channel: str) -> bool:
        return channel in (cls.parse(channels) or [])

    @classmethod
    def includes_sms(cls, channels: str) -> bool:
        return cls.includes(channels, MessageChannel.SMS)

    @classmethod
    def includes_in_app(cls, channels: str) -> bool:
        return cls.includes(channels, MessageChannel.IN_APP)

    @classmethod
    def message_channels(cls, channels: str) -> list[str]:
        return cls.parse(channels) or []

    @classmethod
    def reaches_guardians(cls, channels: str) -> bool:
        """Guardians have no login, so an announcement reaches them only when
        some external channel is on."""
        return any(cls.includes(channels, channel) for channel in MessageChannel.external())


class TransportStatus(models.TextChoices):
    ACTIVE = "active"
    INACTIVE = "inactive"


class TripDirection(models.TextChoices):
    PICKUP = "pickup"
    DROP = "drop"


class TripStatus(models.TextChoices):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TripEventType(models.TextChoices):
    STARTED = "started"
    STOP_REACHED = "stop_reached"
    BOARDED = "boarded"
    DROPPED = "dropped"
    ABSENT = "absent"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    # The attendant pressed Call Parent for a rider. Kept on the timeline:
    # who was called about which child, and when, is part of the trip.
    GUARDIAN_CALLED = "guardian_called"
    # The crew asked the school for help from the road (docs/driver-app.md,
    # D5.2). It changes nothing about the trip - the bus keeps running, the
    # children stay marked - and exists to be seen quickly.
    SOS = "sos"
    # The crew told the waiting parents the bus is running late
    # (docs/mobile-apps-review.md, M7). The note says by how much.
    DELAY_REPORTED = "delay_reported"


class AbsenceNoteStatus(models.TextChoices):
    """A parent's absence note (Family app, F5): sent, then seen by staff."""

    SENT = "sent", "Sent"
    ACKNOWLEDGED = "acknowledged", "Seen by the class teacher"


class TripRiderStatus(models.TextChoices):
    PENDING = "pending"
    BOARDED = "boarded"
    DROPPED = "dropped"
    ABSENT = "absent"

    @classmethod
    def can_become(cls, current: str, following: str) -> bool:
        """Pending boards or is absent; boarded is dropped; dropped and absent
        are final."""
        return following in {
            cls.PENDING: (cls.BOARDED, cls.ABSENT),
            cls.BOARDED: (cls.DROPPED,),
        }.get(current, ())


class EarlyAccessStatus(models.TextChoices):
    NEW = "new", "New"
    CONTACTED = "contacted", "Contacted"
    CONVERTED = "converted", "Converted"
    DECLINED = "declined", "Declined"

    @classmethod
    def settable(cls) -> tuple:
        """Converted is not among them: it means a school exists, and the
        system sets it when one does."""
        return (cls.NEW, cls.CONTACTED, cls.DECLINED)

    @classmethod
    def open(cls) -> tuple:
        return (cls.NEW, cls.CONTACTED)


class DemoRequestStatus(models.TextChoices):
    """Where a demo request stands (decided 2026-10-29)."""

    NEW = "new", "New"
    SCHEDULED = "scheduled", "Scheduled"
    DONE = "done", "Done"
    DECLINED = "declined", "Declined"

    @classmethod
    def open(cls) -> tuple:
        return (cls.NEW, cls.SCHEDULED)


class PreferredTime(models.TextChoices):
    """A part of the visitor's day, in their own timezone."""

    MORNING = "morning", "Morning"
    AFTERNOON = "afternoon", "Afternoon"
    EVENING = "evening", "Evening"


class NoticeKind(models.TextChoices):
    """What somebody in the Communication Center is writing (docs/communication.md)."""

    MESSAGE = "message", "Message"
    EMERGENCY = "emergency", "Emergency alert"
    FEE_REMINDER = "fee_reminder", "Fee reminder"

    @classmethod
    def event(cls, kind: str) -> str:
        return {
            cls.MESSAGE: MessageEvent.GENERAL_MESSAGE,
            cls.EMERGENCY: MessageEvent.EMERGENCY_ALERT,
            cls.FEE_REMINDER: MessageEvent.FEE_REMINDER,
        }[kind]


class NoticeAudience(models.TextChoices):
    """Who a notice is for. The first two name one person and are sent at
    once; the rest are groups and are fanned out by the queue."""

    STUDENT = "student", "One student"
    STAFF_MEMBER = "staff_member", "One staff member"
    CLASS_SECTION = "class_section", "A class section"
    DEPARTMENT = "department", "A department"
    PARENTS = "parents", "All parents"
    STUDENTS = "students", "All students"
    TEACHERS = "teachers", "All teachers"
    STAFF = "staff", "All staff"
    EVERYONE = "everyone", "Everyone"

    @classmethod
    def needs_target(cls, audience: str) -> bool:
        return audience in (cls.STUDENT, cls.STAFF_MEMBER, cls.CLASS_SECTION, cls.DEPARTMENT)

    @classmethod
    def is_individual(cls, audience: str) -> bool:
        return audience in (cls.STUDENT, cls.STAFF_MEMBER)

    @classmethod
    def reaches_students(cls, audience: str) -> bool:
        """Audiences made of students - reached through their guardians, or
        directly, or both (NoticeRecipients)."""
        return audience in (cls.STUDENT, cls.CLASS_SECTION, cls.PARENTS, cls.STUDENTS, cls.EVERYONE)

    @classmethod
    def reaches_staff(cls, audience: str) -> bool:
        return audience in (cls.STAFF_MEMBER, cls.DEPARTMENT, cls.TEACHERS, cls.STAFF, cls.EVERYONE)


class NoticeRecipients(models.TextChoices):
    """For an audience made of students: who actually receives it."""

    GUARDIANS = "guardians", "Parents / guardians"
    STUDENTS = "students", "Students themselves"
    BOTH = "both", "Both"

    @classmethod
    def for_audience(cls, audience: str, chosen: str | None) -> str:
        """"All parents" and "all students" say it in their name; the other
        student audiences take the form's choice, guardians by default."""
        if audience == NoticeAudience.PARENTS:
            return cls.GUARDIANS

        if audience == NoticeAudience.STUDENTS:
            return cls.STUDENTS

        return chosen or cls.GUARDIANS

    @classmethod
    def includes_guardians(cls, recipients: str) -> bool:
        return recipients in (cls.GUARDIANS, cls.BOTH)

    @classmethod
    def includes_students(cls, recipients: str) -> bool:
        return recipients in (cls.STUDENTS, cls.BOTH)
