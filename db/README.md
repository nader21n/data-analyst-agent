markdown

PR #5: database workflow
Scope: core schema + agent_readonly role + idempotent seed + /health/db.
The full v_country_year view belongs to PR #6 with the curation manifest.

Files
db/schema.sql - core WDI tables and comments.
db/roles.sql - agent_readonly role: SELECT only, no DDL/DML, statement_timeout.
db/seed.sql - tiny synthetic fixture, idempotent.
docker-compose.yml - local Postgres 17 for dev/tests.
Local Postgres
Start Docker Desktop, then:

docker compose up -d
docker compose ps

Wait for `healthy` on the `postgres` service.

## Apply the database contract

Use the admin URL from `.env` (never commit it):

```powershell
$env:DATABASE_URL_ADMIN = "postgresql://postgres:***@localhost:5432/data_analyst_agent"
psql $env:DATABASE_URL_ADMIN -v ON_ERROR_STOP=1 -f db/schema.sql
psql $env:DATABASE_URL_ADMIN -v readonly_password="$env:READONLY_DB_PASSWORD" -f db/roles.sql
psql $env:DATABASE_URL_ADMIN -v ON_ERROR_STOP=1 -f db/seed.sql
For Supabase, use the admin pooler URL in DATABASE_URL_ADMIN.
For the app, use the read-only pooler URL in DATABASE_URL_READONLY.

Security
.env is ignored; .env.example is the only env file tracked.
API_KEYS and DB passwords are never committed.
API_KEYS in CI is a harmless dummy "***", not a real key.
PR #5 checklist
 Core schema: countries, indicators, observations, dataset_metadata + comments.
 db/roles.sql: agent_readonly SELECT-only, no DDL/DML, statement_timeout ~5s.
 db/seed.sql: tiny synthetic fixture, idempotent.
 app/db.py + GET /health/db using DATABASE_URL_READONLY, no connection strings in responses.
 Read-only proof: SELECT works; INSERT/UPDATE/DELETE/DROP/CREATE rejected.
 docker-compose.yml local Postgres 17.
 CI Postgres service container; Supabase tests local/manual, skipped in CI.
 Supabase dashboard steps done by Nader; proof output shown.