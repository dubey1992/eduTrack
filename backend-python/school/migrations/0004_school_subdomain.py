"""Every school gets its own address (docs/multi-tenant.md, T1).

Adds `schools.subdomain` and fills it in for the schools that already exist:
each standalone school and each group's parent gets one made from its name,
the way Add School suggests one (school/subdomains.py). Branches stay null;
they are reached through their group's (D4).

The naming rules are copied here rather than imported, so this migration
keeps doing what it did the day it ran even if school/subdomains.py changes.
A new database has no schools yet, so there the fill does nothing.

Reversing drops the column; nothing else depends on it yet.
"""

import re
import unicodedata

from django.db import migrations, models

MAX_LENGTH = 30

# school/subdomains.py's RESERVED as of 2026-12-22.
RESERVED = frozenset({
    "admin", "agent", "agents", "api", "app", "apps", "assets", "auth", "billing",
    "blog", "cdn", "cpanel", "dashboard", "demo", "dev", "docs", "driver", "email",
    "family", "files", "ftp", "help", "imap", "login", "m", "mail", "media",
    "mobile", "ns1", "ns2", "ns3", "ns4", "pop", "pop3", "portal", "school365ai",
    "secure", "smtp", "sso", "staff", "staging", "static", "status", "support",
    "superadmin", "test", "teacher", "uploads", "webmail", "whm", "www",
})


def stem(name):
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"['’`]", "", text)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    text = text[:MAX_LENGTH].rstrip("-")

    if len(text) < 3:
        text = f"{text}-school".strip("-") if text else "school"

    return text


def fill_in(apps, schema_editor):
    School = apps.get_model("school", "School")
    used = set(School.objects.exclude(subdomain=None).values_list("subdomain", flat=True))

    # Oldest first, so the school that has been here longest keeps the plain
    # name when two share one.
    for school in School.objects.filter(subdomain=None, parent_school=None).order_by("id"):
        base = stem(school.name)
        candidate, number = base, 1

        while candidate in used or candidate in RESERVED:
            number += 1
            suffix = f"-{number}"
            candidate = base[: MAX_LENGTH - len(suffix)].rstrip("-") + suffix

        used.add(candidate)
        School.objects.filter(pk=school.pk).update(subdomain=candidate)


class Migration(migrations.Migration):
    dependencies = [("school", "0003_drop_laravel_tables")]

    operations = [
        migrations.AddField(
            model_name="school",
            name="subdomain",
            field=models.CharField(blank=True, max_length=30, null=True, unique=True),
        ),
        migrations.RunPython(fill_in, migrations.RunPython.noop),
    ]
