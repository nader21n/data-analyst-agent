import os

import psycopg
import pytest

pytestmark = pytest.mark.supabase

ADMIN_URL = os.getenv("DATABASE_URL_ADMIN") or ""
READONLY_URL = os.getenv("DATABASE_URL_READONLY") or ""

if not ADMIN_URL or not READONLY_URL:
    pytest.skip("DATABASE_URL_ADMIN/READONLY not set", allow_module_level=True)


def _fetch(url: str, sql: str):
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchone()


def test_sparse_counts_and_nulls():
    row = _fetch(
        ADMIN_URL,
        """
        SELECT count(*),
               count(*) FILTER (WHERE value IS NULL),
               min(year),
               max(year),
               count(*) FILTER (WHERE year < 1990)
        FROM observations
        """,
    )
    assert row == (969272, 0, 1990, 2025, 0)


def test_coverage_names_and_flags():
    row = _fetch(
        ADMIN_URL,
        """
        SELECT (SELECT count(*) FROM coverage),
               (SELECT count(*) FROM country_aliases),
               (SELECT count(*) FROM countries WHERE short_name IS NOT NULL),
               (SELECT count(*) FROM countries WHERE is_mena),
               (SELECT count(*) FROM countries WHERE is_arab_league),
               (SELECT count(*) FROM countries WHERE is_gcc)
        """,
    )
    assert row == (29743, 456, 265, 23, 22, 6)


def test_matview():
    row = _fetch(
        ADMIN_URL,
        """
        SELECT count(*),
               (SELECT count(*) FROM pg_attribute
                                  WHERE attrelid = 'public.v_country_year'::regclass
                                    AND attnum > 0
                                    AND NOT attisdropped)
        FROM v_country_year
        """,
    )
    assert row == (9540, 33)
