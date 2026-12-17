import csv
import json
import os
from datetime import date
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv()
DSN = os.getenv("DATABASE_URL_ADMIN")
if not DSN:
    raise SystemExit("DATABASE_URL_ADMIN is not set. Put it in .env; do not paste it here.")

SELECTED = "curation/wdi_scored.csv"
SERIES = "data/processed/wdi_raw/WDISeries.csv"
COUNTRIES = "data/processed/wdi_raw/WDICountry.csv"
LONG = "data/processed/wdi_observations_long.csv"
MANIFEST = Path("data/raw/manifest.json")
if not MANIFEST.exists():
    raise SystemExit("manifest not found: data/raw/manifest.json")
manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
release_date = date.fromisoformat(manifest["wdi_release_date"])
source_url = manifest["url"]
sha256 = manifest["sha256"]

with open(SERIES, newline="", encoding="utf-8-sig") as f:
    series = {(r.get("Series Code") or "").strip(): r for r in csv.DictReader(f)}

with open(SELECTED, newline="", encoding="utf-8-sig") as f:
    selected = [r for r in csv.DictReader(f) if (r.get("include") or "").strip().lower() == "yes"]

with open(COUNTRIES, newline="", encoding="utf-8-sig") as f:
    country_rows = list(csv.DictReader(f))

with psycopg.connect(DSN) as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.observations')")
        if cur.fetchone()[0] is None:
            raise SystemExit("schema not applied: run db/schema.sql first with the admin URL")

        cur.execute("BEGIN")
        cur.execute("SET statement_timeout = 0")
        cur.execute("SET lock_timeout = 0")
        cur.execute("TRUNCATE observations, indicators, countries RESTART IDENTITY CASCADE")

        for r in country_rows:
            code = (r.get("Country Code") or "").strip()
            if not code:
                continue
            notes = (r.get("Special Notes") or "").lower()
            is_aggregate = "aggregate" in notes
            cur.execute(
                """
                INSERT INTO countries
                                  (iso3, name, short_name, region, income_group, lending_category,
                                   is_aggregate, is_arab_league, is_gcc, is_mena)
                                VALUES (%s,%s,%s,%s,%s,%s,%s,false,false,false)
                                ON CONFLICT (iso3) DO UPDATE SET
                                  name=EXCLUDED.name,
                                  short_name=EXCLUDED.short_name,
                                  region=EXCLUDED.region,
                                  income_group=EXCLUDED.income_group,
                                  lending_category=EXCLUDED.lending_category,
                                  is_aggregate=EXCLUDED.is_aggregate
                                """,
                (
                    code,
                    r.get("Long Name") or r.get("Short Name"),
                    (r.get("Short Name") or r.get("Long Name") or "").strip(),
                    r.get("Region") or None,
                    r.get("Income Group") or None,
                    r.get("Lending category") or None,
                    is_aggregate,
                ),
            )

        for r in selected:
            code = (r.get("code") or "").strip()
            s = series.get(code, {})
            definition = "\n".join(
                x for x in [s.get("Short definition"), s.get("Long definition")] if x
            )
            cur.execute(
                """
                INSERT INTO indicators
                  (code, name, theme, unit, definition, source_organization, license_note)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (code) DO UPDATE SET
                  name=EXCLUDED.name,
                  theme=EXCLUDED.theme,
                  unit=EXCLUDED.unit,
                  definition=EXCLUDED.definition,
                  source_organization=EXCLUDED.source_organization,
                  license_note=EXCLUDED.license_note
                """,
                (
                    code,
                    r.get("name"),
                    r.get("theme"),
                    r.get("unit"),
                    definition,
                    s.get("Source"),
                    r.get("license_type"),
                ),
            )

        with cur.copy(
            "COPY observations (country_iso3, indicator_code, year, value) "
            "FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')"
        ) as copy:
            with open(LONG, newline="", encoding="utf-8-sig") as lf:
                for line in lf:
                    copy.write(line)

        cur.execute("SELECT count(*) FROM observations")
        row_count = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM observations WHERE value IS NULL")
        null_count = cur.fetchone()[0]

        cur.execute(
            """
    INSERT INTO dataset_metadata
      (id, wdi_release_date, build_date, row_count, source_url, script_version, notes)
    VALUES (1, %s, CURRENT_DATE, %s, %s, %s, %s)
    ON CONFLICT (id) DO UPDATE SET
      wdi_release_date=EXCLUDED.wdi_release_date,
      build_date=EXCLUDED.build_date,
      row_count=EXCLUDED.row_count,
      source_url=EXCLUDED.source_url,
      script_version=EXCLUDED.script_version,
      notes=EXCLUDED.notes
    """,
            (
                release_date,
                row_count,
                source_url,
                "wdi-load-2",
                f"sparse 1990+; countries={len(country_rows)}; indicators={len(selected)}; NULLs={null_count}; sha256={sha256}",
            ),
        )

        cur.execute("ANALYZE observations")
        cur.execute("COMMIT")

    with conn.cursor() as cur:
        cur.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
        print("database_size:", cur.fetchone()[0])
        cur.execute("SELECT pg_size_pretty(pg_total_relation_size('observations'))")
        print("observations_total:", cur.fetchone()[0])
        cur.execute("SELECT pg_size_pretty(pg_indexes_size('observations'))")
        print("observations_indexes:", cur.fetchone()[0])
        cur.execute("SELECT count(*) FROM observations WHERE value IS NULL")
        print("null_values:", cur.fetchone()[0])
