"""Every failure this API can return, in the one shape the client can read.

`{code, message, details}` - CLAUDE.md rule 12, and a direct port of
backend/app/Exceptions/ApiExceptionRenderer.php. The Flutter client renders
`message` to the user and reads `details.errors` to mark up a form, so an
error that arrives in a different shape is an error the user never sees
properly. That makes this file contract, not plumbing.

Only the codes M8's endpoints can raise are here. The rest arrive with the
modules that raise them, rather than sitting unreachable in a match arm that
nothing has tested.

Nothing here ever puts a password, a token or an Authorization header into a
message or a log line (CLAUDE.md rule 11), and a genuinely unexpected failure
answers SERVER_ERROR with nothing else - no SQL, no stack trace.
"""

from __future__ import annotations

import logging

from django.http import Http404, JsonResponse
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
)
from rest_framework.exceptions import ValidationError as DrfValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


class ApiError(APIException):
    """A failure with a code the client is expected to branch on.

    Subclasses name their own status and code, the way the PHP exceptions did:
    the code is part of the contract, so it belongs on the exception rather
    than in a lookup somewhere else that can drift out of step.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "HTTP_ERROR"

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class AccountInactive(ApiError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "ACCOUNT_INACTIVE"

    def __init__(self, message: str = "This account has been deactivated. Contact your school administrator.") -> None:
        super().__init__(message)


class AccountLocked(ApiError):
    """Too many wrong passwords in a row (Phase 21, docs/security.md).

    423 Locked, and said plainly with how long is left: a person who has
    forgotten their password should know to wait or reset it, not keep
    guessing at a form that will refuse even the right answer.
    """

    status_code = 423
    error_code = "ACCOUNT_LOCKED"

    def __init__(self, minutes: int) -> None:
        unit = "minute" if minutes == 1 else "minutes"
        super().__init__(
            f"Too many failed sign-in attempts. Try again in {minutes} {unit}, reset your password, "
            "or ask your school administrator to unlock the account."
        )


class Unauthenticated(ApiError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "UNAUTHENTICATED"


class MapsUnavailable(ApiError):
    """Google could not be asked (docs/maps.md).

    503 rather than 500: nothing here is broken. Either no key is set up or
    Google is unreachable, and the app's answer to both is the same - fall
    back to the list screen, and let somebody type the coordinates in by
    hand if they have them.
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "MAPS_UNAVAILABLE"


class InvalidCoordinate(ApiError):
    status_code = 422
    error_code = "VALIDATION_ERROR"


class InvalidPostalCode(ApiError):
    status_code = 422
    error_code = "VALIDATION_ERROR"


class HolidayOverlap(ApiError):
    """Two holidays covering the same day.

    Refused rather than merged: which one a date belongs to decides what the
    calendar says it is, and guessing would put the wrong reason next to a
    closed day.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "HOLIDAY_OVERLAP"


class AttendanceAlreadySubmitted(ApiError):
    """A register for this class and day already exists.

    Refused rather than overwritten: a duplicate tap must not silently
    replace a different set of marks. Correcting a day is its own action.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "ATTENDANCE_ALREADY_SUBMITTED"


