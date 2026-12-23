"""The business rules, away from the HTTP.

app/Services, ported. Controllers stay thin - request, validation, service,
response (CLAUDE.md rule 8) - so anything here is a rule about the product
rather than about the web, and can be tested without one.
"""

from __future__ import annotations

import datetime as dt
import decimal
import secrets
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Case, Count, F, IntegerField, Min, Q, Sum, Value, When
from django.utils import timezone

from . import (
    attendants,
    audit,
    crypto,
    dates,
    photos,
    hashing,
    jobs,
    mailer,
    modules,
    money,
    notice_attachments,
    notices,
    notifications,
    payment_items,
    permissions,
    platform_messaging,
    provisioning,
    queue,
    roll_numbers,
    route_paths,
    school_breaks,
    sms,
    student_photos,
    subdomains,
    tenancy,
    syllabus_scope,
    tokens,
    whatsapp,
    working_hours,
)
from .fees.dues import FeeDueService
from .gateways import Template
from .clock import DATE_TIME, TIME, SchoolClock
from .fields import as_utc
from . import punches, week
from .week import WorkingWeek
from .enums import (
    FAMILY_ROLES,
    GradeScaleKind,
    AssessmentStatus,
    AssessmentType,
    EnrollmentStatus,
    NoticeAudience,
    NoticeKind,
    NoticeRecipients,
    DemoRequestStatus,
    EarlyAccessStatus,
    TripDirection,
    TripEventType,
    TripRiderStatus,
    TripStatus,
    TransportStatus,
    AnnouncementAudience,
    AnnouncementChannels,
    AttendanceStatus,
    LeaveStatus,
    LeaveType,
    MessageChannel,
    MessageEvent,
    MessageStatus,
    PaymentStatus,
    SchoolStatus,
    StaffAttendanceStatus,
    StudentStatus,
    UserRole,
    UserStatus,
)
from .family_accounts import GuardianService
from .errors import (
    AssessmentNotPublished,
    StudentHasFinished,
    AssessmentPublished,
    MarksIncomplete,
    MaxMarksLocked,
    ApiError,
    DeviceNotRegistered,
    SetupCodeRejected,
    GatewayTestFailed,
    KeptBySchoolOffice,
    NotAnAttendant,
    PasscodeLocked,
    UsePasscodeSignIn,
    WrongPasscode,
    NoStaffRecord,
    SettingRefused,
    StaffOnLeave,
    WorkedOnLeaveDay,
    AccountInactive,
    AccountLocked,
    AttendanceAlreadySubmitted,
    AttendanceOnHoliday,
    HasDependentRecords,
    HolidayOverlap,
    LeaveAlreadyReviewed,
    LeaveOnNonWorkingDays,
    LeaveOverlap,
    NonWorkingDay,
    TeacherScheduleConflict,
    UnreachableAudience,
    RouteCapacityFull,
    TripRule,
    TeachingReportAlreadyReviewed,
    TeachingReportNotReturned,
    TeachingReportReturned,
    TeachingReportAlreadySubmitted,
    TeachingReportOnHoliday,
    Unauthenticated,
)
from .models import (
    AuditLog,
    FeeReceipt,
    FeeStructure,
    BusStop,
    AttendantCredential,
    AttendantDevice,
    BiometricDevice,
    BiometricPunch,
    MailSetting,
    TransportTripLocation,
    ModuleSetting,
    RolePermission,
    WhatsappTemplate,
    AcademicTerm,
    AcademicYear,
    Assessment,
    AssessmentMark,
    StudentEnrollment,
    GradeBand,
    GradeScale,
    Announcement,
    Attendance,
    ClassSection,
    CompanyProfile,
    MessageTemplate,
    Message,
    CommunicationSetting,
    DailyTeachingReport,
    Department,
    Holiday,
    Payment,
    PaymentItem,
    Period,
    SchoolBreak,
    StaffAttendance,
    StaffLeave,
    SyllabusTopic,
    SyllabusTopicProgress,
    TimetableEntry,
    DemoRequest,
    EarlyAccessRequest,
    PersonalAccessToken,
    School,
    SchoolClass,
    StaffProfile,
    Student,
    Subject,
    Driver,
    StudentTermRemark,
    StudentTransportAssignment,
    TransportRoute,
    TransportStop,
    TransportTrip,
    Vehicle,
    TransportTripEvent,
    TransportTripRider,
    PasswordResetToken,
    User,
)
from .requests import php_int
from .resources import timestamp
from .policies import crew_routes
from .scope import SchoolScope


