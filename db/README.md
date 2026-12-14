# PR #5: database workflow

Scope: core schema + `agent_readonly` role + idempotent seed + `/health/db` + CI read-only proof. The full `v_country_year` view belongs to PR #6 with the curation manifest.

## Files

- `db/schema.sql` — core WDI tables and comments.
- `db/roles.sql` — `agent_readonly` role: SELECT only, no DDL/DML, `statement_timeout` 5s.
- `db/seed.sql` — tiny synthetic fixture, idempotent.
- `docker-compose.yml` — local Postgres 17 for dev/tests.
- `app/db.py` — lazy read-only `ConnectionPool`.
- `app/main.py` — `GET /health/db` using `DATABASE_URL_READONLY`.
- `.github/workflows/ci.yml` — Postgres 17 service container, schema/roles/seed, read-only proof.

## Local Postgres

Start Docker Desktop, then:

```powershell
docker compose up -d
docker compose ps
```

Wait for `healthy` on the `postgres` service.

## Apply the database contract

Use the admin URL from `.env` (never commit it):

```powershell
$env:DATABASE_URL_ADMIN = "postgresql://postgres:***@localhost:5432/data_analyst_agent"
$env:READONLY_DB_PASSWORD = "choose-a-local-test-password"

psql $env:DATABASE_URL_ADMIN -v ON_ERROR_STOP=1 -f db/schema.sql
psql $env:DATABASE_URL_ADMIN -v readonly_password="$env:READONLY_DB_PASSWORD" -v ON_ERROR_STOP=1 -f db/roles.sql
psql $env:DATABASE_URL_ADMIN -v ON_ERROR_STOP=1 -f db/seed.sql
```

For Supabase, use the admin pooler/direct URL in `DATABASE_URL_ADMIN`. For the app, use the read-only pooler URL in `DATABASE_URL_READONLY`.

## Read-only proof

CI runs `tests/test_readonly.py` against a Postgres 17 service container. It checks:

- `SELECT 1`, `SELECT count(*) FROM countries`, `SELECT count(*) FROM observations`.
- `SHOW statement_timeout` is `5s` (or `00:00:05`).
- `INSERT`, `UPDATE`, `DELETE`, `CREATE TABLE`, and `DROP TABLE` are rejected with `InsufficientPrivilege`.

The same test can be run against Supabase locally/manual by setting:

```powershell
$env:DATABASE_URL_ADMIN = "postgresql://postgres.hkufmbdpvzjalrbnhqug:***@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
$env:DATABASE_URL_READONLY = "postgresql://agent_readonly.hkufmbdpvzjalrbnhqug:***@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
.\.venv\Scripts\python.exe -m pytest -q -m "not supabase"
```

For Supabase, Nader must create the `agent_readonly` role in the SQL editor or with `psql`, grant `SELECT` on the schema/tables, and set the read-only connection string in `.env`. CI never touches Supabase; Supabase tests are local/manual only.

## `/health/db`

- `200` → `{"status":"ok","database":"ok"}`
- `503` → `{"status":"error","database":"unavailable"}`

The response never contains a connection string. `/health` does not touch the DB.

## Security

- `.env` is ignored; `.env.example` is the only env file tracked.
- `API_KEYS` and DB passwords are never committed.
- CI-only test credentials are placeholders (`postgres` / `readonly-test-password`), not real secrets.
- `API_KEYS` in CI is a harmless dummy `"***"`, not a real key.

## Verified locally (2026-12-14, Docker Postgres 17)

- `docker compose up -d` → `postgres` healthy.
- Applied `db/schema.sql`, `db/roles.sql`, `db/seed.sql` → `COMMIT`, `CREATE ROLE`, seed `5/3/30/1`.
- Read-only proof:
  - `SELECT 1` → `1`
  - `SELECT count(*) FROM countries` → `5`
  - `SELECT count(*) FROM observations` → `30`
  - `SHOW statement_timeout` → `5s`
  - `INSERT` / `UPDATE` / `DELETE` → `permission denied for table countries`
  - `CREATE TABLE` → `permission denied for schema public`
  - `DROP TABLE` → `must be owner of table countries`
