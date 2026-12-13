"""Hand an existing database over to the Django migrations - safely.

docs/schema-to-python.md, S4. Every database built before 2026-12-13 got its
tables from Laravel's migrations and has no record of the Django ones. Running
`migrate` there would try to create tables that already exist. This command
runs before `migrate` on every deploy and does one of three things:

- the database already has Django's history: nothing to do;
- the database is empty: nothing to do - `migrate` builds it;
- the database has the tables but no history (production, once): compare
  its structure - every column, constraint and index - with the fingerprint
  of the baseline, and only if they are identical, record 0001_baseline and
  0002_starter_content as applied. No table or row is touched; the one thing
  it may change is a name (see `renames`). 0002 is
  recorded rather than run because these databases already got their pages
  from Laravel, and a page somebody deleted must stay deleted.

Any other difference stops it with an error naming each one, rolls back, and
the deploy stops before `migrate`. Nothing is guessed.

`--check` does all of it in a transaction it then rolls back.
`--write-fingerprint` (development only) writes the fingerprint from the
current database, which must have been built by `migrate` from empty.
"""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder

FINGERPRINT = Path(__file__).resolve().parents[2] / "migrations" / "0001_baseline.fingerprint.json"
ADOPTED = ("0001_baseline", "0002_starter_content")

# Tables the baseline does not have, which a database may still hold: Laravel's
# own plumbing, and Django's. They are never part of a fingerprint.
IGNORED = {"migrations", "jobs", "job_batches", "failed_jobs", "cache", "cache_locks", "sessions"}


def ignored(table_name: str) -> bool:
    return table_name in IGNORED or table_name.startswith(("django_", "auth_"))

COLUMNS_SQL = """
    SELECT table_name, column_name, data_type, character_maximum_length, numeric_precision,
           numeric_scale, datetime_precision, is_nullable, column_default
    FROM information_schema.columns
    WHERE table_schema = 'public'
"""
CONSTRAINTS_SQL = """
    SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid)
    FROM pg_constraint con
    JOIN pg_class rel ON rel.oid = con.conrelid
    JOIN pg_namespace ns ON ns.oid = rel.relnamespace
    WHERE ns.nspname = 'public'
"""
INDEXES_SQL = "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"


def fingerprint() -> dict[str, dict]:
    """The current database's structure, table by table."""
    tables: dict[str, dict] = {}

    def table(name: str) -> dict:
        return tables.setdefault(name, {"columns": {}, "constraints": {}, "indexes": {}})

    with connection.cursor() as cursor:
        cursor.execute(COLUMNS_SQL)
        for name, column, *shape in cursor.fetchall():
            table(name)["columns"][column] = [None if value is None else str(value) for value in shape]

        cursor.execute(CONSTRAINTS_SQL)
        for name, constraint, definition in cursor.fetchall():
            table(name)["constraints"][constraint] = definition

        cursor.execute(INDEXES_SQL)
        for name, index, definition in cursor.fetchall():
            table(name)["indexes"][index] = definition

    return {name: parts for name, parts in tables.items() if not ignored(name)}


def differences(live: dict[str, dict], expected: dict[str, dict]) -> list[str]:
    """Every way the live database differs from the expected one, for the
    tables the expected one has. Extra tables in the live one are ignored."""
    found = []
    for name, want in sorted(expected.items()):
        have = live.get(name)
        if have is None:
            found.append(f"{name}: table missing")
            continue

        for part, one in (("columns", "column"), ("constraints", "constraint"), ("indexes", "index")):
            for key in sorted(set(want[part]) | set(have[part])):
                if key not in have[part]:
                    found.append(f"{name}: {one} {key} missing")
                elif key not in want[part]:
                    found.append(f"{name}: unexpected {one} {key}")
                elif have[part][key] != want[part][key]:
                    found.append(f"{name}: {one} {key} is {have[part][key]}, expected {want[part][key]}")

    return found