class AuthService:
    MODULE = "auth"

    @classmethod
    def login(cls, email: str, password: str, device: str | None = None, tenant: School | None = None) -> tuple[User, str]:
        """Checks credentials and issues a token.

        The same 401 for an address nobody has and for the wrong password: the
        two are indistinguishable to the caller on purpose, so the login form
        cannot be used to find out which addresses have accounts.

        A deactivated account is different, and deliberately so - those
        credentials *were* right, and the person needs to be told why they
        cannot get in rather than left retyping a correct password.
        """
        user = User.objects.select_related("school").filter(email=email).first()

        # A password is verified even when there is no such account, against a
        # hash of nothing in particular, so that "no such address" does not
        # answer measurably faster than "wrong password". Laravel does not do
        # this - its provider returns before hashing - but it costs one bcrypt
        # round on a failed login and closes an oracle that the identical 401
        # message above was already trying to close.
        stored = user.password if user is not None else hashing.NO_SUCH_ACCOUNT
        correct = hashing.check(password, stored)

        # A locked account refuses even the right password until the lock
        # runs out - otherwise the lock would only slow a guesser down. But
        # only the right password is told it is locked: a wrong one gets the
        # same answer as an address nobody has, or "locked" would confirm to
        # a guesser that the account exists (decided 2026-10-26).
        if user is not None and cls.locked_for(user):
            if correct:
                raise AccountLocked(cls.locked_for(user))

            cls._record(user, "user.sign_in_failed", {"while_locked": True})
            raise Unauthenticated("These credentials do not match our records.")

        if not correct or user is None:
            cls._failed(user, email)
            raise Unauthenticated("These credentials do not match our records.")

        if not user.is_active():
            # An agent has no school to ask: it is School365AI that switched
            # them off (docs/agents.md).
            if UserRole.is_agent(user.role):
                raise AccountInactive("This agent account is switched off. Contact School365AI.")
            raise AccountInactive()

        tenancy.assert_school_on(user)

        if UserRole.is_crew(user.role):
            raise UsePasscodeSignIn()

        # At a school's own address, only its accounts (docs/multi-tenant.md,
        # T2) - checked only now the password is known to be right.
        tenancy.assert_belongs(user, tenant)

        User.objects.filter(pk=user.pk).update(failed_login_attempts=0, locked_until=None)
        token = tokens.issue(user, device)
        cls._record(user, "user.signed_in", {"device": tokens.describe_device(device)})

        return user, token

    @staticmethod
    def locked_for(user: User) -> int:
        """Whole minutes the account stays locked, rounded up; 0 when it is not."""
        if user.locked_until is None:
            return 0

        remaining = (as_utc(user.locked_until) - timezone.now()).total_seconds()

        return 0 if remaining <= 0 else -(-int(remaining) // 60)

    @classmethod
    def _failed(cls, user: User | None, email: str) -> None:
        """Counts a wrong password, and locks the account at the limit.

        Counted with an UPDATE ... + 1 so two guesses at once cannot both read
        nine and both write ten. An address with no account has nothing to
        count, but the attempt is still recorded - a run of them is exactly
        what a security review looks for.
        """
        from django.conf import settings

        if user is None:
            audit.record(actor=None, action="user.sign_in_failed", module=cls.MODULE, entity_type="user",
                         entity_id=None, school_id=None, new={"email": email})
            return

        User.objects.filter(pk=user.pk).update(failed_login_attempts=F("failed_login_attempts") + 1)
        attempts = User.objects.values_list("failed_login_attempts", flat=True).get(pk=user.pk)
        cls._record(user, "user.sign_in_failed", {"attempts": attempts})

        if attempts >= settings.LOCKOUT_ATTEMPTS:
            until = timezone.now() + dt.timedelta(minutes=settings.LOCKOUT_MINUTES)
            User.objects.filter(pk=user.pk).update(failed_login_attempts=0, locked_until=until)
            cls._record(user, "user.locked", {"locked_until": until, "attempts": attempts})

    @classmethod
    def unlock(cls, user: User) -> None:
        """An administrator lets a locked-out user try again straight away."""
        User.objects.filter(pk=user.pk).update(failed_login_attempts=0, locked_until=None)
        AttendantCredential.objects.filter(user_id=user.pk).update(failed_attempts=0, locked_at=None)
        audit.record(action="user.unlocked", module=cls.MODULE, entity_type="user", entity_id=user.id,
                     school_id=user.school_id)

    @classmethod
    def _record(cls, user: User, action: str, new: dict | None = None) -> None:
        # Sign-in happens before anybody is authenticated, so the actor is
        # named rather than taken from the request.
        audit.record(actor=user, action=action, module=cls.MODULE, entity_type="user", entity_id=user.id,
                     school_id=user.school_id, new=new)

    @staticmethod
    def change_password(user: User, new_password: str, current_token: PersonalAccessToken) -> None:
        """Sets a new password and revokes every other session.

        If an imported account's temporary password reached the wrong person,
        this is the moment that stops mattering. The token in the caller's own
        hand keeps working, so nobody is signed out of the browser they are
        changing it from.
        """
        User.objects.filter(pk=user.pk).update(
            password=hashing.make(new_password),
            must_change_password=False,
            updated_at=timezone.now(),
        )

        ended = tokens.revoke_all(user, keep=current_token)
        AuthService._record(user, "user.password_changed", {"other_sessions_ended": ended})

    @staticmethod
    def logout(user: User, current_token: PersonalAccessToken) -> None:
        if current_token is not None:
            PersonalAccessToken.objects.filter(pk=current_token.pk).delete()
            AuthService._record(user, "user.signed_out")

    @staticmethod
    def end_session(user: User, session_id: int) -> bool:
        """Signs one of the user's own devices out. False when it is not theirs."""
        deleted, _ = PersonalAccessToken.objects.filter(
            pk=session_id, tokenable_type=tokens.TOKENABLE_TYPE, tokenable_id=user.pk
        ).delete()

        if deleted:
            AuthService._record(user, "user.session_ended", {"session_id": session_id})

        return bool(deleted)

    @staticmethod
    def end_other_sessions(user: User, current_token: PersonalAccessToken) -> int:
        ended = tokens.revoke_all(user, keep=current_token)
        AuthService._record(user, "user.other_sessions_ended", {"sessions_ended": ended})

        return ended


class EarlyAccessService:
    """The marketing page's signups, and the Super Admin's queue of them."""

    FIELDS = (
        "school_name", "contact_name", "contact_role", "email", "phone", "city", "country",
        "expected_students", "current_software", "message",
    )

    @classmethod
    def record(cls, data: dict) -> None:
        """A signup - or the same address asking again.

        Asking again while the request is new or being followed up does not
        queue a second one: the request keeps its place and its status. It
        fills in only what was left blank, and never overwrites an answer -
        nobody proves they own the address on a public form, so letting the
        latest submission win would let anybody rewrite somebody else's
        request. What the repeat said is kept in the audit trail instead, for
        whoever follows the request up (decided 2026-10-26).
        """
        now = timezone.now()
        existing = (
            EarlyAccessRequest.objects.filter(email=data["email"], status__in=EarlyAccessStatus.open())
            .order_by("-id")
            .first()
        )

        if existing is None:
            request = EarlyAccessRequest.objects.create(
                **{field: data.get(field) for field in cls.FIELDS},
                status=EarlyAccessStatus.NEW, created_at=now, updated_at=now,
            )
            # Nobody is signed in to apply: the applicant is the actor, and
            # they have no account yet.
            audit.created("schools", request)

            return

        audit.record(
            actor=None, action="early_access.asked_again", module="schools", entity_type="early_access_request",
            entity_id=existing.pk, school_id=None,
            new={field: data.get(field) for field in cls.FIELDS if data.get(field) not in (None, "")},
        )

        blanks = [
            field for field in cls.FIELDS
            if data.get(field) not in (None, "") and getattr(existing, field) in (None, "")
        ]

        if blanks:
            for field in blanks:
                setattr(existing, field, data[field])

            existing.updated_at = now
            existing.save(update_fields=[*blanks, "updated_at"])

    @staticmethod
    def visible_to(filters: dict):
        requests = EarlyAccessRequest.objects.select_related("converted_school", "reviewed_by")

        if filters.get("status"):
            requests = requests.filter(status=filters["status"])

        if filters.get("q"):
            like = f"%{filters['q']}%"
            requests = requests.filter(Q(school_name__ilike=like) | Q(contact_name__ilike=like) | Q(email__ilike=like))

        # Newest first: the panel is a queue, and what nobody has looked at
        # yet is what matters.
        return requests.order_by("-id")

    @staticmethod
    def review(request, data: dict, actor: User):
        before = audit.fields_of(request)

        now = timezone.now()

        for field, value in data.items():
            setattr(request, field, value)

        request.reviewed_by_id = actor.id
        request.reviewed_at = now
        request.updated_at = now
        request.save(update_fields=[*data.keys(), "reviewed_by", "reviewed_at", "updated_at"])
        audit.updated("schools", request, before, action="early_access_request.reviewed")

        return EarlyAccessRequest.objects.select_related("converted_school", "reviewed_by").get(pk=request.pk)

    @staticmethod
    def mark_converted(request, school: School, actor: User):
        """Marks a request as having become a school.

        Set by the system when the school is actually created, never by hand:
        a list that says "Converted" with no school behind it is worse than
        one that says nothing.
        """
        EarlyAccessRequest.objects.filter(pk=request.pk).update(
            status="converted",
            converted_school_id=school.id,
            reviewed_by_id=actor.id,
            reviewed_at=timezone.now(),
            updated_at=timezone.now(),
        )
        audit.record(action="early_access_request.converted", module="schools", entity_type="early_access_request",
                     entity_id=request.pk, school_id=None, new={"converted_school_id": school.id})

        return EarlyAccessRequest.objects.get(pk=request.pk)


class DemoRequestService:
    """The marketing page's demo requests, and the Super Admin's list of them
    (decided 2026-10-29). The same rules as early access for a repeat: one
    open request per address, filled in but never overwritten."""

    FIELDS = (
        "contact_name", "school_name", "email", "phone", "city", "country", "expected_students",
        "preferred_date", "preferred_time", "timezone", "message",
    )

    @classmethod
    def record(cls, data: dict) -> None:
        """A request - or the same address asking again.

        A new one is written down and the Super Admin emailed, through the
        queue so the visitor is not kept waiting on a mail server. A repeat
        while the first is still open keeps its place: what it said goes to
        the audit trail and fills only what was blank, since nobody proves
        they own the address on a public form.
        """
        now = timezone.now()
        existing = (
            DemoRequest.objects.filter(email=data["email"], status__in=DemoRequestStatus.open())
            .order_by("-id")
            .first()
        )

        if existing is None:
            request = DemoRequest.objects.create(
                **{field: data.get(field) for field in cls.FIELDS},
                status=DemoRequestStatus.NEW, created_at=now, updated_at=now,
            )
            audit.created("schools", request)
            queue.push(jobs.DEMO_REQUEST_EMAIL, {"demo_request_id": request.id})

            return

        audit.record(
            actor=None, action="demo_request.asked_again", module="schools", entity_type="demo_request",
            entity_id=existing.pk, school_id=None,
            new={
                field: str(data[field]) for field in cls.FIELDS if data.get(field) not in (None, "")
            },
        )

        blanks = [
            field for field in cls.FIELDS
            if data.get(field) not in (None, "") and getattr(existing, field) in (None, "")
        ]

        if blanks:
            for field in blanks:
                setattr(existing, field, data[field])

            existing.updated_at = now
            existing.save(update_fields=[*blanks, "updated_at"])

    @staticmethod
    def visible_to(filters: dict):
        requests = DemoRequest.objects.select_related("reviewed_by")

        if filters.get("status"):
            requests = requests.filter(status=filters["status"])

        if filters.get("q"):
            like = f"%{filters['q']}%"
            requests = requests.filter(Q(school_name__ilike=like) | Q(contact_name__ilike=like) | Q(email__ilike=like))

        # Newest first, like the early access list.
        return requests.order_by("-id")

    @staticmethod
    def review(request, data: dict, actor: User):
        before = audit.fields_of(request)
        now = timezone.now()

        for field, value in data.items():
            setattr(request, field, value)

        request.reviewed_by_id = actor.id
        request.reviewed_at = now
        request.updated_at = now
        request.save(update_fields=[*data.keys(), "reviewed_by", "reviewed_at", "updated_at"])
        audit.updated("schools", request, before, action="demo_request.reviewed")

        return DemoRequest.objects.select_related("reviewed_by").get(pk=request.pk)


# The three staff reminders' switches (staff_reminders.py) - named here, not
# imported, because staff_reminders builds on this module.
STAFF_REMINDER_SWITCHES = (
    ("attendance", "remind_register"),
    ("staff_attendance", "remind_check_in"),
    ("teaching_reports", "remind_reports_owed"),
)

# The automations' switches (docs/automation.md, decision D1): on for a school
# created after they shipped, off for schools already live until an admin
# switches them on in Settings -> Modules.
AUTOMATION_SWITCHES = (
    ("teaching_reports", "suggest_topic"),
)


class SchoolService:
    @staticmethod
    def scoped(actor: User, filters: dict | None = None):
        """*Which* schools this actor may see, with nothing added for any
        particular screen.

        Scoped on the table's own `id`, not a `school_id` column - a school
        *is* the tenant. A Group Admin sees their group; a Super Admin sees
        every school there is.

        Split out from [visible_to] so the map reaches the same schools by
        the same rule without the list's branch counts and parent join: one
        definition of who sees what, two shapes of answer. **The filters
        live here rather than on the list**, so a filtered list and the map
        beside it never disagree about which schools exist. Ordered by name
        with id as a tiebreaker - see StudentService.visible_to for why the
        second column is not optional.
        """
        schools = SchoolScope.for_actor(actor).apply_to(School.objects.all(), column="id")
        filters = filters or {}

        if filters.get("status"):
            schools = schools.filter(status=filters["status"])

        if filters.get("category"):
            schools = schools.filter(category=filters["category"])

        if filters.get("q"):
            # The four things somebody actually knows about a school they
            # are looking for. Case-insensitive, and the term's own % and _
            # are left alone - see the ILike lookup in school/fields.py.
            like = f"%{filters['q']}%"
            schools = schools.filter(
                Q(name__ilike=like)
                | Q(registration_number__ilike=like)
                | Q(email__ilike=like)
                | Q(city__ilike=like)
            )

        return schools.order_by("name", "id")

    @staticmethod
    def visible_to(actor: User, filters: dict | None = None):
        """Those schools as the list screen needs them.

        **Active first, then newest.** A platform of a hundred and fifty
        schools is a list somebody searches, not one they scroll, and the
        two things worth having at the top are the ones still running and
        the one onboarded this morning. Inactive schools sort below rather
        than disappearing: a list that silently omits them is how somebody
        concludes a school was deleted.

        The branch count is in the query rather than per row, so a list of
        branches does not fire a query each (CLAUDE.md rule 22).
        """
        return (
            SchoolService.scoped(actor, filters)
            .select_related("parent_school")
            .annotate(
                branch_count=Count("school"),
                # A column rather than a raw ordering, so the rule is one
                # readable thing and MySQL and PostgreSQL agree about it.
                is_active=Case(
                    When(status=SchoolStatus.ACTIVE, then=Value(1)),
                    default=Value(0),
                    output_field=IntegerField(),
                ),
            )
            .order_by("-is_active", "-created_at", "-id")
        )

    @staticmethod
    def create(data: dict, admin: dict | None = None, actor: User | None = None) -> School:
        """The school and, when `admin` is given, its first School Admin -
        both or neither, so a failure creating the admin never leaves a school
        that nobody can sign in to."""
        now = timezone.now()
        data = {**data}

        # Every tenant has an address; a branch is reached through its group's.
        if data.get("parent_school_id") is None and not data.get("subdomain"):
            data["subdomain"] = subdomains.suggest(data.get("name", ""))

        with transaction.atomic():
            school = School.objects.create(
                status=SchoolStatus.ACTIVE, created_at=now, updated_at=now, **data
            )

            audit.created("schools", school)
            first_admin = None

            # Staff reminders and automations start on for a new school;
            # schools that were already live keep them off until an admin says
            # otherwise (staff_reminders.py, decided 2026-11-18; automations,
            # docs/automation.md D1). One row per module: a module may hold
            # several switches, and a school has one settings row per module.
            switched_on: dict[str, dict[str, bool]] = {}
            for module, key in (*STAFF_REMINDER_SWITCHES, *AUTOMATION_SWITCHES):
                switched_on.setdefault(module, {})[key] = True

            for module, settings in switched_on.items():
                ModuleSetting.objects.create(
                    school_id=school.id, module=module, settings=settings, created_at=now, updated_at=now
                )

            if admin is not None:
                first_admin = UserService.create(
                    actor, {**admin, "role": UserRole.SCHOOL_ADMIN, "school_id": school.id}
                )

            # The school's own address hears it is set up, unless it is the
            # admin's and their welcome already said so (docs/onboarding.md).
            queue.push(WELCOME_SCHOOL, {"school_id": school.id, "admin_user_id": getattr(first_admin, "id", None)})

            # Its set-up, step by step, for the Super Admin to follow
            # (docs/multi-tenant.md, T3). A branch is set up with its group.
            provisioning.start(school)

        return school

    @staticmethod
    def update(school: School, data: dict) -> School:
        before = audit.fields_of(school)

        for field, value in data.items():
            setattr(school, field, value)

        # A branch that has left its group is a tenant again, and needs an
        # address of its own.
        left_its_group = school.parent_school_id is None and not school.subdomain
        if left_its_group:
            school.subdomain = subdomains.suggest(school.name, school_id=school.id)

        school.updated_at = timezone.now()
        school.save()
        audit.updated("schools", school, before)

        # Now a tenant of its own, so it is set up as one.
        if left_its_group:
            provisioning.start(school)

        return school

    @classmethod
    def activate(cls, school: School) -> School:
        return cls.set_status(school, SchoolStatus.ACTIVE)

    @classmethod
    def deactivate(cls, school: School) -> School:
        return cls.set_status(school, SchoolStatus.INACTIVE)

    @staticmethod
    def set_status(school: School, status: str) -> School:
        before = audit.fields_of(school)

        with transaction.atomic():
            school.status = status
            school.updated_at = timezone.now()
            school.save(update_fields=["status", "updated_at"])

            # A switched-off school's people cannot sign in, so whoever is
            # signed in now is signed out (docs/multi-tenant.md, T4).
            if status != SchoolStatus.ACTIVE:
                tokens.revoke_schools([school.id])

            action = "school.activated" if status == SchoolStatus.ACTIVE else "school.deactivated"
            audit.updated("schools", school, before, action=action)

        return school

    @staticmethod
    def branch_count(school: School) -> int:
        return School.objects.filter(parent_school_id=school.id).count()


class AttendanceService:
    """The daily register.

    Two rules carry the risk here, and both are about a day rather than a
    student.

    **A register can only be taken for a day the school actually ran.** A
    holiday names itself in the refusal; a weekend is refused too, because
    every working-day figure in the product excludes both and a Saturday
    register that no percentage counts is worse than none.

    **Submitting is not the same action as correcting.** A first submission
    for a class and day is refused if one already exists, so a duplicate tap
    cannot silently overwrite a different set of marks.
    """

    @staticmethod
    def register(section: ClassSection, date) -> dict:
        """The class's active roster for one day, each student paired with
        their existing mark - or null where the day has not been submitted.
        """
        students = Student.objects.filter(
            class_section_id=section.id, status=StudentStatus.ACTIVE
        ).order_by("first_name", "id")

        existing = {
            row.student_id: row
            for row in Attendance.objects.filter(
                class_section_id=section.id, attendance_date=date
            )
        }

        holiday = HolidayService.holiday_on(section.school_class.school_id, date)

        # A parent's absence note for the day, beside the child (Family app,
        # F5). Never a mark: the teacher still marks the register.
        from .absence_notes import covering

        notes = covering(section.id, date)

        return {
            "class_section_id": section.id,
            "attendance_date": str(date),
            "submitted": bool(existing),
            "holiday": None if holiday is None else holiday_summary(holiday),
            "students": [
                {
                    "student_id": student.id,
                    "name": student.name,
                    "roll_number": student.roll_number,
                    # Beside the name, to help a new or substitute teacher
                    # (docs/student-photos.md, D4); null shows the initials.
                    "photo_url": student_photos.photo_url(student),
                    "status": existing[student.id].status if student.id in existing else None,
                    "remarks": existing[student.id].remarks if student.id in existing else None,
                    "absence_note": (
                        {"id": notes[student.id].id, "reason": notes[student.id].reason,
                         "status": notes[student.id].status, "has_photo": bool(notes[student.id].photo_path)}
                        if student.id in notes else None
                    ),
                }
                for student in students
            ],
        }

    @classmethod
    def submit(cls, section: ClassSection, data: dict, actor: User) -> dict:
        existing = list(
            Attendance.objects.filter(class_section_id=section.id, attendance_date=data["attendance_date"])
        )

        if existing:
            # The School365ai app saves a register on the phone and sends it
            # when it has signal, and may send it again if the answer to the
            # first send was lost (docs/teacher-app.md, T2). That resend is
            # the same teacher's same marks, and lands as done - nothing is
            # written twice and no parent is texted twice. Anything else - a
            # different set of marks, or a register somebody else took - is
            # the refusal it always was.
            if cls.is_resend(existing, data, actor):
                return {**cls.register(section, data["attendance_date"]), "resent": True}

            raise AttendanceAlreadySubmitted("Attendance has already been submitted.")

        return cls.save(section, data, actor)

    @staticmethod
    def is_resend(existing: list, data: dict, actor: User) -> bool:
        """Whether a second submission is the first one again: every mark
        already there was put there by this person, and says exactly what
        this submission says, student for student."""
        marked = {row.student_id: row.status for row in existing}
        sent = {record["student_id"]: record["status"] for record in data["records"]}

        return all(row.marked_by_id == actor.id for row in existing) and marked == sent

    @classmethod
    def update(cls, section: ClassSection, data: dict, actor: User) -> dict:
        """Corrects an already-submitted day, or fills in a student the first
        submission missed. An explicit, separate action from submit()."""
        return cls.save(section, data, actor)

    @classmethod
    def save(cls, section: ClassSection, data: dict, actor: User) -> dict:
        # Never trusted from the client - taken from the section's own class,
        # the same way a payment's currency is taken from its school.
        school_id = section.school_class.school_id
        academic_year_id = section.school_class.academic_year_id
        date = data["attendance_date"]

        cls.assert_school_is_open(school_id, date)
        assert_not_too_late(school_id, "attendance", date)

        with transaction.atomic():
            changed = {}
            previous = {}

            for record in data["records"]:
                attendance, created = Attendance.objects.get_or_create(
                    class_section_id=section.id,
                    student_id=record["student_id"],
                    attendance_date=date,
                    defaults={
                        "school_id": school_id,
                        "academic_year_id": academic_year_id,
                        "status": record["status"],
                        "remarks": record.get("remarks"),
                        "marked_by_id": actor.id,
                        "created_at": timezone.now(),
                        "updated_at": timezone.now(),
                    },
                )

                if created:
                    changed[attendance.student_id] = attendance.status
                else:
                    was = attendance.status

                    attendance.status = record["status"]
                    attendance.remarks = record.get("remarks")
                    attendance.marked_by_id = actor.id
                    attendance.updated_at = timezone.now()
                    attendance.save()

                    # Only a new mark or a changed one alerts the guardian, so
                    # correcting a remark does not text a parent twice.
                    if was != attendance.status:
                        changed[attendance.student_id] = attendance.status
                        previous[attendance.student_id] = was

            # One entry for the register, not one per child: "8 A, 14 Sep,
            # these three changed" is what someone reviewing it needs.
            if changed:
                audit.record(
                    action="attendance.corrected" if previous else "attendance.marked", module="attendance",
                    entity_type="class_section", entity_id=section.id, school_id=school_id,
                    old={"attendance_date": date, "marks": previous} if previous else None,
                    new={"attendance_date": date, "marks": changed},
                )

            cls.alert_guardians(section, date, changed, actor)

            return cls.register(section, date)

    @staticmethod
    def assert_school_is_open(school_id: int, date) -> None:
        holiday = HolidayService.holiday_on(school_id, date)

        if holiday is not None:
            raise AttendanceOnHoliday(
                f"Attendance cannot be marked on {holiday.name} - it is a holiday."
            )

        if not HolidayService.is_working_day(school_id, date):
            raise NonWorkingDay(
                "The school does not run on that day, so attendance cannot be marked."
            )

    @staticmethod
    def alert_guardians(section: ClassSection, date, changed: dict, actor: User) -> None:
        """Tells guardians what was marked.

        Which statuses actually go out is the school's choice, and the sending
        is queued - marking a register is never held up by a gateway.
        """
        if not changed:
            return

        events = {
            AttendanceStatus.ABSENT: MessageEvent.ATTENDANCE_ABSENT,
            AttendanceStatus.PRESENT: MessageEvent.ATTENDANCE_PRESENT,
        }

        for student in Student.objects.select_related("school").filter(id__in=changed):
            event = events.get(changed[student.id])

            # A student marked "leave" is not news to the person who asked for
            # it, so there is no event for it.
            if event is None:
                continue

            notifications.notify_guardian(
                event,
                student,
                {
                    "class_name": f"{section.school_class.name} {section.name}".strip(),
                    "date": dates.us(as_date(date)),
                },
                actor=actor,
            )

    @staticmethod
    def visible_to(actor: User, filters: dict):
        marks = Attendance.objects.select_related(
            "student", "class_section__school_class", "marked_by"
        )

        marks = SchoolScope.for_actor(actor).apply_to(marks, filters.get("school_id"))

        # A teacher only ever sees attendance for sections they are the class
        # teacher of - never another class, regardless of filters.
        if actor.role == UserRole.TEACHER:
            marks = marks.filter(class_section__class_teacher_id=actor.id)

        for field in ("class_section_id", "student_id", "status"):
            if filters.get(field):
                marks = marks.filter(**{field: filters[field]})

        if filters.get("date_from"):
            marks = marks.filter(attendance_date__gte=filters["date_from"])

        if filters.get("date_to"):
            marks = marks.filter(attendance_date__lte=filters["date_to"])

        return marks.order_by("-attendance_date", "student_id", "id")


def holiday_summary(holiday) -> dict:
    """Just enough of a holiday for the register screen to name it.

    Three fields, matching Laravel's holidayPayload() exactly. The first
    version of this returned the dates too, which no client reads and which
    the cross-backend diff would not have caught - neither date it compared
    happened to be a holiday. Extra fields are harmless to the contract suite
    by design, which is precisely why adding them quietly is easy.
    """
    return {"id": holiday.id, "name": holiday.name, "type": holiday.type}


class StaffAttendanceService:
    """The staff register.

    The same day-rules as the student one - no holiday, no weekend, and
    submitting is not correcting - plus one of its own: **an HOD's roster is
    always narrowed to the departments they head**, whatever `department_id`
    was asked for. Never trusted from the client, the same principle as a
    teacher only seeing their own sections.
    """

    @staticmethod
    def roster(school_id: int, department_id, actor: User):
        staff = (
            StaffProfile.objects.select_related("user", "department")
            .filter(school_id=school_id, user__status=UserStatus.ACTIVE)
            .order_by("employee_id", "id")
        )

        if actor.role == UserRole.HOD:
            return staff.filter(department__hod_user_id=actor.id)

        if department_id:
            staff = staff.filter(department_id=department_id)

        return staff

    @classmethod
    def register(cls, school_id: int, department_id, date, actor: User) -> dict:
        staff = list(cls.roster(school_id, department_id, actor))

        existing = {
            row.staff_profile_id: row
            for row in StaffAttendance.objects.filter(
                school_id=school_id,
                attendance_date=date,
                staff_profile_id__in=[profile.id for profile in staff],
            )
        }

        holiday = HolidayService.holiday_on(school_id, date)

        # What the devices saw, for the people nobody has marked yet. A saved
        # row already carries these times - punches fill it when they arrive
        # (school/punches.py) - so this only speaks where the register is
        # still blank, and the screen says the times came from a device so
        # that whoever sets the status knows they did not type them.
        # Nothing to ask when the school has no readers: the module is off
        # and there are no punches to find (school/modules.py).
        from_device = (
            punches.register_times(
                school_id, date, [profile.id for profile in staff if profile.id not in existing]
            )
            if modules.is_enabled(school_id, "biometric")
            else {}
        )

        # Lateness is the first period of the day, the same rule the staff
        # report counts by (StaffReportService) - one rule, so the screen and
        # the report can never disagree. Deliberately not a status: four
        # places count `status == PRESENT`, one of them the day credit
        # payroll reads, and somebody who arrived at 09:05 was present.
        late_after = Period.objects.filter(school_id=school_id).aggregate(first=Min("start_time"))["first"]

        return {
            "school_id": school_id,
            "attendance_date": str(date),
            "submitted": bool(existing),
            "holiday": None if holiday is None else holiday_summary(holiday),
            "staff": [
                {
                    "staff_profile_id": profile.id,
                    "employee_id": profile.employee_id,
                    "name": profile.user.name,
                    "department_name": (
                        profile.department.name if profile.department_id else None
                    ),
                    "status": mark(existing, profile, "status"),
                    "check_in": working_hours.clock(
                        mark(existing, profile, "check_in") or _device_time(from_device, profile, "check_in")
                    ),
                    "check_out": working_hours.clock(
                        mark(existing, profile, "check_out") or _device_time(from_device, profile, "check_out")
                    ),
                    "working_hours": working_hours.format_span(
                        working_hours.clock(
                            mark(existing, profile, "check_in") or _device_time(from_device, profile, "check_in")
                        ),
                        working_hours.clock(
                            mark(existing, profile, "check_out") or _device_time(from_device, profile, "check_out")
                        ),
                    ),
                    "times_from_device": profile.id in from_device,
                    # Marked by a punch rather than by a person: the row
                    # exists and nobody's name is on it (school/punches.py).
                    "marked_by_device": profile.id in existing and existing[profile.id].marked_by_id is None,
                    # Checked in from the phone by the person themselves, and
                    # not since corrected by the office (school/check_in.py).
                    "checked_in_from_app": profile.id in existing
                    and existing[profile.id].check_in is not None
                    and existing[profile.id].marked_by_id == profile.user_id,
                    "late": _is_late(
                        mark(existing, profile, "check_in") or _device_time(from_device, profile, "check_in"),
                        late_after,
                    ),
                    "remarks": mark(existing, profile, "remarks"),
                }
                for profile in staff
            ],
        }

    @classmethod
    def submit(cls, school_id: int, data: dict, actor: User) -> dict:
        already = StaffAttendance.objects.filter(
            school_id=school_id,
            attendance_date=data["attendance_date"],
            staff_profile_id__in=[r["staff_profile_id"] for r in data["records"]],
        ).exists()

        if already:
            raise AttendanceAlreadySubmitted("Attendance has already been submitted.")

        return cls.save(school_id, data, actor)

    @classmethod
    def update(cls, school_id: int, data: dict, actor: User) -> dict:
        return cls.save(school_id, data, actor)

    @staticmethod
    def assert_nobody_on_leave(date, records) -> None:
        """Marking somebody present on a day of their leave - approved or
        applied for - is asked about first (decided 2026-11-02)."""
        at_work = [
            record["staff_profile_id"]
            for record in records
            if record["status"] in (StaffAttendanceStatus.PRESENT, StaffAttendanceStatus.HALF_DAY)
        ]
        if not at_work:
            return

        leaves = list(
            StaffLeave.objects.select_related("staff_profile__user")
            .filter(
                staff_profile_id__in=at_work,
                status__in=[LeaveStatus.APPROVED, LeaveStatus.PENDING],
                start_date__lte=date,
                end_date__gte=date,
            )
            .exclude(leave_type=LeaveType.HALF_DAY)
        )
        if not leaves:
            return

        people = [
            {
                "staff_profile_id": leave.staff_profile_id,
                "name": leave.staff_profile.user.name,
                "leave_status": leave.status,
            }
            for leave in leaves
        ]
        names = ", ".join(person["name"] for person in people)
        raise StaffOnLeave(
            f"{names} {'is' if len(people) == 1 else 'are'} on leave that day. Mark present anyway?",
            {"staff": people},
        )

    @classmethod
    def save(cls, school_id: int, data: dict, actor: User) -> dict:
        AttendanceService.assert_school_is_open(school_id, data["attendance_date"])
        assert_not_too_late(school_id, "staff_attendance", data["attendance_date"])

        if not data.get("confirm_leave"):
            cls.assert_nobody_on_leave(data["attendance_date"], data["records"])

        with transaction.atomic():
            before = dict(
                StaffAttendance.objects.filter(
                    staff_profile_id__in=[record["staff_profile_id"] for record in data["records"]],
                    attendance_date=data["attendance_date"],
                ).values_list("staff_profile_id", "status")
            )

            for record in data["records"]:
                now = timezone.now()

                StaffAttendance.objects.update_or_create(
                    staff_profile_id=record["staff_profile_id"],
                    attendance_date=data["attendance_date"],
                    defaults={
                        "school_id": school_id,
                        "status": record["status"],
                        "check_in": record.get("check_in"),
                        "check_out": record.get("check_out"),
                        "remarks": record.get("remarks"),
                        "marked_by_id": actor.id,
                        "updated_at": now,
                    },
                    create_defaults={
                        "school_id": school_id,
                        "status": record["status"],
                        "check_in": record.get("check_in"),
                        "check_out": record.get("check_out"),
                        "remarks": record.get("remarks"),
                        "marked_by_id": actor.id,
                        "created_at": now,
                        "updated_at": now,
                    },
                )

            changed = {
                record["staff_profile_id"]: record["status"]
                for record in data["records"]
                if before.get(record["staff_profile_id"]) != record["status"]
            }
            if changed:
                corrected = {key: before[key] for key in changed if key in before}
                audit.record(
                    action="staff_attendance.corrected" if corrected else "staff_attendance.marked",
                    module="staff_attendance", entity_type="school", entity_id=school_id, school_id=school_id,
                    old={"attendance_date": data["attendance_date"], "marks": corrected} if corrected else None,
                    new={"attendance_date": data["attendance_date"], "marks": changed},
                )

            # No guardian to tell. Staff attendance is a record the school
            # keeps, not news anybody is waiting for - which is why this
            # module has no notification step and the student one does.
            return cls.register(school_id, data.get("department_id"), data["attendance_date"], actor)

    @staticmethod
    def visible_to(actor: User, filters: dict):
        marks = StaffAttendance.objects.select_related(
            "staff_profile__user", "staff_profile__department", "marked_by"
        )

        marks = SchoolScope.for_actor(actor).apply_to(marks, filters.get("school_id"))

        # An HOD only ever sees attendance for staff in the departments they
        # head - never another department, regardless of filters.
        if actor.role == UserRole.HOD:
            marks = marks.filter(staff_profile__department__hod_user_id=actor.id)

        if filters.get("staff_profile_id"):
            marks = marks.filter(staff_profile_id=filters["staff_profile_id"])

        if filters.get("department_id"):
            marks = marks.filter(staff_profile__department_id=filters["department_id"])

        if filters.get("status"):
            marks = marks.filter(status=filters["status"])

        if filters.get("date_from"):
            marks = marks.filter(attendance_date__gte=filters["date_from"])

        if filters.get("date_to"):
            marks = marks.filter(attendance_date__lte=filters["date_to"])

        return marks.order_by("-attendance_date", "staff_profile_id", "id")


def mark(existing: dict, profile, field: str):
    """One field of a staff member's mark, or None when the day is unmarked."""
    row = existing.get(profile.id)

    return None if row is None else getattr(row, field)


def _device_time(from_device: dict, profile, field: str):
    """What the fingerprint reader has for this person, if anything."""
    return (from_device.get(profile.id) or {}).get(field)


def _is_late(check_in, late_after) -> bool:
    """After the first period of the school's day.

    False when the school has no timetable to be late against, which is the
    same answer the staff report gives rather than a guess at a start time.
    """
    return bool(check_in and late_after and check_in > late_after)


class StaffLeaveService:
    """Applying for leave, and deciding it.

    Two things here are not bookkeeping.

    **Approving writes attendance.** Every working day in an approved range is
    marked `leave` on the staff register, so an approved request and the
    register can never quietly disagree about whether somebody was expected
    in. Weekends and holidays inside the range are left alone - they are not
    attendance days, and marking them would contradict the holiday calendar.

    **A School Admin's own request approves itself.** Nobody else has standing
    to review the head of a school: a Sub Admin cannot manage an admin
    account, and a peer School Admin reviewing the actual head is backwards.
    So it is approved on application with a remark saying why, rather than
    sitting pending for ever. A Sub Admin is still subordinate to the School
    Admin who created them and goes through the normal flow.
    """

    WITH = ("staff_profile__user", "staff_profile__department", "applied_by", "reviewed_by")

    @classmethod
    def apply(cls, profile: StaffProfile, data: dict, actor: User):
        cls.assert_covers_a_working_day(
            profile.school_id, data["start_date"], data["end_date"]
        )
        cls.assert_enough_notice(profile.school_id, data["start_date"])
        cls.assert_no_overlap(profile.id, data["start_date"], data["end_date"])

        is_school_head = actor.role == UserRole.SCHOOL_ADMIN and not actor.is_sub_admin

        with transaction.atomic():
            now = timezone.now()

            leave = StaffLeave.objects.create(
                school_id=profile.school_id,
                staff_profile_id=profile.id,
                leave_type=data["leave_type"],
                start_date=data["start_date"],
                end_date=data["end_date"],
                reason=data["reason"],
                status=LeaveStatus.APPROVED if is_school_head else LeaveStatus.PENDING,
                applied_by_id=actor.id,
                reviewed_by_id=actor.id if is_school_head else None,
                review_remarks=(
                    "Auto-approved - School Admin is the head of the school."
                    if is_school_head
                    else None
                ),
                created_at=now,
                updated_at=now,
            )
            audit.created("leave", leave, action="staff_leave.applied")

            if is_school_head:
                cls.sync_attendance(leave, actor)

            return cls.fresh(leave)

    @staticmethod
    def assert_not_worked(leave) -> None:
        """Approving full-day leave for a day the person was at work - checked
        in, punched in or marked present - is asked about first (decided
        2026-11-02). That day becomes leave if the approver goes ahead."""
        if leave.leave_type == LeaveType.HALF_DAY:
            return

        worked = {}
        for row in StaffAttendance.objects.filter(
            staff_profile_id=leave.staff_profile_id,
            attendance_date__gte=leave.start_date,
            attendance_date__lte=leave.end_date,
        ).filter(
            Q(check_in__isnull=False)
            | Q(status__in=[StaffAttendanceStatus.PRESENT, StaffAttendanceStatus.HALF_DAY])
        ):
            worked[row.attendance_date] = (
                f"checked in at {working_hours.clock(row.check_in)}" if row.check_in else "marked present"
            )

        for punch in BiometricPunch.objects.filter(
            staff_profile_id=leave.staff_profile_id,
            local_date__gte=leave.start_date,
            local_date__lte=leave.end_date,
        ).order_by("punched_at"):
            worked.setdefault(punch.local_date, "punched in on the fingerprint reader")

        if not worked:
            return

        name = leave.staff_profile.user.name if leave.staff_profile_id else "This person"
        days = "; ".join(f"{dates.us(day)} ({how})" for day, how in sorted(worked.items()))
        raise WorkedOnLeaveDay(
            f"{name} was at work on {days}. Approve the leave anyway? Those days will be marked leave.",
            {"days": [day.isoformat() for day in sorted(worked)]},
        )

    @classmethod
    def approve(cls, leave, actor: User, remarks):
        cls.assert_pending(leave)

        with transaction.atomic():
            cls.record_decision(leave, LeaveStatus.APPROVED, actor, remarks)

            cls.sync_attendance(leave, actor)
            cls.notify_applicant(leave, MessageEvent.LEAVE_APPROVED, actor)

            return cls.fresh(leave)

    @classmethod
    def reject(cls, leave, actor: User, remarks):
        cls.assert_pending(leave)

        cls.record_decision(leave, LeaveStatus.REJECTED, actor, remarks)

        cls.notify_applicant(leave, MessageEvent.LEAVE_REJECTED, actor)

        return cls.fresh(leave)

    @staticmethod
    def withdraw(leave, actor: User):
        """The applicant takes back a request nobody has decided yet.

        Only while pending: an approved request has already written leave
        onto the register and may have been planned around, so undoing it
        is the office's call, not a button. Nothing else changes - a
        pending request writes no attendance - and the days are free for a
        new request at once, since only pending and approved ones overlap.
        """
        if leave.status == LeaveStatus.WITHDRAWN:
            raise LeaveAlreadyReviewed("This leave request has already been withdrawn.")

        if leave.status != LeaveStatus.PENDING:
            raise LeaveAlreadyReviewed(
                f"This leave request has already been {leave.status}, so it can no longer be withdrawn. "
                "Ask your school office to change it."
            )

        before = audit.fields_of(leave)
        leave.status = LeaveStatus.WITHDRAWN
        leave.updated_at = timezone.now()
        leave.save(update_fields=["status", "updated_at"])
        audit.updated("leave", leave, before, action="staff_leave.withdrawn")

        return StaffLeaveService.fresh(leave)

    @classmethod
    def taken_this_year(cls, profile: StaffProfile) -> dict:
        """The person's own leave over the school's current academic year -
        or the calendar year, where the school has not set one - in working
        days, counted the way the leave-usage report counts them: weekends
        and holidays inside a request take nothing, a half day is half
        (docs/mobile-apps-review.md, 1.9). There is no allowance to set it
        against yet, so this is what was taken, not what is left."""
        school_id = profile.school_id
        year = AcademicYear.objects.filter(school_id=school_id, is_current=True).first()

        if year is not None:
            start, end, label = year.start_date, year.end_date, year.name
        else:
            today = SchoolClock.for_school(school_id).now().date()
            start, end, label = dt.date(today.year, 1, 1), dt.date(today.year, 12, 31), str(today.year)

        working = HolidayService.working_dates(school_id, start, end)
        leaves = StaffLeave.objects.filter(
            staff_profile_id=profile.id,
            status__in=(LeaveStatus.APPROVED, LeaveStatus.PENDING),
            start_date__lte=end,
            end_date__gte=start,
        )

        taken = {leave_type: 0.0 for leave_type in LeaveType.values}
        pending = 0

        for leave in leaves:
            if leave.status == LeaveStatus.PENDING:
                pending += 1
            else:
                taken[leave.leave_type] = taken.get(leave.leave_type, 0.0) + HodReportService.leave_days_within(
                    leave, working
                )

        return {
            "label": label,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "types": [{"leave_type": leave_type, "days": php_number(days)} for leave_type, days in taken.items()],
            "total_days": php_number(sum(taken.values())),
            "pending_requests": pending,
        }

    @staticmethod
    def record_decision(leave, status: str, actor: User, remarks) -> None:
        before = audit.fields_of(leave)

        leave.status = status
        leave.reviewed_by_id = actor.id
        leave.review_remarks = remarks
        leave.updated_at = timezone.now()
        leave.save(update_fields=["status", "reviewed_by", "review_remarks", "updated_at"])
        audit.updated("leave", leave, before, action=f"staff_leave.{status}")

    @classmethod
    def fresh(cls, leave):
        """The row again, with every relation the resource reads.

        Re-fetched rather than reusing the instance in hand: the one being
        returned has to carry the names, and an instance built by `create()`
        has none of them cached.
        """
        return StaffLeave.objects.select_related(*cls.WITH).get(pk=leave.pk)

    @staticmethod
    def assert_enough_notice(school_id: int, start_date) -> None:
        """The school's minimum notice (module settings, docs/settings.md):
        leave must start this many days after today, on the school's clock.
        Zero, the default, allows leave from today."""
        notice = modules.setting(school_id, "leave", "min_notice_days")

        if notice and as_date(start_date) < SchoolClock.for_school(school_id).now().date() + dt.timedelta(days=notice):
            raise SettingRefused(
                f"Leave must be applied for at least {notice} day{'s' if notice != 1 else ''} in advance."
            )

    @staticmethod
    def notify_applicant(leave, event: str, actor: User) -> None:
        """Tells the staff member what was decided, in their inbox and by SMS.

        The reviewer's own action is never held up by the send - the message
        is written and queued, and the cron worker does the talking.
        """
        applicant = leave.staff_profile.user if leave.staff_profile_id else None

        if applicant is None:
            return

        notifications.notify_staff(
            event,
            applicant,
            {
                "leave_type": LeaveType.label_for(leave.leave_type),
                "start_date": dates.us(leave.start_date),
                "end_date": dates.us(leave.end_date),
                "days": str((leave.end_date - leave.start_date).days + 1),
                "remarks": leave.review_remarks,
            },
            actor=actor,
        )

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        leaves = StaffLeave.objects.select_related(*cls.WITH)

        leaves = cls.scoped(leaves, actor, filters.get("school_id"))

        if filters.get("mine"):
            leaves = leaves.filter(staff_profile__user_id=actor.id)

        if filters.get("to_review"):
            leaves = leaves.filter(status=LeaveStatus.PENDING).exclude(staff_profile__user_id=actor.id)

        if filters.get("staff_profile_id"):
            leaves = leaves.filter(staff_profile_id=filters["staff_profile_id"])

        if filters.get("department_id"):
            leaves = leaves.filter(staff_profile__department_id=filters["department_id"])

        if filters.get("status"):
            leaves = leaves.filter(status=filters["status"])

        # Newest first, and id to break the tie: two requests applied for in
        # the same second would otherwise be in no fixed order, which shows
        # one row twice and skips another as the reviewer pages through.
        # Any request that touches the range, so a week's view shows leave
        # that started last week and runs into this one.
        if filters.get("date_from"):
            leaves = leaves.filter(end_date__gte=filters["date_from"])

        if filters.get("date_to"):
            leaves = leaves.filter(start_date__lte=filters["date_to"])

        return leaves.order_by("-created_at", "-id")

    @classmethod
    def summary(cls, actor: User, filters: dict) -> dict:
        """The stat cards above the leave list.

        Counted over the same visibility the list uses, not over the page in
        front of the reviewer - "3 pending" means three they can act on.
        """
        base = cls.scoped(StaffLeave.objects.all(), actor, filters.get("school_id"))

        # start_date and end_date are calendar dates at the school, so "today"
        # and "this month" are read on the school's calendar too.
        clock = SchoolClock.for_scope(actor, filters.get("school_id"))
        today = clock.date()
        month_start = clock.now().date().replace(day=1)

        return {
            "pending": base.filter(status=LeaveStatus.PENDING).count(),
            "approved_this_month": base.filter(
                status=LeaveStatus.APPROVED, start_date__gte=month_start
            ).count(),
            "rejected": base.filter(status=LeaveStatus.REJECTED).count(),
            "on_leave_today": base.filter(
                status=LeaveStatus.APPROVED, start_date__lte=today, end_date__gte=today
            ).count(),
        }

    @staticmethod
    def scoped(leaves, actor: User, school_id_filter):
        leaves = SchoolScope.for_actor(actor).apply_to(leaves, school_id_filter)

        # An HOD only ever sees leave for staff in the departments they head -
        # the same rule the staff register applies.
        if actor.role == UserRole.HOD:
            return leaves.filter(staff_profile__department__hod_user_id=actor.id)

        # Admins see their whole scope, already applied above.
        if actor.role == UserRole.SUPER_ADMIN or UserRole.administers_school(actor.role):
            return leaves

        # Everybody else - Teacher, Staff, Transport Manager, Accountant, and
        # any role added later - only ever sees their own history. Listed the
        # other way round, a new role would have seen the whole school's leave
        # until somebody remembered to add it.
        profile = actor.staff_profile

        return leaves.filter(staff_profile_id=profile.id if profile else 0)

    @staticmethod
    def assert_no_overlap(staff_profile_id: int, start, end) -> None:
        overlaps = StaffLeave.objects.filter(
            staff_profile_id=staff_profile_id,
            status__in=(LeaveStatus.PENDING, LeaveStatus.APPROVED),
            start_date__lte=end,
            end_date__gte=start,
        ).exists()

        if overlaps:
            raise LeaveOverlap(
                "This staff member already has a leave request overlapping these dates."
            )

    @staticmethod
    def assert_pending(leave) -> None:
        if leave.status != LeaveStatus.PENDING:
            raise LeaveAlreadyReviewed("This leave request has already been reviewed.")

    @staticmethod
    def assert_covers_a_working_day(school_id: int, start, end) -> None:
        if not HolidayService.working_dates(school_id, start, end):
            raise LeaveOnNonWorkingDays(
                "The selected dates fall entirely on days the school does not run - "
                "there is no working day to take leave from."
            )

    @staticmethod
    def sync_attendance(leave, actor: User) -> None:
        """Marks the approved range on the staff register.

        Only working days get a mark: a weekend or a holiday inside the range
        is not an attendance day, and marking it would contradict the holiday
        calendar, which refuses attendance on exactly those days.
        """
        now = timezone.now()

        for date in HolidayService.working_dates(
            leave.school_id, leave.start_date, leave.end_date
        ):
            StaffAttendance.objects.update_or_create(
                staff_profile_id=leave.staff_profile_id,
                attendance_date=date,
                defaults={
                    "school_id": leave.school_id,
                    "status": StaffAttendanceStatus.LEAVE,
                    "marked_by_id": actor.id,
                    "updated_at": now,
                },
                create_defaults={
                    "school_id": leave.school_id,
                    "status": StaffAttendanceStatus.LEAVE,
                    "marked_by_id": actor.id,
                    "created_at": now,
                    "updated_at": now,
                },
            )



class TimetableService:
    """The week's grid, edited one cell at a time.

    One cell rather than a whole week submitted at once, because that is how
    the screen works: a person drops a subject into Tuesday's third period and
    expects that to be the change. A week-shaped write would also have to
    decide what an omitted cell means, and "the teacher forgot to scroll" is
    not a decision worth making.
    """

    WITH = ("class_section__school_class", "period", "subject", "teacher")

    @staticmethod
    def of_year(entries, academic_year_id):
        """Narrows a timetable query to one academic year.

        A section belongs to exactly one year, so this is how a timetable
        question means "now" rather than "ever". Without it a school in its
        second year counts every period twice - last year's Monday and this
        year's - and the teacher's screen shows both (docs/promotion.md).
        """
        if academic_year_id is None:
            return entries

        return entries.filter(class_section__school_class__academic_year_id=academic_year_id)

    @staticmethod
    def current_year_id(school_id):
        if school_id is None:
            return None

        return (
            AcademicYear.objects.filter(school_id=school_id, is_current=True)
            .values_list("id", flat=True)
            .first()
        )

    @classmethod
    def this_year(cls, entries, school_id):
        """The school's current year, for the screens that mean today."""
        return cls.of_year(entries, cls.current_year_id(school_id))

    @classmethod
    def for_class_section(cls, class_section_id: int):
        """One class's whole week, in no particular order - the client lays it
        out against the school's periods itself, because it already has them
        for the header row."""
        return TimetableEntry.objects.select_related(*cls.WITH).filter(
            class_section_id=class_section_id
        )

    @classmethod
    def taught_pairs(cls, teacher: User) -> list[dict]:
        """Each class and subject the teacher is timetabled for this year,
        once, ordered by class then subject."""
        pairs = {}
        for entry in cls.for_teacher(teacher).select_related("class_section__school_class", "subject"):
            key = (entry.class_section_id, entry.subject_id)
            if key not in pairs:
                section = entry.class_section
                pairs[key] = {
                    "class_section_id": section.id,
                    "class_section": f"{section.school_class.name} {section.name}".strip(),
                    "subject_id": entry.subject_id,
                    "subject_name": entry.subject.name,
                }

        return sorted(pairs.values(), key=lambda row: (row["class_section"], row["subject_name"]))

    @classmethod
    def for_teacher(cls, teacher: User):
        """One teacher's periods across every class they teach, this year.

        Last year's grid is not a second timetable to read: it belongs to
        sections nobody is in any more.
        """
        return cls.this_year(
            TimetableEntry.objects.select_related(*cls.WITH).filter(teacher_id=teacher.id),
            teacher.school_id,
        )

    @classmethod
    def upsert(cls, data: dict):
        cls.assert_the_teacher_is_free(data)

        now = timezone.now()
        existing = TimetableEntry.objects.filter(
            class_section_id=data["class_section_id"], period_id=data["period_id"], day_of_week=data["day_of_week"]
        ).first()
        before = audit.fields_of(existing) if existing is not None else None

        entry, _ = TimetableEntry.objects.update_or_create(
            class_section_id=data["class_section_id"],
            period_id=data["period_id"],
            day_of_week=data["day_of_week"],
            defaults={
                "school_id": data["school_id"],
                "subject_id": data["subject_id"],
                "teacher_id": data["teacher_id"],
                "updated_at": now,
            },
            create_defaults={
                "school_id": data["school_id"],
                "subject_id": data["subject_id"],
                "teacher_id": data["teacher_id"],
                "created_at": now,
                "updated_at": now,
            },
        )

        if before is None:
            audit.created("timetable", entry)
        else:
            audit.updated("timetable", entry, before)

        return TimetableEntry.objects.select_related(*cls.WITH).get(pk=entry.pk)

    @staticmethod
    def delete(entry) -> None:
        audit.deleted("timetable", entry)
        entry.delete()

    @staticmethod
    def assert_the_teacher_is_free(data: dict) -> None:
        """Nobody teaches two class sections at once.

        The one clash the table's own unique key cannot catch: that key guards
        a single class section's grid, and this is a collision between two of
        them.
        """
        section = ClassSection.objects.select_related("school_class").filter(
            pk=data["class_section_id"]
        ).first()
        year_id = None if section is None else section.school_class.academic_year_id

        # Within the same year only. A teacher who took Monday period 1 last
        # year is not busy this year, and a check that thought so would make
        # a school's second timetable impossible to build (docs/promotion.md).
        clashes = (
            TimetableService.of_year(
                TimetableEntry.objects.filter(
                    teacher_id=data["teacher_id"],
                    day_of_week=data["day_of_week"],
                    period_id=data["period_id"],
                ),
                year_id,
            )
            .exclude(class_section_id=data["class_section_id"])
            .exists()
        )

        if clashes:
            raise TeacherScheduleConflict(
                "This teacher is already scheduled for another class section "
                "at this day and period."
            )



class DailyTeachingReportService:
    """What each period actually covered, filed by the teacher who taught it.

    Scheduled comes from the timetable and submitted from this table, both
    counted over the same visibility, so "3 pending" on the KPI row means
    three periods this viewer could chase. There is no separate "conducted"
    figure: the system has no signal for it other than a report being filed.
    """

    WITH = (
        "timetable_entry__class_section__school_class",
        "timetable_entry__period",
        "timetable_entry__subject",
        "teacher",
        "reviewed_by",
        "returned_by",
        # The topic rides along, or every row in the list costs a query.
        "syllabus_topic",
    )

    @classmethod
    def create(cls, entry, data: dict, actor: User):
        holiday = HolidayService.holiday_on(entry.school_id, data["report_date"])

        if holiday is not None:
            raise TeachingReportOnHoliday(
                f"No periods are taught on {holiday.name} - it is a holiday."
            )

        # The timetable runs Monday to Friday, so a weekend period is not a
        # period that existed to be taught.
        if not HolidayService.is_working_day(entry.school_id, data["report_date"]):
            raise NonWorkingDay("No periods are taught on a day the school does not run.")

        already = DailyTeachingReport.objects.filter(
            timetable_entry_id=entry.id, report_date=data["report_date"]
        ).exists()

        if already:
            raise TeachingReportAlreadySubmitted(
                "A report has already been submitted for this period and date."
            )

        # The teacher's own attendance that day (decided 2026-11-02).
        if modules.setting(entry.school_id, "teaching_reports", "needs_attendance"):
            from .presence import assert_present_for_report

            assert_present_for_report(actor, entry.school_id, as_date(data["report_date"]))

        # The school's filing window (module settings): 0 means no limit.
        window = modules.setting(entry.school_id, "teaching_reports", "filing_window_days")

        if window and as_date(data["report_date"]) < SchoolClock.for_school(entry.school_id).now().date() - dt.timedelta(days=window):
            raise SettingRefused(
                f"A report can only be filed up to {window} day{'s' if window != 1 else ''} after the period."
            )

        now = timezone.now()

        with transaction.atomic():
            report = DailyTeachingReport.objects.create(
                school_id=entry.school_id,
                timetable_entry_id=entry.id,
                teacher_id=actor.id,
                report_date=data["report_date"],
                topic_taught=data["topic_taught"],
                syllabus_topic_id=data.get("syllabus_topic_id"),
                homework=data.get("homework"),
                remarks=data.get("remarks"),
                created_at=now,
                updated_at=now,
            )
            audit.created("teaching", report)
            cls.cover_the_topic(report, entry, actor, now)

        return cls.fresh(report)

    @staticmethod
    def cover_the_topic(report, entry, actor: User, now) -> None:
        """Filing a report that names a topic marks it covered for the class
        it was taught to (docs/insights.md, slice 3).

        One entry instead of two: the teacher used to write the topic here
        and then tick the same topic on the Syllabus screen.

        **It only ever adds.** A topic already covered is left exactly as it
        was - the same lesson taught again, or revised, does not rewrite who
        covered it first or when. And nothing here un-covers anything: a
        report edited to name a different topic does not withdraw the first,
        because another teacher or another section may be relying on it, and
        a record quietly reversed by somebody else's edit is worse than one
        corrected on purpose. The Syllabus screen is where it comes off.
        """
        if report.syllabus_topic_id is None:
            return

        _, created = SyllabusTopicProgress.objects.get_or_create(
            syllabus_topic_id=report.syllabus_topic_id,
            class_section_id=entry.class_section_id,
            defaults={
                "school_id": entry.school_id,
                "completed_by_id": actor.id,
                "completed_at": now,
                "created_at": now,
                "updated_at": now,
            },
        )

        if created:
            # The same action the Syllabus screen records, so one audit
            # trail answers "when was this ticked, and by what".
            audit.record(
                action="syllabus_topic.ticked",
                module="syllabus",
                entity_type="syllabus_topic",
                entity_id=report.syllabus_topic_id,
                school_id=entry.school_id,
                new={"class_section_id": entry.class_section_id, "from": "daily_teaching_report"},
            )

    @classmethod
    def review(cls, report, actor: User, note: str | None = None):
        """Final. A report sent back and not yet resent may still be
        reviewed - the HOD may decide it was fine after all - which takes
        it off the teacher's list."""
        before = audit.fields_of(report)

        if report.reviewed_by_id is not None:
            raise TeachingReportAlreadyReviewed("This report has already been reviewed.")

        now = timezone.now()
        report.reviewed_by_id = actor.id
        report.reviewed_at = now
        report.returned_at = None
        if note:
            report.review_note = note
        report.updated_at = now
        report.save(update_fields=["reviewed_by", "reviewed_at", "returned_at", "review_note", "updated_at"])
        audit.updated("teaching", report, before, action="daily_teaching_report.reviewed")

        reviewed = cls.fresh(report)
        cls.tell_the_teacher(reviewed, actor, MessageEvent.REPORT_REVIEWED)

        return reviewed

    @classmethod
    def send_back(cls, report, actor: User, note: str):
        """Back to its teacher with a note saying what to change
        (docs/teacher-app.md, T7). It leaves the HOD's queue until they
        send it again."""
        before = audit.fields_of(report)

        if report.reviewed_by_id is not None:
            raise TeachingReportAlreadyReviewed("This report has already been reviewed.")

        if report.returned_at is not None:
            raise TeachingReportReturned("This report is already back with its teacher.")

        now = timezone.now()
        report.returned_at = now
        report.returned_by_id = actor.id
        report.review_note = note
        report.updated_at = now
        report.save(update_fields=["returned_at", "returned_by", "review_note", "updated_at"])
        audit.updated("teaching", report, before, action="daily_teaching_report.returned")

        returned = cls.fresh(report)
        cls.tell_the_teacher(returned, actor, MessageEvent.REPORT_RETURNED, note)

        return returned

    @classmethod
    def resubmit(cls, report, data: dict):
        """The teacher's changes to a report sent back to them, which puts
        it in the HOD's queue again. The note stays, so what was asked can
        still be read."""
        before = audit.fields_of(report)

        if report.reviewed_by_id is not None or report.returned_at is None:
            raise TeachingReportNotReturned("Only a report sent back for changes can be changed.")

        report.topic_taught = data["topic_taught"]
        report.homework = data.get("homework") or None
        report.remarks = data.get("remarks") or None
        report.returned_at = None
        report.updated_at = timezone.now()
        report.save(update_fields=["topic_taught", "homework", "remarks", "returned_at", "updated_at"])
        audit.updated("teaching", report, before, action="daily_teaching_report.resubmitted")

        return cls.fresh(report)

    @staticmethod
    def tell_the_teacher(report, actor: User, event: str, note: str | None = None) -> None:
        """The teacher hears that their report was read, or sent back - in
        the inbox, and on their phone where push is set up (T6, T7)."""
        entry = report.timetable_entry
        section = entry.class_section if entry else None

        notifications.notify_staff(
            event,
            report.teacher,
            {
                "note": note or "",
                "reviewer_name": actor.name,
                "subject_name": entry.subject.name if entry else "",
                "class_name": f"{section.school_class.name} {section.name}".strip() if section else "",
                "period": str(entry.period.period_number) if entry else "",
                "date": dates.us(report.report_date),
            },
            actor=actor,
        )

    @classmethod
    def fresh(cls, report):
        return DailyTeachingReport.objects.select_related(*cls.WITH).get(pk=report.pk)

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        reports = cls.scoped(
            DailyTeachingReport.objects.select_related(*cls.WITH),
            actor,
            filters.get("school_id"),
        )

        if filters.get("mine"):
            # Your own, whatever else you may see. An HOD's view is narrowed
            # to the departments they head, which leaves out their own
            # reports when their own profile sits in another department.
            reports = SchoolScope.for_actor(actor).apply_to(
                DailyTeachingReport.objects.select_related(*cls.WITH), filters.get("school_id")
            ).filter(teacher_id=actor.id)
        elif filters.get("teacher_id"):
            reports = reports.filter(teacher_id=filters["teacher_id"])

        if filters.get("report_date"):
            reports = reports.filter(report_date=filters["report_date"])

        if filters.get("date_from"):
            reports = reports.filter(report_date__gte=filters["date_from"])

        if filters.get("date_to"):
            reports = reports.filter(report_date__lte=filters["date_to"])

        if filters.get("class_section_id"):
            reports = reports.filter(timetable_entry__class_section_id=filters["class_section_id"])

        if filters.get("subject_id"):
            reports = reports.filter(timetable_entry__subject_id=filters["subject_id"])

        if filters.get("to_review"):
            # What the caller could review: not yet reviewed, not waiting on
            # its teacher, and never their own - nobody reviews their own
            # report (DailyTeachingReportPolicy).
            reports = reports.filter(reviewed_by__isnull=True, returned_at__isnull=True).exclude(teacher_id=actor.id)

        # One teacher files a report per period, so a teacher and a date are
        # nowhere near unique - id breaks the tie, or paging repeats a report
        # and skips another.
        return reports.order_by("-report_date", "teacher_id", "id")

    @classmethod
    def summary(cls, actor: User, filters: dict, date) -> dict:
        school_id = SchoolScope.for_actor(actor).writable_school_id(
            SchoolScope.requested_id(filters.get("school_id"))
        )

        # Only nameable when the question is about one school: a Super Admin
        # looking across every school has no single calendar to consult.
        holiday = None if school_id is None else HolidayService.holiday_on(school_id, date)

        if holiday is not None:
            scheduled = 0
        else:
            entries = TimetableService.this_year(
                cls.scoped(TimetableEntry.objects.all(), actor, filters.get("school_id")),
                school_id,
            ).filter(day_of_week=date.strftime("%A").lower())

            scheduled = entries.exclude(teacher_id__in=cls.on_leave(school_id, date)).count()

        submitted = cls.scoped(
            DailyTeachingReport.objects.all(), actor, filters.get("school_id")
        ).filter(report_date=date).count()

        return {
            "scheduled": scheduled,
            "submitted": submitted,
            "pending": max(0, scheduled - submitted),
            "holiday": holiday.name if holiday else None,
        }

    @staticmethod
    def on_leave(school_id, date) -> list:
        """Whose leave the school has already approved for this date.

        A period taught by somebody the school agreed would not be there is
        not a period anybody failed to report on, so it is not counted as
        scheduled and never becomes pending. The approval already wrote the
        staff register; this stops it also needing a human to know to
        ignore the nag (docs/insights.md, slice 5).

        **Only this count.** The teaching coverage report still counts the
        period as missing, and that is not an oversight: "who owes me a
        report" and "did the class get the lesson" are different questions,
        and a lesson nobody taught is a gap in coverage whatever the reason.

        Approved only. A request still waiting is somebody's hope, not the
        school's decision.
        """
        if school_id is None:
            return []

        return list(
            StaffLeave.objects.filter(
                school_id=school_id,
                status=LeaveStatus.APPROVED,
                start_date__lte=date,
                end_date__gte=date,
            ).values_list("staff_profile__user_id", flat=True)
        )

    @staticmethod
    def scoped(rows, actor: User, school_id_filter):
        """Reports and timetable entries narrow the same way: an HOD to the
        departments they head, a teacher to their own."""
        rows = SchoolScope.for_actor(actor).apply_to(rows, school_id_filter)

        if actor.role == UserRole.HOD:
            return rows.filter(teacher__staffprofile__department__hod_user_id=actor.id)

        if actor.role == UserRole.TEACHER:
            return rows.filter(teacher_id=actor.id)

        return rows


class SyllabusTopicService:
    """A subject's outline: its topics, in teaching order."""

    @staticmethod
    def for_subject(subject_id: int, level: int | None = None):
        """The subject's outline - one class's, with `level` (its own topics
        and those for every class), or every topic without."""
        topics = SyllabusTopic.objects.select_related("subject").filter(subject_id=subject_id)

        return syllabus_scope.for_level(topics, level).order_by(
            F("class_level").asc(nulls_first=True), "sequence_number"
        )

    @staticmethod
    def create(subject, data: dict):
        now = timezone.now()

        topic = SyllabusTopic.objects.create(
            school_id=subject.school_id,
            subject_id=subject.id,
            class_level=data.get("class_level"),
            title=data["title"],
            sequence_number=data["sequence_number"],
            created_at=now,
            updated_at=now,
        )
        audit.created("syllabus", topic)

        return SyllabusTopic.objects.select_related("subject").get(pk=topic.pk)

    @staticmethod
    def update(topic, data: dict):
        before = audit.fields_of(topic)

        changed = [field for field, value in data.items() if getattr(topic, field) != value]

        # Eloquent saves nothing, timestamp included, when nothing changed;
        # an edit that sends back the same title is not an edit.
        if changed:
            for field in changed:
                setattr(topic, field, data[field])

            topic.updated_at = timezone.now()
            topic.save(update_fields=[*changed, "updated_at"])
            audit.updated("syllabus", topic, before)

        return SyllabusTopic.objects.select_related("subject").get(pk=topic.pk)

    @staticmethod
    def delete(topic) -> None:
        audit.deleted("syllabus", topic)
        topic.delete()


def percent_of(part: int, whole: int) -> int:
    """A whole-number percentage, halves rounded *up*.

    PHP's round() takes 12.5 to 13; Python's round() takes it to 12, because
    it rounds halves to even. One topic of eight is exactly that case, so a
    bare round() here would disagree with Laravel on an ordinary syllabus.
    """
    if whole == 0:
        return 0

    return int(Decimal(part * 100) / Decimal(whole) + Decimal("0.5"))


class SyllabusProgressService:
    @staticmethod
    def mine(teacher: User) -> list[dict]:
        """Every class and subject this teacher is timetabled for this year,
        each with how far its syllabus has got (docs/teacher-app.md, T3).

        Read from the live timetable, the same rule that lets them tick a
        topic (SyllabusTopicPolicy.mark), so the list is exactly what they
        may mark. Three queries whatever the size: the pairs, the topic
        counts, the ticks.
        """
        pairs = {
            (row["class_section_id"], row["subject_id"]): row for row in TimetableService.taught_pairs(teacher)
        }

        subject_ids = {subject_id for _, subject_id in pairs}
        per_level = syllabus_scope.counts(subject_ids)
        levels = syllabus_scope.levels_of_sections({section_id for section_id, _ in pairs})
        ticked = {
            (row["class_section_id"], row["syllabus_topic__subject_id"]): row["n"]
            for row in SyllabusTopicProgress.objects.filter(
                class_section_id__in={section_id for section_id, _ in pairs},
                syllabus_topic__subject_id__in=subject_ids,
            )
            .values("class_section_id", "syllabus_topic__subject_id")
            .annotate(n=Count("id"))
        }

        rows = []
        for key, row in pairs.items():
            total = syllabus_scope.total_for(per_level, row["subject_id"], levels.get(key[0]))
            done = ticked.get(key, 0)
            rows.append({**row, "total_topics": total, "completed_topics": done,
                         "progress_percent": percent_of(done, total)})

        return sorted(rows, key=lambda row: (row["class_section"], row["subject_name"]))

    @staticmethod
    def checklist(subject, section) -> dict:
        """A subject's topics in order, each with this section's completion
        mark or none - the syllabus equivalent of the attendance register."""
        level = section.school_class.level if section.school_class_id else None
        topics = list(
            syllabus_scope.for_level(SyllabusTopic.objects.filter(subject_id=subject.id), level).order_by(
                F("class_level").asc(nulls_first=True), "sequence_number"
            )
        )

        marks = {
            mark.syllabus_topic_id: mark
            for mark in SyllabusTopicProgress.objects.select_related("completed_by").filter(
                class_section_id=section.id, syllabus_topic_id__in=[topic.id for topic in topics]
            )
        }

        return {
            "subject_id": subject.id,
            "subject_name": subject.name,
            "class_section_id": section.id,
            # Which class's syllabus this is, so a topic added here is filed
            # for it (school/syllabus_scope.py).
            "class_level": level,
            "class_level_name": syllabus_scope.level_name(level),
            "total_topics": len(topics),
            "completed_topics": len(marks),
            "progress_percent": percent_of(len(marks), len(topics)),
            "topics": [
                {
                    "id": topic.id,
                    "title": topic.title,
                    "sequence_number": topic.sequence_number,
                    # Null: written before topics had classes, for every class.
                    "class_level": topic.class_level,
                    "completed": topic.id in marks,
                    "completed_by_name": (
                        marks[topic.id].completed_by.name if topic.id in marks else None
                    ),
                    "completed_at": (
                        timestamp(marks[topic.id].completed_at) if topic.id in marks else None
                    ),
                }
                for topic in topics
            ],
        }

    @staticmethod
    def toggle(topic, section, completed: bool, actor: User) -> None:
        """Ticking records who and when, again if it was already ticked;
        unticking removes the mark rather than keeping a "not done" row."""
        if not completed:
            deleted, _ = SyllabusTopicProgress.objects.filter(
                syllabus_topic_id=topic.id, class_section_id=section.id
            ).delete()

            if deleted:
                audit.record(action="syllabus_topic.unticked", module="syllabus", entity_type="syllabus_topic",
                             entity_id=topic.id, school_id=topic.school_id, old={"class_section_id": section.id})

            return

        now = timezone.now()
        audit.record(action="syllabus_topic.ticked", module="syllabus", entity_type="syllabus_topic",
                     entity_id=topic.id, school_id=topic.school_id, new={"class_section_id": section.id})

        SyllabusTopicProgress.objects.update_or_create(
            syllabus_topic_id=topic.id,
            class_section_id=section.id,
            defaults={
                "school_id": topic.school_id,
                "completed_by_id": actor.id,
                "completed_at": now,
                "updated_at": now,
            },
            create_defaults={
                "school_id": topic.school_id,
                "completed_by_id": actor.id,
                "completed_at": now,
                "created_at": now,
                "updated_at": now,
            },
        )



def php_number(value):
    """A number as PHP's json_encode writes it.

    PHP drops a whole float's fraction - 50.0 goes out as `50`, 0.0 as `0` -
    and Python's json keeps it. A client that reads the field as an int
    would break on `50.0`, so whole floats become ints here.
    """
    if isinstance(value, float) and value.is_integer():
        return int(value)

    return value


def php_round_1(value: float) -> float:
    """PHP 8.3's round($value, 1).

    Halves go away from zero, where Python's round() goes to even (6.25 is
    6.3 in PHP and 6.2 in Python). And PHP first pre-rounds to 15 significant
    digits, so a float a hair under a half, the way binary arithmetic leaves
    them, still rounds up. `.15g` is that pre-round.
    """
    return float(Decimal(f"{value:.15g}").quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


class HodReportService:
    """One month of a department's teaching, computed from what the earlier
    modules already record. Nothing here is stored.

    The definitions were fixed on 2026-09-09 and are the contract:

    - **Working days**: weekdays in the month that are not school holidays,
      and for the current month only up to today - today at the *school*.
    - **Attendance %**: (present + half a day for each half-day) / working
      days. Every present or half-day mark in the month counts, including one
      on a date a later holiday removed from the working days - the numerator
      is the register as it stands.
    - **Leave days**: approved leave on working days, clipped to the month; a
      half-day leave is half a day.
    - **Late marks**: check-ins after the school's earliest period starts.
    - **Classes assigned**: timetable slots on working days; **taught**: those
      on days the teacher was present or on a half day.
    - **Syllabus %**: completed over total topics across every subject and
      section the teacher is timetabled for - cumulative, not this month's.
    - **Status**: "review" when reports await review or fewer were filed than
      classes taught; otherwise "on_track".
    """

    TEACHING_ROLES = (UserRole.TEACHER, UserRole.HOD)

    @classmethod
    def department_report(cls, actor: User, school, department, month: str, page: int, per_page: int) -> dict:
        departments = cls.departments_in_scope(actor, school, department)
        department_ids = [row.id for row in departments]

        year, month_number = (int(part) for part in month.split("-"))
        month_start = dt.date(year, month_number, 1)
        month_end = (month_start + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)

        # Never count working days the school has not reached yet.
        today = SchoolClock.for_school(school).now().date()
        working_dates = HolidayService.working_dates(school.id, month_start, min(month_end, today))
        weekdays = [date.strftime("%A").lower() for date in working_dates]

        late_after = Period.objects.filter(school_id=school.id).aggregate(first=Min("start_time"))["first"]

        teachers = StaffProfile.objects.filter(
            school_id=school.id,
            department_id__in=department_ids,
            user__role__in=cls.TEACHING_ROLES,
            user__status=UserStatus.ACTIVE,
        )
        scoped_ids = list(teachers.values_list("id", flat=True))

        leaves = list(
            StaffLeave.objects.filter(
                staff_profile_id__in=scoped_ids,
                status=LeaveStatus.APPROVED,
                start_date__lte=month_end,
                end_date__gte=month_start,
            )
        )

        total = len(scoped_ids)
        last_page = max(1, -(-total // per_page))
        offset = (page - 1) * per_page

        # First name, then id - the id so two teachers called Priya page
        # without repeating one and skipping the other.
        profiles = list(
            teachers.select_related("user", "department").order_by("user__first_name", "id")[
                offset : offset + per_page
            ]
        )
        profile_ids = [profile.id for profile in profiles]
        user_ids = [profile.user_id for profile in profiles]

        attendance = {}
        for row in StaffAttendance.objects.filter(
            staff_profile_id__in=profile_ids, attendance_date__range=(month_start, month_end)
        ):
            attendance.setdefault(row.staff_profile_id, []).append(row)

        entries = {}
        for entry in TimetableEntry.objects.filter(school_id=school.id, teacher_id__in=user_ids).values(
            "teacher_id", "day_of_week", "subject_id", "class_section_id"
        ):
            entries.setdefault(entry["teacher_id"], []).append(entry)

        # "Pending review" leaves out a report sent back: it is with its
        # teacher, not waiting on the HOD (docs/teacher-app.md, T7).
        waiting_on_the_hod = Q(reviewed_by__isnull=True, returned_at__isnull=True)
        reports = {
            row["teacher_id"]: row
            for row in DailyTeachingReport.objects.filter(
                teacher_id__in=user_ids, report_date__range=(month_start, month_end)
            )
            .values("teacher_id")
            .annotate(submitted=Count("id"), pending=Count("id", filter=waiting_on_the_hod))
        }

        syllabus = cls.syllabus_coverage([entry for rows in entries.values() for entry in rows])

        rows = [
            cls.teacher_row(
                profile,
                working_dates,
                weekdays,
                late_after,
                attendance.get(profile.id, []),
                [leave for leave in leaves if leave.staff_profile_id == profile.id],
                entries.get(profile.user_id, []),
                reports.get(profile.user_id),
                syllabus,
            )
            for profile in profiles
        ]

        working_days = len(working_dates)
        credit = cls.attendance_credit(scoped_ids, month_start, month_end)

        return {
            "month": month,
            "school_id": school.id,
            "departments": [{"id": row.id, "name": row.name} for row in departments],
            "working_days": working_days,
            "teacher_count": total,
            "avg_attendance_percent": php_number(
                0.0
                if working_days == 0 or total == 0
                else php_round_1(credit / (working_days * total) * 100)
            ),
            "leave_days": php_number(sum((cls.leave_days_within(leave, working_dates) for leave in leaves), 0)),
            "late_marks": cls.late_marks(scoped_ids, month_start, month_end, late_after),
            "data": rows,
            "meta": {
                "current_page": page,
                "last_page": last_page,
                "total": total,
                "per_page": per_page,
            },
        }

    @classmethod
    def teacher_row(cls, profile, working_dates, weekdays, late_after, attendance, leaves, entries, reports, syllabus) -> dict:
        status_by_date = {row.attendance_date: row.status for row in attendance}
        present = sum(1 for row in attendance if row.status == StaffAttendanceStatus.PRESENT)
        half_day = sum(1 for row in attendance if row.status == StaffAttendanceStatus.HALF_DAY)
        working_days = len(working_dates)

        slots_by_day = {}
        for entry in entries:
            slots_by_day[entry["day_of_week"]] = slots_by_day.get(entry["day_of_week"], 0) + 1

        assigned = 0
        taught = 0
        for date, weekday in zip(working_dates, weekdays):
            slots = slots_by_day.get(weekday, 0)
            assigned += slots

            if status_by_date.get(date) in (StaffAttendanceStatus.PRESENT, StaffAttendanceStatus.HALF_DAY):
                taught += slots

        submitted = reports["submitted"] if reports else 0
        pending = reports["pending"] if reports else 0

        topics_total = 0
        topics_completed = 0
        for subject_id, section_id in dict.fromkeys(
            (entry["subject_id"], entry["class_section_id"]) for entry in entries
        ):
            topics_total += syllabus["totals"].get((subject_id, section_id), 0)
            topics_completed += syllabus["completed"].get((subject_id, section_id), 0)

        return {
            "staff_profile_id": profile.id,
            "user_id": profile.user_id,
            "teacher_name": profile.user.name,
            "employee_id": profile.employee_id,
            "department_id": profile.department_id,
            "department_name": profile.department.name if profile.department_id else None,
            "attendance_percent": php_number(
                0.0 if working_days == 0 else php_round_1((present + 0.5 * half_day) / working_days * 100)
            ),
            "leave_days": php_number(sum((cls.leave_days_within(leave, working_dates) for leave in leaves), 0)),
            "late_marks": 0
            if late_after is None
            else sum(1 for row in attendance if row.check_in is not None and row.check_in > late_after),
            "classes_assigned": assigned,
            "classes_taught": taught,
            "reports_submitted": submitted,
            "reports_pending_review": pending,
            "syllabus_percent": percent_of(topics_completed, topics_total),
            "status": "review" if pending > 0 or submitted < taught else "on_track",
        }

    @staticmethod
    def departments_in_scope(actor: User, school, department) -> list:
        if department is not None:
            return [department]

        departments = Department.objects.filter(school_id=school.id)

        if actor.role == UserRole.HOD:
            departments = departments.filter(hod_user_id=actor.id)

        return list(departments.order_by("name"))

    @staticmethod
    def leave_days_within(leave, working_dates) -> float:
        days = sum(1 for date in working_dates if leave.start_date <= date <= leave.end_date)

        return days * 0.5 if leave.leave_type == LeaveType.HALF_DAY else float(days)

    @staticmethod
    def attendance_credit(profile_ids, start, end) -> float:
        """Day credits across the whole scope: present 1, half day 0.5."""
        counts = dict(
            StaffAttendance.objects.filter(
                staff_profile_id__in=profile_ids,
                attendance_date__range=(start, end),
                status__in=(StaffAttendanceStatus.PRESENT, StaffAttendanceStatus.HALF_DAY),
            )
            .values_list("status")
            .annotate(total=Count("id"))
        )

        return counts.get(StaffAttendanceStatus.PRESENT, 0) + 0.5 * counts.get(StaffAttendanceStatus.HALF_DAY, 0)

    @staticmethod
    def late_marks(profile_ids, start, end, late_after) -> int:
        if late_after is None:
            return 0

        return StaffAttendance.objects.filter(
            staff_profile_id__in=profile_ids,
            attendance_date__range=(start, end),
            check_in__isnull=False,
            check_in__gt=late_after,
        ).count()

    @staticmethod
    def syllabus_coverage(entries) -> dict:
        """Topic totals per subject, and completed counts per subject and
        section, for every pair the page's teachers are timetabled for."""
        subject_ids = {entry["subject_id"] for entry in entries}
        section_ids = {entry["class_section_id"] for entry in entries}

        if not subject_ids:
            return {"totals": {}, "completed": {}}

        per_level = syllabus_scope.counts(subject_ids)
        levels = syllabus_scope.levels_of_sections(section_ids)
        # Keyed by (subject, section): a subject has as many syllabuses as
        # it has classes.
        totals = {
            (entry["subject_id"], entry["class_section_id"]): syllabus_scope.total_for(
                per_level, entry["subject_id"], levels.get(entry["class_section_id"])
            )
            for entry in entries
        }

        completed = {
            (row["syllabus_topic__subject_id"], row["class_section_id"]): row["done"]
            for row in SyllabusTopicProgress.objects.filter(
                syllabus_topic__subject_id__in=subject_ids, class_section_id__in=section_ids
            )
            .values("syllabus_topic__subject_id", "class_section_id")
            .annotate(done=Count("id"))
        }

        return {"totals": totals, "completed": completed}



def php_truthy(value) -> bool:
    """PHP's truthiness for a query-string value: "" and "0" are false,
    every other string is true - "false" included."""
    if isinstance(value, str):
        # Trimmed first, as Laravel's middleware trims every input.
        value = value.strip()

    return value not in (None, "", "0")


class MessageService:
    """Reading and re-driving the message log. Sending lives in
    notifications.py; nothing here writes a message from scratch."""

    @staticmethod
    def scoped(actor: User, filters: dict):
        clock = SchoolClock.for_scope(actor, filters.get("school_id"))
        messages = SchoolScope.for_actor(actor).apply_to(Message.objects.all(), filters.get("school_id"))

        for field in ("category", "channel", "status"):
            if filters.get(field):
                messages = messages.filter(**{field: filters[field]})

        # The dates come off a date picker, so they are days at the school;
        # created_at is a UTC instant. Windows are compared, not dates.
        if filters.get("date_from"):
            messages = messages.filter(created_at__gte=clock.start_of_day_utc(filters["date_from"]))

        if filters.get("date_to"):
            messages = messages.filter(created_at__lt=clock.end_of_day_utc(filters["date_to"]))

        if filters.get("q"):
            like = f"%{filters['q']}%"
            messages = messages.filter(
                Q(recipient_name__ilike=like)
                | Q(student_name__ilike=like)
                | Q(recipient_mobile__ilike=like)
                | Q(body__ilike=like)
            )

        return messages

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        return (
            cls.scoped(actor, filters)
            .select_related("student", "user", "school")
            .order_by("-created_at", "-id")
        )

    @classmethod
    def summary(cls, actor: User, filters: dict) -> dict:
        """The KPI tiles: today's volume, what landed, what failed, and what
        never left the building - all counted on the school's day."""
        start, end = SchoolClock.for_scope(actor, filters.get("school_id")).today_range()

        school_id = SchoolScope.for_actor(actor).writable_school_id(filters.get("school_id"))
        provider = CommunicationSetting.objects.filter(school_id=school_id).values_list("provider", flat=True).first()

        today = cls.scoped(actor, filters).filter(created_at__gte=start, created_at__lt=end)

        sent = today.filter(status=MessageStatus.SENT).count()
        failed = today.filter(status=MessageStatus.FAILED).count()
        skipped = today.filter(status=MessageStatus.SKIPPED).count()
        # Everybody today's messages were meant to reach. A skipped one is a
        # person the school meant to tell and did not, so leaving it out
        # read as 100% on a day when three people of two hundred and sixty
        # heard anything.
        intended = sent + failed + skipped

        return {
            "sent_today": sent,
            # "SMS Sent Today" on the tile, so the in-app copies beside them
            # do not count.
            "sms_sent_today": today.filter(status=MessageStatus.SENT, channel=MessageChannel.SMS).count(),
            "queued_today": today.filter(status=MessageStatus.QUEUED).count(),
            "failed_today": failed,
            "skipped_today": skipped,
            # Why they were not sent, commonest first - almost always a
            # missing phone number, which is a thing somebody can go and fix.
            # Reading it off the log meant opening them one at a time.
            "skipped_reasons_today": cls.reasons_for_skipping(today),
            "delivery_rate": None if intended == 0 else php_number(php_round_1(sent / intended * 100)),
            "total": cls.scoped(actor, filters).count(),
            # What actually carries these messages. Until a real provider is
            # set up it is a gateway that delivers nothing, and the screen has
            # to say so next to the word "Sent".
            "provider_label": sms.label(provider),
            "provider_delivers": sms.delivers(provider),
        }

    # Enough to name the problem without turning the tile into a report.
    REASONS_SHOWN = 3

    @classmethod
    def reasons_for_skipping(cls, today) -> list[dict]:
        rows = (
            today.filter(status=MessageStatus.SKIPPED)
            .values("failure_reason")
            .annotate(count=Count("id"))
            .order_by("-count", "failure_reason")[: cls.REASONS_SHOWN]
        )

        return [
            {"reason": row["failure_reason"] or "No reason recorded.", "count": row["count"]} for row in rows
        ]

    @staticmethod
    def retry(message):
        """Back on the queue. The body is not rebuilt: the log must keep
        showing what was actually sent."""
        message.status = MessageStatus.QUEUED
        message.failure_reason = None
        message.updated_at = timezone.now()
        message.save(update_fields=["status", "failure_reason", "updated_at"])

        queue.push(notifications.SEND_MESSAGE, {"message_id": message.id})

        return Message.objects.get(pk=message.pk)

    @staticmethod
    def inbox_of(actor: User):
        """The in-app channel only. A leave decision also goes out by SMS, and
        that copy belongs in the log, not the reader's inbox. An announcement
        that was deleted or has expired drops out of the feed; its messages
        stay in the log either way."""
        today = SchoolClock.for_user(actor).date()

        return Message.objects.filter(
            Q(announcement_id__isnull=True)
            | Q(
                announcement__deleted_at__isnull=True,
                announcement__isnull=False,
            )
            & (Q(announcement__expires_at__isnull=True) | Q(announcement__expires_at__gte=today)),
            user_id=actor.id,
            channel=MessageChannel.IN_APP,
            status__in=(MessageStatus.SENT, MessageStatus.QUEUED),
        )

    @classmethod
    def inbox(cls, actor: User, unread, date_from=None, date_to=None):
        messages = cls.inbox_of(actor).select_related("school")

        if php_truthy(unread):
            messages = messages.filter(read_at__isnull=True)

        # By the day a message arrived at the school, not on the server's
        # UTC calendar, so "today" in Pune starts at Pune's midnight.
        clock = SchoolClock.for_user(actor)
        if date_from:
            messages = messages.filter(created_at__gte=clock.start_of_day_utc(date_from))

        if date_to:
            messages = messages.filter(created_at__lt=clock.end_of_day_utc(date_to))

        return messages.order_by("-created_at", "-id")

    @classmethod
    def unread_count(cls, actor: User) -> int:
        return cls.inbox_of(actor).filter(read_at__isnull=True).count()

    @staticmethod
    def mark_read(message):
        if message.read_at is None:
            now = timezone.now()
            message.read_at = now
            message.updated_at = now
            message.save(update_fields=["read_at", "updated_at"])

        return Message.objects.get(pk=message.pk)

    @classmethod
    def mark_all_read(cls, actor: User) -> int:
        now = timezone.now()

        return cls.inbox_of(actor).filter(read_at__isnull=True).update(read_at=now, updated_at=now)


class MessageTemplateService:
    """The wording of every automatic message. A school only has a row for an
    event it rewords, so the defaults on MessageEvent stay the source of truth
    for everybody else."""

    @staticmethod
    def list_for(school_id: int) -> list[dict]:
        overrides = {
            row.event: row
            for row in MessageTemplate.objects.select_related("updated_by").filter(school_id=school_id)
        }

        rows = []
        whatsapp_rows = platform_messaging.templates_by_event()

        for event in MessageEvent.values:
            override = overrides.get(event)
            custom = override is not None and override.is_active

            rows.append(
                {
                    "event": event,
                    "body": override.body if custom else MessageEvent.default_body(event),
                    "default_body": MessageEvent.default_body(event),
                    "is_custom": custom,
                    "whatsapp": whatsapp_rows.get(event),
                    "updated_at": override.updated_at if override else None,
                    "updated_by_name": (
                        override.updated_by.name if override and override.updated_by_id else None
                    ),
                }
            )

        return rows

    @classmethod
    def row_for(cls, school_id: int, event: str) -> dict:
        return next(row for row in cls.list_for(school_id) if row["event"] == event)

    @staticmethod
    def update(school_id: int, event: str, body: str, actor: User) -> None:
        existing = MessageTemplate.objects.filter(school_id=school_id, event=event).first()
        now = timezone.now()

        if existing is None:
            template = MessageTemplate.objects.create(
                school_id=school_id, event=event, body=body, is_active=True,
                updated_by_id=actor.id, created_at=now, updated_at=now,
            )
            audit.created("communication", template)

            return

        # Eloquent writes nothing, updated_at included, when nothing changed.
        if (existing.body, existing.is_active, existing.updated_by_id) != (body, True, actor.id):
            before = audit.fields_of(existing)
            existing.body = body
            existing.is_active = True
            existing.updated_by_id = actor.id
            existing.updated_at = now
            existing.save(update_fields=["body", "is_active", "updated_by", "updated_at"])
            audit.updated("communication", existing, before)

    @staticmethod
    def reset(school_id: int, event: str) -> None:
        """Drops the override, so the event falls back to its shipped wording."""
        for template in MessageTemplate.objects.filter(school_id=school_id, event=event):
            audit.deleted("communication", template)
            template.delete()


class CommunicationSettingService:
    # What a school decides: which channels are on and which alerts go out.
    # Who carries them, and with whose keys, is School365ai's
    # (school/platform_messaging.py, decided 2026-10-29).
    SWITCHES = (
        "sms_enabled", "attendance_alerts", "transport_alerts_enabled", "leave_alerts_enabled",
        "whatsapp_enabled", "email_enabled", "result_alerts_enabled",
    )

    @classmethod
    def update(cls, school_id: int, data: dict):
        setting = notifications.settings_for(school_id)
        values = {field: data[field] for field in cls.SWITCHES if field in data}

        changed = [field for field, value in values.items() if getattr(setting, field) != value]
        now = timezone.now()
        before = audit.fields_of(setting)

        for field in changed:
            setattr(setting, field, values[field])

        if setting.pk is None:
            setting.school_id = school_id
            setting.created_at = now
            setting.updated_at = now
            setting.save()
        elif changed:
            setting.updated_at = now
            setting.save(update_fields=[*changed, "updated_at"])

        audit.updated("communication", setting, before)

        return CommunicationSetting.objects.get(pk=setting.pk)

    @staticmethod
    def test(school_id: int, channel: str, to: str):
        """One message, now, through the account every school sends by
        (School365ai's), so an administrator sees their switches work before
        a parent depends on them. A WhatsApp test needs the "Message" event's
        template, which the platform maps."""
        school = School.objects.get(pk=school_id)
        body = f"This is a test message from {school.name}. Your messaging settings work."

        if channel == MessageChannel.SMS:
            return platform_messaging.send_sms(to, body)

        tokens = {"recipient_name": "Test", "subject": "Test message", "body": body, "school_name": school.name}
        payload = platform_messaging.whatsapp_payload(MessageEvent.GENERAL_MESSAGE, tokens)

        if payload is None:
            raise GatewayTestFailed(
                "WhatsApp is not ready yet: School365ai has no template for this message. Please contact support."
            )

        return platform_messaging.send_whatsapp(
            to, Template(name=payload["template"], language=payload["language"], values=payload["values"])
        )


class CompanyProfileService:
    """School365ai as a business (docs/pdf-design.md, phase 5). One row,
    Super Admin only, saved whole from the Company details screen."""

    FIELDS = (
        "legal_name", "trading_name", "address", "city", "state", "postal_code", "country", "phone", "email",
        "website", "tax_number", "registration_number", "logo_url",
    )

    @staticmethod
    def current():
        return CompanyProfile.objects.select_related("updated_by").order_by("id").first()

    @classmethod
    def save(cls, data: dict, actor: User):
        with transaction.atomic():
            row = CompanyProfile.objects.select_for_update().order_by("id").first()
            now = timezone.now()
            creating = row is None

            if creating:
                row = CompanyProfile(created_at=now)

            before = audit.fields_of(row)

            for field in cls.FIELDS:
                if field in data:
                    setattr(row, field, data[field] or None)

            row.updated_by_id = actor.id
            row.updated_at = now
            row.save()

            if creating:
                audit.created("company", row)
            else:
                audit.updated("company", row, before)

        return cls.current()


class MailSettingService:
    """The platform's SMTP server (docs/communication.md). One row, Super
    Admin only, password encrypted and never returned."""

    FIELDS = ("is_active", "host", "port", "encryption", "username", "from_address", "from_name")

    @staticmethod
    def current():
        return mailer.stored()

    @classmethod
    def save(cls, data: dict, actor: User):
        row = mailer.stored()
        now = timezone.now()
        creating = row is None

        if creating:
            row = MailSetting(created_at=now)

        before = audit.fields_of(row)

        for field in cls.FIELDS:
            if field in data:
                setattr(row, field, data[field])

        # Absent keeps the password; blank or null clears it.
        if "password" in data:
            row.password = crypto.encrypt(data["password"]) if data["password"] else None

        row.updated_by_id = actor.id
        row.updated_at = now
        row.save()

        if creating:
            audit.created("mail", row)
        else:
            audit.updated("mail", row, before)

        return MailSetting.objects.get(pk=row.pk)

    @staticmethod
    def test(row, to: str, actor: User) -> None:
        """Sends the test and keeps the outcome on the row, whichever way it
        went - the screen shows the last result beside the settings."""
        try:
            mailer.send_test(row, to)
        finally:
            row.updated_at = timezone.now()
            row.save(update_fields=["last_tested_at", "last_test_error", "updated_at"])
            audit.record(
                action="mail_setting.tested", module="mail", entity_type="mail_setting", entity_id=row.id,
                school_id=None, new={"to": to, "error": row.last_test_error},
            )


class NoticeService:
    """A message somebody wrote in the Communication Center: to one person,
    a class, a department, everybody. There is no row for a notice - only the
    messages it becomes, which is what the log shows and what the audit
    trail records the sending of."""

    @staticmethod
    def preview(school_id: int, data: dict) -> dict:
        setting = notifications.settings_for(school_id)
        audience = data["audience_type"]
        target = data.get("audience_id")

        counts = notices.count(school_id, audience, target, data.get("recipients"), data["channels"], setting)
        counts["audience_label"] = notices.audience_label(school_id, audience, target)

        return counts

    @classmethod
    def send(cls, data: dict, actor: User) -> dict:
        school_id = data["school_id"]
        audience = data["audience_type"]
        counts = cls.preview(school_id, data)

        if counts["recipients"] == 0:
            raise UnreachableAudience("Nobody in this audience can be reached on the channels chosen.")

        payload = {
            "school_id": school_id,
            "kind": data["kind"],
            "audience_type": audience,
            "audience_id": data.get("audience_id"),
            "audience_label": counts["audience_label"],
            "recipients": NoticeRecipients.for_audience(audience, data.get("recipients")),
            "channels": counts["channels"],
            "subject": data.get("subject"),
            "body": data.get("body"),
            "amount": None if data.get("amount") is None else str(data["amount"]),
            "due_date": None if data.get("due_date") is None else data["due_date"].isoformat(),
            "actor_id": actor.id,
        }

        audit.record(
            action="notice.sent", module="communication", entity_type="notice", entity_id=None,
            school_id=school_id, new={**payload, "recipients_count": counts["recipients"]},
        )

        # One person is told now; a group is handed to the queue, so a
        # whole-school emergency does not hold the request open.
        if NoticeAudience.is_individual(audience):
            return {**counts, "queued": False, "messages": cls.fan_out(payload)}

        queue.push(jobs.SEND_NOTICE, payload)

        return {**counts, "queued": True, "messages": []}

    @classmethod
    def fan_out(cls, payload: dict) -> list:
        """Turns the audience into messages, through the same pipeline every
        automatic alert uses. Runs in the request for one person and on the
        queue for a group."""
        school = School.objects.filter(pk=payload["school_id"]).first()

        if school is None:
            return []

        event = NoticeKind.event(payload["kind"])
        actor = User.objects.filter(pk=payload.get("actor_id")).first() if payload.get("actor_id") else None
        audience = payload["audience_type"]
        target = payload.get("audience_id")
        channels = payload["channels"]
        external = [channel for channel in channels if channel != MessageChannel.IN_APP]
        subject = cls.subject_of(payload)
        tokens = cls.tokens_of(payload, school)
        sent = []

        students = notices.students_for(school.id, audience, target)

        if external and NoticeRecipients.includes_guardians(payload["recipients"]):
            for student in AnnouncementService.chunked(students):
                sent += notifications.notify_guardian(event, student, tokens, actor, channels=external, subject=subject)

        if external and NoticeRecipients.includes_students(payload["recipients"]):
            for student in AnnouncementService.chunked(students):
                sent += notifications.notify_student(event, student, tokens, actor, channels=external, subject=subject)

        users = notices.users_for(school.id, audience, target).select_related("school")

        for user in AnnouncementService.chunked(users):
            sent += notifications.notify_staff(event, user, tokens, actor, channels=channels, subject=subject)

        return sent

    @staticmethod
    def subject_of(payload: dict) -> str:
        if payload["kind"] == NoticeKind.FEE_REMINDER:
            return "Fee reminder"

        if payload["kind"] == NoticeKind.EMERGENCY:
            return payload.get("subject") or "Emergency alert"

        return payload.get("subject") or "Message"

    @staticmethod
    def tokens_of(payload: dict, school) -> dict:
        tokens = {"subject": payload.get("subject"), "body": payload.get("body")}

        if payload.get("amount") is not None:
            tokens["amount"] = money.formatted(Decimal(payload["amount"]), school.currency_code)

        if payload.get("due_date"):
            tokens["due_date"] = dates.us_from_iso(payload["due_date"])

        return tokens



def php_filter_bool(value) -> bool:
    """PHP's filter_var(..., FILTER_VALIDATE_BOOLEAN): "1", "true", "on" and
    "yes", in any case, are true; everything else is false."""
    return str(value).strip().lower() in ("1", "true", "on", "yes") if value is not None else False


class AnnouncementService:
    """Publishing a notice to part of a school. The audience is counted here;
    turning it into messages runs on the queue, so a whole-school notice does
    not hold up the request."""

    CHUNK = 200

    @staticmethod
    def visible_to(actor: User, filters: dict):
        announcements = SchoolScope.for_actor(actor).apply_to(
            Announcement.objects.select_related("school", "published_by").filter(deleted_at__isnull=True),
            filters.get("school_id"),
        )

        # A head of department manages their own department's notices and
        # nothing else, so the list must not show them the rest.
        if actor.role == UserRole.HOD:
            announcements = announcements.filter(
                audience_type=AnnouncementAudience.DEPARTMENT,
                audience_id__in=Department.objects.filter(
                    school_id=actor.school_id, hod_user_id=actor.id
                ).values("id"),
            )

        if filters.get("audience_type"):
            announcements = announcements.filter(audience_type=filters["audience_type"])

        if filters.get("q"):
            like = f"%{filters['q']}%"
            announcements = announcements.filter(Q(title__ilike=like) | Q(body__ilike=like))

        # "Still showing" means at the school: an expiry is a day on its
        # calendar, not the server's.
        if php_filter_bool(filters.get("active_only")):
            raw = filters.get("school_id")
            today = SchoolClock.for_scope(actor, None if raw in (None, "") else php_int(raw)).date()
            announcements = announcements.filter(Q(expires_at__isnull=True) | Q(expires_at__gte=today))

        return announcements.order_by("-published_at", "-id")

    @classmethod
    def publish(cls, data: dict, actor: User):
        school_id = data["school_id"]
        audience = data["audience_type"]
        channels = data["channels"]
        target = data.get("audience_id") if AnnouncementAudience.needs_target(audience) else None

        counts = cls.count_recipients(school_id, audience, target, channels)

        if counts["recipients"] == 0:
            raise UnreachableAudience(cls.unreachable_reason(audience, channels))

        now = timezone.now()

        with transaction.atomic():
            announcement = Announcement.objects.create(
                school_id=school_id,
                title=data["title"],
                body=data["body"],
                audience_type=audience,
                audience_id=target,
                audience_label=cls.audience_label(school_id, audience, target),
                channels=channels,
                expires_at=data.get("expires_at"),
                reply_question=data.get("reply_question"),
                reply_by=data.get("reply_by"),
                published_by_id=actor.id,
                published_at=now,
                recipients_count=counts["recipients"],
                sms_count=counts["sms"],
                in_app_count=counts["in_app"],
                created_at=now,
                updated_at=now,
            )
            audit.created("announcements", announcement, action="announcement.published")
            notice_attachments.attach(announcement, data.get("attachment_ids") or [])

            # In the same transaction: the fan-out is queued if and only if
            # the announcement it is for was committed.
            queue.push(PUBLISH_ANNOUNCEMENT, {"announcement_id": announcement.id, "actor_id": actor.id})

        return Announcement.objects.select_related("school", "published_by").get(pk=announcement.pk)

    @classmethod
    def fan_out(cls, announcement, actor) -> None:
        """Turns the audience into messages, a chunk at a time."""
        tokens = {
            "title": announcement.title,
            "body": announcement.body,
            "school_name": announcement.school.name if announcement.school_id else None,
            "audience": announcement.audience_label,
        }
        audience = announcement.audience_type

        channels = AnnouncementChannels.message_channels(announcement.channels)
        external = [channel for channel in channels if channel != MessageChannel.IN_APP]

        if external and AnnouncementAudience.reaches_guardians(audience):
            # No address filter here on purpose: a guardian with no number still
            # gets a "skipped" row, so an admin can see who was missed.
            students = cls.students(announcement.school_id, audience, announcement.audience_id)

            for student in cls.chunked(students):
                notifications.notify_guardian(
                    MessageEvent.ANNOUNCEMENT_PUBLISHED, student, tokens, actor,
                    channels=external, announcement=announcement,
                )

        if AnnouncementAudience.reaches_staff(audience):
            users = cls.users(announcement.school_id, audience, announcement.audience_id).select_related("school")

            for user in cls.chunked(users):
                notifications.notify_staff(
                    MessageEvent.ANNOUNCEMENT_PUBLISHED, user, tokens, actor,
                    channels=channels, announcement=announcement,
                )

    @classmethod
    def chunked(cls, rows):
        """Laravel's chunkById: by id, a page at a time, so a school with a
        thousand students is never one huge read."""
        last = 0

        while True:
            page = list(rows.filter(pk__gt=last).order_by("pk")[: cls.CHUNK])

            if not page:
                return

            yield from page
            last = page[-1].pk

    @staticmethod
    def delete(announcement) -> None:
        """Out of the in-app feed. Messages already sent stay in the log."""
        before = audit.fields_of(announcement)

        now = timezone.now()
        announcement.deleted_at = now
        announcement.updated_at = now
        announcement.save(update_fields=["deleted_at", "updated_at"])
        audit.updated("announcements", announcement, before, action="announcement.deleted")

    @classmethod
    def count_recipients(cls, school_id: int, audience: str, target, channels: str) -> dict:
        """Who the notice reaches and how many copies each channel carries.
        A guardian counts once when any chosen external channel has an
        address for them; staff always have an inbox and an email address."""
        by_mobile = AnnouncementChannels.includes_sms(channels) or AnnouncementChannels.includes(
            channels, MessageChannel.WHATSAPP
        )
        by_email = AnnouncementChannels.includes(channels, MessageChannel.EMAIL)
        with_mobile = with_email = guardians = staff = 0

        if AnnouncementChannels.reaches_guardians(channels) and AnnouncementAudience.reaches_guardians(audience):
            students = cls.students(school_id, audience, target)
            reachable = Q(pk__in=[])

            if by_mobile:
                with_mobile = students.filter(guardian_mobile__isnull=False).count()
                reachable |= Q(guardian_mobile__isnull=False)

            if by_email:
                with_email = students.filter(guardian_email__isnull=False).count()
                reachable |= Q(guardian_email__isnull=False)

            guardians = students.filter(reachable).count()

        if AnnouncementAudience.reaches_staff(audience):
            staff = cls.users(school_id, audience, target).count()

        def copies(channel: str, guardian_copies: int) -> int:
            return guardian_copies + staff if AnnouncementChannels.includes(channels, channel) else 0

        return {
            "recipients": guardians + staff,
            "sms": copies(MessageChannel.SMS, with_mobile),
            "in_app": staff if AnnouncementChannels.includes_in_app(channels) else 0,
            "whatsapp": copies(MessageChannel.WHATSAPP, with_mobile),
            "email": copies(MessageChannel.EMAIL, with_email),
        }

    @staticmethod
    def audience_label(school_id: int, audience: str, target) -> str:
        """The name a class or department target goes by - looked up inside
        this school only. A target that is not this school's gets the same
        generic label as one that does not exist, so a preview cannot be used
        to read another school's class and department names."""
        if audience == AnnouncementAudience.CLASS_SECTION:
            section = (
                ClassSection.objects.select_related("school_class")
                .filter(pk=target, school_class__school_id=school_id)
                .first()
            )

            return "Class" if section is None else f"{section.school_class.name} {section.name}".strip()

        if audience == AnnouncementAudience.DEPARTMENT:
            department = Department.objects.filter(pk=target, school_id=school_id).first()

            return "Department" if department is None else department.name

        return AnnouncementAudience(audience).label

    @staticmethod
    def students(school_id: int, audience: str, target):
        students = Student.objects.filter(school_id=school_id, status=StudentStatus.ACTIVE)

        if audience == AnnouncementAudience.CLASS_SECTION:
            students = students.filter(class_section_id=target)

        return students

    @staticmethod
    def users(school_id: int, audience: str, target):
        """Active staff accounts of this school only - never the platform's
        Super Admins, who belong to none, nor a family's accounts."""
        users = User.objects.filter(school_id=school_id, status=UserStatus.ACTIVE).exclude(role__in=FAMILY_ROLES)

        if audience == AnnouncementAudience.TEACHERS:
            users = users.filter(role__in=(UserRole.TEACHER, UserRole.HOD))

        if audience == AnnouncementAudience.DEPARTMENT:
            users = users.filter(staffprofile__department_id=target)

        return users

    @staticmethod
    def unreachable_reason(audience: str, channels: str) -> str:
        if not AnnouncementChannels.reaches_guardians(channels) and not AnnouncementAudience.reaches_staff(audience):
            return "Guardians have no app login, so this audience can only be reached by SMS, WhatsApp or email."

        return "Nobody in this audience can be reached right now."


PUBLISH_ANNOUNCEMENT = "publish_announcement"



class FleetService:
    """Vehicles and drivers: the same list, create, update and delete rules
    over two tables. A record still on a route, or with trip history, is not
    deleted - it is taken off the route, or deactivated."""

    model = None
    in_use = ""
    has_history = ""
    # What the resource reads beyond the row itself. A list of forty drivers
    # that walked to each one's staff member would be a hundred and twenty
    # queries (CLAUDE.md rule 22).
    related = ("school",)

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        records = SchoolScope.for_actor(actor).apply_to(
            cls.model.objects.select_related(*cls.related), filters.get("school_id")
        )

        if filters.get("status"):
            records = records.filter(status=filters["status"])

        # A name is unique within a school at most, and a Super Admin's list
        # spans every school - the id keeps paging honest.
        return records.order_by("name", "id")

    @classmethod
    def route_of(cls, record):
        return TransportRoute.objects.filter(**{cls.foreign_key: record.pk}).first()

    @classmethod
    def routes_of(cls, records) -> dict:
        """One query for a whole page's routes."""
        return {
            getattr(route, cls.foreign_key): route
            for route in TransportRoute.objects.filter(**{f"{cls.foreign_key}__in": [r.pk for r in records]})
        }

    @classmethod
    def create(cls, data: dict):
        now = timezone.now()
        record = cls.model.objects.create(**data, status=TransportStatus.ACTIVE, created_at=now, updated_at=now)
        audit.created("transport", record)

        return cls.model.objects.select_related("school").get(pk=record.pk)

    @classmethod
    def update(cls, record, data: dict):
        before = audit.fields_of(record)

        changed = [field for field, value in data.items() if getattr(record, field) != value]

        if changed:
            for field in changed:
                setattr(record, field, data[field])

            record.updated_at = timezone.now()
            record.save(update_fields=[*changed, "updated_at"])
            audit.updated("transport", record, before)

        return cls.model.objects.select_related("school").get(pk=record.pk)

    @classmethod
    def delete(cls, record) -> None:
        if TransportRoute.objects.filter(**{cls.foreign_key: record.pk}).exists():
            raise HasDependentRecords(cls.in_use)

        if TransportTrip.objects.filter(**{cls.foreign_key: record.pk}).exists():
            raise HasDependentRecords(cls.has_history)

        audit.deleted("transport", record)
        record.delete()


class VehicleService(FleetService):
    model = Vehicle
    foreign_key = "vehicle_id"
    in_use = "This vehicle is still serving a route. Remove it from the route first."
    has_history = "This vehicle has trip history and cannot be deleted. Deactivate it instead."


class DriverService(FleetService):
    model = Driver
    related = ("school", "staff_profile__user")
    foreign_key = "driver_id"
    in_use = "This driver is still assigned to a route. Remove them from the route first."
    has_history = "This driver has trip history and cannot be deleted. Deactivate them instead."


class BusStopService:
    """The school's list of bus stops (docs/maps.md).

    The places, not the calls: `TransportRouteService` below owns a route
    stopping somewhere fourth at 07:15. A stop here is the corner itself,
    which several routes may call at and which somebody fixes the position
    of once.
    """

    @staticmethod
    def visible_to(actor: User, filters: dict | None = None):
        stops = SchoolScope.for_actor(actor).apply_to(BusStop.objects.select_related("school"))
        filters = filters or {}

        if filters.get("school_id"):
            stops = stops.filter(school_id=filters["school_id"])

        if filters.get("status"):
            stops = stops.filter(status=filters["status"])

        if filters.get("q"):
            like = f"%{filters['q']}%"
            stops = stops.filter(Q(name__ilike=like) | Q(landmark__ilike=like))

        return stops.annotate(routes_count=Count("transportstop", distinct=True)).order_by("name", "id")

    @staticmethod
    def create(data: dict, actor: User) -> BusStop:
        data = dict(data)
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        now = timezone.now()

        stop = BusStop.objects.create(
            school_id=school_id, status=TransportStatus.ACTIVE, created_at=now, updated_at=now, **data
        )
        audit.created("transport", stop)

        return BusStopService.visible_to(actor).get(pk=stop.pk)

    # What a route copies from the place it calls at. Renaming or moving a
    # place has to carry these across, or the two drift and nobody can tell
    # which is right (docs/maps.md, S3).
    COPIED = ("name", "latitude", "longitude")

    @classmethod
    def update(cls, stop: BusStop, data: dict, actor: User) -> BusStop:
        """Changes the place, and every route that calls at it.

        **The point of keeping a list.** Fix a wrong pin once and every
        route using it is right; rename a stop once and every route says
        the new name. Trips keep their own record of where the bus went -
        `transport_trip_events.stop_name` and the riders' are snapshots -
        so this can never rewrite what a trip recorded.
        """
        before = audit.fields_of(stop)
        changed = [field for field in data if cls.stored(stop, field) != data[field]]

        for field, value in data.items():
            setattr(stop, field, value)

        moved = bool({"latitude", "longitude"} & set(changed))
        carried = {field: getattr(stop, field) for field in cls.COPIED if field in changed}

        with transaction.atomic():
            stop.updated_at = timezone.now()
            stop.save()
            audit.updated("transport", stop, before)

            if carried:
                calls = list(
                    TransportStop.objects.filter(bus_stop_id=stop.pk).values_list("id", "route_id")
                )
                TransportStop.objects.filter(bus_stop_id=stop.pk).update(
                    **carried, updated_at=timezone.now()
                )

                if calls:
                    # One entry for the lot: a rename is one act by one
                    # person, and a row per route would bury it.
                    audit.record(
                        action="transport.stops_followed_the_list",
                        module="transport",
                        entity_type="bus_stop",
                        entity_id=stop.pk,
                        school_id=stop.school_id,
                        new={"changed": sorted(carried), "route_ids": sorted({route for _, route in calls})},
                    )

        # Only a move changes the road. A rename moves nothing, and
        # recomputing every path for it would spend a key quota on nothing.
        if moved:
            for route_id in {route for _, route in TransportStop.objects.filter(
                bus_stop_id=stop.pk
            ).values_list("id", "route_id")}:
                route_paths.mark_stale(route_id)

        return cls.visible_to(actor).get(pk=stop.pk)

    @staticmethod
    def stored(stop: BusStop, field: str):
        """A stop's value as the form sends it, so "28.6200000" matches the
        Decimal in the column rather than looking like a change."""
        value = getattr(stop, field)

        return value if field not in ("latitude", "longitude") or value is None else decimal.Decimal(str(value))

    @staticmethod
    def routes_using(stop: BusStop) -> list[str]:
        """The routes that call at this stop, by name. Used to refuse a
        delete, and to say what a change is about to reach."""
        return list(
            TransportRoute.objects.filter(transportstop__bus_stop_id=stop.pk)
            .order_by("name")
            .values_list("name", flat=True)
            .distinct()
        )

    @classmethod
    def delete(cls, stop: BusStop) -> None:
        """A stop a route calls at stays. Deactivate it instead - the same
        rule the rest of transport follows, because a stop trips have called
        at is history somebody may need to read."""
        routes = cls.routes_using(stop)

        if routes:
            raise HasDependentRecords(
                f"{stop.name} is on {_named(routes)}. Take it off there first, or deactivate it instead."
            )

        audit.deleted("transport", stop)
        stop.delete()


def _a_call_at(stop: dict, places: dict) -> dict:
    """One route stop's columns, with the place's name and position copied
    from the school's list (docs/maps.md).

    Copied rather than read through: `transport_stops` is unique on
    (route, name), trips snapshot the name, and every screen that draws a
    route reads these columns. Keeping them in step with the list is S3's
    job; getting them right when the call is made is this one's.
    """
    stop = dict(stop)
    place = places.get(stop.get("bus_stop_id"))

    if place is None:
        return stop

    stop["name"] = place.name
    stop["latitude"] = place.latitude
    stop["longitude"] = place.longitude

    return stop


def _named(names: list[str]) -> str:
    """"Route A", "Route A and Route B", "Route A, Route B and Route C"."""
    if len(names) == 1:
        return names[0]

    return ", ".join(names[:-1]) + " and " + names[-1]


class TransportRouteService:
    @staticmethod
    def with_counts(routes):
        # `path_legs` is left out on purpose, and not only to save sending
        # it: counting with `distinct=True` groups by every selected column,
        # and PostgreSQL's `json` type has no equality operator, so a route
        # list carrying it fails outright with "could not identify an
        # equality operator for type json".
        #
        # When this was written no test could catch that: the test database
        # was built from the models, where Django's JSONField is `jsonb`. It is
        # now built by the migrations, with the real `json` column.
        #
        # Nothing reads the legs from here anyway: the path job and M3's
        # arrival estimate load the route on its own.
        return routes.defer("path_legs").select_related(
            "school", "vehicle", "driver", "attendant_user"
        ).annotate(
            stops_count=Count("transportstop", distinct=True),
            students_count=Count("studenttransportassignment", distinct=True),
        )

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        routes = SchoolScope.for_actor(actor).apply_to(TransportRoute.objects.all(), filters.get("school_id"))

        if filters.get("status"):
            routes = routes.filter(status=filters["status"])

        return cls.with_counts(routes).order_by("name", "id")

    @classmethod
    def detail(cls, route_id: int):
        route = cls.with_counts(TransportRoute.objects.filter(pk=route_id)).get()
        stops = list(cls.stops_of(route.pk))

        return route, stops

    @staticmethod
    def stops_of(route_id: int):
        return (
            TransportStop.objects.filter(route_id=route_id)
            .annotate(students_count=Count("studenttransportassignment"))
            .order_by("sequence_number")
        )

    @staticmethod
    def create(data: dict):
        """A route, and the stops drawn with it if there are any.

        One transaction, because a route built on a map is one thing
        somebody made: half of it saved would leave a route whose shape
        nobody chose, and the person would have to work out which stops
        made it before trying again (CLAUDE.md 9).
        """
        data = dict(data)
        stops = data.pop("stops", None) or []
        places = data.pop("places", None) or {}
        now = timezone.now()

        with transaction.atomic():
            route = TransportRoute.objects.create(
                **data, status=TransportStatus.ACTIVE, created_at=now, updated_at=now
            )
            audit.created("transport", route)

            # Insertion order does not matter: stops_of() reads them back by
            # sequence_number. Sorting here would be logic nothing can see,
            # which is the kind that rots.
            for stop in stops:
                made = TransportStop.objects.create(
                    **_a_call_at(stop, places),
                    route_id=route.pk,
                    school_id=route.school_id,
                    created_at=now,
                    updated_at=now,
                )
                audit.created("transport", made)

        # Once, not once per stop: the road is computed from the whole run.
        if stops:
            route_paths.mark_stale(route.pk)

        return route

    @staticmethod
    def update(route, data: dict):
        before = audit.fields_of(route)

        changed = [field for field, value in data.items() if getattr(route, field) != value]

        if changed:
            for field in changed:
                setattr(route, field, data[field])

            route.updated_at = timezone.now()
            route.save(update_fields=[*changed, "updated_at"])
            audit.updated("transport", route, before)

        return route

    @staticmethod
    def delete(route) -> None:
        if StudentTransportAssignment.objects.filter(route_id=route.pk).exists():
            raise HasDependentRecords("Students are still assigned to this route. Move them to another route first.")

        if TransportTrip.objects.filter(route_id=route.pk).exists():
            raise HasDependentRecords("This route has trip history and cannot be deleted. Deactivate it instead.")

        if FeeStructure.objects.filter(transport_route_id=route.pk).exists():
            raise HasDependentRecords("This route has a bus fee set up for it. Delete its fees first.")

        # Its stops go with it. The schema cascades this on its own; it is
        # spelled out anyway, in one transaction, so the delete does not
        # depend on a database rule nobody reading this code can see.
        with transaction.atomic():
            TransportStop.objects.filter(route_id=route.pk).delete()
            audit.deleted("transport", route)
            route.delete()

    @classmethod
    def add_stop(cls, route, data: dict, place=None):
        now = timezone.now()
        stop = TransportStop.objects.create(
            **_a_call_at(data, {} if place is None else {place.pk: place}),
            route_id=route.pk,
            school_id=route.school_id,
            created_at=now,
            updated_at=now,
        )
        audit.created("transport", stop)
        route_paths.mark_stale(route.pk)

        return cls.stops_of(route.pk).get(pk=stop.pk)

    @classmethod
    def update_stop(cls, stop, data: dict):
        before = audit.fields_of(stop)

        changed = [field for field, value in data.items() if cls.stored(stop, field) != value]

        if changed:
            for field in changed:
                setattr(stop, field, data[field])

            stop.updated_at = timezone.now()
            stop.save(update_fields=[*changed, "updated_at"])
            audit.updated("transport", stop, before)

            # Only when something that decides the road changed. Renaming a
            # stop or changing its pickup time moves nothing.
            if {"latitude", "longitude", "sequence_number"} & set(changed):
                route_paths.mark_stale(stop.route_id)

        return cls.stops_of(stop.route_id).get(pk=stop.pk)

    @staticmethod
    def stored(stop, field):
        """A stop's value as a form would send it, so "07:30" matches 07:30."""
        value = getattr(stop, field)

        return value.strftime("%H:%M") if field in ("pickup_time", "drop_time") and value else value

    @staticmethod
    def delete_stop(stop) -> None:
        if StudentTransportAssignment.objects.filter(transport_stop_id=stop.pk).exists():
            raise HasDependentRecords("Students are still assigned to this stop. Move them to another stop first.")

        # A stop that trips have used can still go: riders and timeline events
        # keep its name, and lose only the link. The real schema nulls those
        # links itself (ON DELETE SET NULL); it is done here as well, in one
        # transaction, because the test database has no such rule and a delete
        # that only works in production is not a tested one.
        with transaction.atomic():
            TransportTrip.objects.filter(current_stop_id=stop.pk).update(current_stop=None)
            TransportTripRider.objects.filter(stop_id=stop.pk).update(stop=None)
            TransportTripEvent.objects.filter(stop_id=stop.pk).update(stop=None)
            audit.deleted("transport", stop)
            route_id = stop.route_id
            stop.delete()

        route_paths.mark_stale(route_id)


class StudentTransportService:
    @staticmethod
    def assign(student, route, stop) -> None:
        # A child who has finished school rides no bus. Refused here rather
        # than in the form, because this is a fact about the student and not
        # about the request (docs/promotion.md).
        if student.status == StudentStatus.GRADUATED:
            raise StudentHasFinished(f"{student.name} has graduated and is no longer on the roll.")

        with transaction.atomic():
            vehicle = route.vehicle if route.vehicle_id else None

            # The student being moved is not counted against the seats: moving
            # them between the route's own stops always works.
            if vehicle is not None:
                others = StudentTransportAssignment.objects.filter(route_id=route.pk).exclude(student_id=student.pk).count()

                if others >= vehicle.capacity:
                    label = f"{vehicle.name} - {route.name}"
                    raise RouteCapacityFull(f"{label} is full - its vehicle seats {vehicle.capacity} students.")

            now = timezone.now()
            existing = StudentTransportAssignment.objects.filter(student_id=student.pk).first()
            before = audit.fields_of(existing) if existing is not None else None
            old_route_id = existing.route_id if existing is not None else None

            defaults = {"school_id": student.school_id, "route_id": route.pk, "transport_stop_id": stop.pk, "updated_at": now}

            if old_route_id is not None and old_route_id != route.pk:
                # A change of route: its fees are charged from today, the
                # school's today. A first route leaves it null - the joining
                # date counts (docs/fees.md, F2).
                defaults["route_since"] = SchoolClock.for_school(student.school_id).now().date()

            assignment, _ = StudentTransportAssignment.objects.update_or_create(
                student_id=student.pk,
                defaults=defaults,
                create_defaults={
                    "school_id": student.school_id, "route_id": route.pk, "transport_stop_id": stop.pk,
                    "created_at": now, "updated_at": now,
                },
            )

            if before is None:
                audit.created("transport", assignment)
            else:
                audit.updated("transport", assignment, before)

            # A new route, or a first one, changes the bus fee (docs/fees.md,
            # F2). Moving between the same route's stops does not.
            if old_route_id != route.pk:
                StudentTransportService.sync_fees(student, assignment.id, [old_route_id, route.pk])

    @staticmethod
    def unassign(student) -> None:
        with transaction.atomic():
            assignment = StudentTransportAssignment.objects.filter(student_id=student.pk).first()

            if assignment is not None:
                audit.deleted("transport", assignment)
                assignment_id, route_id = assignment.id, assignment.route_id
                assignment.delete()
                StudentTransportService.sync_fees(student, assignment_id, [route_id])

    @staticmethod
    def sync_fees(student, assignment_id: int, route_ids) -> None:
        """Reconciles the student in every running year with a published fee
        for the old or the new route, and audits it when that changed
        anything."""
        charged = FeeDueService.sync_route_change(student, route_ids)
        FeeDueService.audit(
            charged, entity_type="transport_assignment", entity_id=assignment_id, school_id=student.school_id
        )

    @staticmethod
    def students_on(route):
        return (
            StudentTransportAssignment.objects.filter(route_id=route.pk)
            .select_related("student__class_section__school_class", "transport_stop")
            # Two children called Aarav at the same stop are not unusual.
            .order_by("transport_stop__sequence_number", "student__first_name", "id")
        )



class TransportTripService:
    """Running a bus trip: start it, reach its stops, board and drop its
    riders, end or cancel it.

    Each step that changes state is re-checked under a row lock, because the
    person running it is tapping a phone on a moving bus: two taps on "Start",
    or a board racing an end, must not both get through.
    """

    LIST = ("route", "vehicle", "driver", "current_stop", "school")

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        trips = SchoolScope.for_actor(actor).apply_to(
            TransportTrip.objects.select_related(*cls.LIST).annotate(riders_count=Count("transporttriprider")),
            filters.get("school_id"),
        )

        if UserRole.is_crew(actor.role):
            trips = trips.filter(crew_routes(actor, "route__"))

        for field, column in (("route_id", "route_id"), ("date", "trip_date"), ("status", "status")):
            if filters.get(field):
                trips = trips.filter(**{column: filters[field]})

        # Stored to the second, and a school's buses leave together.
        return trips.order_by("-trip_date", "-started_at", "-id")

    @staticmethod
    def detail(trip_id: int) -> dict:
        trip = TransportTrip.objects.select_related(
            "route", "vehicle", "driver", "current_stop", "started_by", "school"
        ).get(pk=trip_id)

        return {
            "trip": trip,
            "riders": list(
                TransportTripRider.objects.filter(trip_id=trip.pk)
                .select_related("student__class_section__school_class")
                .order_by("stop_sequence_number", "id")
            ),
            "events": list(
                TransportTripEvent.objects.filter(trip_id=trip.pk).select_related("recorded_by").order_by("recorded_at", "id")
            ),
            "stops": list(TransportStop.objects.filter(route_id=trip.route_id).order_by("sequence_number")),
        }

    # A start sent late by a phone that had no signal (2.4): no further back
    # than a mark may be (TripSyncService.MAX_AGE), never ahead of now.
    LATE_START_LIMIT = dt.timedelta(hours=12)
    START_FUTURE_SLACK = dt.timedelta(minutes=2)

    @classmethod
    def start(cls, route, direction: str, actor: User, started_at: dt.datetime | None = None) -> int:
        # "Today" is the school's date. A 7am pickup in Kolkata happens on the
        # previous UTC day.
        clock = SchoolClock.for_school(route.school_id)
        today = clock.now().date()
        if started_at is not None:
            cls.assert_start_time(started_at, clock)
        vehicle = route.vehicle if route.vehicle_id else None
        driver = route.driver if route.driver_id else None

        if (
            route.status != TransportStatus.ACTIVE
            or vehicle is None or driver is None
            or vehicle.status != TransportStatus.ACTIVE or driver.status != TransportStatus.ACTIVE
        ):
            raise TripRule.route_not_ready(route.name)

        if not HolidayService.is_working_day(route.school_id, today):
            raise TripRule.non_working_day()

        cls.assert_route_is_free(route, direction, today)

        with transaction.atomic():
            # Two taps on "Start Trip" must not both get past the checks.
            TransportRoute.objects.select_for_update().filter(pk=route.pk).first()
            cls.assert_route_is_free(route, direction, today)

            now = timezone.now()
            trip = TransportTrip.objects.create(
                school_id=route.school_id, route_id=route.pk, vehicle_id=route.vehicle_id, driver_id=route.driver_id,
                trip_date=today, direction=direction, status=TripStatus.IN_PROGRESS,
                started_by_id=actor.id, started_at=started_at or now, created_at=now, updated_at=now,
            )
            audit.created("transport", trip, action="transport_trip.started")

            riders = [
                assignment
                for assignment in StudentTransportAssignment.objects.filter(route_id=route.pk)
                .select_related("student", "transport_stop")
                # In a fixed order, so riders' ids follow the assignments.
                .order_by("id")
                if assignment.student.status == StudentStatus.ACTIVE
            ]

            for assignment in riders:
                TransportTripRider.objects.create(
                    trip_id=trip.pk, student_id=assignment.student_id, stop_id=assignment.transport_stop_id,
                    stop_name=assignment.transport_stop.name, stop_sequence_number=assignment.transport_stop.sequence_number,
                    status=TripRiderStatus.PENDING, created_at=now, updated_at=now,
                )

            cls.record(
                trip, TripEventType.STARTED, actor, note=f"Trip started with {len(riders)} students expected",
                at=started_at,
            )

        return trip.pk

    @classmethod
    def assert_start_time(cls, started_at: dt.datetime, clock) -> None:
        """A late start is the school's today, not ahead of now, and recent:
        marks older than that are refused anyway, so a trip started earlier
        could hold nothing."""
        now = timezone.now()

        if started_at > now + cls.START_FUTURE_SLACK:
            raise TripRule("TRIP_START_IN_FUTURE", "The start time is ahead of the server's clock. Check the phone's time.")

        if started_at < now - cls.LATE_START_LIMIT or started_at.astimezone(clock.now().tzinfo).date() != clock.now().date():
            raise TripRule(
                "TRIP_START_TOO_OLD",
                "This trip was started too long ago to record now. Ask the transport office to record it.",
            )

    @staticmethod
    def assert_route_is_free(route, direction: str, today) -> None:
        if TransportTrip.objects.filter(route_id=route.pk, status=TripStatus.IN_PROGRESS).exists():
            raise TripRule.already_in_progress(route.name)

        # A drop takes home the children a pickup brought in, so the day's
        # pickup has to have happened first. Starting a drop on a morning
        # nobody drove would mark every child absent at the end of it, and
        # tell their guardians so (docs/driver-app.md).
        #
        # Started, not finished: a bus that is still out on its pickup may
        # legitimately be prepared for the drop, and the rule is about the
        # order of the day rather than the minute.
        if direction == TripDirection.DROP:
            # Any state, cancelled included: a cancelled pickup still means
            # the morning happened, and children who reached school another
            # way still have to get home. The rule is about a day where no
            # pickup was ever attempted.
            pickup = TransportTrip.objects.filter(
                route_id=route.pk, trip_date=today, direction=TripDirection.PICKUP
            ).exists()

            if not pickup:
                raise TripRule.pickup_first(route.name)

        already = (
            TransportTrip.objects.filter(route_id=route.pk, trip_date=today, direction=direction)
            .exclude(status=TripStatus.CANCELLED)
            .exists()
        )

        if already:
            raise TripRule.already_exists(route.name, direction)

    @staticmethod
    def locked(trip):
        return TransportTrip.objects.select_for_update().get(pk=trip.pk)

    @staticmethod
    def assert_in_progress(trip) -> None:
        if trip.status != TripStatus.IN_PROGRESS:
            raise TripRule.not_in_progress()

    @classmethod
    def reach_stop(cls, trip, stop, actor: User, occurred_at=None, client_id=None, auto: bool = False) -> None:
        """[auto]: the Driver app saw the bus within the school's distance of
        the stop and marked it itself (M7, 1.3) - the timeline says so."""
        cls.assert_in_progress(trip)

        with transaction.atomic():
            cls.assert_in_progress(cls.locked(trip))

            first_time = not TransportTripEvent.objects.filter(
                trip_id=trip.pk, type=TripEventType.STOP_REACHED, stop_id=stop.pk
            ).exists()

            trip.current_stop_id = stop.pk
            trip.updated_at = timezone.now()
            trip.save(update_fields=["current_stop", "updated_at"])

            cls.record(trip, TripEventType.STOP_REACHED, actor, stop=stop, at=occurred_at, client_id=client_id,
                       note="Reached automatically" if auto else None)

        # Once per stop per trip, however it was marked - the office and the
        # crew may both mark the same stop (M7).
        if first_time:
            cls.alert_at_stop(trip, stop, actor, occurred_at or timezone.now())

    @staticmethod
    def waiting_riders(trip, stop=None):
        """The children whose parents are still waiting on this bus: on a
        pickup, those not yet boarded (or marked absent); on a drop, those
        still aboard. With [stop], only that stop's."""
        status = TripRiderStatus.PENDING if trip.direction == TripDirection.PICKUP else TripRiderStatus.BOARDED
        riders = TransportTripRider.objects.filter(trip_id=trip.pk, status=status).select_related("student")

        return riders.filter(stop_id=stop.pk) if stop is not None else riders

    @classmethod
    def alert_at_stop(cls, trip, stop, actor: User, happened) -> int:
        """"The bus has reached your stop" to the parents waiting there - only
        where the school has turned it on (Transport settings, M7). Returns
        how many children's parents were told."""
        from . import modules

        if not modules.setting(trip.school_id, "transport", "at_stop_alert"):
            return 0

        told = 0
        for rider in cls.waiting_riders(trip, stop):
            notifications.notify_guardian(
                MessageEvent.TRANSPORT_AT_STOP,
                rider.student,
                {
                    "time": SchoolClock.for_school(trip.school_id).format(happened, TIME),
                    "stop_name": stop.name,
                    "vehicle_name": trip.vehicle.name,
                    "route_name": trip.route.name,
                    "date": dates.us(trip.trip_date),
                },
                actor,
            )
            told += 1

        return told

    @classmethod
    def report_delay(cls, trip, minutes: int, actor: User, at, client_id: str) -> int:
        """The crew's "Running late" (M7, 5.5): on the trip's timeline for the
        office, and to the parents still waiting on the route, on the
        school's transport-alert channels. Returns how many children's
        parents were told."""
        cls.assert_in_progress(trip)
        cls.record(trip, TripEventType.DELAY_REPORTED, actor, at=at, client_id=client_id,
                   note=f"Running about {minutes} minutes late")

        clock = SchoolClock.for_school(trip.school_id)
        told = 0

        for rider in cls.waiting_riders(trip):
            notifications.notify_guardian(
                MessageEvent.TRANSPORT_DELAY,
                rider.student,
                {
                    "minutes": str(minutes),
                    "time": clock.format(at, TIME),
                    "stop_name": rider.stop_name,
                    "vehicle_name": trip.vehicle.name,
                    "route_name": trip.route.name,
                    "direction": trip.direction,
                    "date": dates.us(trip.trip_date),
                },
                actor,
            )
            told += 1

        return told

    @classmethod
    def update_rider(cls, trip, student, status: str, actor: User, occurred_at=None, client_id=None) -> None:
        cls.assert_in_progress(trip)

        rider = TransportTripRider.objects.get(trip_id=trip.pk, student_id=student.pk)

        if not TripRiderStatus.can_become(rider.status, status):
            raise TripRule.invalid_rider_change(rider.status, status)

        with transaction.atomic():
            cls.assert_in_progress(cls.locked(trip))

            # Re-read under a lock: two quick taps must not board the same
            # student twice, or race a concurrent drop.
            rider = TransportTripRider.objects.select_for_update().get(pk=rider.pk)

            if not TripRiderStatus.can_become(rider.status, status):
                raise TripRule.invalid_rider_change(rider.status, status)

            now = timezone.now()
            # When it happened on the bus - which, for a mark made without
            # signal, is earlier than when it reached us.
            happened = occurred_at or now
            rider.status = status
            rider.boarded_at = happened if status == TripRiderStatus.BOARDED else rider.boarded_at
            rider.dropped_at = happened if status == TripRiderStatus.DROPPED else rider.dropped_at
            rider.updated_at = now
            rider.save(update_fields=["status", "boarded_at", "dropped_at", "updated_at"])

            current_stop = TransportStop.objects.filter(pk=trip.current_stop_id).first() if trip.current_stop_id else None
            cls.record(trip, status, actor, stop=current_stop, student=student, at=happened, client_id=client_id)

            cls.alert_guardian(trip, rider, status, student, actor, happened)

    @staticmethod
    def alert_guardian(trip, rider, status: str, student, actor: User, happened=None) -> None:
        event = {
            TripRiderStatus.BOARDED: MessageEvent.TRANSPORT_BOARDED,
            TripRiderStatus.DROPPED: MessageEvent.TRANSPORT_DROPPED,
            TripRiderStatus.ABSENT: MessageEvent.TRANSPORT_ABSENT,
        }[status]

        notifications.notify_guardian(
            event,
            student,
            {
                # The moment it happened, on the school's clock - the phone's
                # time for a mark sent late, so a delayed alert still says
                # when the child actually boarded.
                "time": SchoolClock.for_school(trip.school_id).format(happened or timezone.now(), TIME),
                "stop_name": rider.stop_name,
                "vehicle_name": trip.vehicle.name,
                "route_name": trip.route.name,
                "direction": trip.direction,
                "date": dates.us(trip.trip_date),
            },
            actor,
        )

    @classmethod
    def end(cls, trip, actor: User, occurred_at=None, client_id=None) -> None:
        before = audit.fields_of(trip)

        cls.assert_in_progress(trip)
        cls.assert_nobody_on_board(trip)

        with transaction.atomic():
            cls.assert_in_progress(cls.locked(trip))
            # Somebody may have boarded between the check above and here.
            cls.assert_nobody_on_board(trip, lock=True)

            now = timezone.now()
            marked_absent = TransportTripRider.objects.filter(
                trip_id=trip.pk, status=TripRiderStatus.PENDING
            ).update(status=TripRiderStatus.ABSENT, updated_at=now)

            trip.status = TripStatus.COMPLETED
            trip.ended_at = occurred_at or now
            trip.updated_at = now
            trip.save(update_fields=["status", "ended_at", "updated_at"])
            audit.updated("transport", trip, before, action="transport_trip.completed")

            note = f"Trip completed; {marked_absent} marked absent" if marked_absent > 0 else "Trip completed"
            cls.record(trip, TripEventType.COMPLETED, actor, note=note, at=occurred_at, client_id=client_id)

    @classmethod
    def cancel(cls, trip, actor: User) -> None:
        before = audit.fields_of(trip)

        cls.assert_in_progress(trip)

        with transaction.atomic():
            cls.assert_in_progress(cls.locked(trip))

            now = timezone.now()
            trip.status = TripStatus.CANCELLED
            trip.ended_at = now
            trip.updated_at = now
            trip.save(update_fields=["status", "ended_at", "updated_at"])
            audit.updated("transport", trip, before, action="transport_trip.cancelled")

            cls.record(trip, TripEventType.CANCELLED, actor, note="Trip cancelled")

    # How recent a left-open trip has to be for anybody to be told. Two
    # days covers "last night" including a weekend morning.
    ALERT_ABOUT = dt.timedelta(days=2)

    @classmethod
    def close_left_open(cls, now=None) -> dict:
        """Closes trips still running after their own day has ended, and
        tells the school (docs/driver-app.md).

        A crew member who forgets to end a trip blocks the next morning's
        run: the route already has one in progress, and only the office can
        clear it. The driver finds this out in a yard at six, which is the
        worst possible moment and the wrong person to find out.

        **Cancelled rather than ended.** Ending marks everyone who never
        boarded as absent and tells their guardians - at two in the morning,
        about a trip nobody watched, that would be inventing a fact and
        texting it to parents. A cancelled trip says only what is true: it
        was running, nobody closed it, and the school should look.

        Each school's own midnight: a school in Dubai and one in Mumbai end
        their days ninety minutes apart, and a trip is late only by its own
        school's clock.
        """
        now = now or timezone.now()
        closed, told = 0, 0

        running = TransportTrip.objects.select_related(
            "school", "route", "vehicle", "started_by"
        ).filter(status=TripStatus.IN_PROGRESS)

        for trip in running:
            clock = SchoolClock.for_school(trip.school)
            ended_at = clock.end_of_day_utc(trip.trip_date)

            # Still its own day where the bus is: leave it alone.

            if now <= ended_at:
                continue

            on_board = TransportTripRider.objects.filter(
                trip_id=trip.pk, status=TripRiderStatus.BOARDED
            ).count()

            cls.close_one(trip, ended_at, on_board)
            closed += 1

            # Only about last night. The first run after this ships finds
            # every trip anybody ever left open - in one dev database, 196
            # of them - and telling a manager about a bus from March is not
            # an alert, it is a flood that teaches people to ignore the
            # ones that matter. Old ones are still closed, and still
            # audited; nobody is asked to look into them.
            if now - ended_at <= cls.ALERT_ABOUT:
                told += cls.tell_the_school(trip, on_board, clock)

        return {"closed": closed, "alerts": told}

    @classmethod
    def close_one(cls, trip, ended_at, on_board: int) -> None:
        before = audit.fields_of(trip)

        with transaction.atomic():
            trip.status = TripStatus.CANCELLED
            # The end of its own day, not the moment the job happened to
            # run: the record should not claim the bus was out until 2am.
            trip.ended_at = ended_at
            trip.updated_at = timezone.now()
            trip.save(update_fields=["status", "ended_at", "updated_at"])

            audit.record(
                action="transport_trip.closed_automatically",
                module="transport",
                entity_type="transport_trip",
                entity_id=trip.pk,
                school_id=trip.school_id,
                old=before,
                new={"status": trip.status, "on_board": on_board},
            )

            # Attributed to whoever started it: nobody else was there, and
            # the column cannot be empty. The note says it was not them.
            cls.record(
                trip,
                TripEventType.CANCELLED,
                trip.started_by,
                note="Closed automatically: the trip was still running at the end of the day.",
            )

    @classmethod
    def raise_sos(cls, trip, actor: User, at, client_id: str) -> int:
        """The crew asked the school for help from the road.

        It changes nothing about the trip: the bus keeps running, the
        children stay marked, and nothing is cancelled. Somebody on a road
        wanted a person, not a state machine (docs/driver-app.md, D5.2).

        Returns how many people were told, which is what the phone shows.
        """
        cls.record(trip, TripEventType.SOS, actor, at=at, client_id=client_id,
                   note="SOS raised from the bus")

        audit.record(action="transport_trip.sos", module="transport", entity_type="transport_trip",
                     entity_id=trip.pk, school_id=trip.school_id,
                     new={"raised_by": actor.id, "occurred_at": at.isoformat()})

        return cls.alert_sos(trip, actor, at)

    @staticmethod
    def alert_sos(trip, actor: User, at) -> int:
        """Everybody at the school who could act on it, and their number for
        the crew is in the message - an alert that cannot be answered is not
        an alert."""
        clock = SchoolClock.for_school(trip.school)
        on_board = TransportTripRider.objects.filter(trip_id=trip.pk, status=TripRiderStatus.BOARDED).count()

        # Both, not one or the other: an SOS is the case where the manager's
        # phone being off must not be the end of it.
        people = list(
            User.objects.filter(
                school_id=trip.school_id,
                role__in=(UserRole.TRANSPORT_MANAGER, UserRole.SCHOOL_ADMIN),
                status=UserStatus.ACTIVE,
            )
        )

        for person in people:
            notifications.notify_staff(
                MessageEvent.TRIP_SOS,
                person,
                {
                    "route_name": trip.route.name,
                    "vehicle_name": trip.vehicle.name if trip.vehicle_id else "no vehicle on record",
                    "direction": trip.direction,
                    "time": clock.format(at, DATE_TIME),
                    "crew_name": actor.name,
                    "crew_mobile": actor.mobile or "no number on record",
                    "on_board": str(on_board),
                },
                subject=f"SOS from {trip.route.name}",
            )

        return len(people)

    @staticmethod
    def tell_the_school(trip, on_board: int, clock) -> int:
        """The transport managers, or the admins where a school has none -
        an alert nobody receives is not an alert."""
        people = list(
            User.objects.filter(
                school_id=trip.school_id, role=UserRole.TRANSPORT_MANAGER, status=UserStatus.ACTIVE
            )
        ) or list(
            User.objects.filter(
                school_id=trip.school_id, role=UserRole.SCHOOL_ADMIN, status=UserStatus.ACTIVE
            )
        )

        for person in people:
            notifications.notify_staff(
                MessageEvent.TRIP_LEFT_OPEN,
                person,
                {
                    "route_name": trip.route.name,
                    "vehicle_name": trip.vehicle.name,
                    "direction": trip.direction,
                    "date": dates.us(trip.trip_date),
                    "started_by": trip.started_by.name,
                    "on_board": str(on_board),
                },
                subject=f"{trip.route.name}: a trip was left open",
            )

        return len(people)

    @staticmethod
    def assert_nobody_on_board(trip, lock: bool = False) -> None:
        riders = TransportTripRider.objects.filter(trip_id=trip.pk, status=TripRiderStatus.BOARDED)

        # Rows read and counted under the lock, not a locked count: PostgreSQL
        # refuses FOR UPDATE on an aggregate.
        on_board = len(riders.select_for_update().values_list("id", flat=True)) if lock else riders.count()

        if on_board > 0:
            raise TripRule.riders_on_board(on_board)

    @staticmethod
    def record(trip, event_type: str, actor: User, stop=None, student=None, note=None, at=None, client_id=None) -> None:
        now = timezone.now()

        TransportTripEvent.objects.create(
            school_id=trip.school_id, trip_id=trip.pk, type=event_type,
            stop_id=stop.pk if stop else None, stop_name=stop.name if stop else None,
            student_id=student.pk if student else None, student_name=student.name if student else None,
            # When it happened on the bus; created_at keeps when it arrived.
            recorded_by_id=actor.id, recorded_at=at or now, note=note, client_id=client_id,
            created_at=now, updated_at=now,
        )



SEND_PASSWORD_RESET = "password_reset_link"
WELCOME_SCHOOL_ADMIN = "school_admin_welcome"
WELCOME_SCHOOL = "school_welcome"


class PasswordResetService:
    """Laravel's password broker, over the same table, so a link either
    backend sends is one either backend honours.

    The email itself goes on the queue with only the user's id in the job -
    the token is made when the job runs, and never sits in a queue row. That
    also keeps the endpoint equally quick whether or not the address has an
    account, which a send inside the request would not.
    """

    @staticmethod
    def request_link(email: str) -> None:
        user = User.objects.filter(email=email).only("id").first()

        if user is not None:
            queue.push(SEND_PASSWORD_RESET, {"user_id": user.id})

    @staticmethod
    def reset(email: str, token: str, password: str) -> bool:
        from django.conf import settings

        user = User.objects.filter(email=email).first()

        if user is None:
            return False

        row = PasswordResetToken.objects.filter(email=user.email).first()
        expires = settings.PASSWORD_RESET_EXPIRE_MINUTES

        if (
            row is None
            or row.created_at is None
            or row.created_at + dt.timedelta(minutes=expires) < timezone.now()
            or not hashing.check(token, row.token)
        ):
            return False

        with transaction.atomic():
            # Choosing a password is choosing a password, however the account
            # got here - an imported employee who uses the link is no longer
            # asked to change it again.
            user.password = hashing.make(password)
            user.must_change_password = False
            # Proving you own the address is as good as an administrator's
            # unlock: a locked-out person's way back in is this link.
            user.failed_login_attempts = 0
            user.locked_until = None
            user.updated_at = timezone.now()
            user.save(update_fields=["password", "must_change_password", "failed_login_attempts", "locked_until",
                                     "updated_at"])

            # Every session ends, and the link is spent.
            tokens.revoke_all(user)
            PasswordResetToken.objects.filter(email=user.email).delete()
            AuthService._record(user, "user.password_reset")

        return True


class StaffProfileService:
    """Teachers and other staff: the login and the employment record together.

    The Add Employee screen is one form and this is why - a login with no
    employment record is invisible to Attendance and Leave, and a profile with
    no login is somebody on a roster who cannot sign in.
    """

    WITH = ("user", "school", "department", "driver")

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        staff = StaffProfile.objects.select_related(*cls.WITH)

        staff = SchoolScope.for_actor(actor).apply_to(staff, filters.get("school_id"))

        # Never the placeholder profile a School Admin account gets so it can
        # use Leave and Staff Attendance (see UserService.create). This list
        # is real employment records only - the ones Add Employee produces.
        staff = staff.exclude(user__role=UserRole.SCHOOL_ADMIN)

        if filters.get("department_id"):
            staff = staff.filter(department_id=filters["department_id"])

        # Whoever is not allowed the roster reads the bus crew only - the
        # Transport Manager's list (StaffProfilePolicy).
        from .policies import permitted

        if not permitted(actor, "staff"):
            staff = staff.filter(user__role__in=(UserRole.DRIVER, UserRole.BUS_ATTENDANT))

        # One role, or several separated by commas: the Crew screen asks
        # for drivers and attendants in one page.
        if filters.get("role"):
            staff = staff.filter(user__role__in=[r.strip() for r in str(filters["role"]).split(",") if r.strip()])

        if filters.get("status"):
            staff = staff.filter(user__status=filters["status"])

        search = filters.get("search")

        if search:
            # icontains on both databases - see StudentService for why a bare
            # LIKE cannot be trusted across the two.
            staff = staff.filter(
                Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
                | Q(user__email__icontains=search)
            )

        # `employee_id` is unique within a school but not across them, so a
        # Super Admin's roster ties - EMP-001 exists at every school.
        return staff.order_by("employee_id", "id")

    @staticmethod
    def classes_taught_by(user_ids) -> dict:
        """Which classes each of these people is class teacher of.

        One query for a whole page. The value is what the screen shows -
        "Grade 8 A" - rather than ids the client would have to join itself.
        """
        taught: dict[int, list[str]] = {}

        for section in ClassSection.objects.select_related("school_class").filter(
            class_teacher_id__in=list(user_ids)
        ).order_by("school_class__name", "name"):
            label = f"{section.school_class.name} {section.name}".strip()
            taught.setdefault(section.class_teacher_id, []).append(label)

        return taught

    @staticmethod
    def create_employee(user_data: dict, profile_data: dict, actor: User) -> StaffProfile:
        """Both rows, in one transaction. Half an employee is not a state the
        product has a screen for."""
        with transaction.atomic():
            user = UserService.create(actor, user_data)
            now = timezone.now()

            profile = StaffProfile.objects.create(
                user_id=user.id,
                # Always the account's own school, resolved by UserService
                # above - never re-derived from client input here.
                school_id=user.school_id,
                employee_id=profile_data["employee_id"],
                biometric_user_id=profile_data.get("biometric_user_id"),
                department_id=profile_data.get("department_id"),
                designation=profile_data.get("designation"),
                joining_date=profile_data["joining_date"],
                address=profile_data.get("address"),
                created_at=now,
                updated_at=now,
            )

            punches.attach_waiting(profile)
            audit.created("staff", profile)

            # A driver is also a licence record, created in the same
            # transaction and linked to the person, so the route picker,
            # the trip and the licence warning all find one driver.
            if user.role == UserRole.DRIVER:
                driver = Driver.objects.create(
                    school_id=user.school_id,
                    name=user.name,
                    mobile=user.mobile,
                    licence_number=profile_data["licence_number"],
                    licence_expiry=profile_data.get("licence_expiry"),
                    status=TransportStatus.ACTIVE,
                    staff_profile=profile,
                    created_at=now,
                    updated_at=now,
                )
                audit.created("transport", driver)

            return profile

    @staticmethod
    def update(profile: StaffProfile, data: dict) -> StaffProfile:
        before = audit.fields_of(profile)
        was_enrolled_as = profile.biometric_user_id

        data = dict(data)
        licence = {field: data.pop(field) for field in ("licence_number", "licence_expiry") if field in data}

        for field, value in data.items():
            setattr(profile, field, value)

        profile.updated_at = timezone.now()
        profile.save()
        audit.updated("staff", profile, before)

        driver = getattr(profile, "driver", None) if licence else None
        if driver is not None:
            was = audit.fields_of(driver)
            for field, value in licence.items():
                setattr(driver, field, value)
            driver.updated_at = profile.updated_at
            driver.save()
            audit.updated("transport", driver, was)

        # Enrolling somebody has to reach backwards. Punches that arrived
        # while the id was unmapped would otherwise stay unattached for ever,
        # and those days' registers could only be fixed by re-uploading the
        # file (school/punches.py). An id corrected lets go of the punches it
        # wrongly claimed, by the same argument.
        if profile.biometric_user_id != was_enrolled_as:
            punches.detach(profile, was_enrolled_as)
            punches.attach_waiting(profile)

        return profile


class PaymentService:
    """Payments a school has made to the platform.

    Not a subscription system and not an accounting one (CLAUDE.md rule 4):
    this records money that arrived. No plans, no renewals, and nothing here
    decides whether a school can use the product.
    """

    WITH = ("school", "created_by")

    @classmethod
    def visible_to(cls, filters: dict):
        # No SchoolScope: only a Super Admin reaches payments at all, and a
        # Super Admin is unrestricted. The school filter is an ordinary filter
        # rather than a scope narrowing.
        payments = Payment.objects.select_related(*cls.WITH).prefetch_related("items")

        for field in ("school_id", "status"):
            if filters.get(field):
                payments = payments.filter(**{field: filters[field]})

        # A payment is of a type when any of its services is.
        if filters.get("payment_type"):
            payments = payments.filter(
                id__in=PaymentItem.objects.filter(service=filters["payment_type"]).values("payment_id")
            )

        # Newest first, and already deterministic - `id` breaks the tie.
        return payments.order_by("-payment_date", "-id")

    @classmethod
    def create(cls, data: dict, actor: User) -> Payment:
        data = dict(data)
        school = School.objects.get(pk=data["school_id"])

        # The sum of the services plus their tax, never a figure the client sent.
        lines = data["items"]
        subtotal = payment_items.total_of(lines)
        rate = data.get("tax_rate") or Decimal("0")
        tax = payment_items.tax_on(subtotal, rate)
        total = subtotal + tax
        paid = money.paid_amount_for(data, total)
        now = timezone.now()

        with transaction.atomic():
            payment = Payment.objects.create(
                school_id=school.id,
                # The first service, so a reader that knows only one still
                # has a value; the lines are the full story.
                payment_type=lines[0]["service"],
                amount=total,
                tax_rate=rate,
                tax_amount=tax,
                paid_amount=paid,
                # Derived from the figures rather than taken at face value, so
                # a payment can never read "Paid" with a balance outstanding.
                status=money.status_for(total, paid, data.get("status")),
                # Never trusted from the client - always the owning school's
                # currency at the moment of payment (CLAUDE.md rule 5).
                currency_code=school.currency_code,
                payment_date=data["payment_date"],
                payment_mode=data["payment_mode"],
                reference_number=data.get("reference_number"),
                notes=data.get("notes"),
                created_by_id=actor.id,
                created_at=now,
                updated_at=now,
            )
            payment_items.write(payment, lines)
            audit.record(
                action="payment.created", module="payments", entity_type="payment", entity_id=payment.id,
                school_id=payment.school_id,
                new={**audit.fields_of(payment), "items": payment_items.described(payment.items.all())},
            )

            # The school's agent earns on it, if the school has one
            # (docs/agents.md) - committed with the payment or not at all.
            from .agents.commission import CommissionService

            CommissionService.sync(payment)

            cls.send_receipt(payment)

        return payment

    @classmethod
    def update(cls, payment: Payment, data: dict) -> Payment:
        data = dict(data)
        audited = audit.fields_of(payment)
        lines_before = payment_items.described(payment.items.all())

        # New lines replace the old ones; none sent leaves them, and the total,
        # as they were.
        lines = data.pop("items", None)
        rate = data.pop("tax_rate", None)

        # New lines or a new rate work the tax and the total out again;
        # neither leaves them as they were.
        if lines or rate is not None:
            subtotal = payment_items.total_of(lines) if lines else money.amount(payment.amount - payment.tax_amount)
            rate = rate if rate is not None else money.amount(payment.tax_rate)
            tax = payment_items.tax_on(subtotal, rate)
            total = subtotal + tax
        else:
            rate, tax = payment.tax_rate, payment.tax_amount
            total = money.amount(payment.amount)

        paid = money.paid_amount_for(data, total, fallback=money.amount(payment.paid_amount))

        before = (money.amount(payment.amount), money.amount(payment.paid_amount), payment.status, lines_before)

        with transaction.atomic():
            for field, value in data.items():
                setattr(payment, field, value)

            if lines:
                payment_items.write(payment, lines)
                payment.payment_type = lines[0]["service"]

            payment.amount = total
            payment.tax_rate = rate
            payment.tax_amount = tax
            payment.paid_amount = paid
            payment.status = money.status_for(total, paid, data.get("status"))
            payment.updated_at = timezone.now()
            payment.save()

            lines_after = payment_items.described(payment.items.all())
            logged = audit.updated("payments", payment, audited)

            # The services are not a column, so a change to them is added to
            # the same entry - or written on its own when nothing else moved.
            if lines_after != lines_before:
                if logged is not None:
                    logged.old_values = {**(logged.old_values or {}), "items": lines_before}
                    logged.new_values = {**(logged.new_values or {}), "items": lines_after}
                    logged.save(update_fields=["old_values", "new_values"])
                else:
                    audit.record(
                        action="payment.updated", module="payments", entity_type="payment", entity_id=payment.id,
                        school_id=payment.school_id, old={"items": lines_before}, new={"items": lines_after},
                    )

            after = (payment.amount, payment.paid_amount, payment.status, lines_after)

            # More received, less, or cancelled: the agent's commission follows.
            from .agents.commission import CommissionService

            CommissionService.sync(payment)

            # Only when the money or the standing changed. Re-sending a receipt
            # because somebody corrected a reference number would be noise.
            if before != after:
                cls.send_receipt(payment)

        return payment

    @staticmethod
    def send_receipt(payment: Payment) -> None:
        """Queues the receipt email.

        Queued, not sent: rendering a PDF and talking to an SMTP server has no
        business holding up the person recording the payment, and a mail
        server being down must never be why a payment fails to save.

        The row is written inside the caller's transaction, so the job exists
        if and only if the payment it is about was committed.
        """
        queue.push(jobs.SEND_PAYMENT_RECEIPT, {"payment_id": payment.id})

    @staticmethod
    def collection_summary() -> dict:
        """Totals for the payments dashboard.

        **Every figure is grouped by currency and never summed across them**
        (CLAUDE.md rule 5). This is a recording system, not a forex one, and a
        single blended total would be a number that is true in no currency.
        """
        platform_now = SchoolClock.platform().now()

        # Collected means money that actually arrived, so it sums paid_amount
        # and counts a part-payment for the part that was paid. Summing
        # `amount` over settled rows only would miss those entirely.
        def collected():
            return (
                Payment.objects.exclude(status=PaymentStatus.CANCELLED)
                .values("currency_code")
                .annotate(total=Sum("paid_amount"))
                .filter(total__gt=0)
                .order_by("currency_code")
            )

        monthly = collected().filter(
            # Cross-school totals belong to no single school, so "this month"
            # is the platform's month.
            payment_date__year=platform_now.year,
            payment_date__month=platform_now.month,
        )

        # Outstanding is what is still owed, which includes the unpaid part of
        # a partial payment - not only the rows nobody has paid at all.
        outstanding = Payment.objects.filter(
            status__in=[PaymentStatus.PENDING, PaymentStatus.PARTIAL]
        )

        by_currency = (
            outstanding.values("currency_code")
            .annotate(total=Sum(F("amount") - F("paid_amount")))
            .filter(total__gt=0)
            .order_by("currency_code")
        )

        return {
            "total_by_currency": [as_total(row) for row in collected()],
            "monthly_by_currency": [as_total(row) for row in monthly],
            "pending_by_currency": [as_total(row) for row in by_currency],
            "pending_count": outstanding.count(),
        }


def as_total(row: dict) -> dict:
    """One currency's total, as a string. See payment_resource for why."""
    return {"currency_code": row["currency_code"], "total": str(money.amount(row["total"]))}


class PeriodService:
    """The school day's shape. Not paginated - a school has eight or nine
    periods, and paging a list that short would be a control nobody uses."""

    @staticmethod
    def visible_to(actor: User, filters: dict):
        periods = Period.objects.all()

        periods = SchoolScope.for_actor(actor).apply_to(periods, filters.get("school_id"))

        return periods.order_by("period_number", "id")

    @staticmethod
    def create(data: dict, actor: User) -> Period:
        data = dict(data)
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        now = timezone.now()

        period = Period.objects.create(
            school_id=school_id,
            period_number=data["period_number"],
            # `full` when nobody says, which is every period that existed
            # before half days did (school/week.py).
            day_shape=data.get("day_shape") or week.FULL_DAY,
            start_time=data["start_time"],
            end_time=data["end_time"],
            created_at=now,
            updated_at=now,
        )

        audit.created("timetable", period)

        return period

    @staticmethod
    def update(period: Period, data: dict) -> Period:
        before = audit.fields_of(period)

        for field, value in data.items():
            setattr(period, field, value)

        period.updated_at = timezone.now()
        period.save()
        audit.updated("timetable", period, before)

        return period

    @staticmethod
    def delete(period: Period) -> None:
        if TimetableEntry.objects.filter(period_id=period.id).exists():
            raise HasDependentRecords(
                "This period still has timetable entries scheduled against it. "
                "Remove them first."
            )

        audit.deleted("timetable", period)
        period.delete()


class BreakService:
    """Breaks in the school day (school/school_breaks.py). Not paginated - a
    school has two or three."""

    @staticmethod
    def visible_to(actor: User, filters: dict):
        found = SchoolScope.for_actor(actor).apply_to(SchoolBreak.objects.all(), filters.get("school_id"))

        return found.order_by("day_shape", "start_time", "id")

    @staticmethod
    def create(data: dict, actor: User) -> SchoolBreak:
        data = dict(data)
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        shape = data.get("day_shape") or week.FULL_DAY
        now = timezone.now()

        with transaction.atomic():
            if data.get("make_room"):
                school_breaks.make_room(school_id, shape, data["start_time"], data["end_time"])

            created = SchoolBreak.objects.create(
                school_id=school_id,
                day_shape=shape,
                name=data["name"],
                start_time=data["start_time"],
                end_time=data["end_time"],
                created_at=now,
                updated_at=now,
            )
            audit.created("timetable", created)

        return created

    @staticmethod
    def update(record: SchoolBreak, data: dict) -> SchoolBreak:
        data = dict(data)
        make_room = data.pop("make_room", False)
        before = audit.fields_of(record)

        with transaction.atomic():
            if make_room:
                school_breaks.make_room(
                    record.school_id, data.get("day_shape", record.day_shape), data["start_time"], data["end_time"],
                    ignoring=record.pk,
                )

            for field, value in data.items():
                setattr(record, field, value)

            record.updated_at = timezone.now()
            record.save()
            audit.updated("timetable", record, before)

        return record

    @staticmethod
    def delete(record: SchoolBreak) -> None:
        audit.deleted("timetable", record)
        record.delete()


class BiometricDeviceService:
    """The fingerprint readers a school has (docs/biometric.md, B1)."""

    @staticmethod
    def visible_to(actor: User, filters: dict | None = None):
        devices = SchoolScope.for_actor(actor).apply_to(
            BiometricDevice.objects.select_related("school")
        )
        filters = filters or {}

        if filters.get("school_id"):
            devices = devices.filter(school_id=filters["school_id"])

        if filters.get("status"):
            devices = devices.filter(status=filters["status"])

        if filters.get("q"):
            like = f"%{filters['q']}%"
            devices = devices.filter(
                Q(name__ilike=like) | Q(serial_number__ilike=like) | Q(location__ilike=like)
            )

        # The ones that have never spoken first: a device registered and
        # never heard from is the one somebody has to go and look at.
        return devices.order_by(F("last_seen_at").asc(nulls_first=True), "name", "id")

    @staticmethod
    def create(data: dict, actor: User) -> BiometricDevice:
        data = dict(data)
        # An empty key is no key, not an empty string: the push endpoint
        # asks "is one set?", and "" would answer yes and refuse every
        # device that cannot send one.
        if "push_key" in data:
            data["push_key"] = (data["push_key"] or "").strip() or None

        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        now = timezone.now()

        device = BiometricDevice.objects.create(
            school_id=school_id,
            status=TransportStatus.ACTIVE,
            created_at=now,
            updated_at=now,
            **data,
        )

        audit.created("biometric", device)

        return device

    @staticmethod
    def update(device: BiometricDevice, data: dict) -> BiometricDevice:
        before = audit.fields_of(device)
        data = dict(data)

        if "push_key" in data:
            data["push_key"] = (data["push_key"] or "").strip() or None

        for field, value in data.items():
            setattr(device, field, value)

        device.updated_at = timezone.now()
        device.save()
        audit.updated("biometric", device, before)

        return device

    @staticmethod
    def delete(device: BiometricDevice) -> None:
        """Removing a device it never heard from is tidying up; removing one
        that has spoken would orphan its punches, which B2 has to settle
        before this becomes more than a registry."""
        audit.deleted("biometric", device)
        device.delete()


class BiometricPunchService:
    """The device log (docs/biometric.md, B2). Reading it; writing is
    school/punches.py, which the upload and the device endpoint share."""

    @staticmethod
    def visible_to(actor: User, filters: dict | None = None):
        found = SchoolScope.for_actor(actor).apply_to(
            BiometricPunch.objects.select_related("device", "staff_profile__user")
        )
        filters = filters or {}

        if filters.get("school_id"):
            found = found.filter(school_id=filters["school_id"])

        if filters.get("date"):
            found = found.filter(local_date=filters["date"])

        if filters.get("from"):
            found = found.filter(local_date__gte=filters["from"])

        if filters.get("to"):
            found = found.filter(local_date__lte=filters["to"])

        # The ones nobody can attribute, which is the only reason this screen
        # needs a filter at all: they are the work it exists to surface.
        if filters.get("unmatched") in ("1", "true", True):
            found = found.filter(staff_profile__isnull=True)

        if filters.get("q"):
            like = f"%{filters['q']}%"
            found = found.filter(
                Q(biometric_user_id__ilike=like)
                | Q(staff_profile__user__first_name__ilike=like)
                | Q(staff_profile__user__last_name__ilike=like)
                | Q(staff_profile__employee_id__ilike=like)
            )

        # Newest first: somebody opening this has just uploaded something, or
        # is looking at today.
        return found.order_by("-punched_at", "-id")

    @staticmethod
    def unmatched_count(actor: User, filters: dict | None = None) -> int:
        """How many punches nobody can attribute, under the same filters.

        Beside the list rather than inside it, because "none on this page"
        and "none at all" are different answers and a page of twenty cannot
        tell them apart.
        """
        narrowed = dict(filters or {})
        narrowed["unmatched"] = True

        return BiometricPunchService.visible_to(actor, narrowed).count()


class HolidayService:
    """The school holiday calendar.

    The working-day questions every date-driven module asks of it - is this a
    working day, which dates in a range are - arrive with the modules that ask
    them, in M10. What is here is the calendar itself.
    """

    @staticmethod
    def visible_to(actor: User, filters: dict):
        holidays = Holiday.objects.select_related("school")

        holidays = SchoolScope.for_actor(actor).apply_to(holidays, filters.get("school_id"))

        # A range filter that overlaps, not one that contains: a holiday
        # running across the boundary of the window is still in the window.
        if filters.get("date_from"):
            holidays = holidays.filter(end_date__gte=filters["date_from"])

        if filters.get("date_to"):
            holidays = holidays.filter(start_date__lte=filters["date_to"])

        return holidays.order_by("start_date", "id")

    @classmethod
    def create(cls, data: dict, actor: User) -> Holiday:
        data = dict(data)
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))

        cls._assert_no_overlap(school_id, data["start_date"], data["end_date"])

        now = timezone.now()

        holiday = Holiday.objects.create(
            school_id=school_id,
            name=data["name"],
            type=data["type"],
            start_date=data["start_date"],
            end_date=data["end_date"],
            created_at=now,
            updated_at=now,
        )

        audit.created("holidays", holiday)

        return holiday

    @classmethod
    def update(cls, holiday: Holiday, data: dict) -> Holiday:
        before = audit.fields_of(holiday)

        start = data.get("start_date", holiday.start_date)
        end = data.get("end_date", holiday.end_date)

        cls._assert_no_overlap(holiday.school_id, start, end, ignoring=holiday.pk)

        for field, value in data.items():
            setattr(holiday, field, value)

        holiday.updated_at = timezone.now()
        holiday.save()
        audit.updated("holidays", holiday, before)

        return holiday

    @staticmethod
    def delete(holiday: Holiday) -> None:
        audit.deleted("holidays", holiday)
        holiday.delete()

    @staticmethod
    def affected_records(holiday: Holiday) -> dict:
        """The day's records that now sit on a non-working day.

        A holiday declared after the fact is a legitimate correction - a
        strike day, a closure nobody knew about on the morning. What is not
        legitimate is doing it silently: those records stop counting towards
        every working-day figure in the product, so whoever declared it is
        told how many there are and can go and clear them.
        """
        between = (holiday.start_date, holiday.end_date)

        return {
            "attendance": Attendance.objects.filter(
                school_id=holiday.school_id, attendance_date__range=between
            ).count(),
            "staff_attendance": StaffAttendance.objects.filter(
                school_id=holiday.school_id, attendance_date__range=between
            ).count(),
            "teaching_reports": DailyTeachingReport.objects.filter(
                school_id=holiday.school_id, report_date__range=between
            ).count(),
        }

    # -- the working-day questions every date-driven module asks ----------
    #
    # A working day is a day the school runs that no holiday covers. Both
    # halves matter: every working-day figure in the product excludes both,
    # so a register nobody's percentage counts is worse than none.
    #
    # **The week belongs to the school** (docs/holidays.md). It was Monday to
    # Friday everywhere until this column existed, which was wrong for every
    # school that runs Sunday to Thursday or six days - attendance refused on
    # their own working days and every rate computed against a week they do
    # not keep.

    @staticmethod
    def holiday_on(school_id: int, date):
        return Holiday.objects.filter(
            school_id=school_id, start_date__lte=date, end_date__gte=date
        ).first()

    @classmethod
    def is_working_day(cls, school_id: int, date) -> bool:
        return bool(cls.working_dates(school_id, date, date))

    @classmethod
    def working_dates(cls, school_id: int, start, end) -> list:
        """Every working date from `start` to `end` inclusive, in order.

        Empty when `start` is after `end`, rather than an error: a report for
        a range nobody has chosen yet asks this before it has both ends.
        """
        start = as_date(start)
        end = as_date(end)

        if start > end:
            return []

        holidays = list(
            Holiday.objects.filter(
                school_id=school_id, start_date__lte=end, end_date__gte=start
            ).values_list("start_date", "end_date")
        )
        week = cls.week_of(school_id)

        dates = []
        day = start

        while day <= end:
            if week.runs_on(day) and not any(first <= day <= last for first, last in holidays):
                dates.append(day)

            day += dt.timedelta(days=1)

        return dates

    @staticmethod
    def week_of(school_id: int) -> WorkingWeek:
        """The days this school runs.

        A school nobody can find gets the default week rather than an error:
        this is asked from inside report loops and attendance marks, and the
        caller has already established the school exists.
        """
        stored = School.objects.filter(pk=school_id).values_list("working_days", flat=True).first()

        return WorkingWeek(stored)

    @staticmethod
    def _assert_no_overlap(school_id, start, end, ignoring=None) -> None:
        overlapping = Holiday.objects.filter(
            school_id=school_id, start_date__lte=end, end_date__gte=start
        )

        if ignoring is not None:
            overlapping = overlapping.exclude(pk=ignoring)

        clash = overlapping.first()

        if clash is not None:
            raise HolidayOverlap(f'These dates overlap the existing holiday "{clash.name}".')


class SchoolClassService:
    WITH = ("school", "academic_year")

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        classes = SchoolClass.objects.select_related(*cls.WITH)

        classes = SchoolScope.for_actor(actor).apply_to(classes, filters.get("school_id"))

        if filters.get("academic_year_id"):
            classes = classes.filter(academic_year_id=filters["academic_year_id"])

        # By level then name, which is the order a school reads its own
        # timetable in. Both repeat across schools and years, hence the id.
        return classes.order_by("level", "name", "id")

    @staticmethod
    def sections_of(class_ids) -> dict:
        """Every section of the given classes, grouped by class.

        One query for a whole page rather than one per class, which is what a
        resource walking the relation itself would cost (CLAUDE.md rule 22).
        """
        grouped: dict[int, list] = {}

        for section in ClassSection.objects.select_related("class_teacher").filter(
            school_class_id__in=list(class_ids)
        ).order_by("name", "id"):
            grouped.setdefault(section.school_class_id, []).append(section)

        return grouped

    @staticmethod
    def create(data: dict, actor: User) -> SchoolClass:
        data = dict(data)
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        now = timezone.now()

        school_class = SchoolClass.objects.create(
            school_id=school_id,
            academic_year_id=data["academic_year_id"],
            name=data["name"],
            level=data["level"],
            created_at=now,
            updated_at=now,
        )

        audit.created("academic", school_class)

        return school_class

    @staticmethod
    def update(school_class: SchoolClass, data: dict) -> SchoolClass:
        before = audit.fields_of(school_class)

        for field, value in data.items():
            setattr(school_class, field, value)

        school_class.updated_at = timezone.now()
        school_class.save()
        audit.updated("academic", school_class, before)

        return school_class

    @staticmethod
    def delete(school_class: SchoolClass) -> None:
        if ClassSection.objects.filter(school_class_id=school_class.id).exists():
            raise HasDependentRecords("This class still has sections under it. Remove them first.")

        # A school's fee book does not disappear with a class (docs/fees.md).
        if FeeStructure.objects.filter(school_class_id=school_class.id).exists():
            raise HasDependentRecords("This class has fees set up for it. Delete its fees first.")

        audit.deleted("academic", school_class)
        school_class.delete()

    @staticmethod
    def quick_setup(data: dict, actor: User) -> dict:
        """The standard classes ticked, each with its sections - A, B, ... -
        created together (docs/onboarding.md). A class the year already has
        is left as it is, so running it twice adds nothing twice."""
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.get("school_id"))
        year_id = data["academic_year_id"]
        existing = set(SchoolClass.objects.filter(academic_year_id=year_id).values_list("name", flat=True))
        section_names = [chr(ord("A") + n) for n in range(data["sections"])]
        now = timezone.now()
        created, skipped = [], []

        with transaction.atomic():
            for name, level in data["classes"]:
                if name in existing:
                    skipped.append(name)
                    continue

                school_class = SchoolClass.objects.create(
                    school_id=school_id, academic_year_id=year_id, name=name, level=level,
                    created_at=now, updated_at=now,
                )
                audit.created("academic", school_class)

                for section_name in section_names:
                    section = ClassSection.objects.create(
                        school_class_id=school_class.id, name=section_name, created_at=now, updated_at=now,
                    )
                    audit.created("academic", section)

                created.append(name)

        return {"created": created, "skipped": skipped, "sections": section_names}

    @staticmethod
    def add_section(school_class: SchoolClass, data: dict) -> ClassSection:
        now = timezone.now()

        section = ClassSection.objects.create(
            school_class_id=school_class.id,
            name=data["name"],
            room_number=data.get("room_number"),
            class_teacher_id=data.get("class_teacher_id"),
            created_at=now,
            updated_at=now,
        )

        audit.created("academic", section)

        return section

    @staticmethod
    def update_section(section: ClassSection, data: dict) -> ClassSection:
        before = audit.fields_of(section)

        for field, value in data.items():
            setattr(section, field, value)

        section.updated_at = timezone.now()
        section.save()
        audit.updated("academic", section, before)

        return section

    @staticmethod
    def delete_section(section: ClassSection) -> None:
        if Student.objects.filter(class_section_id=section.id).exists():
            raise HasDependentRecords(
                "This section still has students assigned to it. "
                "Reassign or remove them first."
            )

        audit.deleted("academic", section)

        with transaction.atomic():
            # A past year's history keeps its class and loses only the
            # section name. Done here rather than left to the foreign key:
            # the real schema nulls it, the test database built from these
            # models does not, and a rule that only holds in production is
            # not a rule (docs/promotion.md).
            StudentEnrollment.objects.filter(class_section_id=section.id).update(
                class_section_id=None, updated_at=timezone.now()
            )
            section.delete()


class DepartmentService:
    WITH = ("school", "hod_user")

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        departments = Department.objects.select_related(*cls.WITH)

        departments = SchoolScope.for_actor(actor).apply_to(departments, filters.get("school_id"))

        # `name` is unique per school but not across them, so the id still
        # matters - see StudentService.visible_to.
        return departments.order_by("name", "id")

    @staticmethod
    def create(data: dict, actor: User) -> Department:
        data = dict(data)
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        now = timezone.now()

        department = Department.objects.create(
            school_id=school_id,
            name=data["name"],
            hod_user_id=data.get("hod_user_id"),
            created_at=now,
            updated_at=now,
        )

        audit.created("academic", department)

        return department

    @staticmethod
    def quick_setup(data: dict, actor: User) -> dict:
        """The departments chosen, created together; one the school already
        has (whatever its capitals) is skipped and named."""
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.get("school_id"))
        existing = {name.lower() for name in Department.objects.filter(school_id=school_id).values_list("name", flat=True)}
        now = timezone.now()
        created, skipped = [], []

        with transaction.atomic():
            for name in data["names"]:
                if name.lower() in existing:
                    skipped.append(name)
                    continue

                department = Department.objects.create(school_id=school_id, name=name, created_at=now, updated_at=now)
                audit.created("academic", department)
                created.append(name)

        return {"created": created, "skipped": skipped}

    @staticmethod
    def update(department: Department, data: dict) -> Department:
        before = audit.fields_of(department)

        for field, value in data.items():
            setattr(department, field, value)

        department.updated_at = timezone.now()
        department.save()
        audit.updated("academic", department, before)

        return department

    @staticmethod
    def delete(department: Department) -> None:
        if Subject.objects.filter(department_id=department.id).exists():
            raise HasDependentRecords(
                "This department still has subjects assigned to it. "
                "Reassign or remove them first."
            )

        audit.deleted("academic", department)
        department.delete()


