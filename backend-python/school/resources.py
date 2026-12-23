"""What a record looks like on the wire.

The Python half of App/Http/Resources. Every key here is read by name in the
Flutter apps, so this file is the contract in the most literal sense: renaming
`first_name`, or sending an id as a string, breaks a client that rule 1 of the
migration says must not be touched.

Plain functions returning dicts, not DRF serializers. Two reasons. Laravel's
resources are exactly this - a method returning an array - so a reviewer can
put the two side by side and see that they agree. And `whenLoaded` has no DRF
equivalent: it omits a key rather than sending null, and reproducing "the key
is absent" through a serializer field would take more machinery than the thing
it is reproducing.
"""

from __future__ import annotations

from django.utils import timezone

from . import dates, mailer, modules, money, notice_attachments, payment_items, permissions, provisioning, school_logo, sms, student_photos, subdomains, teaching_report_photos, syllabus_scope, whatsapp, working_hours
from .clock import DATE, DATE_TIME, TIME, SchoolClock
from .enums import SchoolCategory, DemoRequestStatus, EarlyAccessStatus, PreferredTime, AnnouncementChannels, AttendanceAlertMode, MessageCategory, MessageChannel, MessageDeliveryStatus, MessageEvent, MessageStatus, SignupStatus, UserRole
from .fields import as_utc
from .models import School, Student, StudentTransportAssignment, User
from .scope import SchoolScope
from .week import WorkingWeek


def timestamp(value) -> str | None:
    """An instant in the form Eloquent's JSON serialization produces -
    `2026-09-16T10:23:45.000000Z`.

    Six digits of fractional seconds and a literal Z, always, because that is
    what the client has been parsing since the first release.

    Through `as_utc` rather than a bare `.astimezone()`: a naive datetime out
    of a `timestamp without time zone` column means UTC here, and Python's
    default reading of a naive value is the machine's local zone. See
    school/fields.py - this is the second line of defence, the field being the
    first.
    """
    if value is None:
        return None

    return as_utc(value).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def attendance_resource(mark) -> dict:
    section = mark.class_section

    body = {
        "id": mark.id,
        "school_id": mark.school_id,
        "academic_year_id": mark.academic_year_id,
        "class_section_id": mark.class_section_id,
        "class_section_name": (
            f"{section.school_class.name} {section.name}".strip()
            if section is not None and loaded(section, "school_class")
            else None
        ),
        "student_id": mark.student_id,
        "attendance_date": mark.attendance_date.isoformat(),
        "status": mark.status,
        "remarks": mark.remarks,
        "marked_by": mark.marked_by_id,
        "created_at": timestamp(mark.created_at),
    }

    if loaded(mark, "student"):
        body["student_name"] = mark.student.name if mark.student else None

    if loaded(mark, "marked_by"):
        body["marked_by_name"] = mark.marked_by.name if mark.marked_by else None

    return body


def staff_attendance_resource(mark) -> dict:
    profile = mark.staff_profile

    body = {
        "id": mark.id,
        "school_id": mark.school_id,
        "staff_profile_id": mark.staff_profile_id,
        "employee_id": profile.employee_id if profile else None,
        "attendance_date": mark.attendance_date.isoformat(),
        "status": mark.status,
        "check_in": working_hours.clock(mark.check_in),
        "check_out": working_hours.clock(mark.check_out),
        "working_hours": working_hours.format_span(mark.check_in, mark.check_out),
        "remarks": mark.remarks,
        "marked_by": mark.marked_by_id,
        "created_at": timestamp(mark.created_at),
    }

    if loaded(mark, "staff_profile"):
        body["staff_name"] = profile.user.name if profile else None
        body["department_name"] = (
            profile.department.name if profile and profile.department_id else None
        )

    if loaded(mark, "marked_by"):
        body["marked_by_name"] = mark.marked_by.name if mark.marked_by else None

    return body


def staff_leave_resource(leave) -> dict:
    """One leave request, as the Staff Leave Management screen reads it.

    Every relation this touches is eager-loaded by the service before a
    resource is ever built, so the names are always here rather than
    sometimes - Laravel's `whenLoaded` on the same fields is belt and braces
    against a caller that forgot, not a shape that varies in practice.
    """
    profile = leave.staff_profile

    return {
        "id": leave.id,
        "school_id": leave.school_id,
        "staff_profile_id": leave.staff_profile_id,
        "employee_id": profile.employee_id if profile else None,
        "staff_name": profile.user.name if profile else None,
        "department_name": (
            profile.department.name if profile and profile.department_id else None
        ),
        "leave_type": leave.leave_type,
        "start_date": leave.start_date.isoformat(),
        "end_date": leave.end_date.isoformat(),
        "reason": leave.reason,
        "status": leave.status,
        "applied_by_name": leave.applied_by.name if leave.applied_by_id else None,
        "reviewed_by_name": leave.reviewed_by.name if leave.reviewed_by_id else None,
        "review_remarks": leave.review_remarks,
        "created_at": timestamp(leave.created_at),
    }


def timetable_entry_resource(entry) -> dict:
    """One cell of the week's grid.

    The names travel with the ids because the grid is drawn from this alone -
    a client that had to look up each subject and teacher would fire a request
    per cell.
    """
    section = entry.class_section

    return {
        "id": entry.id,
        "school_id": entry.school_id,
        "class_section_id": entry.class_section_id,
        "class_section_name": (
            f"{section.school_class.name} {section.name}" if section else None
        ),
        "period_id": entry.period_id,
        "period_number": entry.period.period_number if entry.period_id else None,
        # Which shape of day these bells belong to. The teacher's own
        # schedule is drawn from entries alone - it never loads the school's
        # periods - so without this a half day's period would be laid out
        # among the full day's and land under a column that is not there.
        "period_day_shape": entry.period.day_shape if entry.period_id else None,
        # The bell times, so a teacher's own schedule - drawn from entries
        # alone - can put the day's breaks in their place.
        "period_start_time": entry.period.start_time.strftime("%H:%M") if entry.period_id else None,
        "period_end_time": entry.period.end_time.strftime("%H:%M") if entry.period_id else None,
        "day_of_week": entry.day_of_week,
        "subject_id": entry.subject_id,
        "subject_name": entry.subject.name if entry.subject_id else None,
        "teacher_id": entry.teacher_id,
        "teacher_name": entry.teacher.name if entry.teacher_id else None,
    }


def daily_teaching_report_resource(report) -> dict:
    """One period's report, with enough of the period to recognise it by."""
    entry = report.timetable_entry
    section = entry.class_section if entry else None

    return {
        "id": report.id,
        "school_id": report.school_id,
        "timetable_entry_id": report.timetable_entry_id,
        "class_section_name": (
            f"{section.school_class.name} {section.name}" if section else None
        ),
        "period_number": entry.period.period_number if entry else None,
        "subject_name": entry.subject.name if entry else None,
        "teacher_id": report.teacher_id,
        "teacher_name": report.teacher.name if report.teacher_id else None,
        "report_date": report.report_date.isoformat(),
        "topic_taught": report.topic_taught,
        "syllabus_topic_id": report.syllabus_topic_id,
        "syllabus_topic_name": report.syllabus_topic.title if report.syllabus_topic_id else None,
        "homework": report.homework,
        "remarks": report.remarks,
        # awaiting_review, returned (back with its teacher) or reviewed.
        "status": (
            "reviewed" if report.reviewed_by_id
            else "returned" if report.returned_at is not None
            else "awaiting_review"
        ),
        "review_note": report.review_note,
        "returned_at": timestamp(report.returned_at),
        "returned_by_name": report.returned_by.name if report.returned_by_id else None,
        "reviewed_by": report.reviewed_by_id,
        "reviewed_by_name": report.reviewed_by.name if report.reviewed_by_id else None,
        "reviewed_at": timestamp(report.reviewed_at),
        # Up to three photos, staff only (M9, 6.6); prefetched by the list.
        "photos": teaching_report_photos.of_report(report),
    }


def syllabus_topic_resource(topic) -> dict:
    return {
        "id": topic.id,
        "school_id": topic.school_id,
        "subject_id": topic.subject_id,
        "subject_name": topic.subject.name,
        "class_level": topic.class_level,
        "class_level_name": syllabus_scope.level_name(topic.class_level),
        "title": topic.title,
        "sequence_number": topic.sequence_number,
    }


