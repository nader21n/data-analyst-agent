import os
import uuid

import psycopg
import psycopg.sql
import pytest

from db_env import validate_test_admin_url

ADMIN_URL = os.getenv("TEST_DATABASE_URL_ADMIN") or ""
READONLY_URL = os.getenv("DATABASE_URL_READONLY") or ""

pytestmark = pytest.mark.supabase

if not ADMIN_URL or not READONLY_URL:
    pytest.skip("TEST_DATABASE_URL_ADMIN/DATABASE_URL_READONLY not set", allow_module_level=True)
if ADMIN_URL:
    validate_test_admin_url(ADMIN_URL)


def test_future_table_and_view_are_readable_by_agent_readonly():
    suffix = uuid.uuid4().hex[:8]
    table = f"zz_ro_test_{suffix}"
    view = f"zz_ro_test_v_{suffix}"

    with psycopg.connect(ADMIN_URL) as admin_conn:
        with admin_conn.cursor() as cur:
            cur.execute("SELECT current_user")
            admin_role = cur.fetchone()[0]
            cur.execute(
                psycopg.sql.SQL(
                    "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                    "GRANT SELECT ON TABLES TO agent_readonly"
                ).format(psycopg.sql.Identifier(admin_role))
            )
            cur.execute(f"CREATE TABLE public.{table} (id integer primary key, note text)")
            cur.execute(f"INSERT INTO public.{table} (id, note) VALUES (1, 'x')")
            cur.execute(f"CREATE VIEW public.{view} AS SELECT id, note FROM public.{table}")
        admin_conn.commit()

    try:
        with psycopg.connect(READONLY_URL) as readonly_conn:
            with readonly_conn.cursor() as cur:
                cur.execute(f"SELECT count(*) FROM public.{table}")
                assert cur.fetchone()[0] == 1
                cur.execute(f"SELECT count(*) FROM public.{view}")
                assert cur.fetchone()[0] == 1

                for role in ("agent_readonly", "anon", "authenticated"):
                    cur.execute(
                        "SELECT has_table_privilege(%s, %s, 'SELECT'), "
                        "has_table_privilege(%s, %s, 'SELECT')",
                        (role, table, role, view),
                    )
                    can_select_table, can_select_view = cur.fetchone()
                    if role == "agent_readonly":
                        assert can_select_table is True
                        assert can_select_view is True
                    else:
                        assert can_select_table is False
                        assert can_select_view is False

                cur.execute(
                    """
                    SELECT grantee, table_name, privilege_type
                    FROM information_schema.role_table_grants
                    WHERE table_schema = 'public'
                      AND table_name IN (%s, %s)
                    ORDER BY grantee, table_name, privilege_type
                    """,
                    (table, view),
                )
                grants = cur.fetchall()
                assert ("agent_readonly", table, "SELECT") in grants
                assert ("agent_readonly", view, "SELECT") in grants
                assert not any(grantee in {"anon", "authenticated"} for grantee, _, _ in grants)
    finally:
        with psycopg.connect(ADMIN_URL) as admin_conn:
            with admin_conn.cursor() as cur:
                cur.execute(f"DROP VIEW IF EXISTS public.{view}")
                cur.execute(f"DROP TABLE IF EXISTS public.{table}")
            admin_conn.commit()
