"""adopt_schema: handing a Laravel-built database to the Django migrations
(docs/schema-to-python.md, S4)."""

import io
import json

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from school.management.commands import adopt_schema
from school.management.commands.adopt_schema import FINGERPRINT, differences, fingerprint, renames


def table(columns=None, constraints=None, indexes=None) -> dict:
    return {"columns": columns or {}, "constraints": constraints or {}, "indexes": indexes or {}}


# What the migrations after the baseline add, as `differences` words it. The
# fingerprint must keep describing the baseline - it is what adopt_schema
# compares a Laravel-built database with, before `migrate` runs these - so a
# migration that changes the schema adds its lines here, not to the file.
SINCE_THE_BASELINE = [
    # 0004_school_subdomain (docs/multi-tenant.md, T1)
    "schools: unexpected column subdomain",
    "schools: unexpected constraint schools_subdomain_key",
    "schools: unexpected index schools_subdomain_06dd669a_like",
    "schools: unexpected index schools_subdomain_key",
]


class TheFingerprint(TestCase):
    def test_it_is_exactly_what_the_migrations_build(self):
        # The test database is built by running the migrations, so this is the
        # proof the saved fingerprint describes the baseline - not a copy of a
        # database that has since drifted - and that nothing but the listed
        # later migrations changed it.
        expected = json.loads(FINGERPRINT.read_text(encoding="utf-8"))

        self.assertEqual(110, len(expected))
        self.assertEqual(SINCE_THE_BASELINE, differences(fingerprint(), expected))

    def test_laravel_and_django_bookkeeping_tables_are_never_part_of_it(self):
        self.assertTrue(adopt_schema.ignored("migrations"))
        self.assertTrue(adopt_schema.ignored("django_migrations"))
        self.assertTrue(adopt_schema.ignored("failed_jobs"))
        self.assertFalse(adopt_schema.ignored("users"))


class ADatabaseAlreadyOnTheMigrations(TestCase):
    def test_is_left_alone(self):
        out = io.StringIO()
        call_command("adopt_schema", stdout=out)

        self.assertIn("already on the Django migrations", out.getvalue())


class Differences(SimpleTestCase):
    def test_a_changed_column_a_missing_table_and_an_extra_index_are_all_named(self):
        expected = {
            "pages": table(columns={"title": ["character varying", "120"]}),
            "notes": table(),
        }
        live = {
            "pages": table(columns={"title": ["character varying", "200"]}, indexes={"pages_extra": "CREATE INDEX"}),
        }

        found = differences(live, expected)

        self.assertIn("notes: table missing", found)
        self.assertTrue(any(line.startswith("pages: column title is") for line in found))
        self.assertIn("pages: unexpected index pages_extra", found)

    def test_a_table_only_the_live_database_has_is_ignored(self):
        self.assertEqual([], differences({"pages": table(), "sessions": table()}, {"pages": table()}))


class OlderNames(SimpleTestCase):
    def test_the_same_unique_key_under_its_generated_name_is_renamed_once(self):
        expected = {"papers": table(
            constraints={"papers_short_unique": "UNIQUE (a, b)"},
            indexes={"papers_short_unique": "CREATE UNIQUE INDEX papers_short_unique ON public.papers USING btree (a, b)"},
        )}
        live = {"papers": table(
            constraints={"papers_a_b_unique_long": "UNIQUE (a, b)"},
            indexes={"papers_a_b_unique_long": "CREATE UNIQUE INDEX papers_a_b_unique_long ON public.papers USING btree (a, b)"},
        )}

        # The constraint carries its index with it, so only one rename.
        self.assertEqual([("constraint", "papers", "papers_a_b_unique_long", "papers_short_unique")],
                         renames(live, expected))

    def test_a_plain_index_under_another_name_is_renamed(self):
        expected = {"papers": table(indexes={"short": "CREATE INDEX short ON public.papers USING btree (a)"})}
        live = {"papers": table(indexes={"long_name": "CREATE INDEX long_name ON public.papers USING btree (a)"})}

        self.assertEqual([("index", "papers", "long_name", "short")], renames(live, expected))

    def test_a_different_definition_is_never_taken_for_an_older_name(self):
        expected = {"papers": table(constraints={"papers_unique": "UNIQUE (a, b)"})}
        live = {"papers": table(constraints={"papers_other": "UNIQUE (a)"})}

        self.assertEqual([], renames(live, expected))
