import os

import psycopg
import pytest

ADMIN_URL = os.getenv("DATABASE_URL_ADMIN") or ""
READONLY_URL = os.getenv("DATABASE_URL_READONLY") or ""

pytestmark = pytest.mark.supabase

if not ADMIN_URL or not READONLY_URL:
    pytest.skip("DATABASE_URL_ADMIN/READONLY not set", allow_module_level=True)


def test_v_country_year_is_readable_by_agent_readonly():
    with psycopg.connect(READONLY_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT country_iso3, country_name, year, ag_srf_totl_k2
                FROM public.v_country_year
                WHERE country_iso3 = 'EGY' AND year = 2020
                LIMIT 1
                """
            )
            row = cur.fetchone()
            assert row is not None

            cur.execute(
                """
                            SELECT count(*)
                            FROM pg_attribute
                            WHERE attrelid = 'public.v_country_year'::regclass
                              AND attnum > 0
                              AND NOT attisdropped
                            """
            )
            row = cur.fetchone()
            assert row is not None
            assert row[0] == 33


def test_country_flags_and_aggregates_are_set():
    with psycopg.connect(READONLY_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    count(*) FILTER (WHERE is_aggregate) AS aggregates,
                    count(*) FILTER (WHERE is_arab_league) AS arab,
                    count(*) FILTER (WHERE is_gcc) AS gcc,
                    count(*) FILTER (WHERE is_mena) AS mena,
                    count(*) AS total
                FROM countries
                """
            )
            row = cur.fetchone()
            assert row is not None
            aggregates, arab, gcc, mena, total = row
            assert (aggregates, arab, gcc, mena, total) == (48, 23, 6, 25, 268)
