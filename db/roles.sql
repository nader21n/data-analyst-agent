-- db/roles.sql
-- Apply with the admin URL and a password passed as a psql variable:
--   psql "$DATABASE_URL_ADMIN" \
--     -v readonly_password="$READONLY_DB_PASSWORD" \
--     -v ON_ERROR_STOP=1 \
--     -f db/roles.sql
--
-- Do not commit the password. The app connection string goes in .env.

SELECT format(
    'CREATE ROLE agent_readonly LOGIN PASSWORD %L',
    :'readonly_password'
)
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_readonly')
\gexec

SELECT format(
    'ALTER ROLE agent_readonly LOGIN PASSWORD %L',
    :'readonly_password'
)
WHERE EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_readonly')
\gexec

REVOKE ALL ON SCHEMA public FROM agent_readonly;
GRANT USAGE ON SCHEMA public TO agent_readonly;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO agent_readonly;

ALTER ROLE agent_readonly SET statement_timeout = '5s';
ALTER ROLE agent_readonly SET lock_timeout = '2s';

REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM agent_readonly;
REVOKE CREATE, ALTER, DROP ON SCHEMA public FROM agent_readonly;