def renames(live: dict[str, dict], expected: dict[str, dict]) -> list[tuple[str, str, str, str]]:
    """Constraints and indexes that exist under an older name.

    Two Laravel migrations were edited after they had run in production, to
    give a unique key and an index short names (MySQL's 64-character limit);
    a database built before the edit kept the names PostgreSQL generated. A
    name the baseline expects that is missing, and an unexpected name with
    exactly the same definition, are the same thing under two names.

    Returns (kind, table, old name, baseline name). A unique constraint is
    renamed as a constraint, which renames its index with it, so its index is
    not listed again.
    """
    found = []
    for name, want in sorted(expected.items()):
        have = live.get(name)
        if have is None:
            continue

        renamed_constraints = set()
        for kind, part, same in (("constraint", "constraints", lambda key, d: d),
                                 ("index", "indexes", lambda key, d: d.replace(f"INDEX {key} ON", "INDEX ? ON", 1))):
            missing = [key for key in sorted(want[part]) if key not in have[part]]
            extra = [key for key in sorted(have[part]) if key not in want[part]]
            for target in missing:
                if kind == "index" and target in renamed_constraints:
                    continue
                matches = [old for old in extra if same(old, have[part][old]) == same(target, want[part][target])]
                if len(matches) == 1:
                    found.append((kind, name, matches[0], target))
                    extra.remove(matches[0])
                    if kind == "constraint":
                        renamed_constraints.add(target)

    return found


def rename(kind: str, table: str, old: str, new: str) -> None:
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        if kind == "constraint":
            cursor.execute(f"ALTER TABLE {qn(table)} RENAME CONSTRAINT {qn(old)} TO {qn(new)}")
        else:
            cursor.execute(f"ALTER INDEX {qn(old)} RENAME TO {qn(new)}")


class Command(BaseCommand):
    help = "Record the baseline migrations as applied on a database Laravel built, if its schema matches."

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true", help="Compare only; record nothing.")
        parser.add_argument("--write-fingerprint", action="store_true",
                            help="Write the baseline's fingerprint from this (freshly migrated) database.")

    def handle(self, *args, check=False, write_fingerprint=False, **options):
        if write_fingerprint:
            FINGERPRINT.write_text(json.dumps(fingerprint(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
            self.stdout.write(f"wrote {FINGERPRINT.name}")
            return

        recorder = MigrationRecorder(connection)
        if recorder.has_table() and recorder.migration_qs.filter(app="school", name=ADOPTED[0]).exists():
            self.stdout.write("already on the Django migrations - nothing to adopt")
            return

        if "users" not in connection.introspection.table_names():
            self.stdout.write("an empty database - migrate will build it")
            return

        expected = json.loads(FINGERPRINT.read_text(encoding="utf-8"))
        old_names = renames(fingerprint(), expected)
        for kind, table, old, new in old_names:
            self.stdout.write(f"  {table}: {kind} {old} -> {new} (same definition, older name)")

        with transaction.atomic():
            # Renamed, compared and recorded in one transaction: if anything
            # still differs afterwards, the renames are rolled back with it.
            for kind, table, old, new in old_names:
                rename(kind, table, old, new)

            found = differences(fingerprint(), expected)
            if found:
                for line in found[:50]:
                    self.stdout.write(f"  {line}")
                if len(found) > 50:
                    self.stdout.write(f"  ... and {len(found) - 50} more")
                raise CommandError(f"the schema differs from the baseline in {len(found)} place(s) - nothing changed")

            self.stdout.write(f"the schema matches the baseline ({len(expected)} tables)")
            if check:
                transaction.set_rollback(True)
                self.stdout.write("--check: nothing renamed or recorded")
                return

            recorder.ensure_schema()
            for name in ADOPTED:
                recorder.record_applied("school", name)

        self.stdout.write("recorded as applied: " + ", ".join(ADOPTED))
