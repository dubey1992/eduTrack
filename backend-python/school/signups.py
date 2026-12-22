"""A school signing itself up on the website (docs/multi-tenant.md,
"Website sign-up", decided 2026-12-22).

1. **The form** (`record`) keeps what was typed and emails a link. Nothing
   is created yet, and the answer is the same whether or not the address
   already has an account, so the form cannot be used to find out who does.
2. **The link** (`verify`) proves the address and sets the password. It works
   once, for `LINK_HOURS`.
3. **A Super Admin** approves (`approve`) - which creates the school as In
   Trial for `TRIAL_DAYS`, with this person as its School Admin and their
   own password - or rejects (`reject`).

The link's token is made when the email job runs and only its SHA-256 is
kept, so it never sits in a queue row or the database.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets
import zoneinfo
from urllib.parse import quote

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import audit, hashing, mailer
from .enums import SchoolCategory, SignupStatus
from .errors import ApiError
from .models import School, SchoolSignup, User
from .queue import handler, push

SEND_SIGNUP_LINK = "signup_link"

LINK_HOURS = 24
TRIAL_DAYS = 30

FIELDS = (
    "school_name", "first_name", "last_name", "email", "phone", "address", "city", "state",
    "postal_code", "country", "currency_code", "timezone",
)


class SignupLinkInvalid(ApiError):
    status_code = 410
    error_code = "SIGNUP_LINK_INVALID"


class SignupNotAwaiting(ApiError):
    status_code = 409
    error_code = "SIGNUP_NOT_AWAITING"


class SignupEmailTaken(ApiError):
    status_code = 409
    error_code = "SIGNUP_EMAIL_TAKEN"


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def email_in_use(email: str) -> bool:
    """An address that already signs in, or is a school's own: a sign-up for
    it could never be approved."""
    return User.objects.filter(email=email).exists() or School.objects.filter(email=email).exists()


def record(data: dict, ip: str | None = None) -> None:
    """The form. Quietly does nothing for an address already in use or with a
    sign-up waiting for approval; otherwise keeps the latest answers - nothing
    is trusted until the link is used - and emails a fresh link."""
    email = data["email"]
    if email_in_use(email):
        return
    if SchoolSignup.objects.filter(email=email, status=SignupStatus.AWAITING_APPROVAL).exists():
        return

    now = timezone.now()
    values = {field: data[field] for field in FIELDS}
    signup = (
        SchoolSignup.objects.filter(email=email, status=SignupStatus.EMAIL_UNVERIFIED).order_by("-id").first()
    )

    if signup is None:
        signup = SchoolSignup.objects.create(
            **values, status=SignupStatus.EMAIL_UNVERIFIED, ip=ip, created_at=now, updated_at=now
        )
        # Nobody is signed in: the person signing up is the actor, with no
        # account yet - the same as an early-access request.
        audit.created("schools", signup)
    else:
        before = audit.fields_of(signup)
        # Asked again before using the link: the latest answers, a new link,
        # and the old one no longer works.
        for field, value in values.items():
            setattr(signup, field, value)
        signup.token_digest = None
        signup.token_expires_at = None
        signup.ip = ip
        signup.updated_at = now
        signup.save()
        audit.updated("schools", signup, before, action="signup.asked_again")

    push(SEND_SIGNUP_LINK, {"signup_id": signup.id})


@handler(SEND_SIGNUP_LINK)
def send_link(signup_id: int) -> None:
    from .welcome_emails import signup_link

    signup = SchoolSignup.objects.filter(pk=signup_id, status=SignupStatus.EMAIL_UNVERIFIED).first()
    if signup is None:
        return

    token = secrets.token_urlsafe(32)
    now = timezone.now()
    SchoolSignup.objects.filter(pk=signup.id).update(
        token_digest=digest(token), token_expires_at=now + dt.timedelta(hours=LINK_HOURS), updated_at=now
    )

    # The web app routes on the fragment; the token is percent-encoded as a
    # query value (see jobs.issue_reset_link).
    link = f"{settings.FRONTEND_URL.rstrip('/')}/#/signup/verify?token={quote(token, safe='')}"
    subject, text, body = signup_link(
        first_name=signup.first_name, school_name=signup.school_name, link=link, hours=LINK_HOURS,
        year=now.year,
    )
    mailer.message(subject=subject, body=text, to=[signup.email], html=body).send()


def by_token(token: str | None) -> SchoolSignup:
    """The sign-up a link belongs to, if it still works."""
    signup = (
        SchoolSignup.objects.filter(token_digest=digest(token), status=SignupStatus.EMAIL_UNVERIFIED).first()
        if token
        else None
    )
    if signup is None or signup.token_expires_at is None or signup.token_expires_at < timezone.now():
        raise SignupLinkInvalid(
            "This link has expired or has already been used. Sign up again to be sent a new one."
        )
    return signup


def verify(token: str, password: str) -> SchoolSignup:
    """The link used: the address is proved and the password chosen. The
    sign-up now waits for a Super Admin."""
    signup = by_token(token)
    now = timezone.now()

    signup.password = hashing.make(password)
    signup.verified_at = now
    signup.token_digest = None
    signup.token_expires_at = None
    signup.status = SignupStatus.AWAITING_APPROVAL
    signup.updated_at = now
    signup.save()

    audit.record(
        actor=None, action="signup.email_confirmed", module="schools", entity_type="school_signup",
        entity_id=signup.id, school_id=None, new={"email": signup.email, "school_name": signup.school_name},
    )
    return signup


def _awaiting(signup: SchoolSignup) -> None:
    if signup.status != SignupStatus.AWAITING_APPROVAL:
        raise SignupNotAwaiting("Only a sign-up awaiting approval can be approved or rejected.")


def trial_end(signup: SchoolSignup) -> dt.date:
    """TRIAL_DAYS from today, where the school is."""
    try:
        zone = zoneinfo.ZoneInfo(signup.timezone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        zone = dt.timezone.utc
    return timezone.now().astimezone(zone).date() + dt.timedelta(days=TRIAL_DAYS)


def approve(signup: SchoolSignup, actor: User) -> SchoolSignup:
    """Creates the school, In Trial, with the person who signed up as its
    School Admin, signing in with the password they chose. The school is then
    set up like any other (school/provisioning.py)."""
    from .services import SchoolService

    _awaiting(signup)
    if email_in_use(signup.email):
        raise SignupEmailTaken(
            "This email now belongs to another account or school, so this sign-up cannot become a school. "
            "Reject it, or contact the person."
        )

    now = timezone.now()
    with transaction.atomic():
        school = SchoolService.create(
            {
                "name": signup.school_name,
                "email": signup.email,
                "phone": signup.phone,
                "address": signup.address,
                "city": signup.city,
                "state": signup.state,
                "postal_code": signup.postal_code,
                "country": signup.country,
                "currency_code": signup.currency_code,
                "timezone": signup.timezone,
                "category": SchoolCategory.TRIAL,
                "trial_ends_on": trial_end(signup),
            },
            admin={
                "first_name": signup.first_name,
                "last_name": signup.last_name,
                "email": signup.email,
                "mobile": signup.phone,
                "password_hash": signup.password,
            },
            actor=actor,
        )

        before = audit.fields_of(signup)
        signup.status = SignupStatus.APPROVED
        signup.school = school
        signup.password = None
        signup.reviewed_by = actor
        signup.reviewed_at = now
        signup.updated_at = now
        signup.save()
        audit.updated("schools", signup, before, action="signup.approved", school_id=school.id)

    return signup


def reject(signup: SchoolSignup, actor: User, reason: str | None) -> SchoolSignup:
    """Turned down. Nothing is created and the chosen password is dropped;
    the person is not emailed (decided 2026-12-22 - the Super Admin contacts
    them if they wish)."""
    _awaiting(signup)

    now = timezone.now()
    before = audit.fields_of(signup)
    signup.status = SignupStatus.REJECTED
    signup.password = None
    signup.rejection_reason = reason or None
    signup.reviewed_by = actor
    signup.reviewed_at = now
    signup.updated_at = now
    signup.save()
    audit.updated("schools", signup, before, action="signup.rejected")

    return signup


def visible_to(filters: dict):
    rows = SchoolSignup.objects.select_related("school", "reviewed_by")

    if filters.get("status"):
        rows = rows.filter(status=filters["status"])
    else:
        # Not-yet-confirmed sign-ups are noise until the address is proved.
        rows = rows.exclude(status=SignupStatus.EMAIL_UNVERIFIED)

    term = str(filters.get("search") or "").strip()
    if term:
        from django.db.models import Q

        rows = rows.filter(Q(school_name__icontains=term) | Q(email__icontains=term) | Q(city__icontains=term))

    return rows.order_by("-created_at", "-id")