class SubjectService:
    WITH = ("school", "department", "lead_teacher")

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        subjects = Subject.objects.select_related(*cls.WITH)

        subjects = SchoolScope.for_actor(actor).apply_to(subjects, filters.get("school_id"))

        if filters.get("department_id"):
            subjects = subjects.filter(department_id=filters["department_id"])

        return subjects.order_by("name", "id")

    @staticmethod
    def create(data: dict, actor: User) -> Subject:
        data = dict(data)
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        now = timezone.now()

        subject = Subject.objects.create(
            school_id=school_id,
            department_id=data["department_id"],
            code=data["code"],
            name=data["name"],
            min_class_level=data["min_class_level"],
            max_class_level=data["max_class_level"],
            lead_teacher_id=data.get("lead_teacher_id"),
            created_at=now,
            updated_at=now,
        )

        audit.created("academic", subject)

        return subject

    @staticmethod
    def update(subject: Subject, data: dict) -> Subject:
        before = audit.fields_of(subject)

        for field, value in data.items():
            setattr(subject, field, value)

        subject.updated_at = timezone.now()
        subject.save()
        audit.updated("academic", subject, before)

        return subject

    @staticmethod
    def delete(subject: Subject) -> None:
        # No dependency check, matching Laravel. A subject is removed from the
        # catalogue; the timetable entries and syllabus topics that referenced
        # it are handled by the database's own foreign keys.
        audit.deleted("academic", subject)
        subject.delete()


