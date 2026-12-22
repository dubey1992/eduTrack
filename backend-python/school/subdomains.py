"""A school's own address: `<subdomain>.school365ai.com` (docs/multi-tenant.md, T1).

The subdomain is how a request will say which school it is for (T2), so the
rules here are the ones a hostname has to keep, plus the names the platform
keeps for itself. One subdomain per tenant: a standalone school or the parent
of a group has one, a branch has none and is reached through its group's
(D4, decided 2026-12-22).

Stored lower case. DNS does not care about case, so "ABC" and "abc" are the
same address and must be the same row - normalising before the uniqueness
check is what makes them collide.
"""

from __future__ import annotations

import re
import unicodedata

from django.conf import settings

MIN_LENGTH = 3
MAX_LENGTH = 30

# Letters and digits, hyphens only inside. A hostname label may not start or
# end with a hyphen.
PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")

# Addresses the platform uses, or will plausibly need, or that would read as
# the platform's own if a school had them. Lower case, compared after
# normalising.
RESERVED = frozenset({
    "admin", "agent", "agents", "api", "app", "apps", "assets", "auth", "billing",
    "blog", "cdn", "cpanel", "dashboard", "demo", "dev", "docs", "driver", "email",
    "family", "files", "ftp", "help", "imap", "login", "m", "mail", "media",
    "mobile", "ns1", "ns2", "ns3", "ns4", "pop", "pop3", "portal", "school365ai",
    "secure", "smtp", "sso", "staff", "staging", "static", "status", "support",
    "superadmin", "test", "teacher", "uploads", "webmail", "whm", "www",
})


def base_domain() -> str:
    """The domain every school's address sits under."""
    return settings.TENANT_BASE_DOMAIN


def normalise(value: str | None) -> str | None:
    """Trimmed and lower case; blank is None, which means "assign one"."""
    if value is None:
        return None

    value = value.strip().lower()

    return value or None


def problem(value: str, *, school_id: int | None = None) -> str | None:
    """Why `value` (already normalised) cannot be a school's subdomain, or None.

    `school_id` is the school being edited, which may keep its own address.
    """
    from .models import School

    if len(value) < MIN_LENGTH or len(value) > MAX_LENGTH:
        return f"A subdomain is {MIN_LENGTH} to {MAX_LENGTH} characters long."

    if not PATTERN.match(value):
        return "Use only lower-case letters, numbers and hyphens, starting and ending with a letter or number."

    # Two hyphens in a row: "xn--" is how an internationalised name is written
    # in DNS, and a browser may show such an address as different characters.
    if "--" in value:
        return "A subdomain cannot have two hyphens in a row."

    if value in RESERVED:
        return f'"{value}" is kept for School365AI itself. Choose another.'

    taken = School.objects.filter(subdomain=value)

    if school_id is not None:
        taken = taken.exclude(pk=school_id)

    if taken.exists():
        return f'"{value}.{base_domain()}" is already used by another school.'

    return None


def suggest(name: str, *, school_id: int | None = None) -> str:
    """A free, valid subdomain made from a school's name.

    "St. Mary's Convent School" becomes "st-marys-convent-school"; when that
    is taken or reserved, "-2", "-3" ... until one is free.
    """
    stem = _stem(name)
    candidate = stem
    number = 1

    while problem(candidate, school_id=school_id) is not None:
        number += 1
        suffix = f"-{number}"
        candidate = stem[: MAX_LENGTH - len(suffix)].rstrip("-") + suffix

    return candidate


def portal_url(subdomain: str | None) -> str | None:
    if not subdomain:
        return None

    return f"https://{subdomain}.{base_domain()}"


def _stem(name: str) -> str:
    """The name as a hostname label: ASCII, lower case, words joined by hyphens."""
    ascii_name = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii").lower()
    # An apostrophe joins its word ("mary's" -> "marys") rather than splitting it.
    ascii_name = re.sub(r"['’`]", "", ascii_name)
    stem = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    stem = stem[:MAX_LENGTH].rstrip("-")

    # A name with too little in it ("AB", or a name in a script with no ASCII
    # letters) still needs an address somebody can type.
    if len(stem) < MIN_LENGTH:
        stem = f"{stem}-school".strip("-") if stem else "school"

    return stem
