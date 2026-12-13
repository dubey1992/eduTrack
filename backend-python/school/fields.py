"""Reading the timestamps Laravel wrote.

One field, and it exists because of a bug the M8 gate found - the sort that
passes every test and is wrong in production.

Laravel's migrations create timestamps as `timestamp without time zone`, and
the project stores instants in UTC in them (APP_TIMEZONE is pinned to UTC; see
docs/timezones.md). A naive column is a perfectly good place to keep a UTC
instant as long as everybody agrees that is what it means.

Django does not agree by default. It expects `timestamp with time zone`, so
against the real schema psycopg hands back a **naive** datetime - and the
moment anything calls `.astimezone()` on that, Python assumes it is in the
machine's local zone and shifts it. On a developer's laptop in Asia/Kolkata
every stored instant came back five and a half hours early.

The reason it passed every Django test: the test database is built *from these
models*, where Django creates the column as `timestamp with time zone`, so the
value comes back already aware and the bug cannot appear. It only shows up
against a schema Laravel built - which is the exact gap `manage.py
check_models` exists for, and the exact reason the gate is driven through the
real app against the real database rather than through the test suite alone.
(Since 2026-12-13 the test database is built by running the migrations, so it
has the real column types and this gap is closed - docs/schema-to-python.md.)

So: attach UTC on the way in, once, at the field. Every model, every module,
without anybody having to remember.
"""

from __future__ import annotations

import datetime as dt

from django.db import models

UTC = dt.timezone.utc


def as_utc(value: dt.datetime | None) -> dt.datetime | None:
    """A datetime read from the database, as an instant.

    Naive means UTC here - that is the storage convention, not a guess. An
    already-aware value is converted rather than stamped, so this is safe to
    call twice and safe to call on a column that is `timestamptz` after all.
    """
    if value is None:
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)

    return value.astimezone(UTC)


class UtcDateTimeField(models.DateTimeField):
    """A DateTimeField that knows a naive column holds UTC."""

    def db_type(self, connection):
        # Every timestamp column in the schema is Laravel's: whole seconds,
        # no time zone, holding UTC. A column added by a Django migration is
        # built the same way, so old and new columns never behave differently
        # (docs/schema-to-python.md, decision 3).
        return "timestamp(0) without time zone"

    def get_prep_value(self, value):
        # Whole seconds, cut down rather than rounded - what Laravel always
        # sent. Left with its microseconds, PostgreSQL rounds a value to the
        # nearest second, so a job saved as due "now" could be stored up to
        # half a second in the future and not be due when asked straight
        # away. The same cut applies to a value compared in a query, so
        # "due by now" asks the question the stored value can answer.
        value = super().get_prep_value(value)
        if isinstance(value, dt.datetime):
            return value.replace(microsecond=0)

        return value

    def from_db_value(self, value, expression, connection):
        return as_utc(value)


class LaravelJSONField(models.JSONField):
    """A JSONField that reads a `json` column as well as a `jsonb` one.

    The same shape of bug as the timestamps above, found the same way and
    worth the same warning.

    Laravel's `$table->json()` creates a **`json`** column on PostgreSQL.
    Django's JSONField assumes **`jsonb`**: with psycopg3 it registers a
    loader so `jsonb` arrives as a raw string, which Django then decodes
    itself. That registration does not cover `json`, so a `json` column
    arrives already decoded into a dict - and Django's `json.loads` is handed
    a dict and raises `TypeError: the JSON object must be str, bytes or
    bytearray, not dict`.

    Invisible in the test suite at the time, because the test database was
    then built from these models and Django creates `jsonb` there. It only appears against a schema
    Laravel built, which is what `manage.py check_models` is for - and is what
    caught it.

    Reading a value that has already been decoded is the whole fix. Changing
    the column to `jsonb` would also work and was rejected: it is the better
    column type, but it would make PostgreSQL and MySQL disagree about a
    type, and `schema:diff` proving those two identical is load-bearing for
    the whole migration.

    **The column type is declared here too**, so the test database is built
    the way Laravel builds the real one. Reading was only half the problem:
    `json` has no equality operator, so a query that counts with
    `distinct=True` over a selected `json` column fails outright, and
    Django's own lookups against one generate `= 'null'::jsonb`, which
    `json` refuses. Left to Django's default of `jsonb`, every test would
    pass on a column type production does not have, and the first anybody
    would know of it is a 500 from a screen. There is one such query in the
    codebase today - the route list, which counts two relations - and the
    only reason it is not on this list is that its column was moved to
    text. Nothing stops the next one.
    """

    def db_type(self, connection):
        # Laravel's $table->json() builds `json` on PostgreSQL and `json` on
        # MySQL. Django would build `jsonb` on PostgreSQL, which is a better
        # column and the wrong one to test against.
        return "json"

    def from_db_value(self, value, expression, connection):
        # Already a Python value - psycopg decoded a `json` column for us.
        if value is None or isinstance(value, (dict, list, int, float, bool)):
            return value

        return super().from_db_value(value, expression, connection)


@models.CharField.register_lookup
@models.TextField.register_lookup
class ILike(models.Lookup):
    """`column ILIKE value`, with the value's own % and _ left alone.

    Laravel's whereLike(..., caseSensitive: false) on PostgreSQL is exactly
    this, and it does not escape the term - so searching the message log for
    "%" matches everything. Django's icontains escapes both wildcards and
    would match a literal percent sign instead. Use as
    `field__ilike="%term%"`.
    """

    lookup_name = "ilike"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = self.process_lhs(compiler, connection)
        rhs, rhs_params = self.process_rhs(compiler, connection)

        return f"{lhs}::text ILIKE {rhs}", [*lhs_params, *rhs_params]