class AcademicYearService:
    @staticmethod
    def visible_to(actor: User, filters: dict):
        years = AcademicYear.objects.select_related("school")

        years = SchoolScope.for_actor(actor).apply_to(years, filters.get("school_id"))

        # Newest first - the year somebody is working in is almost always the
        # latest one. `id` breaks the tie, since two years can start on the
        # same date at different schools.
        return years.order_by("-start_date", "-id")

    @classmethod
    def create(cls, data: dict, actor: User) -> AcademicYear:
        data = dict(data)

        # Never the client's school_id (CLAUDE.md rule 10).
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))
        is_current = data.pop("is_current", False)
        now = timezone.now()

        with transaction.atomic():
            if is_current:
                cls._clear_current_for(school_id)

            year = AcademicYear.objects.create(
                school_id=school_id,
                name=data["name"],
                start_date=data["start_date"],
                end_date=data["end_date"],
                # Never None. The column is NOT NULL with a default of false,
                # and a request that omits the field used to leave the API
                # answering `"is_current": null` for a column that cannot be
                # null - a client reading it as a boolean would fail on the
                # backend's own contract. Found by the contract suite, which
                # omits the field where the Flutter client always sends it.
                is_current=bool(is_current),
                created_at=now,
                updated_at=now,
            )

            audit.created("academic", year)

            return year

    @staticmethod
    def update(year: AcademicYear, data: dict) -> AcademicYear:
        before = audit.fields_of(year)

        for field, value in data.items():
            setattr(year, field, value)

        year.updated_at = timezone.now()
        year.save()
        audit.updated("academic", year, before)

        return year

    @classmethod
    def set_current(cls, year: AcademicYear) -> AcademicYear:
        before = audit.fields_of(year)

        with transaction.atomic():
            cls._clear_current_for(year.school_id)

            year.is_current = True
            year.updated_at = timezone.now()
            year.save(update_fields=["is_current", "updated_at"])
            audit.updated("academic", year, before, action="academic_year.set_current")

        return year

    @staticmethod
    def delete(year: AcademicYear) -> None:
        if SchoolClass.objects.filter(academic_year_id=year.id).exists():
            raise HasDependentRecords(
                "This academic year still has classes set up under it. Remove them first."
            )

        # The database would cascade these away without a word. A term is
        # where results are filed, so losing one silently is worse than being
        # made to remove it on purpose (docs/assessments.md).
        if AcademicTerm.objects.filter(academic_year_id=year.id).exists():
            raise HasDependentRecords(
                "This academic year still has terms set up under it. Remove them first."
            )

        # Route fees belong to a year without belonging to any class, so the
        # class check above does not cover them.
        if FeeStructure.objects.filter(academic_year_id=year.id).exists():
            raise HasDependentRecords("This academic year has fees set up for it. Delete its fees first.")

        # A receipt belongs to the year its date falls in, whatever year the
        # dues it paid are from - and money taken is never deleted.
        if FeeReceipt.objects.filter(academic_year_id=year.id).exists():
            raise HasDependentRecords("This academic year has fee receipts dated in it, so it can't be deleted.")

        audit.deleted("academic", year)
        year.delete()

    @staticmethod
    def _clear_current_for(school_id) -> None:
        """Exactly one year is current per school, so setting one clears the
        rest in the same transaction."""
        AcademicYear.objects.filter(school_id=school_id).update(
            is_current=False, updated_at=timezone.now()
        )