def message_resource(message) -> dict:
    """One row of the message log, or one message in an inbox.

    The times are rendered server-side on the school's clock, so the log
    agrees with the time written inside the message itself.
    """
    clock = SchoolClock.for_school(message.school if loaded(message, "school") else message.school_id)

    return {
        "id": message.id,
        "school_id": message.school_id,
        "event": message.event,
        "event_label": MessageEvent(message.event).label,
        "category": message.category,
        "category_label": MessageCategory.label_for(message.category),
        "channel": message.channel,
        "channel_label": MessageChannel(message.channel).label,
        "recipient_name": message.recipient_name,
        "recipient_mobile": message.recipient_mobile,
        "recipient_email": message.recipient_email,
        "student_id": message.student_id,
        "student_name": message.student_name,
        "announcement_id": message.announcement_id,
        "subject": message.subject,
        "body": message.body,
        "status": message.status,
        "status_label": MessageStatus.label_for(message.status),
        "provider": message.provider,
        "provider_label": provider_label(message.channel, message.provider),
        "failure_reason": message.failure_reason,
        # What the phone network reported back (docs/dashboard.md, D2).
        "delivery_status": message.delivery_status,
        "delivery_status_label": (
            MessageDeliveryStatus(message.delivery_status).label if message.delivery_status else None
        ),
        "delivered_at": timestamp(message.delivered_at),
        "delivery_error": message.delivery_error,
        "sent_at": timestamp(message.sent_at),
        "read_at": timestamp(message.read_at),
        "created_at": timestamp(message.created_at),
        "created_at_label": clock.format(message.created_at, TIME),
        "created_on_label": clock.format(message.created_at, DATE),
        "sent_at_label": clock.format(message.sent_at, TIME),
        "timezone": clock.timezone(),
    }


def provider_label(channel: str, provider: str | None) -> str | None:
    """What carried a message, named for the channel it went on."""
    if provider is None:
        return None

    if channel == MessageChannel.WHATSAPP:
        return whatsapp.label(provider)

    if channel == MessageChannel.EMAIL:
        return "Email"

    return sms.label(provider)


def whatsapp_template_resource(row) -> dict | None:
    if row is None:
        return None

    return {
        "template_name": row.template_name,
        "language": row.language,
        "parameters": row.parameter_names(),
        "updated_at": timestamp(row.updated_at),
    }


def message_template_resource(row: dict) -> dict:
    event = row["event"]

    return {
        "event": event,
        "event_label": MessageEvent(event).label,
        "category": MessageEvent.category(event),
        "channels": list(MessageEvent.channels(event)),
        "body": row["body"],
        "default_body": row["default_body"],
        "is_custom": row["is_custom"],
        "is_manual": MessageEvent.is_manual(event),
        "tokens": MessageEvent.tokens(event),
        "whatsapp": whatsapp_template_resource(row.get("whatsapp")),
        "updated_at": timestamp(row["updated_at"]),
        "updated_by_name": row["updated_by_name"],
    }


def communication_setting_resource(setting) -> dict:
    """A school's switches, and how its messages go out. The carrier is
    School365ai's account for every school (school/platform_messaging.py),
    so this says which it is and whether it delivers - never its keys."""
    from . import platform_messaging

    provider = platform_messaging.provider()

    return {
        "school_id": setting.school_id,
        "sms_enabled": setting.sms_enabled,
        "attendance_alerts": setting.attendance_alerts,
        "attendance_alerts_label": AttendanceAlertMode(setting.attendance_alerts).label,
        "transport_alerts_enabled": setting.transport_alerts_enabled,
        "leave_alerts_enabled": setting.leave_alerts_enabled,
        "result_alerts_enabled": setting.result_alerts_enabled,
        "provider": provider,
        "provider_label": sms.label(provider),
        "provider_delivers": sms.delivers(provider),
        "whatsapp_enabled": setting.whatsapp_enabled,
        "whatsapp_provider": provider,
        "whatsapp_provider_label": whatsapp.label(provider),
        "whatsapp_provider_delivers": whatsapp.delivers(provider),
        "email_enabled": setting.email_enabled,
        # Whether the platform has an SMTP server to send through at all.
        "email_delivers": mailer.active() is not None,
        # Whether the school has ever saved these, or is looking at defaults.
        "is_saved": setting.pk is not None,
    }


def platform_messaging_resource(row) -> dict:
    """School365ai's account for the Super Admin: the provider, which keys
    are set - a non-secret one showing its last four characters, a secret
    one nothing - when it was last tested, and every event's WhatsApp
    template."""
    from . import crypto, platform_messaging

    stored = crypto.decrypt_json(row.credentials) or {}
    clock = SchoolClock.platform()
    templates = platform_messaging.templates_by_event()

    return {
        "is_saved": row.pk is not None,
        "provider": platform_messaging.provider(),
        "available_providers": [
            {"value": name, "label": sms.label(name), "delivers": sms.delivers(name)}
            for name in platform_messaging.PROVIDERS
        ],
        "fields": [
            {
                "key": key,
                "label": label,
                "secret": secret,
                "set": bool(stored.get(key)),
                "hint": None if secret or not stored.get(key) else "…" + str(stored[key])[-4:],
            }
            for key, label, secret in platform_messaging.FIELDS["twilio"]
        ],
        "last_tested_at": timestamp(row.last_tested_at),
        "last_tested_at_label": clock.format(row.last_tested_at, DATE_TIME),
        "last_test_error": row.last_test_error,
        "updated_by_name": row.updated_by.name if row.updated_by_id else None,
        "whatsapp_templates": [
            {
                "event": event,
                "event_label": MessageEvent(event).label,
                "tokens": MessageEvent.tokens(event),
                "template": whatsapp_template_resource(templates.get(event)),
            }
            for event in MessageEvent.values
            if MessageChannel.WHATSAPP in MessageEvent.channels(event)
        ],
    }


COMPANY_FIELDS = (
    "legal_name", "trading_name", "address", "city", "state", "postal_code", "country", "phone", "email",
    "website", "tax_number", "registration_number", "logo_url",
)


def company_profile_resource(row) -> dict:
    """School365ai's business details, or empty ones before the first save."""
    if row is None:
        return {"is_saved": False, **{field: None for field in COMPANY_FIELDS}, "updated_by_name": None,
                "updated_at": None}

    return {
        "is_saved": True,
        **{field: getattr(row, field) for field in COMPANY_FIELDS},
        "updated_by_name": row.updated_by.name if row.updated_by_id else None,
        "updated_at": timestamp(row.updated_at),
    }


def mail_setting_resource(row) -> dict:
    """The SMTP settings without the password - only whether one is set."""
    from django.conf import settings

    if row is None:
        return {
            "is_saved": False,
            "is_active": False,
            "host": settings.EMAIL_HOST,
            "port": settings.EMAIL_PORT,
            "encryption": "ssl" if settings.EMAIL_USE_SSL else "tls" if settings.EMAIL_USE_TLS else "none",
            "username": settings.EMAIL_HOST_USER or None,
            "password_set": bool(settings.EMAIL_HOST_PASSWORD),
            "from_address": settings.DEFAULT_FROM_EMAIL,
            "from_name": settings.MAIL_FROM_NAME,
            "last_tested_at": None,
            "last_tested_at_label": None,
            "last_test_error": None,
            "updated_by_name": None,
            "source": "environment",
        }

    clock = SchoolClock.platform()

    return {
        "is_saved": True,
        "is_active": row.is_active,
        "host": row.host,
        "port": row.port,
        "encryption": row.encryption,
        "username": row.username,
        "password_set": bool(row.password),
        "from_address": row.from_address,
        "from_name": row.from_name,
        "last_tested_at": timestamp(row.last_tested_at),
        "last_tested_at_label": clock.format(row.last_tested_at, DATE_TIME),
        "last_test_error": row.last_test_error,
        "updated_by_name": row.updated_by.name if row.updated_by_id else None,
        "source": "database" if row.is_active else "environment",
    }


