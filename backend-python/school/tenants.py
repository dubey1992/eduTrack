"""The Super Admin's view of every school address (docs/multi-tenant.md, T4).

A tenant is a school with an address of its own: a standalone school, or a
group's main school with its branches folded in. The Super Admin sees
figures about each one - how far its set-up got, how many students and
staff, when somebody last signed in - and never the school's own records.

Switching a tenant off switches off the school and every branch in one
save: nobody there can sign in, and whoever is signed in is signed out.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q
from django.utils import timezone

from . import audit, provisioning, tokens
from .enums import ProvisioningStatus, SchoolCategory, SchoolStatus, StudentStatus, UserStatus
from .errors import NotATenant, TenantStatusUnchanged
from .models import AuditLog, School, SchoolProvisioningStep, StaffProfile, Student

MODULE = "schools"
SIGNED_IN = "user.signed_in"
SETUP_STATES = (provisioning.READY, provisioning.IN_PROGRESS, provisioning.FAILED)


def visible_to(filters: dict):
    """Every tenant, newest first, narrowed by the list's filters. Unknown
    filter values are ignored rather than refused, like the other lists."""
    found = School.objects.filter(parent_school_id__isnull=True)

    search = (filters.get("search") or "").strip()
    if search:
        found = found.filter(Q(name__icontains=search) | Q(subdomain__icontains=search) | Q(city__icontains=search))

    if filters.get("status") in SchoolStatus.values:
        found = found.filter(status=filters["status"])

    if filters.get("category") in SchoolCategory.values:
        found = found.filter(category=filters["category"])

    setup = filters.get("setup")
    if setup in SETUP_STATES:
        found = _with_setup(found, setup)

    return found.order_by("-created_at", "-id")


def _with_setup(found, setup: str):
    """The same rule as provisioning.overall, said in SQL: any failed step is
    failed; every step done or skipped is ready; anything else is still
    being set up."""
    steps = SchoolProvisioningStep.objects.filter(school_id=OuterRef("pk"))
    failed = Exists(steps.filter(status=ProvisioningStatus.FAILED))
    waiting = Exists(steps.exclude(status__in=[ProvisioningStatus.DONE, ProvisioningStatus.SKIPPED]))
    any_step = Exists(steps)

    if setup == provisioning.FAILED:
        return found.filter(failed)
    if setup == provisioning.READY:
        return found.filter(any_step).exclude(waiting)
    return found.exclude(failed).filter(waiting | ~any_step)


def figures(tenants: list[School]) -> dict[int, dict]:
    """The numbers on each row, for one page of tenants, in a fixed handful
    of queries whatever the page size. Branches count towards their group."""
    ids = [tenant.id for tenant in tenants]
    owner = {tenant_id: tenant_id for tenant_id in ids}
    branches: dict[int, int] = {tenant_id: 0 for tenant_id in ids}

    for branch_id, parent_id in School.objects.filter(parent_school_id__in=ids).values_list("id", "parent_school_id"):
        owner[branch_id] = parent_id
        branches[parent_id] += 1

    def per_tenant(rows) -> dict[int, int]:
        totals: dict[int, int] = {}
        for school_id, n in rows:
            totals[owner[school_id]] = totals.get(owner[school_id], 0) + n
        return totals

    students = per_tenant(
        Student.objects.filter(school_id__in=owner, status=StudentStatus.ACTIVE)
        .order_by().values("school_id").annotate(n=Count("id")).values_list("school_id", "n")
    )
    staff = per_tenant(
        StaffProfile.objects.filter(school_id__in=owner, user__status=UserStatus.ACTIVE)
        .order_by().values("school_id").annotate(n=Count("id")).values_list("school_id", "n")
    )

    last_sign_in: dict[int, object] = {}
    rows = (
        AuditLog.objects.filter(action=SIGNED_IN, school_id__in=owner)
        .order_by().values("school_id").annotate(last=Max("created_at")).values_list("school_id", "last")
    )
    for school_id, last in rows:
        tenant_id = owner[school_id]
        if last_sign_in.get(tenant_id) is None or last > last_sign_in[tenant_id]:
            last_sign_in[tenant_id] = last

    steps: dict[int, list] = {tenant_id: [] for tenant_id in ids}
    for row in SchoolProvisioningStep.objects.filter(school_id__in=ids):
        steps[row.school_id].append(row)

    return {
        tenant_id: {
            "branches": branches[tenant_id],
            "students": students.get(tenant_id, 0),
            "staff": staff.get(tenant_id, 0),
            "last_sign_in_at": last_sign_in.get(tenant_id),
            "setup": provisioning.overall(steps[tenant_id]),
        }
        for tenant_id in ids
    }


def switch(school: School, status: str, reason: str | None) -> dict:
    """Switches a tenant and all its branches off or on. Returns how many
    schools changed and how many sessions ended."""
    if not provisioning.is_tenant(school):
        raise NotATenant("A branch is switched off and on with its group.")

    if school.status == status:
        state = "on" if status == SchoolStatus.ACTIVE else "off"
        raise TenantStatusUnchanged(f"{school.name} is already switched {state}.")

    group = list(School.objects.filter(Q(pk=school.pk) | Q(parent_school_id=school.pk)).order_by("id"))
    ids = [row.id for row in group]

    with transaction.atomic():
        School.objects.filter(pk__in=ids).update(status=status, updated_at=timezone.now())
        ended = tokens.revoke_schools(ids) if status != SchoolStatus.ACTIVE else 0

        audit.record(
            action="school.activated" if status == SchoolStatus.ACTIVE else "school.deactivated",
            module=MODULE, entity_type="school", entity_id=school.id, school_id=school.id,
            old={"status": school.status},
            new={
                "status": status,
                "reason": reason,
                "branches": [row.id for row in group if row.id != school.id],
                "sessions_ended": ended,
            },
        )

    school.refresh_from_db()
    return {"schools": len(ids), "sessions_ended": ended}
