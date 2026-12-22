"""Setting a school up as a tenant, one step at a time (docs/multi-tenant.md, T3).

A school with an address of its own - a standalone school or a group's head
office - is set up in steps: its address, its database, its first School
Admin. Each step is a row in `school_provisioning_steps`, so the Super Admin
can see where a new school stands and what went wrong.

The steps run in the queue worker, in order, and each one is safe to run
again: a step that is done is never redone, and a failed step stops the ones
after it until a Super Admin retries. Nothing here stops a school being used
- while every school shares one database the steps only check what Add School
already made. When each school gets a database of its own (T5) the database
step creates and migrates it, and the school waits for it.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import audit, queue, subdomains
from .enums import ProvisioningStatus, UserRole, UserStatus
from .errors import NothingToRetry, NotATenant
from .models import School, SchoolProvisioningStep, User
from .queue import handler

logger = logging.getLogger(__name__)

PROVISION_SCHOOL = "provision_school"

ADDRESS = "address"
DATABASE = "database"
FIRST_ADMIN = "first_admin"

# In the order they run.
STEPS = (ADDRESS, DATABASE, FIRST_ADMIN)

LABELS = {
    ADDRESS: "School address",
    DATABASE: "Database",
    FIRST_ADMIN: "First School Admin",
}

# A step still "running" this long after it started belongs to a worker that
# died; a retry may start it again.
STUCK_AFTER = timedelta(minutes=15)

SHARED_DATABASE = "Uses the shared database until each school has its own."
NO_ADMIN = "No active School Admin yet. Add one in Users, then retry."

# What the set-up as a whole says.
READY = "ready"
IN_PROGRESS = "in_progress"
FAILED = "failed"
BRANCH = "branch"


class StepFailed(Exception):
    """A step that could not finish, with words for the Super Admin."""


def is_tenant(school: School) -> bool:
    return school.parent_school_id is None


def start(school: School) -> None:
    """Gives the school a row for every step it has not got yet and queues the
    set-up. Safe to call again: steps already there are left as they are."""
    if not is_tenant(school):
        return

    now = timezone.now()
    have = set(SchoolProvisioningStep.objects.filter(school_id=school.id).values_list("step", flat=True))
    SchoolProvisioningStep.objects.bulk_create([
        SchoolProvisioningStep(
            school_id=school.id, step=step, status=ProvisioningStatus.PENDING, attempts=0,
            created_at=now, updated_at=now,
        )
        for step in STEPS
        if step not in have
    ])

    queue.push(PROVISION_SCHOOL, {"school_id": school.id})


def steps_of(school: School) -> list[SchoolProvisioningStep]:
    order = {step: index for index, step in enumerate(STEPS)}
    rows = SchoolProvisioningStep.objects.filter(school_id=school.id)
    return sorted(rows, key=lambda row: order.get(row.step, len(order)))


def overall(rows: list[SchoolProvisioningStep]) -> str:
    statuses = {row.status for row in rows}
    if ProvisioningStatus.FAILED in statuses:
        return FAILED
    if rows and statuses <= {ProvisioningStatus.DONE, ProvisioningStatus.SKIPPED}:
        return READY
    return IN_PROGRESS


def _stuck(row: SchoolProvisioningStep, now) -> bool:
    return row.status == ProvisioningStatus.RUNNING and (row.started_at is None or now - row.started_at > STUCK_AFTER)


def retry(school: School) -> None:
    """Puts every failed or stuck step back to waiting and queues the set-up."""
    if not is_tenant(school):
        raise NotATenant("A branch is set up with its group.")

    now = timezone.now()
    again = [row for row in steps_of(school) if row.status == ProvisioningStatus.FAILED or _stuck(row, now)]
    if not again and len(steps_of(school)) == len(STEPS):
        raise NothingToRetry("Nothing has failed, so there is nothing to retry.")

    with transaction.atomic():
        SchoolProvisioningStep.objects.filter(pk__in=[row.pk for row in again]).update(
            status=ProvisioningStatus.PENDING, detail=None, updated_at=now
        )
        audit.record(
            action="school.provisioning_retried", module="schools", entity_type="School",
            entity_id=school.id, school_id=school.id, new={"steps": [row.step for row in again]},
        )
        # Also adds any step a school is missing, for one set up before it existed.
        start(school)


@handler(PROVISION_SCHOOL)
def provision(school_id: int) -> None:
    """Runs the school's waiting steps in order, stopping at the first that
    fails. A failure is recorded on the step, not thrown: the queue's own
    retries would only fail again the same way, so the retry is the Super
    Admin's, once the cause is fixed."""
    school = School.objects.filter(pk=school_id).first()
    if school is None or not is_tenant(school):
        return

    for row in steps_of(school):
        if row.status in (ProvisioningStatus.DONE, ProvisioningStatus.SKIPPED):
            continue
        if row.status != ProvisioningStatus.PENDING:
            # Failed, or another worker has it: nothing after it may run yet.
            return

        now = timezone.now()
        # Claimed by whichever worker flips it first.
        claimed = SchoolProvisioningStep.objects.filter(pk=row.pk, status=ProvisioningStatus.PENDING).update(
            status=ProvisioningStatus.RUNNING, attempts=F("attempts") + 1, started_at=now, finished_at=None,
            updated_at=now,
        )
        if not claimed:
            return

        try:
            status, detail = RUNNERS[row.step](school)
        except StepFailed as failure:
            _finish(row, ProvisioningStatus.FAILED, str(failure))
            return
        except Exception:
            # Words for the Super Admin on the screen; the detail in the log.
            logger.exception("Setting up school %s failed at %s", school.id, row.step)
            _finish(row, ProvisioningStatus.FAILED, "Something went wrong on the server. Retry, or check the logs.")
            return

        _finish(row, status, detail)
        school.refresh_from_db()


def _finish(row: SchoolProvisioningStep, status: str, detail: str | None) -> None:
    now = timezone.now()
    SchoolProvisioningStep.objects.filter(pk=row.pk).update(
        status=status, detail=(detail or None) and detail[:500], finished_at=now, updated_at=now
    )


def _address(school: School) -> tuple[str, str]:
    """The school has a valid address of its own - one is made from its name
    if it has none."""
    if not school.subdomain:
        school.subdomain = subdomains.suggest(school.name, school_id=school.id)
        School.objects.filter(pk=school.id).update(subdomain=school.subdomain, updated_at=timezone.now())

    problem = subdomains.problem(school.subdomain, school_id=school.id)
    if problem:
        raise StepFailed(problem)

    return ProvisioningStatus.DONE, subdomains.portal_url(school.subdomain).removeprefix("https://")


def _database(school: School) -> tuple[str, str]:
    """Nothing to make yet: every school shares one database until T5."""
    return ProvisioningStatus.SKIPPED, SHARED_DATABASE


def _first_admin(school: School) -> tuple[str, str]:
    """Somebody can sign in and run the school."""
    admin = (
        User.objects.filter(school_id=school.id, role=UserRole.SCHOOL_ADMIN, status=UserStatus.ACTIVE)
        .order_by("id")
        .first()
    )
    if admin is None:
        raise StepFailed(NO_ADMIN)

    return ProvisioningStatus.DONE, admin.email


RUNNERS = {ADDRESS: _address, DATABASE: _database, FIRST_ADMIN: _first_admin}