def module_setting_resource(module, row, viewer) -> dict:
    """One module for one school: its switches, its settings and the schema
    the settings screen draws them from."""
    # With no row, the module's own default decides - which is True for
    # everything except the one a school has to ask for (school/modules.py).
    # Reading True here regardless is what made the settings screen show
    # Biometric as on for a school that did not have it.
    platform_enabled = row.platform_enabled if row is not None else module.granted_by_default
    school_enabled = row.school_enabled if row is not None else True

    return {
        "module": module.key,
        "label": module.label,
        "description": module.description,
        "switchable": module.switchable,
        "platform_enabled": platform_enabled,
        "school_enabled": school_enabled,
        "enabled": (not module.switchable) or (platform_enabled and school_enabled),
        "can_change_platform": viewer.role == UserRole.SUPER_ADMIN,
        "settings": modules.settings_for(row.school_id if row is not None else None, module.key)
        if row is None
        else _settings_of(row, module),
        "settings_schema": [
            {
                "key": setting.key,
                "label": setting.label,
                "type": setting.type,
                "default": setting.default,
                "help": setting.help,
                "min": setting.min,
                "max": setting.max,
                "max_length": setting.max_length,
                "multiline": setting.multiline,
                "choices": [{"value": value, "label": label} for value, label in setting.choices],
            }
            for setting in module.settings
        ],
        "updated_at": timestamp(row.updated_at) if row is not None else None,
        "updated_by_name": row.updated_by.name if row is not None and row.updated_by_id else None,
    }


def _settings_of(row, module) -> dict:
    values = module.defaults()

    if row.settings:
        values.update({key: value for key, value in row.settings.items() if key in values})

    return values


def role_label(role: str) -> str:
    """"HOD" stays an initialism; the rest read as titles."""
    return "HOD" if role == UserRole.HOD else role.replace("_", " ").title()


def has_email(user) -> bool:
    """False for an attendant created without an address, who carries a
    placeholder nobody can receive mail at (school/attendants.py)."""
    from .attendants import is_placeholder_email

    return not is_placeholder_email(user.email)


def permissions_resource(viewer) -> dict:
    """The whole matrix, with what each name means, for the matrix screen."""
    return {
        "roles": [{"value": role, "label": role_label(role)} for role in permissions.EDITABLE_ROLES],
        "modules": [
            {"value": key, "label": modules.get(key).label, "description": modules.get(key).description}
            for key in permissions.MODULES
        ],
        "levels": [
            {"value": permissions.NONE, "label": "None"},
            {"value": permissions.VIEW, "label": "View"},
            {"value": permissions.MANAGE, "label": "Manage"},
        ],
        "matrix": permissions.matrix(),
        "defaults": permissions.DEFAULTS,
        "can_edit": viewer.role == UserRole.SUPER_ADMIN,
    }


def notice_result_resource(result: dict) -> dict:
    return {
        "recipients": result["recipients"],
        "by_channel": result["by_channel"],
        "channels": result["channels"],
        "audience_label": result["audience_label"],
        "queued": result.get("queued", False),
        "messages": [message_resource(row) for row in result.get("messages", [])],
    }


def announcement_resource(announcement) -> dict:
    clock = SchoolClock.for_school(
        announcement.school if loaded(announcement, "school") else announcement.school_id
    )

    return {
        "id": announcement.id,
        "school_id": announcement.school_id,
        "school_name": announcement.school.name,
        "title": announcement.title,
        "body": announcement.body,
        "audience_type": announcement.audience_type,
        "audience_id": announcement.audience_id,
        "audience_label": announcement.audience_label,
        "channels": announcement.channels,
        "channels_label": AnnouncementChannels.label_for(announcement.channels),
        "expires_at": announcement.expires_at.isoformat() if announcement.expires_at else None,
        # Expired means before today *at the school*.
        "has_expired": announcement.expires_at is not None and announcement.expires_at.isoformat() < clock.date(),
        "published_by_name": announcement.published_by.name if announcement.published_by_id else None,
        "published_at": timestamp(announcement.published_at),
        "published_at_label": clock.format(announcement.published_at, DATE_TIME),
        "recipients_count": announcement.recipients_count,
        "sms_count": announcement.sms_count,
        "in_app_count": announcement.in_app_count,
        # Of those in-app copies, how many have been opened (4.2).
        "in_app_read_count": _in_app_read_count(announcement),
        # A notice that asks parents (Family app, F5): the question and the answers so far.
        "reply_question": announcement.reply_question,
        "reply_by": announcement.reply_by.isoformat() if announcement.reply_by else None,
        "reply_counts": _reply_counts(announcement) if announcement.reply_question else None,
        # The files it carries (M9, 8.3); prefetched by the list.
        "attachments": [
            notice_attachments.resource(row)
            for row in sorted(announcement.attachments.all(), key=lambda row: (row.sort_order, row.id))
        ],
    }


def _in_app_read_count(announcement) -> int:
    """Read from the list's annotation when there is one, else counted."""
    annotated = getattr(announcement, "in_app_read", None)
    if annotated is not None:
        return annotated

    from .enums import MessageChannel
    from .models import Message

    return Message.objects.filter(
        announcement_id=announcement.id, channel=MessageChannel.IN_APP, read_at__isnull=False
    ).count()


def _reply_counts(announcement) -> dict:
    from .models import AnnouncementReply

    answers = list(AnnouncementReply.objects.filter(announcement_id=announcement.id).values_list("answer", flat=True))
    return {"yes": sum(1 for a in answers if a), "no": sum(1 for a in answers if not a)}


def route_label(route) -> str:
    """"Bus 3 - Route A", or just the route's name while it has no vehicle."""
    return route.name if route.vehicle_id is None else f"{route.vehicle.name} - {route.name}"


def fleet_resource(record, route, extra: dict) -> dict:
    """A vehicle or a driver, and the route it is on if any."""
    return {
        "id": record.id,
        "school_id": record.school_id,
        "school_name": record.school.name,
        "name": record.name,
        **extra,
        "status": record.status,
        "route_id": route.id if route else None,
        "route_name": route.name if route else None,
        "created_at": timestamp(record.created_at),
    }


def vehicle_resource(vehicle, route) -> dict:
    return fleet_resource(
        vehicle, route,
        {"registration_number": vehicle.registration_number, "capacity": vehicle.capacity},
    )


def driver_resource(driver, route) -> dict:
    return fleet_resource(
        driver, route,
        {
            "mobile": driver.mobile,
            "licence_number": driver.licence_number,
            "licence_expiry": driver.licence_expiry.isoformat() if driver.licence_expiry else None,
            # Who this driver is, where somebody has said. Null means they
            # cannot sign in to the app (docs/driver-app.md).
            "staff_profile_id": driver.staff_profile_id,
            "staff_name": driver.staff_profile.user.name if driver.staff_profile_id else None,
        },
    )


def transport_stop_resource(stop, students_count: int) -> dict:
    return {
        "id": stop.id,
        "route_id": stop.route_id,
        # Which place in the school's list this is a call at, or null for a
        # one-off made before there was a list (docs/maps.md). The screen
        # uses it to know whether the name is the route's to change.
        "bus_stop_id": stop.bus_stop_id,
        "name": stop.name,
        "sequence_number": stop.sequence_number,
        "pickup_time": stop.pickup_time.strftime("%H:%M") if stop.pickup_time else None,
        "drop_time": stop.drop_time.strftime("%H:%M") if stop.drop_time else None,
        "latitude": None if stop.latitude is None else str(stop.latitude),
        "longitude": None if stop.longitude is None else str(stop.longitude),
        "students_count": students_count,
    }


def route_path_resource(route) -> dict:
    """The road a route follows, as the maps read it (docs/maps.md, M2).

    Shared by the route detail and the trip detail, which draw the same road
    on the same kind of map and must never disagree about what state it is
    in. Detail views only - a polyline per row would be the largest thing in
    a list."""
    return {
        "status": route.path_status,
        "polyline": route.path_polyline,
        "distance_m": route.path_distance_m,
        "duration_s": route.path_duration_s,
        "failure_reason": route.path_failure_reason,
        "computed_at": timestamp(route.path_computed_at),
    }


