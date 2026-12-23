"""Which school a request is made at (docs/multi-tenant.md, T2).

A school's own address is `<subdomain>.school365ai.com` (school/subdomains.py).
A request says which school it is made at in one of two ways:

- its Host is the school's address - the API served on the school's own
  subdomain; or
- it carries `X-School-Subdomain: <subdomain>` - the web app on a school's
  address calling the shared API host, `api.school365ai.com`.

The Host wins when it names a school; the header is read only when it does not.

**The tenant only ever refuses.** What a user may see is still decided by
their own account, through SchoolScope; the tenant adds one more condition -
the account must belong to this school or one of its branches - and never
removes one. A client that sends no header, or a forged one, can therefore
reach nothing it could not reach before. A request with no tenant (the main
address, the phone apps until T7) behaves exactly as it always has.

An address no school has is a 404 before anything else runs, so a mistyped
address says so rather than offering a sign-in form that can never work. The
platform's own labels (www, api, ...) are not schools and mean no tenant.
"""

from __future__ import annotations

from django.core.exceptions import DisallowedHost
from django.http import JsonResponse

from . import subdomains
from .enums import SchoolStatus, UserRole

HEADER = "HTTP_X_SCHOOL_SUBDOMAIN"
NOT_FOUND = "SCHOOL_NOT_FOUND"


def label_of_host(host: str) -> str | None:
    """`abc` for `abc.school365ai.com[:port]`; None for any other host."""
    host = host.split(":", 1)[0].strip().lower().rstrip(".")
    suffix = "." + subdomains.base_domain()

    if not host.endswith(suffix):
        return None

    label = host[: -len(suffix)]

    # One level only: `x.abc.school365ai.com` is not abc's address.
    return label if label and "." not in label else None


def requested_label(request) -> str | None:
    """The school address a request names, or None for none."""
    try:
        host = request.get_host()
    except DisallowedHost:
        host = ""

    label = label_of_host(host)

    # The platform's own hosts - api.school365ai.com above all, which every
    # school's web app calls - name no school, so the header says which.
    if label is None or label in subdomains.RESERVED:
        label = subdomains.normalise(request.META.get(HEADER))

    if label is None or label in subdomains.RESERVED:
        return None

    return label


def resolve(label: str | None):
    """The school at that address, or None. Branches have no address."""
    from .models import School

    if label is None:
        return None

    return School.objects.filter(subdomain=label, parent_school__isnull=True).first()


def group_ids(tenant) -> set[int]:
    """The schools an address answers for: the school and its branches (D4)."""
    from .models import School

    return {tenant.id, *School.objects.filter(parent_school_id=tenant.id).values_list("id", flat=True)}


def belongs(user, tenant) -> bool:
    """Whether this account may be used at this school's address.

    A Super Admin and an agent are platform accounts, with no school, and use
    the main address.
    """
    if user.role == UserRole.SUPER_ADMIN or UserRole.is_agent(user.role):
        return False

    return user.school_id is not None and user.school_id in group_ids(tenant)


def home_of(user) -> str | None:
    """The address this account belongs at: its school's, or its group's."""
    school = getattr(user, "school", None)

    if school is None:
        return None

    if school.parent_school_id is not None:
        school = school.parent_school

    return subdomains.portal_url(school.subdomain)


def assert_belongs(user, tenant) -> None:
    """Refuses an account at another school's address. Call only once the
    credentials are known to be right, so the refusal teaches a guesser
    nothing."""
    if tenant is None or belongs(user, tenant):
        return

    from .errors import WrongSchoolAddress

    raise WrongSchoolAddress(home_of(user))


def school_is_off(user) -> bool:
    """The account's school is switched off (docs/multi-tenant.md, T4).
    Super Admin and agents have no school, so this never stops them."""
    school = getattr(user, "school", None)
    return school is not None and school.status != SchoolStatus.ACTIVE


def assert_school_on(user) -> None:
    """Refuses everybody at a switched-off school. Call only once the
    credentials are known to be right, like assert_belongs."""
    if school_is_off(user):
        from .errors import SchoolInactive

        raise SchoolInactive()


class TenantMiddleware:
    """Sets `request.tenant` - the school whose address this is, or None."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        label = requested_label(request)
        request.tenant = resolve(label)

        if label is not None and request.tenant is None:
            return JsonResponse(
                {
                    "code": NOT_FOUND,
                    "message": f"No school uses {label}.{subdomains.base_domain()}. Check the address.",
                    "details": {},
                },
                status=404,
            )

        return self.get_response(request)
