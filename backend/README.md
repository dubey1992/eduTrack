# backend/: settings only

There is no code here. The API is the Python backend in [`../backend-python/`](../backend-python/),
and its database schema is owned by the Django migrations in
`backend-python/school/migrations/` (docs/schema-to-python.md).

This folder only keeps the settings file the backend reads, `backend/.env`. Production's copy has
always lived here, so it stays here. `.env.example` lists every setting; copy it to `.env` and fill it
in. Real `.env*` files are never committed (`.gitignore`).

Until 2026-12-16 this folder held a Laravel install, first the whole API and then only its
migrations. Both are gone: the API on 2026-12-13 (a17982d) and the migrations in S5 of the
schema-to-Python plan.