class AcademicTermService:
    """Terms: the slices of a year a result is filed under (docs/assessments.md).

    Ordinary school-owned CRUD. What is not ordinary lives in the form, which
    has to read the year and the sibling terms to know whether these dates are
    allowed at all.
    """

    @staticmethod
    def visible_to(actor: User, filters: dict):
        terms = AcademicTerm.objects.select_related("academic_year")

        terms = SchoolScope.for_actor(actor).apply_to(terms, filters.get("school_id"))

        if filters.get("academic_year_id"):
            terms = terms.filter(academic_year_id=filters["academic_year_id"])

        # Newest year first, then the curriculum's own order within it. `id`
        # breaks the tie, since two schools can both call a term "Term 1".
        return terms.order_by("-academic_year__start_date", "sequence_number", "id")

    @staticmethod
    def create(data: dict, actor: User) -> AcademicTerm:
        now = timezone.now()

        term = AcademicTerm.objects.create(
            # Resolved by the form from the academic year, never sent by the
            # client (CLAUDE.md rule 10).
            school_id=data["school_id"],
            academic_year_id=data["academic_year_id"],
            name=data["name"],
            sequence_number=data["sequence_number"],
            start_date=data["start_date"],
            end_date=data["end_date"],
            created_at=now,
            updated_at=now,
        )

        audit.created("academic", term)

        return term

    @staticmethod
    def update(term: AcademicTerm, data: dict) -> AcademicTerm:
        before = audit.fields_of(term)

        for field, value in data.items():
            setattr(term, field, value)

        term.updated_at = timezone.now()
        term.save()
        audit.updated("academic", term, before)

        return term

    @staticmethod
    def delete(term: AcademicTerm) -> None:
        audit.deleted("academic", term)
        term.delete()


