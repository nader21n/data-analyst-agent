# PR #5 — database workflow proof

Date: 2026-12-14  
Repo: `nader21n/data-analyst-agent`  
Branch merged: `db/schema-role-health` → `main`  
Merge commit: `f053f64b56e00c28ffce1c1436659d71360f95dd`  
Docs commit: `249ecb9 docs: record live Supabase proof for PR 5`

## Scope

PR #5 delivers:

- `db/schema.sql` — core WDI tables and comments.
- `db/roles.sql` — `agent_readonly` role: SELECT-only, no DDL/DML, `statement_timeout` 5s.
- `db/seed.sql` — tiny synthetic fixture, idempotent.
- `docker-compose.yml` — local Postgres 17.
- `app/db.py` — lazy read-only `ConnectionPool`.
- `app/main.py` — `GET /health/db` using `DATABASE_URL_READONLY`.
- `tests/test_health_db.py` — `/health/db` 200/503 behavior.
- `tests/test_readonly.py` — read-only proof.
- `.github/workflows/ci.yml` — Postgres 17 service container, schema/roles/seed, read-only proof.

## Local proof (Docker Postgres 17)

- Applied `db/schema.sql`, `db/roles.sql`, `db/seed.sql`.
- Read-only SELECT:
  - `SELECT 1` → `1`
  - `SELECT count(*) FROM countries` → `5`
  - `SELECT count(*) FROM observations` → `30`
  - `SHOW statement_timeout` → `5s`
- Denied:
  - `INSERT`, `UPDATE`, `DELETE` → `permission denied for table countries`
  - `CREATE TABLE` → `permission denied for schema public`
  - `DROP TABLE` → `must be owner of table countries`
- `pytest -q -m "not supabase"` → `13 passed`.
- App with local read-only DB:
  - `GET /health` → `200 {"status":"ok"}`
  - `GET /health/db` → `200 {"status":"ok","database":"ok"}`

## Live Supabase proof (Session pooler)

The direct host `db.hkufmbdpvzjalrbnhqug.supabase.co` did not resolve from the build machine (`getaddrinfo failed`), so the live proof used the Session pooler:

```text
aws-1-eu-west-1.pooler.supabase.com:5432
```

Users:

- Admin: `postgres.hkufmbdpvzjalrbnhqug`
- Read-only through the pooler: `agent_readonly.hkufmbdpvzjalrbnhqug`

The pooler requires the project-ref suffix for the read-only role. Using `agent_readonly` alone fails with `no tenant identifier provided`.

Results:

- Schema/seed applied.
- Role/grants applied.
- `SELECT 1` → `1`
- countries → `5`
- observations → `30`
- `SHOW statement_timeout` → `5s`
- `INSERT`, `UPDATE`, `DELETE`, `CREATE TABLE`, `DROP TABLE` → SQLSTATE `42501`
- `pytest -q -m "not supabase"` against the pooler → `13 passed`
- App with `DATABASE_URL_READONLY` on the pooler:
  - `GET /health` → `200 {"status":"ok"}`
  - `GET /health/db` → `200 {"status":"ok","database":"ok"}`

No passwords are recorded in this file. Keep them in `.env`, which is ignored by Git.

## Reproduce locally

Use the admin URL for schema/seed/role setup, and the read-only URL for the app/tests. For the Session pooler, use the host `aws-1-eu-west-1.pooler.supabase.com:5432` and the project-ref suffixed users.

Example shape (replace password values in your own `.env`):

```powershell
$env:DATABASE_URL_ADMIN = "postgresql://postgres.hkufmbdpvzjalrbnhqug:***@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
$env:READONLY_DB_PASSWORD = "***"
$env:DATABASE_URL_READONLY = "postgresql://agent_readonly.hkufmbdpvzjalrbnhqug:***@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
```

Then:

```powershell
psql $env:DATABASE_URL_ADMIN -v ON_ERROR_STOP=1 -f db/schema.sql
psql $env:DATABASE_URL_ADMIN -v readonly_password="$env:READONLY_DB_PASSWORD" -v ON_ERROR_STOP=1 -f db/roles.sql
psql $env:DATABASE_URL_ADMIN -v ON_ERROR_STOP=1 -f db/seed.sql
.\.venv\Scripts\python.exe -m pytest -q -m "not supabase"
```

If `psql` is not installed, install the PostgreSQL client or use Supabase SQL Editor for schema/seed; `db/roles.sql` uses `\gexec`, which the SQL Editor does not support, so use the equivalent role/grants SQL manually.

## CI

- PR #5 CI: `49243694369` success.
- Merge commit CI: `49243852765` success.
- Docs commit CI: `49246973995` success.

## Note on `.venv`

The local `.venv` has a pre-existing `pydantic_core` import issue (`ArgsKwargs`). For local runs, use a clean virtual environment created from `requirements.txt`. CI uses a fresh Python 3.11 environment and passes.