class AttendanceOnHoliday(ApiError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "ATTENDANCE_ON_HOLIDAY"


class NonWorkingDay(ApiError):
    """A weekend. Refused for the same reason a holiday is: every
    working-day figure in the product excludes both, so a Saturday register
    that no percentage counts is worse than none."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "NON_WORKING_DAY"


class AssessmentPublished(ApiError):
    """A published result has already been sent to guardians.

    409 rather than 422: the request is well formed and the test is real -
    the answer is no because of what has already happened to it.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "ASSESSMENT_PUBLISHED"


class MaxMarksLocked(ApiError):
    """A test somebody has already been marked out of cannot be re-scaled.

    422 rather than 409: the request is refused by a rule about the field it
    is trying to change, and the client marks that field up.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "MAX_MARKS_LOCKED"


class AssessmentNotPublished(ApiError):
    """Nothing to take back: this test is already a draft.

    409 for the same reason as its opposite - the request is well formed and
    the test is real; the answer is no because of the state it is in.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "ASSESSMENT_NOT_PUBLISHED"


class SameAcademicYear(ApiError):
    """A class cannot be promoted into the year it is already in.

    422: the request is well formed and the pairing is not, and the fix is to
    pick a different year.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "SAME_ACADEMIC_YEAR"


class TargetYearNotFound(ApiError):
    """The year to promote into does not belong to this school.

    404 rather than 403: another school's year is not a year this one may be
    told about, even to be refused it.
    """

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "TARGET_YEAR_NOT_FOUND"


class TargetSectionMismatch(ApiError):
    """The named section is not in the year being promoted into.

    The one refusal that stops children being moved into somebody else's
    class by changing an id in the request.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "TARGET_SECTION_MISMATCH"


class StudentHasFinished(ApiError):
    """A graduated student is not on the roll any more.

    They keep every record they earned and take no new place: no bus seat,
    no register, no promotion into a further year. 409 rather than 422 - the
    request is well formed, and the answer is no because of what has already
    happened to them (docs/promotion.md).
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "STUDENT_HAS_FINISHED"


class AlreadyEnrolled(ApiError):
    """A student in this batch already has a place in the target year.

    409: the request is well formed and the answer is no because of what has
    already happened - somebody promoted them, or admitted them straight into
    the new year. The unique key on (student, year) is what really enforces
    it; this is the same rule, said in a sentence.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "ALREADY_ENROLLED"


class RosterChanged(ApiError):
    """The class is not the class that was previewed.

    The refusal that matters in practice: two administrators, one admits a
    child while the other is reviewing, and the run must refuse rather than
    quietly promote a stale list.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "ROSTER_CHANGED"


class NothingToPromote(ApiError):
    """An empty section, or a batch that names nobody."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "NOTHING_TO_PROMOTE"


class RetainClassMissing(ApiError):
    """A child held back needs the same class to exist in the new year.

    Retaining means repeating the year in the same class, so a school that
    has not set that class up in the target year is asked to, rather than
    having a child quietly promoted or silently dropped from the batch.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "RETAIN_CLASS_MISSING"


class MarksIncomplete(ApiError):
    """A class with anybody unmarked cannot be published.

    422 rather than 409: it is a rule about what the sheet contains, and the
    fix is to fill it in.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "MARKS_INCOMPLETE"


class HasDependentRecords(ApiError):
    """Something is still built on top of this, so it cannot be removed.

    409 rather than 422: the request was well formed and the record is real -
    the answer is no because of what else exists. The message names what is in
    the way, because "cannot delete" without a reason sends somebody hunting.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "HAS_DEPENDENT_RECORDS"


class BulkImportFailed(ApiError):
    """A file that could not be imported, and every reason why.

    422 rather than 409: the upload was a malformed request, and the client
    renders the rows exactly as it renders field errors.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "BULK_IMPORT_FAILED"

    def __init__(self, label: str, row_errors: list[dict], row_count: int) -> None:
        self.label = label
        super().__init__(
            "Nothing was imported. Fix the rows below and upload the file again.",
            {"rows": row_errors, "row_count": row_count},
        )


class LeaveOverlap(ApiError):
    """A second live request for days already spoken for.

    Refused rather than merged: a staff member's history should never carry
    two pending or approved requests covering the same day, because the
    attendance sync would then have two answers for what that day was.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "LEAVE_OVERLAP"


class LeaveAlreadyReviewed(ApiError):
    """Approve or reject, once. A decision is not re-taken through the same
    endpoint that took it, so a second reviewer's click cannot quietly
    overturn the first's."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "LEAVE_ALREADY_REVIEWED"


class LeaveOnNonWorkingDays(ApiError):
    """A range with no working day in it. There is nothing to take leave
    from: weekends and holidays are already not attendance days."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "LEAVE_ON_NON_WORKING_DAYS"


class StaffProfileRequired(ApiError):
    """The actor has no employment record to apply against.

    409 and a sentence naming the fix, rather than the 403 the shape invites:
    the role is allowed to apply, the data simply is not there yet, and
    "forbidden" would send the user arguing with the wrong person.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "STAFF_PROFILE_REQUIRED"


class TeacherScheduleConflict(ApiError):
    """One teacher, two class sections, the same period of the same day.

    The one clash the table's own unique key cannot catch: it guards a class
    section's grid, and this is a collision between two of them.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "TEACHER_SCHEDULE_CONFLICT"


class TeachingReportOnHoliday(ApiError):
    """Nothing was taught, so there is nothing to report. Named separately
    from a weekend so the refusal can say which holiday."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "TEACHING_REPORT_ON_HOLIDAY"


class TeachingReportAlreadySubmitted(ApiError):
    """One report per period per day. A second tap must not file a second
    report that the HOD then has to work out which of to believe."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "TEACHING_REPORT_ALREADY_SUBMITTED"


class TeachingReportAlreadyReviewed(ApiError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "TEACHING_REPORT_ALREADY_REVIEWED"


class TeachingReportReturned(ApiError):
    """Already sent back to its teacher, who has not sent it again yet."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "TEACHING_REPORT_RETURNED"


class TeachingReportNotReturned(ApiError):
    """Only a report sent back for changes can be changed."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "TEACHING_REPORT_NOT_RETURNED"


class MessageNotRetryable(ApiError):
    """Only a failed message goes back on the queue. Re-sending anything else
    would either duplicate what was delivered or race the worker already
    holding it."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "MESSAGE_NOT_RETRYABLE"


class DeviceNotRegistered(ApiError):
    """Sign-in from a phone that is not registered to this mobile number - or
    a number nobody signs in with. The two are one answer on purpose, so the
    form cannot be used to find out which numbers belong to attendants."""

    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "DEVICE_NOT_REGISTERED"

    def __init__(self) -> None:
        super().__init__(
            "This phone is not registered for that mobile number. Ask your school office for a setup code."
        )


class WrongPasscode(ApiError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "WRONG_PASSCODE"


class SetupCodeRejected(ApiError):
    """Any setup attempt that does not register the phone: a number nobody
    signs in with, a crew member with no code waiting, a wrong code or an
    expired one. One answer for all four, so the form tells a stranger
    nothing about which numbers belong to the bus crew."""

    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "SETUP_CODE_REJECTED"

    def __init__(self) -> None:
        super().__init__(
            "That setup code does not match this mobile number, or it has expired. "
            "Ask your school office for a new one."
        )


class PasscodeLocked(ApiError):
    """Five wrong guesses. Unlike a password lock this does not run out: a
    four-digit code gets no second round of guessing until a person at the
    school has looked into it."""

    status_code = status.HTTP_423_LOCKED
    error_code = "ACCOUNT_LOCKED"

    def __init__(self) -> None:
        super().__init__("Too many wrong tries. Ask your school office to unlock your account.")


class FamilyLocked(ApiError):
    """Five wrong family passcodes: the account opens again by itself after
    15 minutes (school/family.py)."""

    status_code = status.HTTP_423_LOCKED
    error_code = "ACCOUNT_LOCKED"

    def __init__(self, minutes: int) -> None:
        super().__init__(
            f"Too many wrong tries. Try again in {minutes} {'minute' if minutes == 1 else 'minutes'}.",
            {"retry_after_minutes": minutes},
        )


class FamilyAppOnly(ApiError):
    """A family account calling anything but the Family app's own API. Kept
    in one place (school/authentication.py) so no staff screen, report or
    list can be reached with a parent's session, whatever its own checks."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "FAMILY_APP_ONLY"

    def __init__(self) -> None:
        super().__init__("This account is for the School365ai Family app only.")


class WrongSchoolAddress(ApiError):
    """A real account used at another school's address (docs/multi-tenant.md,
    T2). Raised only once the credentials or token are known to be good, so
    it names the account's own address: telling its rightful holder where to
    go reveals nothing to anyone else."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "WRONG_SCHOOL_ADDRESS"

    def __init__(self, home: str | None) -> None:
        where = home.removeprefix("https://") if home else None
        message = (
            f"This account belongs to another school. Sign in at {where}."
            if where
            else "This account is not for this school's address. Sign in at the main School365AI address."
        )
        super().__init__(message, details={"portal_url": home})


class NotAFamilyAccount(ApiError):
    """Somebody other than a parent or student calling the Family app's API."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "NOT_A_FAMILY_ACCOUNT"

    def __init__(self) -> None:
        super().__init__("Only parents and students use the Family app.")


class GuardianProblem(ApiError):
    """Something the school office asked of a guardian that cannot be done:
    no mobile number to sign in with, consent not recorded, the Family app
    switched off for the school."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "GUARDIAN_PROBLEM"


class UsePasscodeSignIn(ApiError):
    """A Bus Attendant tried the email and password form."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "USE_PASSCODE_SIGN_IN"

    def __init__(self) -> None:
        super().__init__(
            "Bus crew sign in with their mobile number and passcode, in the School365ai Bus app on their phone."
        )


class KeptBySchoolOffice(ApiError):
    """A detail a Bus Attendant cannot change themselves: the mobile number
    they sign in with, or an email address they have no password to confirm
    a change of. Their school office changes it for them."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "KEPT_BY_SCHOOL_OFFICE"


class NotAnAttendant(ApiError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "NOT_AN_ATTENDANT"


class NoStaffRecord(ApiError):
    """A home address belongs to an employment record, and this account has
    none - a Super Admin, for one."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "NO_STAFF_RECORD"


class AttendanceRequired(ApiError):
    """A teaching report for a day its teacher was not marked present, or was
    on leave. Its code says which, so the app can offer to check in."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "ATTENDANCE_REQUIRED"

    def __init__(self, message: str, code: str = "ATTENDANCE_REQUIRED", details: dict | None = None) -> None:
        super().__init__(message, details)
        self.error_code = code


class StaffOnLeave(ApiError):
    """The office marking somebody present on a day of their leave. Sent
    again with `confirm_leave` it goes through - the office may know better."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "STAFF_ON_LEAVE"


class WorkedOnLeaveDay(ApiError):
    """Approving leave for a day the person was at work - checked in, punched
    in or marked present. Sent again with `confirm` it goes through."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "WORKED_ON_LEAVE_DAY"


class SettingRefused(ApiError):
    """A write that a module's own setting forbids (docs/settings.md): a
    register marked too long after the day, leave asked for at too short
    notice, a report filed too late. A 422 with the setting's own sentence."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "SETTING_REFUSED"


class ModuleDisabled(ApiError):
    """The module is switched off for this school (docs/settings.md). A 403
    with its own code, so the app can say so rather than "not allowed"."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "MODULE_DISABLED"

    def __init__(self, module_label: str) -> None:
        super().__init__(f"{module_label} is switched off for this school.")


class MailTestFailed(ApiError):
    """The SMTP settings could not send a test email. The message is the
    mail server's own explanation, minus anything secret."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "MAIL_TEST_FAILED"


class GatewayTestFailed(ApiError):
    """The school's SMS or WhatsApp provider refused a test message."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "GATEWAY_TEST_FAILED"


class UnreachableAudience(ApiError):
    """An announcement that would reach nobody. Refused rather than recorded
    as sent to zero people, which would read as if something went out."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "UNREACHABLE_AUDIENCE"


class PayrollRunExists(ApiError):
    """One run per school per month - the second would pay everybody twice."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAYROLL_RUN_EXISTS"


class PayrollRunLocked(ApiError):
    """A finalized run is a record of what people were told they are paid.
    Nothing about it changes except whether each payslip has been paid."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAYROLL_RUN_LOCKED"


class PayslipEmailRefused(ApiError):
    """An employee's "email me my payslip" that cannot be sent: no real
    address on the account, or one sent a moment ago. 422, a code per reason."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = code


class PayrollRunNotFinalized(ApiError):
    """Money leaves the school only against a finalized run."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAYROLL_RUN_NOT_FINALIZED"


class PayrollRunEmpty(ApiError):
    """A run with no payslips has nothing to finalize - most likely no salary
    has been set yet."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAYROLL_RUN_EMPTY"


class PayslipAlreadyPaid(ApiError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "PAYSLIP_ALREADY_PAID"


# -- fees (docs/fees.md) ---------------------------------------------------


class FeeHeadLimitReached(ApiError):
    """Fifty fee types per school, Transport included. A school with more is
    almost certainly typing one per class; the cap keeps the set-up screen and
    its unpaginated list honest."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_HEAD_LIMIT_REACHED"


class FeeHeadProtected(ApiError):
    """The Transport fee type carries every bus route's fee, so it stays."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_HEAD_PROTECTED"

    def __init__(self) -> None:
        super().__init__("The Transport fee type is used for bus route fees, so it can't be renamed or retired.")


class FeeHeadInUse(ApiError):
    """A fee type that fees are set up with is retired, not deleted."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_HEAD_IN_USE"


class FeeStructurePublished(ApiError):
    """A published fee is what students are (from F2) charged against."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_STRUCTURE_PUBLISHED"

    def __init__(self) -> None:
        super().__init__("A published fee can't be deleted.")


class FeesLocked(ApiError):
    """The fee books are closed up to a date (docs/dashboard.md, D3)."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "FEES_LOCKED"

    def __init__(self, locked_until, what: str) -> None:
        from . import dates

        super().__init__(
            f"The fee books are closed up to {dates.us(locked_until)}, so {what} dated then cannot be recorded. "
            "A School Admin or Accountant can move the date lock back, with a reason.",
            details={"locked_until": locked_until.isoformat()},
        )


class StaffAdvanceNotCancellable(ApiError):
    """An advance that is cancelled, or partly recovered, stays as it is."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "STAFF_ADVANCE_NOT_CANCELLABLE"


class FeeReceiptCancelled(ApiError):
    """A cancelled receipt stays cancelled: its dues have already gone back
    to owing, and cancelling again would take the money off them twice."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_RECEIPT_CANCELLED"

    def __init__(self) -> None:
        super().__init__("This receipt is already cancelled.")


class FeeConcessionRevoked(ApiError):
    """A revoked discount stays revoked: its dues are already back to what
    they were."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_CONCESSION_REVOKED"

    def __init__(self) -> None:
        super().__init__("This discount is already removed.")


class FeeReceiptCreditRefunded(ApiError):
    """Part of a receipt's money went to the student's credit and was then
    refunded to the family (F6): it cannot be taken back off the account,
    so the receipt cannot be cancelled."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_RECEIPT_CREDIT_REFUNDED"

    def __init__(self, amount: str) -> None:
        super().__init__(
            f"{amount} of this receipt has already been refunded to the family from their credit, "
            "so the receipt can't be cancelled."
        )


class FeeDueNotWaivable(ApiError):
    """Only a line still owed can be forgiven: a paid one was paid, a
    cancelled one is not owed, and a waived one is already forgiven."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "FEE_DUE_NOT_WAIVABLE"

    def __init__(self) -> None:
        super().__init__("Only an installment or fine still owed can be waived.")


class UnprocessableRequest(ApiError):
    """Laravel's bare `abort(422)`: no validator involved, so no field
    errors - just the framework's generic sentence under a generic code."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "HTTP_ERROR"

    def __init__(self) -> None:
        super().__init__("An error occurred while processing the request.")


class RouteCapacityFull(ApiError):
    """Every seat on the route's vehicle is spoken for. A student already on
    the route is not counted against it, so moving them between its own stops
    always works."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "ROUTE_CAPACITY_FULL"


class TripRule(ApiError):
    """A rule of running a bus trip. One class, several codes, as Laravel's
    TripRuleException has them - each named by the constructor below it."""

    status_code = status.HTTP_409_CONFLICT

    def __init__(self, code: str, message: str) -> None:
        self.error_code = code
        super().__init__(message)

    @classmethod
    def route_not_ready(cls, route_name: str):
        return cls("ROUTE_NOT_READY", f"{route_name} needs an active vehicle and driver before a trip can start.")

    @classmethod
    def non_working_day(cls):
        return cls("TRIP_ON_NON_WORKING_DAY", "Trips do not run on a day the school is closed.")

    @classmethod
    def pickup_first(cls, route_name: str):
        return cls(
            "PICKUP_NOT_STARTED",
            f"The pickup on {route_name} has not started yet. A drop takes home the children a pickup brought in.",
        )

    @classmethod
    def already_in_progress(cls, route_name: str):
        return cls("TRIP_ALREADY_IN_PROGRESS", f"{route_name} already has a trip in progress. End or cancel it first.")

    @classmethod
    def already_exists(cls, route_name: str, direction: str):
        return cls("TRIP_ALREADY_EXISTS", f"Today's {direction} trip for {route_name} has already been run.")

    @classmethod
    def not_in_progress(cls):
        return cls("TRIP_NOT_IN_PROGRESS", "This trip is no longer in progress.")

    @classmethod
    def riders_on_board(cls, count: int):
        noun = "student is" if count == 1 else "students are"

        return cls("TRIP_RIDERS_ON_BOARD", f"{count} {noun} still on board. Drop them off before ending the trip.")

    @classmethod
    def invalid_rider_change(cls, current: str, following: str):
        return cls("INVALID_RIDER_STATUS_CHANGE", f"A {current} student cannot be marked {following}.")


class NothingToReport(ApiError):
    """There is no published result to put in a progress report.

    422: the request is well formed and the term simply holds nothing yet.
    A sheet reading "no result published" is not what a family is waiting
    for, so it is refused rather than sent (docs/insights.md).
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "NOTHING_TO_REPORT"


class NoGuardianEmail(ApiError):
    """The student has no guardian email address on record.

    422 and said plainly: the fix is a field on the student, and the person
    sending can go and fill it in.
    """

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    error_code = "NO_GUARDIAN_EMAIL"


class EmailNotSent(ApiError):
    """The school has email switched off, so nothing was recorded or sent.

    409: a switched-off channel logs nothing anywhere in the product
    (docs/settings.md), which would leave somebody who pressed Send with no
    message and no explanation. This is the explanation.
    """

    status_code = status.HTTP_409_CONFLICT
    error_code = "EMAIL_NOT_SENT"


class PageNotFound(ApiError):
    """A website page nobody may read: no such address, deleted, or never
    published (docs/site-pages.md). One answer for all three, so the public
    endpoint says nothing about drafts that exist but are not live."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "PAGE_NOT_FOUND"

    def __init__(self) -> None:
        super().__init__("This page is not available.")


class PageBuiltIn(ApiError):
    """About Us, the privacy policy and the terms are linked from the footer
    and required by the app stores, so they are edited, never removed."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAGE_BUILT_IN"

    def __init__(self) -> None:
        super().__init__("Built-in pages can be edited but not deleted.")


class PageLimitReached(ApiError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "PAGE_LIMIT_REACHED"

    def __init__(self, limit: int) -> None:
        super().__init__(f"There can be at most {limit} website pages. Delete one you no longer need first.")


class PageNeedsSummary(ApiError):
    """A blog post or help article published with no summary: it is the
    line its card shows in the blog or help list, and its search snippet."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAGE_NEEDS_SUMMARY"

    def __init__(self) -> None:
        super().__init__("Write a summary before publishing - it is the line shown under the title in the list.")


class PageEmpty(ApiError):
    """A draft may be blank while somebody is still deciding; a published
    page may not - a visitor would land on a title and nothing under it."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAGE_EMPTY"

    def __init__(self) -> None:
        super().__init__("Write something on this page before publishing it.")



def envelope(status_code: int, code: str, message: str, details: dict | None = None) -> Response:
    return Response(
        {
            "code": code,
            "message": message,
            # An empty dict, never an empty list. PHP's [] encodes as a JSON
            # array and the Flutter client cannot parse that as the
            # Map<String, dynamic> it expects; the PHP renderer forces {} for
            # the same reason, once, rather than trusting every branch.
            "details": details or {},
        },
        status=status_code,
    )


def handler(exc, context):
    """DRF's exception hook. Every error the API returns comes through here."""
    if isinstance(exc, ApiError):
        return envelope(exc.status_code, exc.error_code, exc.message, exc.details)

    if isinstance(exc, DrfValidationError):
        return envelope(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "VALIDATION_ERROR",
            "The given data was invalid.",
            {"errors": validation_errors(exc.detail)},
        )

    if isinstance(exc, NotAuthenticated):
        # 401, not DRF's default 403. An API that answers 403 to a missing
        # token tells the client "you are signed in and not allowed", and the
        # client will not send the user to sign in again.
        return envelope(
            status.HTTP_401_UNAUTHORIZED,
            "UNAUTHENTICATED",
            "Authentication is required to access this resource.",
        )

    if isinstance(exc, PermissionDenied):
        return envelope(
            status.HTTP_403_FORBIDDEN,
            "FORBIDDEN",
            "You are not authorized to perform this action.",
        )

    # Both spellings of "not here": Django's, which get_object_or_404 raises,
    # and DRF's, which a view raises directly. They are the same answer to the
    # client and must read the same - the cross-backend diff caught the day
    # they did not, with one of them saying "Not found." under a generic code.
    if isinstance(exc, (Http404, NotFound)):
        return envelope(
            status.HTTP_404_NOT_FOUND,
            "NOT_FOUND",
            "The requested resource was not found.",
        )

    response = drf_exception_handler(exc, context)

    if response is not None:
        if response.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
            return envelope(
                response.status_code,
                "TOO_MANY_REQUESTS",
                "Too many requests. Please try again later.",
            )

        return envelope(response.status_code, "HTTP_ERROR", str(exc))

    # Anything DRF does not recognise is a bug in this backend. It is logged
    # in full so it can be fixed, and described to the client in a sentence
    # that gives away nothing about why.
    logger.exception("Unhandled exception on %s", getattr(context.get("request"), "path", "?"))

    return envelope(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "SERVER_ERROR",
        "Something went wrong. Please try again later.",
    )


# -- the failures that never reach a view -----------------------------------
#
# A URL that matches no route, or a crash before DRF is involved, is handled by
# Django itself and never sees the exception hook above. Left alone it answers
# an HTML page, which is how the contract suite found this: a client that asks
# for an endpoint this backend has not ported yet gets a document where it
# expects `{code, message, details}`, and reports a parse error rather than a
# 404.
#
# Laravel answers JSON for anything under api/*, so this does too.


def page_not_found(request, exception=None) -> JsonResponse:
    return JsonResponse(
        {
            "code": "NOT_FOUND",
            "message": "The requested resource was not found.",
            "details": {},
        },
        status=status.HTTP_404_NOT_FOUND,
    )


def server_error(request) -> JsonResponse:
    return JsonResponse(
        {
            "code": "SERVER_ERROR",
            "message": "Something went wrong. Please try again later.",
            "details": {},
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def validation_errors(detail) -> dict:
    """DRF's error detail, flattened into Laravel's `{field: [messages]}`.

    Laravel sends every field as a list of strings, whatever the shape of the
    rule that failed, and the client indexes into `errors[field][0]`. DRF
    nests - a dict for a nested serializer, a bare list for a non-field error -
    so the nesting is flattened here rather than at each call site.
    """
    if not isinstance(detail, dict):
        return {"non_field_errors": [str(message) for message in as_list(detail)]}

    flattened = {}

    for field, messages in detail.items():
        flattened[field] = [str(message) for message in as_list(messages)]

    return flattened


def as_list(value) -> list:
    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        # A nested serializer's errors, reported against the parent field.
        # M8 has none of these; flattening rather than dropping them means the
        # first module that does gets a readable message instead of silence.
        return [f"{key}: {' '.join(str(item) for item in as_list(inner))}" for key, inner in value.items()]

    return [value]


class BusNotLive(ApiError):
    """A parent asked to watch the bus when their child's trip is not running
    for them (docs/parent-student-app.md, F4, decision D9)."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "BUS_NOT_LIVE"

    def __init__(self) -> None:
        super().__init__("The bus can be followed only while your child's trip is on the road.")


class ProgressReportNotReady(ApiError):
    """A parent asked for a term's progress report before the term is over,
    or for a term that is not their child's (docs/parent-student-app.md, F2)."""

    status_code = status.HTTP_404_NOT_FOUND
    error_code = "PROGRESS_REPORT_NOT_READY"

    def __init__(self) -> None:
        super().__init__("The progress report is ready once the term is over.")


class AdmitCardUnavailable(ApiError):
    """An admit card that cannot be issued: the exam is not published, the
    student's class sits no paper in it, or the card is held back - by name,
    or for overdue fees (docs/examinations.md). The message is the reason,
    in words the reader may see."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "ADMIT_CARD_UNAVAILABLE"


class ExaminationNotDraftable(ApiError):
    """A change the exam's state refuses - publishing a date sheet with no
    paper on it, say."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "EXAMINATION_NOT_READY"


class OfflinePaymentSettled(ApiError):
    """A payment taken offline that was already made into a receipt or
    settled (docs/offline-web.md, O4)."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "OFFLINE_PAYMENT_SETTLED"


class AgentPortalOnly(ApiError):
    """An agent's session calling anything but the Agent Portal's own API
    (docs/agents.md). Kept in one place (school/authentication.py) like the
    Family app's fence."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "AGENT_PORTAL_ONLY"

    def __init__(self) -> None:
        super().__init__("This account is for the School365AI Agent Portal only.")


class AgentNotActive(ApiError):
    """Only an active agent is given a school (docs/agents.md, AG2)."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "AGENT_NOT_ACTIVE"


class AgentHasSchools(ApiError):
    """An agent's schools go to somebody else before the agent is
    deactivated (docs/agents.md, decision 7)."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "AGENT_HAS_SCHOOLS"


class AgentDeactivated(ApiError):
    """A deactivated agent is permanent (docs/agents.md, decision 7)."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "AGENT_DEACTIVATED"


class PayoutNotAllowed(ApiError):
    """A payout request that cannot move as asked - approving one already
    decided, paying one not approved (docs/agents.md, AG5)."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "PAYOUT_NOT_ALLOWED"


class NothingToRetry(ApiError):
    """A school's set-up was retried with no step failed or stuck
    (docs/multi-tenant.md, T3): running it again would do nothing, or race
    the worker already on it."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "NOTHING_TO_RETRY"


class NotATenant(ApiError):
    """A branch has no set-up of its own: it is set up with its group."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "NOT_A_TENANT"


class SchoolInactive(ApiError):
    """The person's school is switched off (docs/multi-tenant.md, T4).
    Said only once the password is known to be right, so it tells a guesser
    nothing about which schools exist."""

    status_code = status.HTTP_403_FORBIDDEN
    error_code = "SCHOOL_INACTIVE"

    def __init__(self, message: str = "Your school's account is switched off. Contact School365AI.") -> None:
        super().__init__(message)


class TenantStatusUnchanged(ApiError):
    """Switching a school off that is already off, or on that is already on."""

    status_code = status.HTTP_409_CONFLICT
    error_code = "TENANT_STATUS_UNCHANGED"