class TermRemarkService:
    """The class teacher's term remark (docs/pdf-design.md). One row per
    student per term: saved over, or deleted when the text is cleared.
    Audited, because it goes home on the progress report."""

    @staticmethod
    def save(student, term_id: int, text: str, actor, request=None) -> None:
        with transaction.atomic():
            found = StudentTermRemark.objects.select_for_update().filter(
                student_id=student.id, academic_term_id=term_id
            ).first()
            before = None if found is None else {"remark": found.remark}
            now = timezone.now()

            if not text:
                if found is None:
                    return
                found.delete()
                after = None
            elif found is None:
                found = StudentTermRemark.objects.create(
                    school_id=student.school_id, student_id=student.id, academic_term_id=term_id, remark=text,
                    written_by_id=getattr(actor, "id", None), created_at=now, updated_at=now,
                )
                after = {"remark": text}
            else:
                found.remark = text
                found.written_by_id = getattr(actor, "id", None)
                found.updated_at = now
                found.save(update_fields=["remark", "written_by", "updated_at"])
                after = {"remark": text}

            audit.record(
                actor=actor, action="student_remark.saved" if after else "student_remark.removed",
                module="assessments", entity_type="student", entity_id=student.id, school_id=student.school_id,
                old=before, new={**(after or {}), "academic_term_id": term_id}, request=request,
            )


class GradeScaleService:
    """A school's grade scales (docs/assessments.md).

    The bands are replaced as a set on every save, because that is how they
    are checked and how the screen edits them. Replacing rather than
    reconciling row by row means a scale is never half-old and half-new, and
    the band ids are nobody's business outside this table.
    """

    WITH = ("school",)

    @staticmethod
    def visible_to(actor: User, filters: dict):
        scales = GradeScale.objects.select_related(*GradeScaleService.WITH).prefetch_related("bands")

        scales = SchoolScope.for_actor(actor).apply_to(scales, filters.get("school_id"))

        # The default first - it is the one a form will offer - then by name.
        return scales.order_by("-is_default", "name", "id")

    @classmethod
    def create(cls, data: dict, actor: User) -> GradeScale:
        now = timezone.now()

        with transaction.atomic():
            school_id = data["school_id"]
            # The first scale a school makes is its default whatever the
            # request said: a school with scales and no default would leave
            # every later assessment without one.
            is_default = bool(data.get("is_default")) or not GradeScale.objects.filter(school_id=school_id).exists()

            if is_default:
                cls._clear_default_for(school_id)

            scale = GradeScale.objects.create(
                school_id=school_id,
                name=data["name"],
                is_default=is_default,
                kind=data.get("kind") or GradeScaleKind.PERCENTAGE,
                gpa_multiplier=data.get("gpa_multiplier"),
                created_at=now,
                updated_at=now,
            )
            cls._write_bands(scale, data["bands"], now)

            audit.created("academic", scale, school_id=school_id)

            return scale

    @classmethod
    def update(cls, scale: GradeScale, data: dict) -> GradeScale:
        before = audit.fields_of(scale)
        now = timezone.now()

        with transaction.atomic():
            if data.get("is_default"):
                cls._clear_default_for(scale.school_id)
                scale.is_default = True

            scale.name = data["name"]
            scale.kind = data.get("kind") or GradeScaleKind.PERCENTAGE
            scale.gpa_multiplier = data.get("gpa_multiplier")
            scale.updated_at = now
            scale.save(update_fields=["name", "is_default", "kind", "gpa_multiplier", "updated_at"])

            scale.bands.all().delete()
            cls._write_bands(scale, data["bands"], now)

            audit.updated("academic", scale, before)

            return scale

    @staticmethod
    def delete(scale: GradeScale) -> None:
        # A school's only scale may go; its default may not while another
        # remains, because the replacement has to be chosen on purpose
        # rather than picked by whatever sorts first.
        # A published result was graded by this scale's bands, and a draft is
        # about to be. Either way the scale is the record of what a grade
        # meant, so it stays (docs/assessments.md).
        if Assessment.objects.filter(grade_scale_id=scale.id).exists():
            raise HasDependentRecords(
                "This grade scale is used by class tests. Change those tests before deleting it."
            )

        if scale.is_default and GradeScale.objects.filter(school_id=scale.school_id).exclude(pk=scale.id).exists():
            raise HasDependentRecords(
                "This is the school's default grade scale. Make another one the default first."
            )

        audit.deleted("academic", scale)

        with transaction.atomic():
            # Deleted here rather than left to the foreign key: the real
            # schema cascades, the test database built from these models does
            # not, and a rule that only holds in production is not a rule.
            scale.bands.all().delete()
            scale.delete()

    @staticmethod
    def grade_for(scale: GradeScale, percentage) -> GradeBand | None:
        """The band a percentage falls in: the highest one whose minimum it
        reaches.

        Not "between min and max", so that a school may write its bands the
        way it says them - 91 to 100, then 81 to 90 - and 90.5 still has a
        grade instead of falling down the crack between them.
        """
        if percentage is None:
            return None

        reached = [band for band in scale.bands.all() if band.min_percentage <= percentage]

        return max(reached, key=lambda band: band.min_percentage) if reached else None

    @staticmethod
    def _clear_default_for(school_id) -> None:
        GradeScale.objects.filter(school_id=school_id, is_default=True).update(
            is_default=False, updated_at=timezone.now()
        )

    @staticmethod
    def _write_bands(scale: GradeScale, bands: list[dict], now) -> None:
        GradeBand.objects.bulk_create([
            GradeBand(
                grade_scale_id=scale.id,
                label=band["label"],
                min_percentage=band["min_percentage"],
                max_percentage=band["max_percentage"],
                is_failing=band["is_failing"],
                grade_point=band.get("grade_point"),
                description=band.get("description"),
                created_at=now,
                updated_at=now,
            )
            for band in bands
        ])