def transport_route_resource(route, stops=None) -> dict:
    """A route. `stops` is given for the detail view only: the list leaves the
    key out entirely rather than sending an empty array, as Laravel does."""
    vehicle = route.vehicle if route.vehicle_id else None
    driver = route.driver if route.driver_id else None

    body = {
        "id": route.id,
        "school_id": route.school_id,
        "school_name": route.school.name,
        "name": route.name,
        "label": route_label(route),
        "status": route.status,
        "vehicle_id": route.vehicle_id,
        "vehicle_name": vehicle.name if vehicle else None,
        "vehicle_registration_number": vehicle.registration_number if vehicle else None,
        "capacity": vehicle.capacity if vehicle else None,
        "driver_id": route.driver_id,
        "driver_name": driver.name if driver else None,
        "driver_mobile": driver.mobile if driver else None,
        "attendant_user_id": route.attendant_user_id,
        "attendant_name": route.attendant_user.name if route.attendant_user_id else None,
        "stops_count": route.stops_count,
        "students_count": route.students_count,
    }

    if stops is not None:
        body["stops"] = [transport_stop_resource(stop, stop.students_count) for stop in stops]
        # Where the route's school is, because the road ends there and the
        # map draws it. Null for a school nobody has placed yet, which the
        # map says rather than guessing.
        body["school_latitude"] = None if route.school.latitude is None else str(route.school.latitude)
        body["school_longitude"] = None if route.school.longitude is None else str(route.school.longitude)
        # The road, on the detail view only: the list draws no map, and a
        # polyline per row would be the largest thing in the answer.
        body["path"] = route_path_resource(route)

    body["created_at"] = timestamp(route.created_at)

    return body


def route_student_resource(assignment) -> dict:
    student = assignment.student
    section = student.class_section

    return {
        "student_id": student.id,
        "admission_number": student.admission_number,
        "name": student.name,
        "class_section_name": (
            None if section is None else f"{section.school_class.name} {section.name}".strip()
        ),
        "guardian_name": student.guardian_name,
        "guardian_mobile": student.guardian_mobile,
        "stop_id": assignment.transport_stop_id,
        "stop_name": assignment.transport_stop.name,
        "stop_sequence_number": assignment.transport_stop.sequence_number,
    }


def transport_trip_resource(trip, riders_count=None, riders=None, events=None, stops=None) -> dict:
    """One trip. The list passes a count; the detail passes the riders, the
    events and the route's stops, and only then do the per-status counts,
    `stops_left` and those three lists appear - as Laravel's resource adds
    them only when the relations are loaded."""
    clock = SchoolClock.for_school(trip.school if loaded(trip, "school") else trip.school_id)

    body = {
        "id": trip.id,
        "school_id": trip.school_id,
        "route_id": trip.route_id,
        "route_name": trip.route.name,
        "route_label": f"{trip.vehicle.name} - {trip.route.name}",
        "vehicle_id": trip.vehicle_id,
        "vehicle_name": trip.vehicle.name,
        "vehicle_registration_number": trip.vehicle.registration_number,
        "driver_id": trip.driver_id,
        "driver_name": trip.driver.name,
        "driver_mobile": trip.driver.mobile,
        "trip_date": trip.trip_date.isoformat(),
        "direction": trip.direction,
        "status": trip.status,
        "current_stop_id": trip.current_stop_id,
        "current_stop_name": trip.current_stop.name if trip.current_stop_id else None,
    }

    if riders is not None:
        body["started_by_name"] = trip.started_by.name

    body.update({
        "started_at": timestamp(trip.started_at),
        "ended_at": timestamp(trip.ended_at),
        "started_at_label": clock.format(trip.started_at, TIME),
        "ended_at_label": clock.format(trip.ended_at, TIME),
        "timezone": clock.timezone(),
        "riders_count": len(riders) if riders is not None else riders_count,
    })

    if riders is None:
        return body

    for status in ("pending", "boarded", "dropped", "absent"):
        body[f"{status}_count"] = sum(1 for rider in riders if rider.status == status)

    reached = list(dict.fromkeys(
        event.stop_id for event in events if event.type == "stop_reached" and event.stop_id is not None
    ))

    body["stops_left"] = sum(1 for stop in stops if stop.id not in reached)
    # The last mark made about each child, whoever made it. Events arrive
    # oldest first, so the last one written wins - which is the one that put
    # the child in the state the rider row now shows.
    marks = {}
    for event in events:
        if event.student_id is not None and event.type in RIDER_MARKS:
            marks[event.student_id] = event

    body["riders"] = [trip_rider_resource(rider, clock, marks.get(rider.student_id)) for rider in riders]
    body["events"] = [trip_event_resource(event, clock) for event in events]
    # How close the Driver app marks a stop Reached by itself; 0 is off
    # (Transport settings, M7).
    body["auto_reach_m"] = modules.setting(trip.school_id, "transport", "auto_reach_m") or 0
    body["stops"] = [
        {
            "id": stop.id,
            "name": stop.name,
            "sequence_number": stop.sequence_number,
            "pickup_time": stop.pickup_time.strftime("%H:%M") if stop.pickup_time else None,
            "drop_time": stop.drop_time.strftime("%H:%M") if stop.drop_time else None,
            "latitude": None if stop.latitude is None else str(stop.latitude),
            "longitude": None if stop.longitude is None else str(stop.longitude),
            "reached": stop.id in reached,
        }
        for stop in stops
    ]

    # What the trip map draws around the stops: the road the route follows
    # and the school at the end of it. Detail only, like the route's own.
    body["school_latitude"] = None if trip.school.latitude is None else str(trip.school.latitude)
    body["school_longitude"] = None if trip.school.longitude is None else str(trip.school.longitude)
    body["path"] = route_path_resource(trip.route)

    return body


def trip_rider_resource(rider, clock, mark=None) -> dict:
    """One child on a trip. [mark] is the event that put them in their
    current state, where there is one: a bus carries a driver and an
    attendant, either of them may have marked a child, and the other should
    not have to ask who did (docs/driver-app.md)."""
    student = rider.student
    section = student.class_section

    return {
        "student_id": rider.student_id,
        "admission_number": student.admission_number,
        "name": student.name,
        "class_section_name": None if section is None else f"{section.school_class.name} {section.name}".strip(),
        "guardian_name": student.guardian_name,
        "guardian_mobile": student.guardian_mobile,
        "photo_url": student_photos.photo_url(student),
        "stop_id": rider.stop_id,
        "stop_name": rider.stop_name,
        "stop_sequence_number": rider.stop_sequence_number,
        "status": rider.status,
        "boarded_at": timestamp(rider.boarded_at),
        "dropped_at": timestamp(rider.dropped_at),
        "boarded_at_label": clock.format(rider.boarded_at, TIME),
        "dropped_at_label": clock.format(rider.dropped_at, TIME),
        "marked_by_name": None if mark is None else mark.recorded_by.name,
        "marked_at_label": None if mark is None else clock.format(mark.recorded_at, TIME),
    }


# The event types that say something about a child rather than the bus.
RIDER_MARKS = ("boarded", "dropped", "absent")


def trip_event_resource(event, clock) -> dict:
    return {
        "id": event.id,
        "type": event.type,
        "stop_id": event.stop_id,
        "stop_name": event.stop_name,
        "student_id": event.student_id,
        "student_name": event.student_name,
        "recorded_by_name": event.recorded_by.name,
        "recorded_at": timestamp(event.recorded_at),
        "recorded_at_label": clock.format(event.recorded_at, TIME),
        "note": event.note,
    }


def early_access_resource(request) -> dict:
    """A signup request. It belongs to no school, so there is no school clock
    to read it by - the platform's is the only honest one."""
    clock = SchoolClock.platform()

    return {
        "id": request.id,
        "school_name": request.school_name,
        "contact_name": request.contact_name,
        "contact_role": request.contact_role,
        "email": request.email,
        "phone": request.phone,
        "city": request.city,
        "country": request.country,
        "expected_students": request.expected_students,
        "current_software": request.current_software,
        "message": request.message,
        "status": request.status,
        "status_label": EarlyAccessStatus(request.status).label,
        "notes": request.notes,
        "converted_school_id": request.converted_school_id,
        "converted_school_name": request.converted_school.name if request.converted_school_id else None,
        "reviewed_by_name": request.reviewed_by.name if request.reviewed_by_id else None,
        "reviewed_at": clock.format(request.reviewed_at, DATE_TIME),
        "submitted_at": clock.format(request.created_at, DATE_TIME),
    }


