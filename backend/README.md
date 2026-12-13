# backend/ — database migrations only

This is **not** the API. The API is the Python backend in [`../backend-python/`](../backend-python/).

This Laravel install exists for one job: it owns the database schema. Every table and column is
created or changed by a migration in `database/migrations/`, and every production deploy runs
`php artisan migrate --force` (`scripts/cpanel-deploy.sh`). Three of those migrations also load the
starter blog and help pages from `database/content/`.

There are no routes, controllers or models here. The Laravel API they belonged to was retired after
the move to Python and removed on 2026-12-13. Do not add application code back.

## Adding a schema change

1. Add a migration under `database/migrations/`.
2. Make the matching change to `backend-python/school/models.py`.
3. Run `php artisan migrate --database=pgsql`, then `python manage.py check_models` in `backend-python/`.