class UserService:
    @staticmethod
    def visible_to(actor: User, filters: dict):
        # Staff accounts: a family's are the guardians' business, on the
        # student (docs/parent-student-app.md).
        # Agents are the Agents screen's (docs/agents.md), never Admin Users.
        users = User.objects.select_related("school").exclude(role__in=(*FAMILY_ROLES, UserRole.AGENT))

        # Never trust a client-supplied school filter: the scope decides what
        # is reachable and the filter can only narrow within it.
        users = SchoolScope.for_actor(actor).apply_to(users, filters.get("school_id"))

        if filters.get("role"):
            users = users.filter(role=filters["role"])

        # Comma-separated shorthand for "any of these roles" - used by the
        # academic-config pickers (HOD, lead teacher, class teacher).
        if filters.get("roles"):
            users = users.filter(role__in=str(filters["roles"]).split(","))

        if filters.get("status"):
            users = users.filter(status=filters["status"])

        # See StudentService.visible_to for why the id is not optional.
        return users.order_by("first_name", "id")

    @staticmethod
    def create(actor: User, data: dict) -> User:
        data = dict(data)

        # Never the client's school_id: an actor pinned to one school writes
        # into it whatever the request said (CLAUDE.md rule 10).
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.pop("school_id", None))

        # Only meaningful for a SCHOOL_ADMIN: one created by a Super Admin can
        # create further admin accounts; one created by another admin - a "Sub
        # Admin" - has the same permissions everywhere else but cannot.
        is_sub_admin = (
            data.get("role") == UserRole.SCHOOL_ADMIN and actor.role != UserRole.SUPER_ADMIN
        )

        now = timezone.now()

        # Bus crew - an attendant or a driver - sign in with a passcode, never
        # a password, so theirs is a long random one nobody knows. Anybody
        # else gets the password the office typed or, when it typed none, the
        # same kind of random one plus an email with a link to set their own
        # - so a password need never pass through the office at all.
        chosen = bool(data.get("password") or data.get("password_hash"))
        password = data["password"] if data.get("password") else secrets.token_urlsafe(32)

        user = User.objects.create(
            first_name=data["first_name"],
            last_name=data["last_name"],
            email=data["email"],
            mobile=data.get("mobile"),
            # A website sign-up chose theirs before the account existed, and
            # only its hash was kept (docs/multi-tenant.md, "Website sign-up").
            password=data.get("password_hash") or hashing.make(password),
            role=data["role"],
            school_id=school_id,
            is_sub_admin=is_sub_admin,
            # Only a bulk import sets this: the employee signs in with a
            # temporary password nobody chose and is made to replace it.
            must_change_password=data.get("must_change_password", False),
            status=UserStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )

        if UserRole.is_crew(user.role):
            AttendantCredential.objects.create(
                user_id=user.id, school_id=user.school_id, login_mobile=attendants.login_mobile(user.mobile),
                failed_attempts=0, created_at=now, updated_at=now,
            )

        # A School or Sub Admin otherwise has no StaffProfile at all, which
        # blocks them from the self-service actions that key off one - Staff
        # Leave and Staff Attendance. A minimal profile is enough for those;
        # it deliberately does not appear in the Teachers & Staff roster,
        # since it is not a real employment record the way onboarding through
        # that screen produces one.
        if user.role == UserRole.SCHOOL_ADMIN:
            StaffProfile.objects.create(
                user_id=user.id,
                school_id=user.school_id,
                employee_id=f"ADMIN-{user.id}",
                department_id=None,
                designation="Sub Admin" if user.is_sub_admin else "School Admin",
                joining_date=SchoolClock.for_school(user.school_id).date(),
                created_at=now,
                updated_at=now,
            )

        # A School Admin always gets the real welcome - their school, how to
        # sign in, the first steps (docs/onboarding.md, O3). Anybody else
        # without a password chosen gets the link to set one.
        if user.role == UserRole.SCHOOL_ADMIN:
            queue.push(WELCOME_SCHOOL_ADMIN, {"user_id": user.id, "set_password": not chosen})
        elif not chosen and not UserRole.is_crew(user.role):
            queue.push(SEND_PASSWORD_RESET, {"user_id": user.id, "welcome": True})

        audit.created("users", user)

        return user

    @staticmethod
    def update(user: User, data: dict) -> User:
        before = audit.fields_of(user)

        for field, value in data.items():
            # The model has no hashing cast the way Eloquent does, so the one
            # field that must never be stored as typed is hashed here.
            setattr(user, field, hashing.make(value) if field == "password" else value)

        user.updated_at = timezone.now()
        user.save()

        if UserRole.is_crew(user.role) and "mobile" in data:
            AttendantCredential.objects.filter(user_id=user.pk).update(
                login_mobile=attendants.login_mobile(user.mobile), updated_at=user.updated_at
            )

        # A driver's licence record carries their name and number too, for
        # the route and trip screens that read it; it follows the login.
        if user.role == UserRole.DRIVER and ({"first_name", "last_name", "mobile"} & set(data)):
            Driver.objects.filter(staff_profile__user_id=user.pk).update(
                name=user.name, mobile=user.mobile, updated_at=user.updated_at
            )

        # A new password, a new role or a new sign-in address ends every
        # session: whoever held the old ones was signed in as somebody the
        # account no longer is.
        security_changed = "password" in data or user.role != before["role"] or user.email != before["email"]
        if security_changed:
            tokens.revoke_all(user)

        audit.updated("users", user, before, action="user.role_changed" if user.role != before["role"] else None)
        if "password" in data:
            # The password itself is never recorded - only that it was set.
            audit.record(action="user.password_set", module="users", entity_type="user", entity_id=user.id,
                         school_id=user.school_id, new={"sessions_ended": security_changed})

        return user

    @classmethod
    def activate(cls, user: User) -> User:
        return cls.set_status(user, UserStatus.ACTIVE)

    @classmethod
    def deactivate(cls, user: User) -> User:
        user = cls.set_status(user, UserStatus.INACTIVE)

        # Deactivating signs them out everywhere. Without this the account is
        # switched off but whatever browser it was open in keeps working
        # until the token happens to be used against a check that notices.
        PersonalAccessToken.objects.filter(
            tokenable_type=tokens.TOKENABLE_TYPE, tokenable_id=user.pk
        ).delete()

        return user

    @staticmethod
    def set_status(user: User, status: str) -> User:
        before = audit.fields_of(user)
        user.status = status
        user.updated_at = timezone.now()
        user.save(update_fields=["status", "updated_at"])

        action = "user.activated" if status == UserStatus.ACTIVE else "user.deactivated"
        audit.updated("users", user, before, action=action)

        return user


class AssessmentService:
    @staticmethod
    def setup_for(actor: User) -> dict:
        """What the phone's New test form chooses from (docs/teacher-app.md,
        T5): the classes and subjects the caller teaches this year, this
        year's terms, the school's grade scales and its pass percentage.
        Only ever the caller's own classes."""
        school_id = actor.school_id
        year_id = TimetableService.current_year_id(school_id)

        terms = (
            AcademicTerm.objects.filter(school_id=school_id, academic_year_id=year_id).order_by("sequence_number")
            if year_id is not None
            else AcademicTerm.objects.none()
        )
        scales = GradeScale.objects.filter(school_id=school_id).order_by("-is_default", "name")

        return {
            "classes": TimetableService.taught_pairs(actor),
            "terms": [
                {"id": term.id, "name": term.name, "start_date": term.start_date.isoformat(),
                 "end_date": term.end_date.isoformat()}
                for term in terms
            ],
            "grade_scales": [{"id": scale.id, "name": scale.name, "is_default": scale.is_default} for scale in scales],
            "pass_percentage": modules.setting(school_id, "assessments", "pass_percentage") if school_id else None,
            "types": [{"value": value, "label": label} for value, label in AssessmentType.choices],
        }

    """Class tests: the record, before any mark exists (docs/assessments.md).

    What a person may reach is the policy's business. What this adds is the
    part a filter cannot be trusted with: a teacher's list is narrowed to the
    sections and subjects they actually teach, whatever the query string
    asked for.
    """

    MODULE = "assessments"

    WITH = ("academic_term", "class_section__school_class", "subject", "syllabus_topic", "grade_scale", "created_by")

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        found = Assessment.objects.select_related(*cls.WITH)

        found = SchoolScope.for_actor(actor).apply_to(found, filters.get("school_id"))

        # Narrowed by who the actor is, before any filter they sent. A
        # teacher sees the tests of the sections and subjects the timetable
        # gives them; an HOD sees their department's subjects. Neither can
        # widen this with a filter, because the filters below can only cut
        # further into what is left.
        taught = TimetableEntry.objects.filter(teacher_id=actor.id).values_list("class_section_id", "subject_id")
        pairs = Q(pk__in=[])

        for section_id, subject_id in taught:
            pairs |= Q(class_section_id=section_id, subject_id=subject_id)

        if filters.get("mine"):
            # The tests of the classes the caller teaches, whatever else they
            # may see - the phone's Marks list (docs/teacher-app.md, T5).
            found = found.filter(pairs)
        elif actor.role == UserRole.TEACHER:
            found = found.filter(pairs)
        elif actor.role == UserRole.HOD:
            # Their department's subjects, and any class they teach outside it.
            found = found.filter(Q(subject__department__hod_user_id=actor.id) | pairs)

        for field in ("academic_term_id", "class_section_id", "subject_id", "status", "type"):
            if filters.get(field):
                found = found.filter(**{field: filters[field]})

        if filters.get("year") is not None:
            found = found.filter(academic_term__academic_year_id=filters["year"].id)

        if filters.get("date_from"):
            found = found.filter(assessment_date__gte=filters["date_from"])

        if filters.get("date_to"):
            found = found.filter(assessment_date__lte=filters["date_to"])

        # Newest first: a teacher is almost always looking at the test they
        # just set. `id` breaks the tie, since a class can sit two tests on
        # one day.
        return found.order_by("-assessment_date", "-id")

    @staticmethod
    def create(data: dict, actor: User) -> Assessment:
        now = timezone.now()

        assessment = Assessment.objects.create(
            # Resolved by the form from the section, never sent by the client.
            school_id=data["school_id"],
            academic_year_id=data["academic_year_id"],
            academic_term_id=data["academic_term_id"],
            class_section_id=data["class_section_id"],
            subject_id=data["subject_id"],
            syllabus_topic_id=data.get("syllabus_topic_id"),
            grade_scale_id=data.get("grade_scale_id"),
            type=data["type"],
            title=data["title"],
            max_marks=data["max_marks"],
            pass_marks=data.get("pass_marks"),
            weightage=data.get("weightage"),
            assessment_date=data["assessment_date"],
            # Everything starts as a draft. Nothing is shown to a guardian,
            # and no figure counts it, until somebody publishes it.
            status=AssessmentStatus.DRAFT,
            created_by_id=actor.id,
            created_at=now,
            updated_at=now,
        )

        audit.created(AssessmentService.MODULE, assessment)

        return assessment

    @staticmethod
    def update(assessment: Assessment, data: dict) -> Assessment:
        AssessmentService.assert_draft(assessment)

        # Every percentage already entered is a share of the old maximum.
        # Re-scaling the test would silently change all of them, so it is
        # refused once anybody has been marked (docs/assessments.md).
        if "max_marks" in data and data["max_marks"] != assessment.max_marks:
            if AssessmentMarkService.exists_for(assessment):
                raise MaxMarksLocked(
                    "Marks have already been entered for this test, so it cannot be marked out of a "
                    "different total. Clear the marks first."
                )

        before = audit.fields_of(assessment)

        for field, value in data.items():
            setattr(assessment, field, value)

        assessment.updated_at = timezone.now()
        assessment.save()
        audit.updated(AssessmentService.MODULE, assessment, before)

        return assessment

    @staticmethod
    def delete(assessment: Assessment) -> None:
        AssessmentService.assert_draft(assessment)

        audit.deleted(AssessmentService.MODULE, assessment)

        with transaction.atomic():
            # Deleted here rather than left to the foreign key: the real
            # schema cascades, the test database built from these models does
            # not, and a rule that only holds in production is not a rule.
            AssessmentMark.objects.filter(assessment_id=assessment.id).delete()
            assessment.delete()

    @staticmethod
    def assert_draft(assessment: Assessment) -> None:
        """A published result has been sent to guardians; editing it behind
        their backs is not an edit. Reopening it is its own action, and it
        arrives with publishing."""
        if not assessment.is_draft():
            raise AssessmentPublished(
                "This test has been published. Reopen it before changing anything."
            )


class AssessmentMarkService:
    """The marks sheet: one class's marks for one test (docs/assessments.md).

    Saved as a whole, the way the attendance register is. A class of forty
    entered on a phone in a staffroom cannot afford forty round trips, and a
    half-saved sheet is worse than an unsaved one.

    Three rules worth knowing:

    - **Absent is not zero.** An absentee has no mark at all, and later
      leaves the average's denominator rather than dragging it down.
    - **A blank is not a zero either.** A student sent with neither a mark
      nor an absence has not been marked yet, and any mark they had is
      removed - that is what clearing the box means.
    - **A mark for somebody who has left stays.** The sheet writes only the
      students it was sent; it never deletes a row it was not asked about.
    """

    MODULE = "assessments"

    @staticmethod
    def sheet(assessment: Assessment) -> dict:
        """The class, each student paired with their mark - or nothing where
        they have not been marked yet.

        "The class" is the section's active roster *plus* everybody this test
        already holds a mark for, and the second half is what keeps a result
        readable after the year turns. A promoted class leaves the section
        behind: reading the roster alone would show last year's published
        result as an empty sheet, with the marks still in the table and
        nobody to attach them to (docs/promotion.md).
        """
        marks = {row.student_id: row for row in AssessmentMark.objects.filter(assessment_id=assessment.id)}
        roster = Student.objects.filter(
            class_section_id=assessment.class_section_id, status=StudentStatus.ACTIVE
        )
        marked = Student.objects.filter(id__in=list(marks))

        students = (roster | marked).distinct().order_by("first_name", "id")

        return {
            "assessment": assessment,
            "entries": [(student, marks.get(student.id)) for student in students],
        }

    @classmethod
    def save(cls, assessment: Assessment, marks: list[dict], actor: User) -> dict:
        """Writes the whole sheet, or none of it."""
        now = timezone.now()

        with transaction.atomic():
            # Re-read under a lock: two teachers saving the same sheet at
            # once are serialised here rather than racing each other, and the
            # second one is refused if the first published it.
            locked = Assessment.objects.select_for_update().get(pk=assessment.id)
            AssessmentService.assert_draft(locked)

            before = cls.snapshot(locked)

            for entry in marks:
                student_id = entry["student_id"]

                if entry["is_absent"] or entry["marks_obtained"] is not None:
                    AssessmentMark.objects.update_or_create(
                        assessment_id=locked.id,
                        student_id=student_id,
                        defaults={
                            "school_id": locked.school_id,
                            "marks_obtained": None if entry["is_absent"] else entry["marks_obtained"],
                            "is_absent": entry["is_absent"],
                            "remarks": entry.get("remarks"),
                            "entered_by_id": actor.id,
                            "updated_at": now,
                            "created_at": now,
                        },
                    )
                else:
                    # Cleared: not marked yet, which is not the same as zero.
                    AssessmentMark.objects.filter(assessment_id=locked.id, student_id=student_id).delete()

            audit.record(
                actor=actor,
                action="marks.saved",
                module=cls.MODULE,
                entity_type="assessment",
                entity_id=locked.id,
                school_id=locked.school_id,
                old=before,
                new=cls.snapshot(locked),
            )

        return cls.sheet(Assessment.objects.select_related(*AssessmentService.WITH).get(pk=assessment.id))

    @staticmethod
    def snapshot(assessment: Assessment) -> dict:
        """What the sheet says now, for the audit trail: a mark per student,
        with "absent" spelled out rather than left as a null."""
        return {
            "marks": {
                str(row.student_id): "absent" if row.is_absent else f"{row.marks_obtained:.2f}"
                for row in AssessmentMark.objects.filter(assessment_id=assessment.id).order_by("student_id")
            }
        }

    @staticmethod
    def exists_for(assessment: Assessment) -> bool:
        return AssessmentMark.objects.filter(assessment_id=assessment.id).exists()


    @classmethod
    def pass_mark_for(cls, assessment: Assessment):
        """What counts as a pass on this test.

        The test's own pass mark when it has one, and otherwise the school's
        pass percentage of the total - a school setting, because what counts
        as a pass is a school's decision and not a teacher's (docs/settings.md).
        """
        if assessment.pass_marks is not None:
            return assessment.pass_marks

        percentage = modules.setting(assessment.school_id, cls.MODULE, "pass_percentage")

        return (assessment.max_marks * decimal.Decimal(percentage) / 100).quantize(decimal.Decimal("0.01"))

    @classmethod
    def passed(cls, assessment: Assessment, row) -> bool | None:
        """Whether this mark is a pass, or None where the question does not
        arise - nobody marked yet, or absent."""
        if row is None or row.is_absent or row.marks_obtained is None:
            return None

        return row.marks_obtained >= cls.pass_mark_for(assessment)

    @staticmethod
    def percentage_of(assessment: Assessment, row):
        if row is None or row.is_absent or row.marks_obtained is None or not assessment.max_marks:
            return None

        return (row.marks_obtained / assessment.max_marks * 100).quantize(decimal.Decimal("0.01"))

    @classmethod
    def unmarked_count(cls, assessment: Assessment) -> int:
        """How many of the class have been neither marked nor marked absent."""
        marked = set(
            AssessmentMark.objects.filter(assessment_id=assessment.id).values_list("student_id", flat=True)
        )
        roster = Student.objects.filter(
            class_section_id=assessment.class_section_id, status=StudentStatus.ACTIVE
        ).values_list("id", flat=True)

        return len([student_id for student_id in roster if student_id not in marked])


class AssessmentPublishService:
    """Publishing a result, and taking it back (docs/assessments.md).

    Publishing is the moment a test stops being the school's own business.
    Three things happen together, or none of them do:

    - **Every grade is frozen.** The band a percentage falls in is written
      onto the mark and never recomputed, so a school that later moves a
      boundary cannot change a result somebody has already been told about.
      The same reasoning as a finalized payslip.
    - **The sheet locks.** Marks may not be edited, and the test may not be
      deleted or re-scaled.
    - **The school may take it back.** An administrator or the subject's HOD
      reopens it, which clears the frozen grades and returns it to a draft.
      That is a visible, audited act rather than a quiet edit.

    A class with anybody unmarked is not publishable: a blank is not a zero,
    and a guardian who hears nothing while the rest of the class hears
    something is the worst version of this feature.
    """

    MODULE = "assessments"

    @classmethod
    def publish(cls, assessment: Assessment, actor: User) -> Assessment:
        now = timezone.now()

        with transaction.atomic():
            locked = Assessment.objects.select_for_update().get(pk=assessment.id)

            if not locked.is_draft():
                raise AssessmentPublished("This test has already been published.")

            if not Student.objects.filter(
                class_section_id=locked.class_section_id, status=StudentStatus.ACTIVE
            ).exists():
                raise MarksIncomplete("There is nobody in this class to publish a result for.")

            unmarked = AssessmentMarkService.unmarked_count(locked)

            if unmarked:
                raise MarksIncomplete(
                    f"{unmarked} of the class {'has' if unmarked == 1 else 'have'} no mark yet. "
                    "Mark everybody, or mark them absent, before publishing."
                )

            before = audit.fields_of(locked)

            cls.freeze_grades(locked)

            locked.status = AssessmentStatus.PUBLISHED
            locked.published_by_id = actor.id
            locked.published_at = now
            locked.updated_at = now
            locked.save(update_fields=["status", "published_by", "published_at", "updated_at"])

            audit.updated(cls.MODULE, locked, before, action="assessment.published")

            # In the same transaction, so the fan-out is queued if and only
            # if the publishing it is for was committed - and outside the
            # request, so a class of sixty does not make a teacher wait on a
            # provider, and a provider having a bad morning cannot roll the
            # publishing back.
            if locked.results_announced_at is None:
                queue.push(ANNOUNCE_RESULTS, {"assessment_id": locked.id, "actor_id": actor.id})

        return Assessment.objects.select_related(*AssessmentService.WITH).get(pk=assessment.id)

    @classmethod
    def reopen(cls, assessment: Assessment, actor: User) -> Assessment:
        now = timezone.now()

        with transaction.atomic():
            locked = Assessment.objects.select_for_update().get(pk=assessment.id)

            if locked.is_draft():
                raise AssessmentNotPublished("This test is already a draft.")

            before = audit.fields_of(locked)

            # The frozen grades go with the publishing that made them: a draft
            # carries marks, never grades.
            AssessmentMark.objects.filter(assessment_id=locked.id).update(grade=None, updated_at=now)

            locked.status = AssessmentStatus.DRAFT
            locked.published_by_id = None
            locked.published_at = None
            locked.updated_at = now
            locked.save(update_fields=["status", "published_by", "published_at", "updated_at"])

            audit.updated(cls.MODULE, locked, before, action="assessment.reopened")

        return Assessment.objects.select_related(*AssessmentService.WITH).get(pk=assessment.id)

    @staticmethod
    def freeze_grades(assessment: Assessment) -> None:
        """Writes each mark's grade from the assessment's scale.

        A test with no scale keeps marks and no grades, which is a school
        that reports marks - not an error. An absentee has no grade either:
        there is no percentage to band.
        """
        if assessment.grade_scale_id is None:
            return

        scale = GradeScale.objects.prefetch_related("bands").filter(pk=assessment.grade_scale_id).first()

        if scale is None:
            return

        now = timezone.now()

        for row in AssessmentMark.objects.filter(assessment_id=assessment.id):
            percentage = AssessmentMarkService.percentage_of(assessment, row)
            band = GradeScaleService.grade_for(scale, percentage)

            AssessmentMark.objects.filter(pk=row.id).update(
                grade=band.label if band is not None else None, updated_at=now
            )

    @classmethod
    def announce(cls, assessment_id: int, actor: User | None = None) -> int:
        """Tells each guardian their own child's result.

        Runs in the worker, after the publishing has been committed. Four
        things decide whether a guardian hears anything, and all of them are
        deliberate:

        - **A test that has been taken back is not announced.** Somebody
          reopened it between the publish and this job, so the result they
          would hear about no longer stands.
        - **Nobody is told twice.** `results_announced_at` survives a reopen,
          so a corrected result published a second time sends nothing.
        - **An absentee's guardian hears nothing.** There is no result to
          report, and "scored /20" is worse than silence; the absence is on
          the progress report.
        - **A school that wants none of this records nothing at all** - the
          module switched off, or the result alerts switched off. That is
          NotificationService's rule and it is applied there, which is why
          this counts what was actually recorded rather than assuming.
        """
        assessment = Assessment.objects.select_related("class_section__school_class", "subject", "academic_term").filter(
            pk=assessment_id
        ).first()

        if assessment is None or assessment.is_draft() or assessment.results_announced_at is not None:
            return 0

        recorded = 0

        for mark in cls.announceable_marks(assessment):
            recorded += len(
                notifications.notify_guardian(
                    MessageEvent.RESULT_PUBLISHED, mark.student, cls.tokens_for(assessment, mark), actor
                )
            )

        # Nothing recorded means nothing was wanted - the school has messaging
        # or result alerts switched off. Leaving the stamp null keeps that an
        # honest "nobody has been told", and lets a school that switches the
        # alerts on later still announce a republished result.
        if recorded:
            Assessment.objects.filter(pk=assessment.id, results_announced_at__isnull=True).update(
                results_announced_at=timezone.now()
            )

        return recorded

    @staticmethod
    def announceable_marks(assessment: Assessment):
        """The marks worth telling somebody about: a real mark, and a student
        still on the roll. Read in chunks - a section of sixty is ordinary and
        a school-wide exam is sixty sections of it."""
        return (
            AssessmentMark.objects.select_related("student")
            .filter(assessment_id=assessment.id, is_absent=False, marks_obtained__isnull=False)
            .filter(student__status=StudentStatus.ACTIVE)
            .order_by("id")
            .iterator(chunk_size=200)
        )

    @classmethod
    def tokens_for(cls, assessment: Assessment, mark: AssessmentMark) -> dict:
        """What the wording may use. The school's own date comes from
        notify_guardian(); `test_date` is the day the test was sat."""
        percentage = AssessmentMarkService.percentage_of(assessment, mark)

        section = assessment.class_section

        return {
            "class_name": f"{section.school_class.name} {section.name}".strip(),
            "subject_name": assessment.subject.name,
            "assessment_title": assessment.title,
            "assessment_type": AssessmentType(assessment.type).label,
            "term_name": assessment.academic_term.name,
            "marks": cls.plain(mark.marks_obtained),
            "max_marks": cls.plain(assessment.max_marks),
            "percentage": cls.plain(percentage),
            "grade": mark.grade,
            "test_date": dates.us(assessment.assessment_date),
        }

    @staticmethod
    def plain(value) -> str | None:
        """A figure as a person would write it: 17.5 rather than 17.50, and
        20 rather than 20.00. The column keeps its two decimal places; a text
        message does not need them."""
        if value is None:
            return None

        return f"{value.normalize():f}"


ANNOUNCE_RESULTS = "announce_results"


class StudentEnrollmentService:
    """Which class a student was in, year by year (docs/promotion.md).

    `students.class_section_id` is the present tense and this is the history.
    Nothing else may write either: admitting a student, moving one between
    sections, and the backfill all come through here, so the two can never
    disagree.

    Only `studying` is written here. The other outcomes - promoted, retained,
    graduated, left - are what a promotion records, and promotion is a later
    slice.
    """

    @staticmethod
    def history_for(student: Student):
        """Newest year first: the year somebody is asking about is almost
        always the one just gone."""
        return (
            StudentEnrollment.objects.filter(student_id=student.id)
            .select_related("academic_year", "school_class", "class_section")
            .order_by("-academic_year__start_date", "-id")
        )

    @classmethod
    def sync_current_year(cls, student: Student) -> StudentEnrollment | None:
        """Records where this student is now, in the school's current year.

        Returns None when there is nothing to record: a student with no
        section yet, or a school that has not set a current year. Neither is
        an error - the backfill picks them up once the facts exist.

        An existing row is never blanked. If a student loses their section,
        the row still says which class they were in, because that is the
        thing worth keeping.
        """
        year = AcademicYear.objects.filter(school_id=student.school_id, is_current=True).first()

        if year is None or student.class_section_id is None:
            return None

        section = ClassSection.objects.select_related("school_class").filter(pk=student.class_section_id).first()

        if section is None or section.school_class.academic_year_id != year.id:
            # A section belonging to another year is not where this student
            # is *now*. Promotion moves a student into the new year's
            # section; until then there is nothing to record for this year.
            return None

        now = timezone.now()
        defaults = {
            "school_id": student.school_id,
            "school_class_id": section.school_class_id,
            "class_section_id": section.id,
            "roll_number": student.roll_number,
            "status": EnrollmentStatus.STUDYING,
            "updated_at": now,
        }
        existing = StudentEnrollment.objects.filter(student_id=student.id, academic_year_id=year.id).first()

        if existing is not None and existing.school_class_id != section.school_class_id:
            # A move to another class mid-year: the new class's fees are
            # charged from today, the school's today (docs/fees.md, F2). A
            # new enrollment leaves it null - the joining date counts.
            defaults["class_since"] = SchoolClock.for_school(student.school_id).now().date()

        enrollment, created = StudentEnrollment.objects.update_or_create(
            student_id=student.id, academic_year_id=year.id, defaults=defaults,
        )

        if created:
            StudentEnrollment.objects.filter(pk=enrollment.id).update(created_at=now)

        return enrollment

    @classmethod
    def backfill(cls, school_id: int | None = None) -> dict:
        """Gives the students who were admitted before this table existed
        their row in the current year. Idempotent: run it as often as you
        like."""
        # Students with no section are counted as skipped rather than
        # filtered away, so the number printed matches the sentence beside it.
        students = Student.objects.filter(status=StudentStatus.ACTIVE)

        if school_id is not None:
            students = students.filter(school_id=school_id)

        counted = {"written": 0, "skipped": 0}

        for student in students.iterator():
            if cls.sync_current_year(student) is None:
                counted["skipped"] += 1
            else:
                counted["written"] += 1

        return counted


class StudentService:
    # Laravel's `['school', 'classSection.schoolClass',
    # 'transportAssignment.route.vehicle', 'transportAssignment.stop']`, in
    # Django's spelling. The transport half is loaded even though transport is
    # M11's work: the key is part of the student's shape today, and Laravel
    # sends it as null for every student who does not ride a bus.
    WITH = (
        "school",
        "class_section__school_class",
        "studenttransportassignment__route__vehicle",
        "studenttransportassignment__transport_stop",
    )

    @classmethod
    def visible_to(cls, actor: User, filters: dict):
        """The students this actor may see, filtered as they asked."""
        students = Student.objects.select_related(*cls.WITH)

        students = SchoolScope.for_actor(actor).apply_to(students, filters.get("school_id"))

        year = filters.get("year")

        if year is not None and not year.is_current:
            # Another year (decided 2026-11-05): who was enrolled then, in
            # the class they were in then. One filter() call, so the year,
            # the class and a teacher's own classes all test the same
            # enrollment row rather than any row of the student's.
            then = {"enrollments__academic_year_id": year.id}
            if actor.role == UserRole.TEACHER:
                then["enrollments__class_section__class_teacher_id"] = actor.id
            if filters.get("class_section_id"):
                then["enrollments__class_section_id"] = filters["class_section_id"]
            students = students.filter(**then)
        else:
            # A teacher only ever sees students in sections they are the class
            # teacher of - never another class, regardless of filters.
            if actor.role == UserRole.TEACHER:
                students = students.filter(class_section__class_teacher_id=actor.id)

            if filters.get("class_section_id"):
                students = students.filter(class_section_id=filters["class_section_id"])

        if filters.get("status"):
            students = students.filter(status=filters["status"])

        search = filters.get("search")

        if search:
            # icontains, not contains. MySQL's collation is case-insensitive
            # and PostgreSQL's is not, so a plain LIKE means two different
            # things and the difference is silent - which is exactly the bug
            # M2 went looking for. This compiles to ILIKE.
            students = students.filter(
                Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(admission_number__icontains=search)
            )

        # `first_name` is not unique, so it needs a tiebreaker: without one a
        # page boundary can fall between two students called Aarav and show
        # one of them twice while skipping the other. MySQL and PostgreSQL
        # order ties differently, which is how the two backends were caught
        # disagreeing about a list they both thought they had sorted.
        #
        # Changed on both backends in the same commit, deliberately - a fix
        # applied to one would have been a behaviour difference this migration
        # exists not to introduce.
        #
        # One section is read the way its teacher reads it: by roll number
        # (docs/onboarding.md).
        if filters.get("class_section_id"):
            return students.order_by(*roll_numbers.ORDER)

        return students.order_by("first_name", "id")

    @classmethod
    def classes_of(cls, actor: User, school_id=None, year=None) -> list[dict]:
        """The current year's classes and sections, in class order, with how
        many active students each section has - the Students page's list down
        the side (docs/onboarding.md). A teacher sees the sections they are
        the class teacher of, and nothing else.

        Another `year` (the top bar's, decided 2026-11-05) lists that year's
        classes, each section counting the students enrolled in it then."""
        then = year is not None and not year.is_current
        in_year = Q(academic_year_id=year.id) if then else Q(academic_year__is_current=True)
        classes = SchoolScope.for_actor(actor).apply_to(
            SchoolClass.objects.select_related("school", "academic_year").filter(in_year),
            school_id,
        )
        sections = ClassSection.objects.filter(school_class__in=classes)

        if actor.role == UserRole.TEACHER:
            sections = sections.filter(class_teacher_id=actor.id)

        if then:
            sections = sections.annotate(
                student_count=Count("studentenrollment", filter=Q(studentenrollment__academic_year_id=year.id))
            ).order_by("name", "id")
        else:
            sections = sections.annotate(
                student_count=Count("student", filter=Q(student__status=StudentStatus.ACTIVE))
            ).order_by("name", "id")

        grouped: dict[int, list] = {}

        for section in sections:
            grouped.setdefault(section.school_class_id, []).append(
                {"id": section.id, "name": section.name, "students": section.student_count}
            )

        return [
            {
                "id": school_class.id,
                "name": school_class.name,
                "level": school_class.level,
                "school_id": school_class.school_id,
                "school_name": school_class.school.name,
                "academic_year_name": school_class.academic_year.name,
                "sections": grouped[school_class.id],
            }
            for school_class in classes.order_by("school__name", "level", "name", "id")
            if school_class.id in grouped
        ]

    @staticmethod
    def lock_section(class_section_id) -> None:
        """Holds the section while a number is worked out, so two admissions
        saved at once cannot both take the next one."""
        if class_section_id:
            list(ClassSection.objects.select_for_update().filter(pk=class_section_id).values_list("id", flat=True))

    @staticmethod
    def renumber(section: ClassSection, actor: User) -> int:
        """Numbers the section's active students 1, 2, 3 ... in name order
        (docs/onboarding.md). Asked for and confirmed by a person; each
        changed number is audited. Returns how many students it numbered."""
        with transaction.atomic():
            StudentService.lock_section(section.id)
            students = list(
                Student.objects.select_related(*StudentService.WITH)
                .filter(class_section_id=section.id, status=StudentStatus.ACTIVE)
                .order_by("first_name", "last_name", "id")
            )

            for number, student in enumerate(students, start=1):
                if student.roll_number != str(number):
                    StudentService.update(student, {"roll_number": str(number)})

        return len(students)

    @staticmethod
    def create(data: dict, actor: User) -> Student:
        # Never the client's school_id: an actor pinned to one school writes
        # into it whatever the request said (CLAUDE.md rule 10). The form has
        # already resolved it; this re-asks so a caller that builds the dict
        # itself - the bulk importer - cannot skip the rule.
        school_id = SchoolScope.for_actor(actor).writable_school_id(data.get("school_id"))
        now = timezone.now()

        with transaction.atomic():
            roll_number = (data.get("roll_number") or "").strip() or None

            # Left blank, the next free number in the section (docs/onboarding.md).
            if roll_number is None and data.get("class_section_id"):
                StudentService.lock_section(data["class_section_id"])
                roll_number = roll_numbers.next_free(data["class_section_id"])

            student = Student.objects.create(
                school_id=school_id,
                class_section_id=data.get("class_section_id"),
                admission_number=data["admission_number"],
                first_name=data["first_name"],
                last_name=data["last_name"],
                roll_number=roll_number,
                guardian_name=data["guardian_name"],
                guardian_mobile=data.get("guardian_mobile"),
                guardian_email=data.get("guardian_email"),
                student_mobile=data.get("student_mobile"),
                student_email=data.get("student_email"),
                address=data.get("address"),
                admission_date=data.get("admission_date"),
                gender=data.get("gender"),
                status=StudentStatus.ACTIVE,
                created_at=now,
                updated_at=now,
            )

            audit.created("students", student)
            # The guardian named on the form becomes a guardian, linked as the
            # primary contact - the same person as a sibling's when the number
            # matches (docs/parent-student-app.md).
            GuardianService.follow_student(student)
            # The history follows the student row, always through one service
            # (docs/promotion.md).
            StudentEnrollmentService.sync_current_year(student)
            # And the fees follow the history (docs/fees.md, F2).
            StudentService.sync_fees(student)

        return student

    # A change to any of these can change what the student is charged.
    FEE_FIELDS = ("class_section_id", "status", "admission_date")

    # The primary guardian link follows these (school/family_accounts.py).
    GUARDIAN_FIELDS = ("guardian_name", "guardian_mobile", "guardian_email")

    @staticmethod
    def update(student: Student, data: dict) -> Student:
        before = audit.fields_of(student)
        data = dict(data)

        with transaction.atomic():
            section_id = data.get("class_section_id", student.class_section_id)
            moved = "class_section_id" in data and data["class_section_id"] != student.class_section_id
            cleared = "roll_number" in data and roll_numbers.normalise(data["roll_number"]) is None

            # A number cleared, or a move to another section with no number
            # given, takes the next free one there (docs/onboarding.md).
            if section_id and (cleared or (moved and "roll_number" not in data)):
                StudentService.lock_section(section_id)
                data["roll_number"] = roll_numbers.next_free(section_id)

            for field, value in data.items():
                setattr(student, field, value)

            student.updated_at = timezone.now()
            student.save()
            audit.updated("students", student, before)

            if any(before.get(field) != getattr(student, field) for field in StudentService.GUARDIAN_FIELDS):
                GuardianService.follow_student(student)
            # Moving a student between sections, or renumbering them, changes
            # what this year's row should say.
            StudentEnrollmentService.sync_current_year(student)

            if any(before.get(field) != getattr(student, field) for field in StudentService.FEE_FIELDS):
                StudentService.sync_fees(student)

        return student

    @staticmethod
    def sync_fees(student: Student) -> None:
        """Reconciles the student's dues in every year still running, and
        audits it when that changed anything (docs/fees.md, F2)."""
        charged = FeeDueService.sync_student_everywhere(student)
        FeeDueService.audit(charged, entity_type="student", entity_id=student.id, school_id=student.school_id)

    @classmethod
    def activate(cls, student: Student) -> Student:
        return cls.set_status(student, StudentStatus.ACTIVE)

    @classmethod
    def deactivate(cls, student: Student) -> Student:
        return cls.set_status(student, StudentStatus.INACTIVE)

    @staticmethod
    def set_status(student: Student, status: str) -> Student:
        before = audit.fields_of(student)

        with transaction.atomic():
            student.status = status
            student.updated_at = timezone.now()
            student.save(update_fields=["status", "updated_at"])
            action = "student.activated" if status == StudentStatus.ACTIVE else "student.deactivated"
            audit.updated("students", student, before, action=action)

            if before.get("status") != status:
                # Leaving cancels what falls due after today; coming back
                # charges it again (docs/fees.md, F2).
                StudentService.sync_fees(student)

        return student


