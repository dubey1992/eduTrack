# Schema to Python - plan (2026-12-13)

**Status: plan only, awaiting approval.** Step 2 of the PHP clean-up. Step 1 (a17982d) removed the
retired Laravel API; `backend/` now exists only to run `php artisan migrate`. This plan moves that one
remaining job to Django, so PHP, Composer and the 98 MB `vendor/` folder leave the server for good.

**Rule for every slice:** no feature may be affected. Nothing a school sees changes. Only how tables
get created and changed changes.

## Where things stand

- 138 Laravel migrations build 117 tables. 110 of them have a Python model, every one
  `managed = False`.
- The other 7 are Laravel's own plumbing, unused by Python: `migrations`, `jobs`, `job_batches`,
  `failed_jobs`, `cache`, `cache_locks`, `sessions`. (The Python queue uses its own table.)
- 7 migrations write data, not just structure. On an empty database only 3 do anything: they load
  the starter blog and help pages from `backend/database/content/`. The other 4 fix up existing rows
  (lower-case emails, link guardians, payment backfills) and do nothing on an empty database.
- The test database is built from the models (`config/test_runner.py` flips `managed` on for the run),
  not from the migrations. So tests prove the models agree with themselves. Only `check_models`, in CI
  and on every deploy, proves they agree with the real tables. Two production bugs got past the tests
  this way: naive timestamps read 5 h 30 m early, and `json` columns crashing.
- Production: no `django_migrations` table yet. The `migrations` table holds Laravel's history.

## The approach: one frozen starting point, then Django migrations

1. **Freeze today's schema exactly.** `pg_dump --schema-only` of a database built by all 138
   migrations becomes `school/migrations/0001_baseline.sql`. Laravel's 7 plumbing tables are left out.
2. **Migration `0001_baseline`** runs that SQL to create the tables. Separately, it tells Django what
   the models look like (`SeparateDatabaseAndState`). The database gets the real schema, column for
   column, and Django's records match the models. No table is built from Django's guess at the types.
3. **Migration `0002_starter_content`** loads the same blog and help pages the 3 Laravel migrations
   load. The Markdown files move to `backend-python/school/starter_content/`.
4. **Every model becomes `managed = True`.** From then on a schema change is a normal Django
   migration (`makemigrations`), reviewed like any other code.
5. **Production is told, not changed.** After proving production's schema equals the baseline, its
   two migrations are marked as already applied (`migrate --fake`). Production's tables are not touched.

## Slices

| | What | Size |
|---|---|---|
| **S1** | Baseline: dump, `0001_baseline` + `0002_starter_content`, models `managed = True`, and new columns follow today's conventions (decision 3). Check: a database built by Django migrations and one built by Laravel migrations produce identical `pg_dump` schemas. | M |
| **S2** | Tests build their database from the migrations (decision 1). Remove `UnmanagedModelTestRunner`. Fix whatever this surfaces; anything found is a real bug that production has today. | S-M, depends on what it finds |
| **S3** | CI: drop PHP entirely. Build the schema with `manage.py migrate`, keep `check_models`, and add `makemigrations --check` so a model change without a migration fails the build. | S |
| **S4** | Production switch-over, on your go-ahead. Back up the database. Compare production's live schema with the baseline (a one-off job; any difference stops here and is reported). Run `migrate school --fake`. Change the deploy script: the PHP, Composer and `artisan migrate` steps become `manage.py migrate school --noinput`. Keep the backup before it and `check_models` after it. | S |
| **S5** | Remove: `backend/` from the repo, and `backend/vendor` plus `composer.phar` from the server. Update `CLAUDE.md` §9 (schema changes become Django migrations) and the READMEs. Optionally drop Laravel's 7 plumbing tables (decision 2). | S |

Until S5, `backend/` stays in the repository. If anything goes wrong at S4, putting the deploy
script back restores the old path, and the database backup covers the rest.

## Decisions needed

1. **Build the test database from the migrations (recommended), or keep building it from the models.**
   From the migrations, every test runs on the schema production really has. That closes the gap that
   hid the timestamp and JSON bugs. The cost: S2 may surface failing tests to fix first.
2. **Drop Laravel's 7 unused plumbing tables at the end (recommended), or keep them.** They hold
   nothing Python reads. Dropped only after a backup, and only in S5.
3. **New columns follow today's conventions (recommended):** timestamps without time zone holding UTC,
   and `json` rather than `jsonb`, so new and old columns behave the same. The alternative is Django's
   defaults (`timestamptz`, `jsonb`) for new columns only. That would mean two conventions living side
   by side, the kind of split that caused the earlier bugs.

## What could go wrong, and the guard

| Risk | Guard |
|---|---|
| Baseline differs from production (a hand fix, a failed migration) | S4 compares the live schema with the baseline before marking anything applied; a difference stops the switch |
| Django later emits SQL that does not match the old conventions | Decision 3, plus S1's identical-schema check, repeated in CI |
| A model changes with no migration | `makemigrations --check` in CI (S3) |
| Deploy breaks on the server | Database backup first, the old script kept until S5, `check_models` after every migrate |
| Content pages loaded twice | `0002` inserts only pages that are missing, matched by slug, exactly as the Laravel migrations do |

## Not in this plan

Changing any column type, renaming tables, or moving existing timestamps to `timestamptz`. Those
would be schema changes in their own right, each planned on its own.
