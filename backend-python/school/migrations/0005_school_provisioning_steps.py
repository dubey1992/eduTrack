"""A school's set-up, step by step (docs/multi-tenant.md, T3).

Adds `school_provisioning_steps` and records the schools that already exist
as set up: their address is there (T1 gave every one an address), their
database is the shared one, and their first School Admin is whoever is
already the active School Admin. A school with no active School Admin is
recorded as failed at that step, which is true, and shows the Super Admin what
is missing. Branches have no steps; they are set up with their group.

The words are copied here rather than imported, so this migration keeps doing
what it did the day it ran. Reversing drops the table.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone

import school.fields

# school/provisioning.py as of 2026-12-22.
SHARED_DATABASE = "Uses the shared database until each school has its own."
NO_ADMIN = "No active School Admin yet. Add one in Users, then retry."
NO_ADDRESS = "No address yet. Retry to make one from the school's name."


def record_existing(apps, schema_editor):
    School = apps.get_model("school", "School")
    User = apps.get_model("school", "User")
    Step = apps.get_model("school", "SchoolProvisioningStep")

    now = timezone.now()
    base = getattr(settings, "TENANT_BASE_DOMAIN", "school365ai.com")
    rows = []

    for school in School.objects.filter(parent_school__isnull=True).order_by("id").iterator():
        admin = (
            User.objects.filter(school_id=school.id, role="SCHOOL_ADMIN", status="active")
            .order_by("id")
            .values_list("email", flat=True)
            .first()
        )
        steps = (
            ("address", "done", f"{school.subdomain}.{base}") if school.subdomain else ("address", "failed", NO_ADDRESS),
            ("database", "skipped", SHARED_DATABASE),
            ("first_admin", "done", admin) if admin else ("first_admin", "failed", NO_ADMIN),
        )
        for step, status, detail in steps:
            rows.append(Step(
                school_id=school.id, step=step, status=status, detail=detail, attempts=0,
                finished_at=now, created_at=now, updated_at=now,
            ))

    Step.objects.bulk_create(rows, batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('school', '0004_school_subdomain'),
    ]

    operations = [
        migrations.CreateModel(
            name='SchoolProvisioningStep',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('step', models.CharField(max_length=30)),
                ('status', models.CharField(max_length=20)),
                ('attempts', models.IntegerField(default=0)),
                ('detail', models.CharField(blank=True, max_length=500, null=True)),
                ('started_at', school.fields.UtcDateTimeField(blank=True, null=True)),
                ('finished_at', school.fields.UtcDateTimeField(blank=True, null=True)),
                ('created_at', school.fields.UtcDateTimeField(blank=True, null=True)),
                ('updated_at', school.fields.UtcDateTimeField(blank=True, null=True)),
                ('school', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='school.school')),
            ],
            options={
                'db_table': 'school_provisioning_steps',
                'constraints': [models.UniqueConstraint(fields=('school', 'step'), name='school_provisioning_steps_school_step_unique')],
            },
        ),
        migrations.RunPython(record_existing, migrations.RunPython.noop),
    ]
