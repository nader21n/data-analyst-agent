"""Load short names and English/Arabic aliases from curation/country_aliases.csv."""

import csv
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "curation" / "country_aliases.csv"

load_dotenv(ROOT / ".env")

dsn = os.getenv("DATABASE_URL_ADMIN")
if not dsn:
    raise SystemExit("DATABASE_URL_ADMIN is not set. Do not paste it into chat.")

with CSV_PATH.open(newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

if not rows:
    raise SystemExit("country_aliases.csv is empty")

with psycopg.connect(dsn) as conn:
    with conn.cursor() as cur:
        for r in rows:
            iso3 = (r.get("iso3") or "").strip()
            short_name = (r.get("short_name") or "").strip()
            if iso3 and short_name:
                cur.execute(
                    """
                    UPDATE public.countries
                    SET short_name = %s
                    WHERE iso3 = %s
                    """,
                    (short_name, iso3),
                )

        for r in rows:
            iso3 = (r.get("iso3") or "").strip()
            long_name = (r.get("name") or "").strip()
            short_name = (r.get("short_name") or "").strip()
            arabic = (r.get("arabic_alias") or "").strip()
            if not iso3:
                continue
            aliases = []
            if long_name:
                aliases.append((long_name, "en", False))
            if short_name:
                aliases.append((short_name, "en", True))
            if arabic:
                aliases.append((arabic, "ar", True))
            for alias, language, preferred in aliases:
                cur.execute(
                    """
                    INSERT INTO public.country_aliases
                      (alias, iso3, language, is_preferred)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (alias, language) DO UPDATE SET
                      iso3 = EXCLUDED.iso3,
                      is_preferred = EXCLUDED.is_preferred
                    """,
                    (alias, iso3, language, preferred),
                )

        cur.execute("SELECT count(*) FROM public.country_aliases")
        row = cur.fetchone()
        print("country_aliases_rows:", row[0] if row else 0)
        cur.execute("SELECT count(*) FROM public.countries WHERE short_name IS NOT NULL")
        row = cur.fetchone()
        print("countries_with_short_name:", row[0] if row else 0)
    conn.commit()

print(f"wrote/updated aliases from {CSV_PATH.relative_to(ROOT)}")
