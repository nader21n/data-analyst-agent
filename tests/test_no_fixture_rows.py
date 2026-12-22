import os

import psycopg
import pytest

pytestmark = pytest.mark.supabase

READONLY_URL = os.getenv("DATABASE_URL_READONLY") or ""
pytestmark = pytest.mark.skipif(not READONLY_URL, reason="DATABASE_URL_READONLY not set")


def test_no_fixture_rows_in_real_database():
    with psycopg.connect(READONLY_URL) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                  (SELECT count(*) FROM public.countries WHERE iso3 IN ('TS1','TS2','TS3')),
                  (SELECT count(*) FROM public.indicators WHERE code IN ('TST.GDP','TST.IDX','TST.POP')),
                  (SELECT count(*) FROM public.observations
                    WHERE country_iso3 IN ('TS1','TS2','TS3')
                       OR indicator_code IN ('TST.GDP','TST.IDX','TST.POP')),
                  (SELECT count(*) FROM public.coverage
                    WHERE country_iso3 IN ('TS1','TS2','TS3')
                       OR indicator_code IN ('TST.GDP','TST.IDX','TST.POP')),
                  (SELECT count(*) FROM public.country_aliases
                    WHERE iso3 IN ('TS1','TS2','TS3'))
                """
            )
            assert cur.fetchone() == (0, 0, 0, 0, 0)