def demo_request_resource(request) -> dict:
    """A demo request. Like early access it belongs to no school, so the
    platform's clock reads it; the visitor's own timezone travels with it."""
    clock = SchoolClock.platform()

    return {
        "id": request.id,
        "contact_name": request.contact_name,
        "school_name": request.school_name,
        "email": request.email,
        "phone": request.phone,
        "city": request.city,
        "country": request.country,
        "expected_students": request.expected_students,
        "preferred_date": request.preferred_date.isoformat(),
        "preferred_time": request.preferred_time,
        "preferred_time_label": PreferredTime(request.preferred_time).label if request.preferred_time else None,
        "timezone": request.timezone,
        "message": request.message,
        "status": request.status,
        "status_label": DemoRequestStatus(request.status).label,
        "notes": request.notes,
        "reviewed_by_name": request.reviewed_by.name if request.reviewed_by_id else None,
        "reviewed_at": clock.format(request.reviewed_at, DATE_TIME),
        "submitted_at": clock.format(request.created_at, DATE_TIME),
    }


def photo_url(user) -> str | None:
    """Where the app fetches this person's photo, or None for initials.

    Relative to the API's base, and carrying the stored file's name so a new
    photo is a new address: whatever the app cached for the old one is not
    shown for the new."""
    if not user.photo_path:
        return None

    version = user.photo_path.rsplit("/", 1)[-1].split(".", 1)[0][:12]

    return f"/users/{user.id}/photo?v={version}"


def profile_resource(user) -> dict:
    """The signed-in person's own profile: what they may change, and the
    employment facts an admin keeps, shown but not editable."""
    profile = user.staff_profile

    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "name": user.name,
        # A Bus Attendant created without an address carries a placeholder
        # that is never shown; they sign in with a passcode, not an email.
        "email": user.email if has_email(user) else None,
        "has_email": has_email(user),
        "signs_in_with": "passcode" if UserRole.is_crew(user.role) else "email",
        "mobile": user.mobile,
        "role": user.role,
        "role_label": role_label(user.role),
        "school_name": user.school.name if user.school_id else None,
        "photo_url": photo_url(user),
        # Home address lives on the employment record; somebody without one
        # (a Super Admin) has nothing to put it on.
        "has_staff_record": profile is not None,
        "address": profile.address if profile is not None else None,
        "employment": None if profile is None else {
            "employee_id": profile.employee_id,
            "department_name": profile.department.name if profile.department_id else None,
            "designation": profile.designation,
            "joining_date": profile.joining_date.isoformat(),
            "joining_date_label": dates.us(profile.joining_date),
        },
        "updated_at": timestamp(user.updated_at),
    }


def staff_profile_resource(profile, class_teacher_of=None) -> dict:
    """An employee: their employment record and the login behind it.

    One resource for two rows, because the Add Employee screen is one form.
    `class_teacher_of` is passed in for the same reason `sections` is on a
    class - it is a prefetch, and a resource that walked the relation would
    fire a query per employee in a list.
    """
    user = profile.user
    # The licence record a driver carries beside the employment one. Loaded
    # with the profile (StaffProfileService.WITH), so a list costs no extra
    # queries; everybody else simply has none.
    driver = getattr(profile, "driver", None)

    return {
        "id": profile.id,
        "user_id": profile.user_id,
        "employee_id": profile.employee_id,
        "driver_id": driver.id if driver else None,
        "licence_number": driver.licence_number if driver else None,
        "licence_expiry": driver.licence_expiry.isoformat() if driver and driver.licence_expiry else None,
        # The id this person has on the school's fingerprint devices, or
        # null for the many who are not enrolled on one.
        "biometric_user_id": profile.biometric_user_id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "name": user.name,
        "email": user.email,
        "mobile": user.mobile,
        "role": user.role,
        "status": user.status,
        "locked_until": locked_until(user),
        "photo_url": photo_url(user),
        "has_email": has_email(user),
        "school_id": profile.school_id,
        "school_name": profile.school.name if profile.school_id else None,
        "department_id": profile.department_id,
        "department_name": profile.department.name if profile.department_id else None,
        "designation": profile.designation,
        "joining_date": profile.joining_date.isoformat(),
        "address": profile.address,
        # "Assigned classes" - derived from the class teacher a section names,
        # not a table of its own.
        "class_teacher_of": class_teacher_of or [],
    }


def payment_resource(payment) -> dict:
    body = {
        "id": payment.id,
        "school_id": payment.school_id,
        "payment_type": payment.payment_type,
        # Strings, always. Money through a JSON number is money through a
        # float, and the client formats it rather than doing arithmetic on it.
        "amount": str(payment.amount),
        # The services before tax, the rate, and the tax itself; `amount` is
        # their sum.
        "subtotal_amount": str(money.amount(payment.amount) - money.amount(payment.tax_amount)),
        "tax_rate": str(payment.tax_rate),
        "tax_amount": str(payment.tax_amount),
        "paid_amount": str(payment.paid_amount),
        "remaining_amount": str(
            money.remaining(
                money.amount(payment.amount), money.amount(payment.paid_amount), payment.status
            )
        ),
        # Never absent, and never a converted total. Each payment carries the
        # currency its school used at the time (CLAUDE.md rule 5).
        "currency_code": payment.currency_code,
        "payment_date": payment.payment_date.isoformat(),
        "payment_mode": payment.payment_mode,
        "reference_number": payment.reference_number,
        "notes": payment.notes,
        "status": payment.status,
        "created_by": payment.created_by_id,
        "receipt_sent_at": timestamp(payment.receipt_sent_at),
        "created_at": timestamp(payment.created_at),
    }

    # The services it covers, in the order they were entered.
    lines = list(payment.items.all())
    body["items"] = [
        {
            "id": line.id,
            "service": line.service,
            "name": line.name,
            "label": payment_items.label_of(line.service, line.name),
            "amount": str(line.amount),
        }
        for line in lines
    ]
    body["services_summary"] = payment_items.summary(lines)

    if loaded(payment, "school"):
        body["school_name"] = payment.school.name

    if loaded(payment, "created_by"):
        body["created_by_name"] = payment.created_by.name

    return body


def period_resource(period) -> dict:
    return {
        "id": period.id,
        "school_id": period.school_id,
        "period_number": period.period_number,
        "day_shape": period.day_shape,
        # "09:00", not "09:00:00" - a clock time in the school's own day,
        # rendered the way the timetable shows it.
        "start_time": period.start_time.strftime("%H:%M"),
        "end_time": period.end_time.strftime("%H:%M"),
    }


def break_resource(found) -> dict:
    """A break in the school day, shown in its place in the timetable."""
    return {
        "id": found.id,
        "school_id": found.school_id,
        "day_shape": found.day_shape,
        "name": found.name,
        "start_time": found.start_time.strftime("%H:%M"),
        "end_time": found.end_time.strftime("%H:%M"),
    }


def bus_stop_resource(stop) -> dict:
    """One place in the school's list (docs/maps.md)."""
    return {
        "id": stop.id,
        "school_id": stop.school_id,
        "school_name": stop.school.name,
        "name": stop.name,
        "latitude": str(stop.latitude),
        "longitude": str(stop.longitude),
        "landmark": stop.landmark,
        "status": stop.status,
        # How many routes call here. The screen uses it to say what a delete
        # would break before anybody presses it.
        "routes_count": getattr(stop, "routes_count", 0),
        "created_at": timestamp(stop.created_at),
    }


def biometric_device_resource(device) -> dict:
    """One fingerprint reader (docs/biometric.md, B1)."""
    return {
        "id": device.id,
        "school_id": device.school_id,
        "school_name": device.school.name,
        "serial_number": device.serial_number,
        "name": device.name,
        "location": device.location,
        # Whether one is set, never what it is. Anybody who could read it
        # could post punches for that school, and the set of people who may
        # look at this register is wider than that (docs/biometric.md, B4).
        "has_push_key": bool(device.push_key),
        "status": device.status,
        # Null until the device has actually spoken. The client says "never
        # heard from" rather than showing a blank, because the two mean
        # different things.
        "last_seen_at": timestamp(device.last_seen_at),
        "created_at": timestamp(device.created_at),
    }