- `pytest -q -m "not supabase"` → `13 passed`.
- App with local read-only DB:
  - `GET /health` → `200 {"status":"ok"}`
  - `GET /health/db` → `200 {"status":"ok","database":"ok"}`

## Live Supabase proof (2026-12-14, Session pooler)

- Direct host `db.hkufmbdpvzjalrbnhqug.supabase.co` did not resolve from this machine (`getaddrinfo failed`), so the proof used the Session pooler: `aws-1-eu-west-1.pooler.supabase.com:5432`.
- Admin user: `postgres.hkufmbdpvzjalrbnhqug`; read-only user through the pooler: `agent_readonly.hkufmbdpvzjalrbnhqug` (the pooler needs the project-ref suffix).
- Schema/seed applied; role/grants applied.
- SELECT proof: `SELECT 1` → `1`, countries → `5`, observations → `30`, `statement_timeout` → `5s`.
- Denied writes/DDL: `INSERT`, `UPDATE`, `DELETE`, `CREATE TABLE`, `DROP TABLE` → SQLSTATE `42501`.
- `pytest -q -m "not supabase"` against the pooler → `13 passed`.
- App with `DATABASE_URL_READONLY` on the pooler: `GET /health` → `200`, `GET /health/db` → `200 {"status":"ok","database":"ok"}`.

## PR #5 checklist

- [x] Core schema: `countries`, `indicators`, `observations`, `dataset_metadata` + comments.
- [x] `db/roles.sql`: `agent_readonly` SELECT-only, no DDL/DML, `statement_timeout` 5s.
- [x] `db/seed.sql`: tiny synthetic fixture, idempotent.
- [x] `app/db.py` + `GET /health/db` using `DATABASE_URL_READONLY`, no connection strings in responses.
- [x] Read-only proof: SELECT works; INSERT/UPDATE/DELETE/DROP/CREATE rejected (CI run `49236567050`).
- [x] `docker-compose.yml` local Postgres 17.
- [x] CI Postgres service container; Supabase tests local/manual, skipped in CI.
- [x] Local proof: Docker Postgres 17, read-only denied writes/DDL, pytest 13 passed, `/health/db` 200.
- [x] Live Supabase manual proof: Session pooler `aws-1-eu-west-1.pooler.supabase.com`, pytest 13 passed, `/health/db` 200.

## Live Supabase check (manual, after Nader does the dashboard)

1. Supabase Dashboard → your project → Settings → Database → Connection string. Copy the Direct connection (or Session-mode pooler URL) for the admin user.
2. Run `db/schema.sql` and `db/seed.sql` with the admin URL and `ON_ERROR_STOP=1`.
3. Create/update `agent_readonly` with `db/roles.sql` and a strong password; store it in `.env`.
4. Set `DATABASE_URL_READONLY` to the same host/database but user `agent_readonly.hkufmbdpvzjalrbnhqug` and that password. For the Session pooler, the project-ref suffix is required; the admin user is `postgres.hkufmbdpvzjalrbnhqug`.
5. Run:
   ```powershell
   $env:DATABASE_URL_ADMIN = "postgresql://postgres.hkufmbdpvzjalrbnhqug:***@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
   $env:DATABASE_URL_READONLY = "postgresql://agent_readonly.hkufmbdpvzjalrbnhqug:***@aws-1-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
   .\.venv\Scripts\python.exe -m pytest -q -m "not supabase"
   ```
6. Start the app with `DATABASE_URL_READONLY` pointing at the read-only URL, then:
   ```powershell
   Invoke-RestMethod http://localhost:8000/health
   Invoke-RestMethod http://localhost:8000/health/db
   ```
   Expect `200` and `{"status":"ok","database":"ok"}` for `/health/db`.
7. Report the actual outputs (redact any password). If the pooler rejects prepared statements or fails from Render, note it and test the Session-mode/Direct connection separately.