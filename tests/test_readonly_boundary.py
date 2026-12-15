import os

import psycopg
import pytest

ADMIN_URL = os.getenv("DATABASE_URL_ADMIN") or ""
READONLY_URL = os.getenv("DATABASE_URL_READONLY") or ""

pytestmark = pytest.mark.supabase

if not ADMIN_URL or not READONLY_URL:
    pytest.skip("DATABASE_URL_ADMIN/READONLY not set", allow_module_level=True)


def _readonly_conn():
    return psycopg.connect(READONLY_URL)


def _expect_denied(sql: str) -> None:
    with _readonly_conn() as conn:
        with conn.cursor() as cur:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute(sql)


def _expect_schema_denied(sql: str) -> None:
    try:
        _expect_denied(sql)
    except psycopg.errors.UndefinedTable:
        pytest.skip("schema is not present in this Supabase project")


def test_agent_readonly_role_flags_and_connection_limit():
    with _readonly_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT rolsuper, rolcreaterole, rolcreatedb, rolbypassrls,
                       rolreplication, rolconnlimit
                FROM pg_roles
                WHERE rolname = 'agent_readonly'
                """
            )
            row = cur.fetchone()
    assert row is not None
    rolsuper, rolcreaterole, rolcreatedb, rolbypassrls, rolreplication, connlimit = row
    assert rolsuper is False
    assert rolcreaterole is False
    assert rolcreatedb is False
    assert rolbypassrls is False
    assert rolreplication is False
    assert connlimit == 20


def test_statement_timeout_cancels_pg_sleep():
    with _readonly_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SHOW statement_timeout")
            assert cur.fetchone()[0] in ("5s", "00:00:05")
            with pytest.raises(psycopg.errors.QueryCanceled) as exc:
                cur.execute("SELECT pg_sleep(10)")
            assert exc.value.sqlstate == "57014"


def test_internal_schemas_are_not_readable():
    _expect_schema_denied("SELECT count(*) FROM auth.users")
    _expect_schema_denied("SELECT count(*) FROM vault.decrypted_secrets")


def test_pg_read_file_and_copy_to_program_are_denied():
    with _readonly_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regprocedure('pg_read_file(text)')")
            row = cur.fetchone()
            assert row is not None
            if row[0] is None:
                pytest.skip("pg_read_file is not available")
    _expect_denied("SELECT pg_read_file('/etc/passwd')")
    _expect_denied("COPY (SELECT 1) TO PROGRAM 'echo pwned'")


def test_statement_timeout_can_be_overridden_by_session():
    with _readonly_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = 0")
            cur.execute("SHOW statement_timeout")
            row = cur.fetchone()
            assert row is not None
            assert row[0] == "0"
            cur.execute("SELECT pg_sleep(1)")
            cur.execute("SELECT 1")
            assert cur.fetchone()[0] == 1