def as_date(value) -> dt.date:
    """A date from either a date or a `YYYY-MM-DD` string."""
    if isinstance(value, dt.date):
        return value

    return dt.date.fromisoformat(str(value)[:10])


def assert_not_too_late(school_id: int, module: str, date) -> None:
    """The school's limit on marking a register late (module settings,
    docs/settings.md): a date more than this many days before today, on the
    school's clock, is refused. Zero means today only."""
    limit = modules.setting(school_id, module, "max_backdate_days")
    today = SchoolClock.for_school(school_id).now().date()

    if as_date(date) < today - dt.timedelta(days=limit):
        raise SettingRefused(
            "Attendance can only be marked for today"
            + (f" or the last {limit} day{'s' if limit != 1 else ''}" if limit else "")
            + "."
        )


class ModuleSettingService:
    """Which modules a school has on, and each module's own settings
    (docs/settings.md). A row appears the first time somebody touches a
    module for a school; until then the defaults apply."""

    @staticmethod
    def update(school_id: int, module: str, data: dict, actor: User):
        row = ModuleSetting.objects.filter(school_id=school_id, module=module).first()
        now = timezone.now()
        creating = row is None

        if creating:
            row = ModuleSetting(school_id=school_id, module=module, settings=None, created_at=now)

        before = audit.fields_of(row)

        for switch in ("platform_enabled", "school_enabled"):
            if switch in data:
                setattr(row, switch, data[switch])

        if data.get("settings") is not None:
            row.settings = {**(row.settings or {}), **data["settings"]}

        row.updated_by_id = actor.id
        row.updated_at = now
        row.save()

        if creating:
            audit.created("settings", row, school_id=school_id)
        else:
            audit.updated("settings", row, before, school_id=school_id)

        return ModuleSetting.objects.select_related("updated_by").get(pk=row.pk)


class RolePermissionService:
    """The roles and permissions matrix (docs/settings.md). Only cells that
    differ from the defaults are stored, so resetting is deleting them."""

    @staticmethod
    def save(submitted: dict, actor: User) -> None:
        now = timezone.now()
        current = permissions.matrix()

        with transaction.atomic():
            for role, cells in submitted.items():
                for module, level in cells.items():
                    if current[role][module] == level:
                        continue

                    if level == permissions.DEFAULTS[role][module]:
                        RolePermission.objects.filter(role=role, module=module).delete()
                    else:
                        RolePermission.objects.update_or_create(
                            role=role, module=module,
                            defaults={"level": level, "updated_by_id": actor.id, "updated_at": now, "created_at": now},
                        )

                    audit.record(
                        action="permission.changed", module="settings", entity_type="role_permission",
                        entity_id=None, school_id=None,
                        old={"role": role, "module": module, "level": current[role][module]},
                        new={"role": role, "module": module, "level": level},
                    )

    @staticmethod
    def reset(actor: User) -> None:
        with transaction.atomic():
            changed = list(RolePermission.objects.values_list("role", "module", "level"))
            RolePermission.objects.all().delete()

            for role, module, level in changed:
                audit.record(
                    action="permission.changed", module="settings", entity_type="role_permission",
                    entity_id=None, school_id=None,
                    old={"role": role, "module": module, "level": level},
                    new={"role": role, "module": module, "level": permissions.DEFAULTS[role][module]},
                )


class ProfileService:
    """A person changing their own details (docs/profile.md). Every method
    acts on the account it is given and nothing else - the views pass the
    signed-in user, never an id from the request."""

    USER_FIELDS = ("first_name", "last_name", "mobile")

    @classmethod
    def update(cls, user: User, data: dict) -> User:
        profile = user.staff_profile

        if "address" in data and profile is None:
            raise NoStaffRecord("A home address is kept on a staff record, and this account has none.")

        if "mobile" in data and UserRole.is_crew(user.role) and data["mobile"] != user.mobile:
            raise KeptBySchoolOffice(
                "Your mobile number is how you sign in, so only your school office can change it."
            )

        now = timezone.now()

        with transaction.atomic():
            user_changes = {field: data[field] for field in cls.USER_FIELDS if field in data}

            if user_changes:
                before = audit.fields_of(user)

                for field, value in user_changes.items():
                    setattr(user, field, value)

                user.updated_at = now
                user.save(update_fields=[*user_changes, "updated_at"])
                audit.updated("users", user, before, action="profile.updated")

            if "address" in data:
                before = audit.fields_of(profile)
                profile.address = data["address"]
                profile.updated_at = now
                profile.save(update_fields=["address", "updated_at"])
                audit.updated("staff", profile, before, action="profile.updated")

        return User.objects.select_related("school").get(pk=user.pk)

    @staticmethod
    def change_email(user: User, email: str, current_token) -> User:
        """A new sign-in address. Every other session ends - whoever held one
        was signed in under the old address - and the old address is told,
        so a change nobody asked for does not go unnoticed."""
        old = user.email
        now = timezone.now()

        with transaction.atomic():
            User.objects.filter(pk=user.pk).update(email=email, email_verified_at=None, updated_at=now)
            ended = tokens.revoke_all(user, keep=current_token)

            # Written inside the transaction: the notice is queued if and only
            # if the change was committed.
            queue.push(jobs.EMAIL_CHANGED_NOTICE, {"user_id": user.id, "old_email": old})

            audit.record(
                action="user.email_changed", module="users", entity_type="user", entity_id=user.id,
                school_id=user.school_id, old={"email": old}, new={"email": email, "other_sessions_ended": ended},
            )

        return User.objects.select_related("school").get(pk=user.pk)

    @staticmethod
    def set_photo(user: User, data: bytes, extension: str) -> User:
        """Stores the new photo, points the account at it, and only then
        removes the old file - so a failure part-way never leaves the
        account pointing at nothing."""
        old = user.photo_path
        path = photos.store(data, extension)

        try:
            with transaction.atomic():
                User.objects.filter(pk=user.pk).update(photo_path=path, updated_at=timezone.now())
                audit.record(
                    action="profile.photo_changed", module="users", entity_type="user", entity_id=user.id,
                    school_id=user.school_id, new={"had_photo": old is not None},
                )
        except Exception:
            photos.remove(path)
            raise

        photos.remove(old)

        return User.objects.select_related("school").get(pk=user.pk)

    @staticmethod
    def remove_photo(user: User) -> User:
        old = user.photo_path

        if old is None:
            return user

        with transaction.atomic():
            User.objects.filter(pk=user.pk).update(photo_path=None, updated_at=timezone.now())
            audit.record(
                action="profile.photo_removed", module="users", entity_type="user", entity_id=user.id,
                school_id=user.school_id,
            )

        photos.remove(old)

        return User.objects.select_related("school").get(pk=user.pk)


class AttendantService:
    """How a Bus Attendant signs in, and how an administrator looks after it
    (school/attendants.py has the rules; docs/maps.md the reasons).

    Everything a sign-in attempt does is written before any error is raised,
    so a wrong guess is counted whatever happens next.
    """

    MODULE = "auth"

    @staticmethod
    def credential_of(profile) -> AttendantCredential:
        credential = AttendantCredential.objects.filter(user_id=profile.user_id).first()

        if not UserRole.is_crew(profile.user.role) or credential is None:
            raise NotAnAttendant("Only bus crew - a driver or an attendant - sign in with a setup code and passcode.")

        return credential

    @classmethod
    def issue_setup_code(cls, profile, actor: User) -> tuple[str, dt.datetime]:
        """A fresh one-time code, replacing any earlier one. Shown to the
        administrator once and never stored in clear."""
        credential = cls.credential_of(profile)

        if not profile.user.is_active():
            raise NotAnAttendant("This account is switched off. Switch it on before issuing a setup code.")

        code = attendants.new_setup_code()
        expires = timezone.now() + dt.timedelta(hours=attendants.SETUP_CODE_HOURS)

        AttendantCredential.objects.filter(pk=credential.pk).update(
            setup_code=hashing.make(code), setup_code_expires_at=expires, setup_code_issued_by_id=actor.id,
            updated_at=timezone.now(),
        )
        audit.record(action="attendant.setup_code_issued", module="staff", entity_type="user",
                     entity_id=profile.user_id, school_id=profile.school_id, new={"expires_at": expires})

        return code, expires

    @staticmethod
    def devices_of(profile):
        return AttendantDevice.objects.filter(user_id=profile.user_id).order_by("-created_at", "-id")

    @staticmethod
    def revoke_device(profile, device) -> None:
        """A lost or replaced phone. Every session the attendant has ends too:
        a token cannot say which phone it was issued to, and signing in again
        on the phone they still have takes a passcode."""
        now = timezone.now()

        with transaction.atomic():
            AttendantDevice.objects.filter(pk=device.pk).update(revoked_at=now, updated_at=now)
            ended = tokens.revoke_all(profile.user)
            audit.record(action="attendant.device_revoked", module="staff", entity_type="user",
                         entity_id=profile.user_id, school_id=profile.school_id,
                         new={"device": device.name, "sessions_ended": ended})

    @classmethod
    def credential_for_mobile(cls, mobile: str):
        return (
            AttendantCredential.objects.select_related("user__school")
            .filter(login_mobile=attendants.login_mobile(mobile))
            .first()
        )

    @classmethod
    def assert_not_locked(cls, credential) -> None:
        if credential.locked_at is not None:
            raise PasscodeLocked()

    @classmethod
    def count_failure(cls, credential) -> int:
        """One more wrong guess; the account locks at the limit. An UPDATE ...
        + 1, so two guesses at once cannot both read four and both write five."""
        AttendantCredential.objects.filter(pk=credential.pk).update(failed_attempts=F("failed_attempts") + 1)
        attempts = AttendantCredential.objects.values_list("failed_attempts", flat=True).get(pk=credential.pk)
        user = credential.user

        audit.record(actor=user, action="user.sign_in_failed", module=cls.MODULE, entity_type="user",
                     entity_id=user.id, school_id=user.school_id, new={"attempts": attempts, "method": "passcode"})

        if attempts >= attendants.MAX_ATTEMPTS:
            AttendantCredential.objects.filter(pk=credential.pk).update(locked_at=timezone.now())
            audit.record(actor=user, action="user.locked", module=cls.MODULE, entity_type="user",
                         entity_id=user.id, school_id=user.school_id, new={"attempts": attempts, "method": "passcode"})

        return attempts

    @classmethod
    def count_setup_failure(cls, credential) -> None:
        """One more wrong setup code. Kept apart from the passcode count, and
        at the limit it cancels the code rather than locking anything.

        Counted from the audit trail - wrong guesses since this code was
        issued - so the count lives in the database beside the code itself
        and goes when the code does."""
        user = credential.user
        audit.record(actor=user, action="attendant.setup_failed", module=cls.MODULE, entity_type="user",
                     entity_id=user.id, school_id=user.school_id)

        issued_at = as_utc(credential.setup_code_expires_at) - dt.timedelta(hours=attendants.SETUP_CODE_HOURS)
        attempts = AuditLog.objects.filter(
            action="attendant.setup_failed", entity_type="user", entity_id=user.id, created_at__gte=issued_at
        ).count()

        if attempts >= attendants.MAX_SETUP_ATTEMPTS:
            AttendantCredential.objects.filter(pk=credential.pk).update(
                setup_code=None, setup_code_expires_at=None, updated_at=timezone.now()
            )
            audit.record(actor=user, action="attendant.setup_code_cancelled", module=cls.MODULE, entity_type="user",
                         entity_id=user.id, school_id=user.school_id, new={"attempts": attempts})

    @classmethod
    def setup(cls, mobile: str, setup_code: str, passcode: str, device_name: str | None, user_agent: str | None):
        """Registers this phone with the setup code and sets the passcode.
        Returns (user, token, device secret) - the secret, once."""
        credential = cls.credential_for_mobile(mobile)
        fresh = (
            credential is not None
            and credential.setup_code
            and credential.setup_code_expires_at
            and as_utc(credential.setup_code_expires_at) > timezone.now()
        )

        if not fresh:
            # A number nobody signs in with, or nobody waiting to set up:
            # checked against a hash of nothing, so it does not answer
            # measurably faster than a wrong code, and counted nowhere -
            # nobody can lock a driver out of the phone they already use by
            # knowing their number (docs/maps.md, "Bus crew sign-in").
            hashing.check(setup_code, hashing.NO_SUCH_ACCOUNT)
            raise SetupCodeRejected()

        if not hashing.check(setup_code, credential.setup_code):
            cls.count_setup_failure(credential)
            raise SetupCodeRejected()

        # Only past the code: a locked account says so to somebody holding a
        # code the office just issued, and to nobody else.
        cls.assert_not_locked(credential)

        user = credential.user

        if not user.is_active():
            raise AccountInactive()

        tenancy.assert_school_on(user)

        secret = attendants.new_device_secret()
        now = timezone.now()
        name = (device_name or tokens.describe_device(user_agent) or "A phone")[:120]

        with transaction.atomic():
            AttendantCredential.objects.filter(pk=credential.pk).update(
                passcode=hashing.make(passcode), setup_code=None, setup_code_expires_at=None,
                failed_attempts=0, updated_at=now,
            )
            AttendantDevice.objects.create(
                user_id=user.id, name=name, secret=attendants.device_digest(secret), last_used_at=now,
                created_at=now, updated_at=now,
            )
            audit.record(actor=user, action="attendant.device_registered", module=cls.MODULE, entity_type="user",
                         entity_id=user.id, school_id=user.school_id, new={"device": name})
            token = tokens.issue(user, user_agent)

        return user, token, secret

    @classmethod
    def login(cls, mobile: str, passcode: str, device_secret: str, user_agent: str | None, tenant: School | None = None):
        credential = cls.credential_for_mobile(mobile)
        device = (
            AttendantDevice.objects.filter(secret=attendants.device_digest(device_secret), revoked_at__isnull=True).first()
            if credential is not None else None
        )

        # An unknown number and a phone not registered to it are one answer.
        # The passcode is not checked at all without a registered device, so
        # guessing it from anywhere else teaches nothing.
        if credential is None or device is None or device.user_id != credential.user_id:
            raise DeviceNotRegistered()

        cls.assert_not_locked(credential)

        if not credential.passcode or not hashing.check(passcode, credential.passcode):
            attempts = cls.count_failure(credential)
            left = attendants.MAX_ATTEMPTS - attempts

            if left <= 0:
                raise PasscodeLocked()

            raise WrongPasscode(f"Wrong passcode. {left} {'try' if left == 1 else 'tries'} left.")

        user = credential.user

        if not user.is_active():
            raise AccountInactive()

        tenancy.assert_school_on(user)
        tenancy.assert_belongs(user, tenant)

        now = timezone.now()
        AttendantCredential.objects.filter(pk=credential.pk).update(failed_attempts=0, updated_at=now)
        AttendantDevice.objects.filter(pk=device.pk).update(last_used_at=now, updated_at=now)
        token = tokens.issue(user, user_agent)
        audit.record(actor=user, action="user.signed_in", module=cls.MODULE, entity_type="user",
                     entity_id=user.id, school_id=user.school_id, new={"device": device.name, "method": "passcode"})

        return user, token


class TripSyncService:
    """Marks an attendant made on the bus, sent in a batch - often long after
    they were made, when signal came back (docs/maps.md, "Offline").

    Each mark carries an id the phone made and the time it happened. The id
    makes a resend harmless: a mark that already arrived is reported as a
    duplicate and not recorded again. Each mark gets its own answer - applied,
    duplicate or rejected with a reason the phone shows - and one mark that
    can no longer be applied does not stop the rest.
    """

    # A phone clock a little fast is normal; one an hour ahead is not.
    FUTURE_SLACK = dt.timedelta(minutes=5)
    MAX_AGE = dt.timedelta(hours=12)

    @classmethod
    def sync(cls, trip, operations: list[dict], actor: User) -> list[dict]:
        return [cls.apply(trip, op, actor) for op in operations]

    @classmethod
    def apply(cls, trip, op: dict, actor: User) -> dict:
        answer = {"client_id": op["client_id"], "type": op["type"]}

        if TransportTripEvent.objects.filter(trip_id=trip.pk, client_id=op["client_id"]).exists():
            return {**answer, "status": "duplicate"}

        trip = TransportTrip.objects.select_related("route", "vehicle").get(pk=trip.pk)

        # A bus usually carries a driver and an attendant, and either may
        # mark a child. Both tapping Boarded is not a mistake and not a
        # resend - it is two people doing their job - so the second one is
        # told who got there first rather than quietly writing a second
        # event for a state the child is already in (docs/driver-app.md).
        settled = cls.already_marked(trip, op)

        if settled:
            return {**answer, "status": "already_marked", "reason": settled}

        problem = cls.problem_with(trip, op)

        if problem:
            return {**answer, "status": "rejected", "reason": problem}

        try:
            with transaction.atomic():
                cls.perform(trip, op, actor)
        except ApiError as refused:
            return {**answer, "status": "rejected", "reason": refused.message}

        return {**answer, "status": "applied"}

    # What the phone sends against the state it would put a child in.
    MARKS = {"boarded": TripRiderStatus.BOARDED, "dropped": TripRiderStatus.DROPPED,
             "absent": TripRiderStatus.ABSENT}

    @classmethod
    def already_marked(cls, trip, op: dict) -> str | None:
        """Who already put this child in the state this mark asks for, and
        when - or None if nobody has."""
        wanted = cls.MARKS.get(op["type"])

        if wanted is None or op["student_id"] is None:
            return None

        rider = TransportTripRider.objects.filter(trip_id=trip.pk, student_id=op["student_id"]).first()

        if rider is None or rider.status != wanted:
            return None

        event = (
            TransportTripEvent.objects.filter(trip_id=trip.pk, student_id=op["student_id"], type=op["type"])
            .select_related("recorded_by")
            .order_by("-recorded_at", "-id")
            .first()
        )

        if event is None:
            return f"Already marked {wanted}."

        at = SchoolClock.for_school(trip.school_id).format(event.recorded_at, TIME)

        return f"{event.recorded_by.name} marked them {wanted} at {at}."

    @classmethod
    def problem_with(cls, trip, op: dict) -> str | None:
        now = timezone.now()
        happened = op["occurred_at"]

        if happened > now + cls.FUTURE_SLACK:
            return "The phone's clock is ahead of the school's; check its date and time."

        if happened < now - cls.MAX_AGE:
            return "This mark is more than 12 hours old and was not recorded."

        if trip.status != TripStatus.IN_PROGRESS:
            return "The trip had already ended, so this mark was not recorded."

        if happened < as_utc(trip.started_at) - dt.timedelta(minutes=1):
            return "This mark is from before the trip started."

        if op["stop_id"] is not None and not TransportStop.objects.filter(pk=op["stop_id"], route_id=trip.route_id).exists():
            return "That stop is not on this trip's route."

        if op["student_id"] is not None:
            rider = TransportTripRider.objects.filter(trip_id=trip.pk, student_id=op["student_id"]).first()

            if rider is None:
                return "That student is not on this trip."

            status = {"boarded": TripRiderStatus.BOARDED, "dropped": TripRiderStatus.DROPPED,
                      "absent": TripRiderStatus.ABSENT}.get(op["type"])

            if status is not None and rider.status != status and not TripRiderStatus.can_become(rider.status, status):
                return f"Already marked {rider.status}; it cannot be changed to {status}."

        return None

    @staticmethod
    def perform(trip, op: dict, actor: User) -> None:
        kind = op["type"]
        at = op["occurred_at"]
        client_id = op["client_id"]
        service = TransportTripService

        if kind == "stop_reached":
            service.reach_stop(trip, TransportStop.objects.get(pk=op["stop_id"]), actor, at, client_id,
                               auto=op.get("auto", False))
        elif kind == "delay":
            service.report_delay(trip, op["minutes"], actor, at, client_id)
        elif kind in ("boarded", "dropped", "absent"):
            student = Student.objects.get(pk=op["student_id"])
            rider = TransportTripRider.objects.get(trip_id=trip.pk, student_id=student.pk)

            # The office may already have marked the same thing - that is the
            # outcome the attendant wanted, recorded once.
            if rider.status == kind:
                service.record(trip, TripEventType(kind), actor, student=student, at=at, client_id=client_id,
                               note="Already marked by the office")
                return

            service.update_rider(trip, student, kind, actor, at, client_id)
        elif kind == "guardian_called":
            student = Student.objects.get(pk=op["student_id"])
            service.record(trip, TripEventType.GUARDIAN_CALLED, actor, student=student, at=at, client_id=client_id,
                           note=f"Called {student.guardian_name}")
            audit.record(action="transport_trip.guardian_called", module="transport", entity_type="transport_trip",
                         entity_id=trip.pk, school_id=trip.school_id, new={"student_id": student.pk})
        elif kind == "sos":
            service.raise_sos(trip, actor, at, client_id)
        elif kind == "end":
            service.end(trip, actor, at, client_id)


class TripLocationService:
    """Where the bus is: positions from the phone of whoever runs the trip,
    while it is in progress (docs/maps.md, M3). No map provider involved."""

    MAX_ACCURACY_M = 100
    KEEP_DAYS = 30
    STALE_AFTER = dt.timedelta(minutes=2)

    @classmethod
    def record(cls, trip, points: list[dict], actor: User) -> dict:
        """Stores the points that make sense and counts the rest. A point is
        refused for poor accuracy, a clock in the future, or a time outside
        the trip - never the whole batch for one bad point.

        A completed trip still takes the points taken before it ended: a
        phone out of signal for the last stretch sends its End mark and its
        positions separately, and the End often lands first
        (docs/mobile-apps-review.md, 2.3). A batch with nothing from before
        the end - or any batch for a cancelled trip - is the old answer,
        TRIP_NOT_IN_PROGRESS, which tells the phone to stop sharing."""
        ended = as_utc(trip.ended_at) if trip.status == TripStatus.COMPLETED and trip.ended_at else None

        if trip.status != TripStatus.IN_PROGRESS and ended is None:
            raise TripRule.not_in_progress()

        now = timezone.now()
        started = as_utc(trip.started_at) - dt.timedelta(minutes=1)
        latest = ended + dt.timedelta(minutes=1) if ended else now + dt.timedelta(minutes=2)

        if ended is not None and not any(started <= point["recorded_at"] <= latest for point in points):
            raise TripRule.not_in_progress()

        first_from_this_person = not TransportTripLocation.objects.filter(trip_id=trip.pk, recorded_by_id=actor.id).exists()
        kept = []
        refused = 0

        for point in points:
            accurate = point["accuracy_m"] is None or point["accuracy_m"] <= cls.MAX_ACCURACY_M
            timely = started <= point["recorded_at"] <= latest

            if not (accurate and timely):
                refused += 1
                continue

            kept.append(TransportTripLocation(
                school_id=trip.school_id, trip_id=trip.pk, recorded_by_id=actor.id, created_at=now, updated_at=now,
                **point,
            ))

        TransportTripLocation.objects.bulk_create(kept)

        # Recorded once per person per trip - that sharing began - never each
        # point, which would bury the audit trail.
        if kept and first_from_this_person:
            audit.record(action="transport_trip.location_shared", module="transport", entity_type="transport_trip",
                         entity_id=trip.pk, school_id=trip.school_id)

        # "The bus is near your stop", in the Family app (F4). Never fails
        # the upload; imported here because family_bus builds on this class.
        # Only while the bus is still on its way: a late point from a trip
        # already over tells no parent anything true.
        if kept and ended is None:
            from .family_bus import alert_near_stops

            alert_near_stops(trip)

        # `in_progress` false tells the phone to stop sharing once these
        # late points are in.
        return {"accepted": len(kept), "refused": refused, "in_progress": ended is None}

    @classmethod
    def live(cls, trip) -> dict:
        """The latest position, how old it is, the next stop with how far
        away it is in a straight line, and when the bus should reach it and
        finish the run - see `_eta` for where those two come from."""
        from . import geo

        latest = TransportTripLocation.objects.filter(trip_id=trip.pk).order_by("-recorded_at", "-id").first()
        reached = set(
            TransportTripEvent.objects.filter(trip_id=trip.pk, type=TripEventType.STOP_REACHED)
            .values_list("stop_id", flat=True)
        )
        next_stop = (
            TransportStop.objects.filter(route_id=trip.route_id).exclude(pk__in=reached).order_by("sequence_number").first()
            if trip.status == TripStatus.IN_PROGRESS else None
        )
        now = timezone.now()

        position = None

        if latest is not None:
            age = (now - as_utc(latest.recorded_at)).total_seconds()
            position = {
                "latitude": str(latest.latitude),
                "longitude": str(latest.longitude),
                "accuracy_m": None if latest.accuracy_m is None else float(latest.accuracy_m),
                "speed_mps": None if latest.speed_mps is None else float(latest.speed_mps),
                "heading": None if latest.heading is None else float(latest.heading),
                "recorded_at": latest.recorded_at,
                "age_seconds": int(age),
                "is_stale": age > cls.STALE_AFTER.total_seconds(),
            }

        stop = None

        if next_stop is not None:
            distance = None

            if latest is not None and next_stop.latitude is not None:
                distance = round(geo.distance_m(latest.latitude, latest.longitude, next_stop.latitude, next_stop.longitude))

            stop = {
                "id": next_stop.pk, "name": next_stop.name, "sequence_number": next_stop.sequence_number,
                "latitude": None if next_stop.latitude is None else str(next_stop.latitude),
                "longitude": None if next_stop.longitude is None else str(next_stop.longitude),
                "straight_line_distance_m": distance,
            }

        if stop is not None:
            to_next, to_finish = cls._eta(trip, next_stop, latest)
            stop["eta_seconds"] = to_next
        else:
            to_finish = None

        return {
            "trip_id": trip.pk,
            "status": trip.status,
            "position": position,
            "next_stop": stop,
            "finishes_in_seconds": to_finish,
        }

    @classmethod
    def _eta(cls, trip, next_stop, latest) -> tuple[int | None, int | None]:
        """How long to the next stop, and to the end of the run.

        From the leg durations Google gave when the road was worked out, not
        from a call per refresh: a trip watched by five people for an hour
        would otherwise be twelve hundred calls for a number that barely
        moves. The leg is the road between the stop before this one and this
        one; how much of it is left is taken from the straight-line distance
        still to cover, which is the only thing a position can tell us.

        **Null rather than a guess**, in every case where the stored legs do
        not describe where the bus actually is:

        - nobody has shared a position, so there is no "how far left";
        - the next stop, or the one before it, is not on the map;
        - the next stop is the first of the run. A pickup starts wherever
          the bus happened to be, and a drop starts at the school, which is
          a road Google was never asked about - the stored path runs the
          stops in order and then the school.

        The straight-line share is an approximation, and deliberately a
        conservative one: it is the fraction of the leg still to cover as
        the crow flies, applied to the time the road actually took.
        """
        from . import geo, route_paths

        if latest is None or next_stop is None or next_stop.latitude is None:
            return (None, None)

        route = TransportRoute.objects.select_related("school").filter(pk=trip.route_id).first()

        if route is None:
            return (None, None)

        legs = route_paths.legs_of(route)
        placed = list(
            TransportStop.objects.filter(route_id=trip.route_id, latitude__isnull=False, longitude__isnull=False)
            .order_by("sequence_number", "id")
        )
        ids = [each.pk for each in placed]

        if next_stop.pk not in ids:
            return (None, None)

        # The leg into this stop is the one before it: leg i joins placed
        # point i to point i + 1, in the order route_paths.points_for builds.
        index = ids.index(next_stop.pk) - 1

        if index < 0 or index >= len(legs):
            return (None, None)

        duration = legs[index].get("duration_s")

        if not isinstance(duration, (int, float)) or isinstance(duration, bool) or duration < 0:
            return (None, None)

        previous = placed[index]
        whole = geo.distance_m(previous.latitude, previous.longitude, next_stop.latitude, next_stop.longitude)

        if whole <= 0:
            return (None, None)

        left = geo.distance_m(latest.latitude, latest.longitude, next_stop.latitude, next_stop.longitude)
        # Capped at the whole leg: a bus that has overshot the stop and is
        # coming back is further away than the leg is long, and "longer than
        # the drive itself" is not a useful thing to tell anybody. Never
        # capped below - a distance has no sign.
        share = min(1.0, left / whole)
        to_next = round(duration * share)

        # What is still to travel after this leg. A pickup ends at the
        # school, which is the last stored leg; a drop ends at the last
        # stop, so the leg from there to the school is one it never drives.
        journey = legs if trip.direction == TripDirection.PICKUP else legs[: max(len(placed) - 1, 0)]
        after = sum(
            leg["duration_s"]
            for leg in journey[index + 1:]
            if isinstance(leg.get("duration_s"), (int, float)) and not isinstance(leg["duration_s"], bool)
        )

        return (to_next, to_next + round(after))

    @classmethod
    def purge(cls, days: int | None = None) -> int:
        """Positions older than the retention period go. Run daily by cron."""
        cutoff = timezone.now() - dt.timedelta(days=days or cls.KEEP_DAYS)
        deleted, _ = TransportTripLocation.objects.filter(recorded_at__lt=cutoff).delete()

        return deleted
