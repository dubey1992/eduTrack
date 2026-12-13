# eduTrack

A multi-nation School Management System: Python (Django + DRF) REST API on PostgreSQL, Flutter (Android + Web) frontend.

Development follows the phase-by-phase process defined in [CLAUDE.md](CLAUDE.md) — read that first. It is
the governing spec for this repo: scope, architecture rules, the multi-nation currency model, and the
full phase plan (Phase 0 → Phase 22).

## Repository layout

```
backend-python/     The API (Django + DRF, PostgreSQL, /api/v1/*)
backend/            Laravel install kept only to run the database migrations
frontend/            Flutter app (Android + Web, Riverpod, Dio, go_router)
docs/prototype/       HTML UI/product reference the Flutter app follows
scripts/              Local dev helper scripts
CLAUDE.md            Master development spec — read this first
```

## Local setup

### Database (`backend/`)

The schema belongs to the Laravel migrations in `backend/database/migrations/`; nothing else in
`backend/` is used. PostgreSQL runs on `127.0.0.1:5433` locally (`scripts\start-postgres.ps1`).

1. `composer install` (PHP 8.3+ with `pdo_pgsql`)
2. Copy `.env.example` to `.env` and point it at the local PostgreSQL
3. `php artisan migrate --database=pgsql`

### API (`backend-python/`)

1. `pip install -r requirements.txt`
2. `python manage.py runserver 8000` — API at `http://localhost:8000/api/v1/`

Run the tests: `python manage.py test`. After a migration, `python manage.py check_models` proves the
models still describe the tables.

### Frontend (`frontend/`)

1. `flutter pub get`
2. `flutter run -d chrome --dart-define=API_BASE_URL=http://localhost:8000/api/v1` for web, or
   `flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1` for the Android emulator
   (emulators can't reach `localhost` directly).

Run tests: `flutter test`. Check formatting/analysis: `dart format lib test` and `flutter analyze`.

## Status

Live at school365ai.com. The phase plan and what each phase built are in [CLAUDE.md](CLAUDE.md) and
`docs/`.