def biometric_punch_resource(punch, clock=None) -> dict:
    """One punch, as the device log shows it."""
    clock = clock or SchoolClock.for_school(punch.school_id)
    profile = punch.staff_profile if punch.staff_profile_id else None

    return {
        "id": punch.id,
        "school_id": punch.school_id,
        "biometric_user_id": punch.biometric_user_id,
        # Null when nobody has mapped that id yet. The screen says so rather
        # than leaving a blank, because an unattributed punch is work for
        # somebody rather than an absence of information.
        "staff_profile_id": punch.staff_profile_id,
        "staff_name": profile.user.name if profile else None,
        "employee_id": profile.employee_id if profile else None,
        "device_id": punch.device_id,
        "device_name": punch.device.name if punch.device_id else None,
        "source": punch.source,
        "punched_at": timestamp(punch.punched_at),
        # The school's own clock, because a punch at 09:02 in Muscat is not
        # 09:02 anywhere else and the person reading this is at the school.
        "punched_at_label": clock.format(punch.punched_at, DATE_TIME),
        "local_date": punch.local_date.isoformat(),
    }


def holiday_resource(holiday, affected_records=None) -> dict:
    body = {
        "id": holiday.id,
        "school_id": holiday.school_id,
        "name": holiday.name,
        "type": holiday.type,
        "start_date": holiday.start_date.isoformat(),
        "end_date": holiday.end_date.isoformat(),
        # Inclusive of both ends: a holiday that starts and finishes on the
        # same date is one day, not none.
        "days": (holiday.end_date - holiday.start_date).days + 1,
        "created_at": timestamp(holiday.created_at),
    }

    if loaded(holiday, "school"):
        body["school_name"] = holiday.school.name

    # Only on a write. Reading the calendar should not count attendance rows
    # for every holiday on the page.
    if affected_records is not None:
        body["affected_records"] = affected_records

    return body


def class_section_resource(section) -> dict:
    body = {
        "id": section.id,
        "school_class_id": section.school_class_id,
        "name": section.name,
        "room_number": section.room_number,
        "class_teacher_id": section.class_teacher_id,
    }

    if loaded(section, "class_teacher"):
        body["class_teacher_name"] = (
            section.class_teacher.name if section.class_teacher else None
        )

    return body


def school_class_resource(school_class, sections=None) -> dict:
    """A class, with its sections where they have been fetched.

    `sections` is passed in rather than read off the instance: it is a
    prefetch, and a resource that walked the relation itself would fire a
    query per class in a list.
    """
    body = {
        "id": school_class.id,
        "school_id": school_class.school_id,
        "academic_year_id": school_class.academic_year_id,
        "name": school_class.name,
        "level": school_class.level,
        "created_at": timestamp(school_class.created_at),
    }

    if loaded(school_class, "school"):
        body["school_name"] = school_class.school.name

    if loaded(school_class, "academic_year"):
        body["academic_year_name"] = school_class.academic_year.name
        # Which year a class belongs to is not enough for a picker: class
        # names repeat, so the client needs to know which of two "Grade 8 A"s
        # is the one being lived (docs/promotion.md).
        body["is_current_year"] = school_class.academic_year.is_current

    if sections is not None:
        body["sections"] = [class_section_resource(section) for section in sections]

    return body


def department_resource(department) -> dict:
    body = {
        "id": department.id,
        "school_id": department.school_id,
        "name": department.name,
        "hod_user_id": department.hod_user_id,
        "created_at": timestamp(department.created_at),
    }

    if loaded(department, "school"):
        body["school_name"] = department.school.name

    if loaded(department, "hod_user"):
        body["hod_name"] = department.hod_user.name if department.hod_user else None

    return body


def subject_resource(subject) -> dict:
    body = {
        "id": subject.id,
        "school_id": subject.school_id,
        "department_id": subject.department_id,
        "code": subject.code,
        "name": subject.name,
        "min_class_level": subject.min_class_level,
        "max_class_level": subject.max_class_level,
        "lead_teacher_id": subject.lead_teacher_id,
        "created_at": timestamp(subject.created_at),
    }

    if loaded(subject, "school"):
        body["school_name"] = subject.school.name

    if loaded(subject, "department"):
        body["department_name"] = subject.department.name

    if loaded(subject, "lead_teacher"):
        body["lead_teacher_name"] = subject.lead_teacher.name if subject.lead_teacher else None

    return body


def academic_year_resource(year) -> dict:
    body = {
        "id": year.id,
        "school_id": year.school_id,
        "name": year.name,
        # Dates, not instants: `2026-04-01` is the same day everywhere, and
        # rendering it through a timezone would move it.
        "start_date": year.start_date.isoformat(),
        "end_date": year.end_date.isoformat(),
        "is_current": year.is_current,
        "created_at": timestamp(year.created_at),
    }

    if loaded(year, "school"):
        body["school_name"] = year.school.name

    return body


def academic_term_resource(term) -> dict:
    body = {
        "id": term.id,
        "school_id": term.school_id,
        "academic_year_id": term.academic_year_id,
        "name": term.name,
        "sequence_number": term.sequence_number,
        # Dates, not instants - see academic_year_resource.
        "start_date": term.start_date.isoformat(),
        "end_date": term.end_date.isoformat(),
        "created_at": timestamp(term.created_at),
    }

    if loaded(term, "academic_year"):
        body["academic_year_name"] = term.academic_year.name

    return body


def grade_band_resource(band) -> dict:
    return {
        "id": band.id,
        "label": band.label,
        # Strings, like money: a client that reads them as floats would
        # render 90.0 for a boundary the school wrote as 90.00.
        "min_percentage": f"{band.min_percentage:.2f}",
        "max_percentage": f"{band.max_percentage:.2f}",
        "is_failing": band.is_failing,
        "grade_point": None if band.grade_point is None else f"{band.grade_point:.2f}",
        "description": band.description,
    }


def grade_scale_resource(scale) -> dict:
    body = {
        "id": scale.id,
        "school_id": scale.school_id,
        "name": scale.name,
        "is_default": scale.is_default,
        "kind": scale.kind,
        "gpa_multiplier": None if scale.gpa_multiplier is None else f"{scale.gpa_multiplier:.2f}",
        "bands": [
            grade_band_resource(band)
            for band in sorted(scale.bands.all(), key=lambda band: band.min_percentage, reverse=True)
        ],
        "created_at": timestamp(scale.created_at),
    }

    if loaded(scale, "school"):
        body["school_name"] = scale.school.name

    return body


def promotion_batch_resource(batch) -> dict:
    """One run of a promotion, as the history list prints it."""
    landing = batch.to_class_section

    return {
        "id": batch.id,
        "school_id": batch.school_id,
        "from_academic_year_id": batch.from_academic_year_id,
        "from_academic_year_name": batch.from_academic_year.name,
        "to_academic_year_id": batch.to_academic_year_id,
        "to_academic_year_name": batch.to_academic_year.name,
        "from_class_section_id": batch.from_class_section_id,
        "from_class_section_name": section_label(batch.from_class_section),
        "to_class_section_id": batch.to_class_section_id,
        # Null when every student graduated: there was nowhere to land.
        "to_class_section_name": section_label(landing),
        "promoted_count": batch.promoted_count,
        "retained_count": batch.retained_count,
        "graduated_count": batch.graduated_count,
        "left_count": batch.left_count,
        "student_count": (
            batch.promoted_count + batch.retained_count + batch.graduated_count + batch.left_count
        ),
        "run_by_name": batch.run_by.name,
        "run_at": timestamp(batch.run_at),
    }


def section_label(section) -> str | None:
    if section is None:
        return None

    return f"{section.school_class.name} {section.name}".strip()


def promotion_outcome_resource(enrollment, landing=None) -> dict:
    """What one run did to one student: the year it closed, and where the
    child went, for the two outcomes where they went anywhere."""
    return {
        "student_id": enrollment.student_id,
        "name": enrollment.student.name,
        "admission_number": enrollment.student.admission_number,
        "roll_number": enrollment.roll_number,
        "from_class_name": enrollment.school_class.name,
        "from_section_name": enrollment.class_section.name if enrollment.class_section_id else None,
        # The instruction that produced it, said the way the record does:
        # promoted, retained, graduated, left.
        "outcome": enrollment.status,
        "to_class_name": None if landing is None else landing.school_class.name,
        "to_section_name": None if landing is None or landing.class_section is None else landing.class_section.name,
    }


