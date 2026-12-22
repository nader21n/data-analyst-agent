import os
import pathlib

import psycopg
import pytest

from db_env import validate_test_admin_url

ADMIN_URL = os.getenv("TEST_DATABASE_URL_ADMIN") or ""
READONLY_URL = os.getenv("DATABASE_URL_READONLY") or ""
pytestmark = [
    pytest.mark.supabase,
    pytest.mark.skipif(
        not ADMIN_URL or not READONLY_URL,
        reason="TEST_DATABASE_URL_ADMIN/DATABASE_URL_READONLY not set",
    ),
]
if ADMIN_URL:
    validate_test_admin_url(ADMIN_URL)
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _execute(url: str, sql: str) -> None:
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


def _insert_fixture() -> None:
    with psycopg.connect(ADMIN_URL) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO countries (iso3, name, short_name, region, income_group, lending_category,
                                       is_aggregate, is_arab_league, is_gcc, is_mena)
                VALUES
                    ('TS1', 'Test State', 'Test', 'MENA', 'Low income', 'IDA', false, true, false, true),
                    ('TS2', 'Test State 2', 'Test 2', 'MENA', 'Low income', 'IDA', false, false, false, true),
                    ('TS3', 'Test State 3', 'Test 3', 'Europe', 'High income', 'IBRD', false, false, false, false)
                ON CONFLICT (iso3) DO NOTHING
                """
            )
            cur.execute(
                """
                INSERT INTO indicators (code, name, theme, unit, definition, source_organization, license_note)
                VALUES
                    ('TST.IDX', 'Test index', 'Test', 'index', 'Synthetic test value.', 'Synthetic', 'Synthetic test fixture.'),
                    ('TST.GDP', 'Test GDP', 'Test', 'currency', 'Synthetic test value.', 'Synthetic', 'Synthetic test fixture.'),
                    ('TST.POP', 'Test population', 'Test', 'persons', 'Synthetic test value.', 'Synthetic', 'Synthetic test fixture.')
                ON CONFLICT (code) DO NOTHING
                """
            )
            cur.execute(
                """
                INSERT INTO observations (country_iso3, indicator_code, year, value)
                VALUES
                    ('TS1', 'TST.IDX', 2020, 1), ('TS1', 'TST.IDX', 2021, 2),
                    ('TS1', 'TST.GDP', 2020, 100), ('TS1', 'TST.GDP', 2021, 200),
                    ('TS2', 'TST.IDX', 2020, 3), ('TS2', 'TST.IDX', 2021, 4),
                    ('TS2', 'TST.GDP', 2020, 300), ('TS2', 'TST.GDP', 2021, 400),
                    ('TS3', 'TST.POP', 2020, 500), ('TS3', 'TST.POP', 2021, 600)
                ON CONFLICT (country_iso3, indicator_code, year) DO NOTHING
                """
            )
            cur.execute(
                """
                INSERT INTO country_aliases (alias, iso3, language, is_preferred)
                VALUES
                    ('Test', 'TS1', 'en', true),
                    ('مصر', 'TS1', 'ar', true),
                    ('Test 2', 'TS2', 'en', true),
                    ('Test 3', 'TS3', 'en', true)
                ON CONFLICT (alias, language) DO UPDATE
                SET iso3 = EXCLUDED.iso3, is_preferred = EXCLUDED.is_preferred
                """
            )
            cur.execute((ROOT / "db" / "coverage.sql").read_text(encoding="utf-8"))
    with psycopg.connect(ADMIN_URL) as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("REFRESH MATERIALIZED VIEW public.v_country_year")


@pytest.fixture(autouse=True)
def fixture_data():
    _insert_fixture()
    yield


def test_coverage_counts_and_years():
    with psycopg.connect(ADMIN_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*), min(first_year), max(last_year), sum(n_years)
                FROM coverage
                WHERE country_iso3 IN ('TS1', 'TS2', 'TS3')
                """
            )
            rows, first, last, total_years = cur.fetchone()
            assert rows == 5
            assert first == 2020
            assert last == 2021
            assert total_years == 10


def test_year_spine_and_matview():
    with psycopg.connect(ADMIN_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM year_spine")
            assert cur.fetchone()[0] == 36

            cur.execute(
                "SELECT count(*) FROM v_country_year WHERE country_iso3 IN ('TS1', 'TS2', 'TS3')"
            )
            assert cur.fetchone()[0] == 6

            cur.execute(
                """
                SELECT count(*)
                FROM pg_attribute
                WHERE attrelid = 'public.v_country_year'::regclass
                  AND attnum > 0
                  AND NOT attisdropped
                """
            )
            assert cur.fetchone()[0] == 33


def test_short_name_and_aliases():
    with psycopg.connect(ADMIN_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT short_name FROM countries WHERE iso3 = 'TS1'")
            assert cur.fetchone()[0] == "Test"

            cur.execute(
                """
                SELECT a.alias, a.language, a.iso3
                FROM country_aliases a
                WHERE a.alias IN ('Test', 'مصر') AND a.iso3 = 'TS1'
                ORDER BY a.language
                """
            )
            assert cur.fetchall() == [("مصر", "ar", "TS1"), ("Test", "en", "TS1")]


def test_flags_and_roles():
    with psycopg.connect(ADMIN_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT is_mena, is_arab_league FROM countries WHERE iso3 = 'TS1'")
            assert cur.fetchone() == (True, True)

            cur.execute("SELECT count(*) FROM countries WHERE iso3 = 'TS3'")
            assert cur.fetchone()[0] == 1

    with psycopg.connect(READONLY_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM country_aliases")
            assert cur.fetchone()[0] >= 4

    with psycopg.connect(ADMIN_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF; END $$"
            )
            cur.execute(
                "DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF; END $$"
            )

    for role in ("anon", "authenticated"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            _execute(ADMIN_URL, f"SET ROLE {role}; SELECT count(*) FROM country_aliases;")
