# ADR 0004: Database access model

Status: Accepted
Date: 2026-12-15

## Context

The app needs a read-only connection for `/health/db` and future reads. The
Supabase project has Supabase Auth roles and the Data API, but the app does not
use either. The previous access model was not written down, so a future schema
change could accidentally grant or remove the wrong privileges.

## Dashboard facts checked (2026-12-15)

- Security Advisor: 0 errors, 0 warnings, 0 info.
- Data API: enabled.
  - Exposed schemas: `public`, `extensions`.
  - Tables exposed: 0 of 4 (no public tables exposed through the Data API).
  - Exposed functions: none.
  - Auto-expose new tables: off.
- Row Level Security: no change needed for the current app access path.
- The app connects directly through the Supabase Session pooler as
  `agent_readonly`; it does not use the Data API or the `anon`/`authenticated`
  roles for `/health/db`.
- Verified 2026-12-17: the deployed app on Render connected through the Supabase
  Session pooler as `agent_readonly`, and `/health/db` returned 200. This closes
  the earlier "pooler from Render" UNVERIFIED item.

## Decision

1. The app keeps using `DATABASE_URL_READONLY` against the Session pooler as
   `agent_readonly`. `DATABASE_URL_ADMIN` stays local for migrations and CI.
2. No RLS policy change is made now. The read-only role has explicit
   `SELECT` grants and the database roles are the access boundary for this app.
3. Future tables/views must inherit read access. `db/roles.sql` and the
   read-only privilege test set `ALTER DEFAULT PRIVILEGES ... GRANT SELECT ON
   TABLES TO agent_readonly`; the test creates a new table and view and checks
   `agent_readonly` can SELECT both, while `anon`/`authenticated` have no
   table privileges.
4. If RLS is proposed later, start with default-deny policies and add only the
   policy the app needs. Re-run `/health/db` and the read-only tests after the
   change.
5. If the Data API is disabled, no app change is needed for `/health/db`; the
   app never depended on it. If a future feature needs the Data API, re-check
   the Security Advisor and the exposed-schema count first.

## Consequences

- Schema changes need the default-privileges check; a new table is not
  automatically readable by `agent_readonly` unless the default privileges or
  an explicit grant is in place.
- The read-only connection can still override its own `statement_timeout` with
  `SET statement_timeout = 0`; that is why the Phase 3 SQL guard must reject
  non-SELECT statements, not rely only on the database role.
- The `agent_readonly` role has a connection limit of 20. The app pool is
  `min_size=0`, `max_size=5`; the limit leaves headroom for admin/migrations.
- Security Advisor is clean now, but it should be re-checked after schema or
  Data API changes.