def student_enrollment_resource(enrollment) -> dict:
    """One year of a student's history.

    The class name is sent alongside the ids because that is what a screen
    prints, and because a section that has since been renamed or removed
    should still read as the class it was.
    """
    section = enrollment.class_section

    return {
        "id": enrollment.id,
        "academic_year_id": enrollment.academic_year_id,
        "academic_year_name": enrollment.academic_year.name,
        "school_class_id": enrollment.school_class_id,
        "class_name": enrollment.school_class.name,
        "class_section_id": enrollment.class_section_id,
        "section_name": section.name if section is not None else None,
        "roll_number": enrollment.roll_number,
        "status": enrollment.status,
        "created_at": timestamp(enrollment.created_at),
    }


def assessment_resource(assessment) -> dict:
    """One class test.

    The names travel with the ids because that is what a screen prints, and
    marks are strings for the same reason money is: a client reading 17.50 as
    a float would render 17.5 for a mark the teacher typed.
    """
    section = assessment.class_section
    topic = assessment.syllabus_topic

    return {
        "id": assessment.id,
        "school_id": assessment.school_id,
        "academic_year_id": assessment.academic_year_id,
        "academic_term_id": assessment.academic_term_id,
        "term_name": assessment.academic_term.name,
        "class_section_id": assessment.class_section_id,
        "class_section_name": f"{section.school_class.name} {section.name}".strip(),
        "subject_id": assessment.subject_id,
        "subject_name": assessment.subject.name,
        "syllabus_topic_id": assessment.syllabus_topic_id,
        "syllabus_topic_title": topic.title if topic is not None else None,
        "grade_scale_id": assessment.grade_scale_id,
        "grade_scale_name": assessment.grade_scale.name if assessment.grade_scale_id else None,
        "type": assessment.type,
        "title": assessment.title,
        "max_marks": marks(assessment.max_marks),
        "pass_marks": marks(assessment.pass_marks),
        "weightage": marks(assessment.weightage),
        "assessment_date": assessment.assessment_date.isoformat(),
        "status": assessment.status,
        "created_by_name": assessment.created_by.name,
        "published_at": timestamp(assessment.published_at),
        # When the guardians were told, which a reopen does not clear: the
        # screen uses it to say a republish will not message them again.
        "results_announced_at": timestamp(assessment.results_announced_at),
        "created_at": timestamp(assessment.created_at),
    }


def percentage_string(assessment, row) -> str | None:
    """What the mark comes to, as the two-decimal string a client renders."""
    value = marks_service().percentage_of(assessment, row)

    return None if value is None else f"{value:.2f}"


def passed_value(assessment, row) -> bool | None:
    return marks_service().passed(assessment, row)


def marks_service():
    """Imported when called rather than at the top: services already import
    this module for `timestamp`, and a module-level import would close the
    ring."""
    from .services import AssessmentMarkService

    return AssessmentMarkService


def marks(value) -> str | None:
    """A mark as the two-decimal string the column holds, or nothing."""
    return None if value is None else f"{value:.2f}"


def assessment_sheet_resource(sheet: dict) -> dict:
    """The marks sheet: the test, and a row per student of the class.

    A student with no mark yet is sent with nulls rather than left out, so
    the client can render the whole class from this one answer.
    """
    assessment = sheet["assessment"]

    return {
        "assessment": assessment_resource(assessment),
        "entries": [
            {
                "student_id": student.id,
                "student_name": student.name,
                "admission_number": student.admission_number,
                "roll_number": student.roll_number,
                "marks_obtained": marks(row.marks_obtained) if row is not None else None,
                "is_absent": bool(row.is_absent) if row is not None else False,
                "grade": row.grade if row is not None else None,
                "percentage": percentage_string(assessment, row),
                "passed": passed_value(assessment, row),
                "remarks": row.remarks if row is not None else None,
            }
            for student, row in sheet["entries"]
        ],
    }


def school_category(school: School) -> dict:
    """What kind of account a school is, and for a trial how long it has
    left (docs/school-categories.md). Days left is negative once the trial
    has ended; the school keeps working either way."""
    ends_on = school.trial_ends_on if school.category == SchoolCategory.TRIAL else None
    days_left = None if ends_on is None else (ends_on - SchoolClock.platform().now().date()).days

    return {
        "category": school.category,
        "category_label": SchoolCategory(school.category).label,
        "trial_ends_on": None if ends_on is None else ends_on.isoformat(),
        "trial_ends_label": None if ends_on is None else dates.us(ends_on),
        "trial_days_left": days_left,
    }


def school_resource(school: School, branch_count: int | None = None) -> dict:
    """A school, or a branch of one.

    `branch_count` is passed in rather than read off the instance: it comes
    from an annotation on the list query, and a resource that fetched it
    itself would fire a query per row.
    """
    body = {
        "id": school.id,
        "name": school.name,
        # Where this school sits in its group. Null for a standalone school,
        # which is what most are. See docs/branches.md.
        "parent_school_id": school.parent_school_id,
        "registration_number": school.registration_number,
        "email": school.email,
        "phone": school.phone,
        "address": school.address,
        "city": school.city,
        "state": school.state,
        "country": school.country,
        "postal_code": school.postal_code,
        # Strings, not floats. `decimal(10,7)` through a float loses the
        # seventh place, and Laravel's `decimal:7` cast sends a string too.
        "latitude": None if school.latitude is None else str(school.latitude),
        "longitude": None if school.longitude is None else str(school.longitude),
        "currency_code": school.currency_code,
        "timezone": school.timezone,
        # Both forms: the stored one for a form that edits it, and the day
        # names for a screen that has to lay out a week without knowing how
        # the column is written.
        "working_days": WorkingWeek(school.working_days).stored,
        "working_day_names": WorkingWeek(school.working_days).names,
        "logo_url": school.logo_url,
        # The uploaded logo (docs/school-logo.md), fetched with the token.
        "logo_image_url": school_logo.url_of(school),
        "profile_complete": school_logo.profile_complete(school),
        "status": school.status,
        **school_category(school),
        "billing_cycle": school.billing_cycle,
        # The school's own address (docs/multi-tenant.md). Null on a branch.
        "subdomain": school.subdomain,
        "portal_url": subdomains.portal_url(school.subdomain),
        "created_at": timestamp(school.created_at),
    }

    if loaded(school, "parent_school"):
        body["parent_school_name"] = school.parent_school.name if school.parent_school else None

    if branch_count is not None:
        body["branch_count"] = branch_count

    return body


def locked_until(user: User) -> str | None:
    """When a locked-out account may sign in again (Phase 21), or None when it
    is not locked - a lock that has run out is no lock, so an administrator is
    not offered an Unlock button that would do nothing."""
    until = as_utc(user.locked_until) if user.locked_until else None

    return timestamp(until) if until is not None and until > timezone.now() else None


def user_resource(user: User, viewer: User | None = None) -> dict:
    """The session user - what login returns and what /me answers.

    `viewer` is whoever is reading. It decides one field (see
    `manages_branches` below) and is passed explicitly rather than pulled off
    a request, because at login there is no authenticated request yet: the
    token was issued a line earlier.
    """
    # Reads the already-loaded school where there is one, so a paginated user
    # list does not fire a query per row.
    clock = SchoolClock.for_user(user)

    body = {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "name": user.name,
        "email": user.email,
        "mobile": user.mobile,
        "role": user.role,
        "is_sub_admin": user.is_sub_admin,
        "status": user.status,
        "locked_until": locked_until(user),
        "school_id": user.school_id,
        "photo_url": photo_url(user),
        "has_email": has_email(user),
        # True for an account created by a bulk import, which was given a
        # generated password: the client keeps it on the change-password
        # screen until it chooses one of its own.
        "must_change_password": user.must_change_password,
        "timezone": clock.timezone(),
        # The session's clock. The client measures every date it shows or
        # defaults to against these two, never against the browser's own
        # timezone. A Super Admin belongs to no school and gets the platform's
        # zone.
        "current_time": clock.now_iso8601(),
        # And the shape of their school's week, for the same reason: a
        # timetable grid or a date picker that assumed Monday to Friday would
        # offer a teacher in the Gulf a column the server refuses to write
        # to. A Super Admin belongs to no school and gets the default; the
        # screens that let them act on another school read that school's own.
        "working_days": WorkingWeek(user.school.working_days if user.school_id else None).stored,
        # What the app may show this account (docs/settings.md): each module's
        # level from the permissions matrix, and whether the module is on for
        # their school. Both are read on every sign-in and /me, so an edit
        # to either takes effect the next time the app asks.
        "permissions": permissions.for_user(user),
        "modules": modules.enabled_map(user.school_id),
        # Whether this school lets a trusted computer keep records for working
        # offline (docs/offline-web.md, O2).
        "offline_copies": bool(user.school_id) and bool(modules.setting(user.school_id, "students", "offline_copies")),
    }

    if "school" in user._state.fields_cache:
        body["school_name"] = user.school.name if user.school else None

    # The school's logo for the menu, and whether its profile still needs
    # one - which is what makes the app ask a School Admin at sign-in
    # (docs/school-logo.md). Read off the school the working week above has
    # already loaded.
    school = user.school if user.school_id else None
    body["school_logo_url"] = school_logo.url_of(school)
    body["school_profile_complete"] = school_logo.profile_complete(school)

    # Whether "my school" is ambiguous for this account, so the client knows
    # to ask which branch a record belongs to. True for an admin of a school
    # in a group, false for a standalone one - which is why the client cannot
    # work it out from the role alone.
    #
    # Only ever computed for the signed-in user reading their own session: it
    # costs a query, and a paginated user list would pay it per row for
    # something no row needs.
    if viewer is not None and viewer.id == user.id:
        body["manages_branches"] = SchoolScope.for_actor(user).covers_a_group()

    return body


