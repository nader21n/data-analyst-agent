import os

import psycopg
import pytest

ADMIN_URL = os.getenv("DATABASE_URL_ADMIN")
READONLY_URL = os.getenv("DATABASE_URL_READONLY")

if not ADMIN_URL or not READONLY_URL:
    pytest.skip("DATABASE_URL_ADMIN/READONLY not set", allow_module_level=True)

assert ADMIN_URL is not None
assert READONLY_URL is not None

pytestmark = pytest.mark.supabase


def _execute(url: str, sql: str) -> None:
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


def test_readonly_can_select():
    with psycopg.connect(READONLY_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            assert cur.fetchone() == (1,)

            cur.execute("SELECT count(*) FROM countries")
            assert cur.fetchone()[0] >= 5

            cur.execute("SELECT count(*) FROM observations")
            assert cur.fetchone()[0] >= 30

            cur.execute("SHOW statement_timeout")
            assert cur.fetchone()[0] in ("5s", "00:00:05")


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO countries (iso3, name) VALUES ('XXX', 'Test')",
        "UPDATE countries SET name = name WHERE iso3 = 'DZA'",
        "DELETE FROM countries WHERE iso3 = 'DZA'",
        "CREATE TABLE public.should_not_exist (id integer)",
        "DROP TABLE countries",
    ],
)
def test_readonly_denies_writes_and_ddl(sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _execute(READONLY_URL, sql)
