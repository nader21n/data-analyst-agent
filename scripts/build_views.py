"""Generate db/views.sql from curation/v_country_year_indicators.csv."""

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "curation" / "v_country_year_indicators.csv"
OUTPUT = ROOT / "db" / "views.sql"

with MANIFEST.open(newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

if len(rows) != 30:
    raise SystemExit(f"Expected 30 indicators, found {len(rows)}")

seen_columns = set()
seen_codes = set()
selections = []
for row in rows:
    column = row["column"]
    code = row["code"]
    if not re.fullmatch(r"[a-z][a-z0-9_]*", column):
        raise SystemExit(f"Invalid column name: {column!r}")
    if column in seen_columns:
        raise SystemExit(f"Duplicate column: {column}")
    if code in seen_codes:
        raise SystemExit(f"Duplicate code: {code}")
    seen_columns.add(column)
    seen_codes.add(code)
    selections.append(f"MAX(o.value) FILTER (WHERE o.indicator_code = '{code}') AS {column}")

sql = """BEGIN;
DROP MATERIALIZED VIEW IF EXISTS public.v_country_year;

CREATE MATERIALIZED VIEW public.v_country_year AS
SELECT
    c.iso3 AS country_iso3,
    c.name AS country_name,
    o.year,
    {columns}
FROM public.countries c
JOIN public.observations o ON o.country_iso3 = c.iso3
GROUP BY c.iso3, c.name, o.year;

CREATE UNIQUE INDEX v_country_year_country_year_idx
    ON public.v_country_year (country_iso3, year);
CREATE INDEX v_country_year_year_idx
    ON public.v_country_year (year);

COMMIT;

COMMENT ON MATERIALIZED VIEW public.v_country_year IS
    'Wide country-year materialized view with 30 selected WDI indicators; NULL means missing, never imputed.';
GRANT SELECT ON public.v_country_year TO agent_readonly;

REFRESH MATERIALIZED VIEW CONCURRENTLY public.v_country_year;
""".format(columns=",\n    ".join(selections))

OUTPUT.write_text(sql, encoding="utf-8")
print(f"wrote {OUTPUT.relative_to(ROOT)} with {len(rows)} indicator columns")