def loaded(instance, name: str) -> bool:
    """Has this relation already been fetched?

    The Python answer to Eloquent's `relationLoaded()`, and it decides whether
    a key appears at all - `whenLoaded` omits a field rather than sending null,
    so getting this wrong changes the shape rather than the value. Asked
    through the field's own `is_cached` rather than by poking at the instance,
    because that is the supported way and touching the attribute would silently
    fire the query this is trying to avoid.
    """
    return instance._meta.get_field(name).is_cached(instance)


def student_resource(student: Student) -> dict:
    section = student.class_section

    body = {
        "id": student.id,
        "school_id": student.school_id,
        "class_section_id": student.class_section_id,
        "class_section_name": (
            f"{section.school_class.name} {section.name}".strip()
            if section is not None and loaded(section, "school_class")
            else None
        ),
        "admission_number": student.admission_number,
        "first_name": student.first_name,
        "last_name": student.last_name,
        "name": student.name,
        "roll_number": student.roll_number,
        "guardian_name": student.guardian_name,
        "guardian_mobile": student.guardian_mobile,
        "guardian_email": student.guardian_email,
        "student_mobile": student.student_mobile,
        "student_email": student.student_email,
        "address": student.address,
        "status": student.status,
        # The day they joined (docs/fees.md, F2), or null.
        "admission_date": None if student.admission_date is None else student.admission_date.isoformat(),
        "gender": student.gender,
        # The photo's address (docs/student-photos.md), or null for initials.
        "photo_url": student_photos.photo_url(student),
        "created_at": timestamp(student.created_at),
    }

    if loaded(student, "school"):
        body["school_name"] = student.school.name if student.school else None

    if loaded(student, "studenttransportassignment"):
        body["transport"] = transport_resource(assignment_of(student))

    return body


def assignment_of(student: Student):
    """The student's transport assignment, or None.

    A reverse one-to-one raises rather than returning None when there is no
    matching row, even after select_related has established that there isn't
    one. Django models a missing one-to-one as an error; Laravel models it as
    null, and null is what the client is promised.
    """
    try:
        return student.studenttransportassignment
    except StudentTransportAssignment.DoesNotExist:
        return None


def transport_resource(assignment) -> dict | None:
    """The student's current bus route and stop, or null when they do not use
    school transport.

    Transport is M11's work, but this key is part of the student's shape and
    Laravel's StudentController eager-loads the relation - so Laravel always
    sends `transport`, as null for most students. Omitting the key here would
    have been a difference the Flutter client happens to survive, since it
    reads a missing key and an explicit null the same way. Surviving a
    difference is not the same as not having one.
    """
    if assignment is None:
        return None

    route = assignment.route

    return {
        "route_id": assignment.route_id,
        "route_name": route.name,
        "route_label": route_label(route),
        "vehicle_name": route.vehicle.name if route.vehicle_id else None,
        "stop_id": assignment.transport_stop_id,
        "stop_name": assignment.transport_stop.name,
    }


def route_label(route) -> str:
    """"Bus 04 - Green Park" - the vehicle and the route, as a driver would
    say it. Ported from TransportRoute::label()."""
    vehicle = route.vehicle.name if route.vehicle_id else None

    return f"{vehicle} - {route.name}" if vehicle else route.name


def attendant_device_resource(device) -> dict:
    return {
        "id": device.id,
        "name": device.name,
        "registered_at": timestamp(device.created_at),
        "last_used_at": timestamp(device.last_used_at),
        "revoked_at": timestamp(device.revoked_at),
        "is_active": device.revoked_at is None,
    }


def attendant_access_resource(credential, devices) -> dict:
    """An attendant's sign-in, for the admin screen - never the passcode or
    the setup code, only whether they are set."""
    from .fields import as_utc
    from django.utils import timezone

    pending = (
        credential.setup_code is not None
        and credential.setup_code_expires_at is not None
        and as_utc(credential.setup_code_expires_at) > timezone.now()
    )

    return {
        "login_mobile": credential.login_mobile,
        "has_passcode": credential.passcode is not None,
        "is_locked": credential.locked_at is not None,
        "setup_code_pending": pending,
        "setup_code_expires_at": timestamp(credential.setup_code_expires_at) if pending else None,
        "devices": [attendant_device_resource(device) for device in devices],
    }


def provisioning_resource(school) -> dict:
    """A school's set-up (docs/multi-tenant.md, T3): the whole, then each
    step. A branch has none of its own."""
    if not provisioning.is_tenant(school):
        return {"status": provisioning.BRANCH, "steps": []}

    rows = provisioning.steps_of(school)
    return {
        "status": provisioning.overall(rows),
        "steps": [
            {
                "step": row.step,
                "label": provisioning.LABELS.get(row.step, row.step),
                "status": row.status,
                "detail": row.detail,
                "attempts": row.attempts,
                "started_at": timestamp(row.started_at),
                "finished_at": timestamp(row.finished_at),
            }
            for row in rows
        ],
    }


def tenant_resource(school, figures: dict) -> dict:
    """One school address for the Super Admin's Tenants list
    (docs/multi-tenant.md, T4): figures only, never the school's records."""
    return {
        "id": school.id,
        "name": school.name,
        "subdomain": school.subdomain,
        "portal_url": subdomains.portal_url(school.subdomain),
        "city": school.city,
        "country": school.country,
        "status": school.status,
        **school_category(school),
        "setup": figures["setup"],
        "branches": figures["branches"],
        "students": figures["students"],
        "staff": figures["staff"],
        "last_sign_in_at": timestamp(figures["last_sign_in_at"]),
        # Until each school has a database of its own (T5) every school lives
        # in the one shared database, and is backed up with it.
        "database": "shared",
        "created_at": timestamp(school.created_at),
    }


def signup_resource(signup) -> dict:
    """A website sign-up, for the Super Admin. Never the password or the
    link's digest."""
    school = signup.school
    reviewer = signup.reviewed_by
    return {
        "id": signup.id,
        "school_name": signup.school_name,
        "first_name": signup.first_name,
        "last_name": signup.last_name,
        "email": signup.email,
        "phone": signup.phone,
        "address": signup.address,
        "city": signup.city,
        "state": signup.state,
        "postal_code": signup.postal_code,
        "country": signup.country,
        "currency_code": signup.currency_code,
        "timezone": signup.timezone,
        "status": signup.status,
        "status_label": SignupStatus(signup.status).label if signup.status in SignupStatus.values else signup.status,
        "verified_at": timestamp(signup.verified_at),
        "reviewed_at": timestamp(signup.reviewed_at),
        "reviewed_by": {"id": reviewer.id, "name": f"{reviewer.first_name} {reviewer.last_name}".strip()}
        if reviewer
        else None,
        "rejection_reason": signup.rejection_reason,
        "school": {"id": school.id, "name": school.name, "subdomain": school.subdomain} if school else None,
        "created_at": timestamp(signup.created_at),
    }

