# PR #5 / PR #6 / PR #9: database workflow

Scope: PR #5 core schema + `agent_readonly` role + idempotent seed + `/health/db` + CI read-only proof. PR #6 adds country flags/aggregates, the wide `v_country_year` view, the PR #5 follow-ups, and the data dictionary/CI/cleanup. PR #9 replaces the full-grid plan with sparse 1990+ observations, coverage, aliases/short names, a materialized view, and an index review.

## Files

- `db/schema.sql` — core WDI tables and comments.
- `db/roles.sql` — `agent_readonly` role: SELECT only, no DDL/DML, `statement_timeout` 5s.
- `db/fixtures/ci_seed.sql` — tiny synthetic fixture, idempotent; load with `scripts/load_seed.py` (`ENV=local` or `test`).
- `docker-compose.yml` — local Postgres 17 for dev/tests.
- `app/db.py` — lazy read-only `ConnectionPool`.
- `app/main.py` — `GET /health/db` using `DATABASE_URL_READONLY`.
- `.github/workflows/ci.yml` — Postgres 17 service container, schema/roles/seed, read-only proof.
- `db/flags.sql` — idempotent `is_aggregate`/Arab League/GCC/MENA updates; sources in `curation/flag_sources.csv`.
- `db/views.sql` — generated wide `v_country_year` with 30 indicator columns; manifest in `curation/v_country_year_indicators.csv`.
- `scripts/build_views.py` — generates `db/views.sql` from the manifest and validates 30 rows/unique columns/codes.
- `scripts/apply_sql.py` — applies a SQL file with the admin URL.
- `scripts/run_with_env.py` — loads `.env` without printing values, then runs a command.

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
python scripts/load_seed.py
```

For Supabase, use the admin pooler/direct URL in `DATABASE_URL_ADMIN`. For the app, use the read-only pooler URL in `DATABASE_URL_READONLY`.

## Read-only proof

CI runs `tests/test_readonly.py` against a Postgres 17 service container. It checks:

- `SELECT 1`, `SELECT count(*) FROM countries`, `SELECT count(*) FROM observations`.
- `SHOW statement_timeout` is `5s` (or `00:00:05`).
- `INSERT`, `UPDATE`, `DELETE`, `CREATE TABLE`, and `DROP TABLE` are rejected with `InsufficientPrivilege`.

The same test can be run against Supabase locally/manual by setting:

```powershell
$env:DATABASE_URL_ADMIN = "postgresql://postgres.<PROJECT_REF>:***@<POOLER_HOST>:5432/postgres?sslmode=require"
$env:DATABASE_URL_READONLY = "postgresql://agent_readonly.<PROJECT_REF>:***@<POOLER_HOST>:5432/postgres?sslmode=require"
.\.venv311\Scripts\python.exe -m pytest -m supabase -v
```

For Supabase, Nader must create the `agent_readonly` role in the SQL editor or with `psql`, grant `SELECT` on the schema/tables, and set the read-only connection string in `.env`. CI never touches Supabase; Supabase tests are local/manual only.

## PR #6: flags, wide view, and follow-ups

- `countries` has 265 rows: **48 aggregates**, **22 Arab League members**, **6 GCC members**, **23 MENA economies**. The mapping rules and source URLs/access dates are in `curation/flag_sources.csv`.
- `v_country_year` has **30 indicator columns** plus `country_iso3`, `country_name`, and `year` (33 columns) and **17,490 rows** (265 countries × 66 years). The exact list is `curation/v_country_year_indicators.csv`; `scripts/build_views.py` generates `db/views.sql`.
- Use filtered lookups (`WHERE country_iso3 = ... AND year = ...`) with the view. A full `count(*)` over the wide view can exceed the read-only 5s statement timeout; the view is optimized for filtered reads.
- `dataset_metadata.script_version` is `wdi-load-1+flags-view-1`; the row count remains 2,133,780.
- The new Supabase tests cover future table/view grants, the wide view, flags/aggregates, role flags, statement-timeout cancellation, `auth`/`vault` denial, `pg_read_file`/`COPY TO PROGRAM` denial, and the `SET statement_timeout = 0` override. Current live marker: **8 passed**; full suite: **22 passed**; CI non-Supabase: **14 passed**.
- The PR #5 follow-ups are closed: seed path/ENV guard, default privileges, live `pytest -m supabase -v`, redacted docs, Python 3.11 venv + `pip check`, ADR 0004, secrets/`.env.example`/loader, and boundary tests.
- Python 3.11.15 venv (`.venv311`); `pip check` reports `No broken requirements found.`

## PR #9: sparse 1990+ data shape (current)

- `observations` is sparse: **969,272** non-NULL rows, **0 NULLs**, **1990–2025**, **0 pre-1990**. The old full-grid plan (2,133,780) is not loaded.
- `coverage`: **29,743** rows; `year_spine`: **36** years (1990–2025).
- `country_aliases`: **456**; `countries.short_name`: **265**; flags: MENA **23**, Arab League **22**, GCC **6**.
- `v_country_year` is a materialized view: 30 indicator columns + `country_iso3`/`country_name`/`year` (33 columns), **9,540 rows**, 265 countries. Refresh after data changes.
- Indexes: `observations_pkey` + `observations_indicator_year_inc_idx (indicator_code, year) INCLUDE (country_iso3, value)`. The old single-column indexes were dropped. Measured top-5: 1,894.2 ms → 885.9 ms; `EGY/2020`: 0.662 ms → 0.285 ms.
- Reload: drop old indexes, `TRUNCATE` outside a transaction, load, reload aliases, apply coverage/views, `ANALYZE`, post-check. `pg_dump` is unavailable here; the raw zip + manifest sha256 is the rebuild path. Plan: `docs/supabase-reload-plan.md`.
- ADR: `docs/adr/0006-data-shape.md`; it supersedes ADR 0002 decisions 3, 7, and 9.
- Tests: local non-Supabase **42 passed, 11 deselected**; live Supabase **11 passed, 42 deselected** on 2026-12-17.
- Reload size: **122 MB** DB + **240 MB** WAL (~**362 MB** total), under the 500 MB limit. WAL is high enough to monitor.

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
- Applied `db/schema.sql`, `db/roles.sql`, then `scripts/load_seed.py` with `ENV=local` → `COMMIT`, `CREATE ROLE`, seed `5/3/30/1`.
- Read-only proof:
  - `SELECT 1` → `1`
  - `SELECT count(*) FROM countries` → `5`
  - `SELECT count(*) FROM observations` → `30`
  - `SHOW statement_timeout` → `5s`
  - `INSERT` / `UPDATE` / `DELETE` → `permission denied for table countries`
  - `CREATE TABLE` → `permission denied for schema public`
  - `DROP TABLE` → `must be owner of table countries`
- Current local suite: `pytest -q -m "not supabase"` → `14 passed`; full `pytest -q` → `22 passed`.
- App with local read-only DB:
  - `GET /health` → `200 {"status":"ok"}`
  - `GET /health/db` → `200 {"status":"ok","database":"ok"}`

## Live Supabase proof (2026-12-14, Session pooler)

- Direct host `db.<PROJECT_REF>.supabase.co` did not resolve from this machine (`getaddrinfo failed`), so the proof used the Session pooler: `<POOLER_HOST>:5432`.
- Admin user: `postgres.<PROJECT_REF>`; read-only user through the pooler: `agent_readonly.<PROJECT_REF>` (the pooler needs the project-ref suffix).
- Schema/seed applied; role/grants applied.
- SELECT proof: `SELECT 1` → `1`, countries → `5`, observations → `30`, `statement_timeout` → `5s`.
- Denied writes/DDL: `INSERT`, `UPDATE`, `DELETE`, `CREATE TABLE`, `DROP TABLE` → SQLSTATE `42501`.
- Live Supabase check: `pytest -m supabase -v` → `8 passed`; full `pytest -q` → `22 passed`; CI non-Supabase `pytest -q -m "not supabase"` → `14 passed`.
- App with `DATABASE_URL_READONLY` on the pooler: `GET /health` → `200`, `GET /health/db` → `200 {"status":"ok","database":"ok"}`.

## PR #5 checklist

- [x] Core schema: `countries`, `indicators`, `observations`, `dataset_metadata` + comments.
- [x] `db/roles.sql`: `agent_readonly` SELECT-only, no DDL/DML, `statement_timeout` 5s.
- [x] `db/fixtures/ci_seed.sql` + `scripts/load_seed.py`: tiny synthetic fixture, idempotent, refused outside `ENV=local/test`.
- [x] `app/db.py` + `GET /health/db` using `DATABASE_URL_READONLY`, no connection strings in responses.
- [x] Read-only proof: SELECT works; INSERT/UPDATE/DELETE/DROP/CREATE rejected (CI run `49236567050`).
- [x] `docker-compose.yml` local Postgres 17.
- [x] CI Postgres service container; read-only proof runs in CI; live-only boundary/privilege tests are skipped in CI.
- [x] Local proof: Docker Postgres 17, read-only denied writes/DDL, 14 non-supabase tests passed, `/health/db` 200.
- [x] Live Supabase manual proof: Session pooler `<POOLER_HOST>`, `pytest -m supabase -v` 8 passed, full `pytest -q` 22 passed, `/health/db` 200.

## Live Supabase check (manual, after Nader does the dashboard)

1. Supabase Dashboard → your project → Settings → Database → Connection string. Copy the Direct connection (or Session-mode pooler URL) for the admin user.
2. Apply `db/schema.sql` and `db/roles.sql` with the admin URL and `ON_ERROR_STOP=1`, then run `python scripts/load_seed.py` with `ENV=test`.
3. Create/update `agent_readonly` with `db/roles.sql` and a strong password; store it in `.env`.
4. Set `DATABASE_URL_READONLY` to the same host/database but user `agent_readonly.<PROJECT_REF>` and that password. For the Session pooler, the project-ref suffix is required; the admin user is `postgres.<PROJECT_REF>`.
5. Run:
   ```powershell
   $env:DATABASE_URL_ADMIN = "postgresql://postgres.<PROJECT_REF>:***@<POOLER_HOST>:5432/postgres?sslmode=require"
   $env:DATABASE_URL_READONLY = "postgresql://agent_readonly.<PROJECT_REF>:***@<POOLER_HOST>:5432/postgres?sslmode=require"
   .\.venv311\Scripts\python.exe -m pytest -m supabase -v
   ```
6. Start the app with `DATABASE_URL_READONLY` pointing at the read-only URL, then:
   ```powershell
   Invoke-RestMethod http://localhost:8000/health
   Invoke-RestMethod http://localhost:8000/health/db
   ```
   Expect `200` and `{"status":"ok","database":"ok"}` for `/health/db`.
7. Report the actual outputs (redact any password). If the pooler rejects prepared statements or fails from Render, note it and test the Session-mode/Direct connection separately.