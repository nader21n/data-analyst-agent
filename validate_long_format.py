import csv
from collections import Counter

LONG = "data/processed/wdi_observations_long.csv"
SELECTED = "curation/wdi_selected.csv"
COUNTRIES = "data/processed/wdi_raw/WDICountry.csv"
with open(COUNTRIES, newline="", encoding="utf-8-sig") as f:
    country_rows = list(csv.DictReader(f))
country_codes = {
    (r.get("Country Code") or "").strip()
    for r in country_rows
    if (r.get("Country Code") or "").strip()
}
with open(SELECTED, newline="", encoding="utf-8-sig") as f:
    selected_codes = {
        (r.get("code") or "").strip() for r in csv.DictReader(f) if (r.get("code") or "").strip()
    }
rows = 0
non_empty = 0
empty = 0
value_errors = 0
year_errors = 0
pairs = set()
duplicate_pk = 0
indicators = set()
countries = set()
years = set()
per_indicator = Counter()
per_country = Counter()
per_year = Counter()
min_year = None
max_year = None
with open(LONG, newline="", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    if reader.fieldnames != ["country_iso3", "indicator_code", "year", "value"]:
        print("HEADER_MISMATCH", reader.fieldnames)
        raise SystemExit(1)
    for row in reader:
        rows += 1
        country = (row["country_iso3"] or "").strip()
        code = (row["indicator_code"] or "").strip()
        year_raw = (row["year"] or "").strip()
        value = (row["value"] or "").strip()
        if (country, code, year_raw) in pairs:
            duplicate_pk += 1
        pairs.add((country, code, year_raw))
        indicators.add(code)
        countries.add(country)
        try:
            year = int(year_raw)
        except ValueError:
            year_errors += 1
            continue
        years.add(year)
        min_year = year if min_year is None else min(min_year, year)
        max_year = year if max_year is None else max(max_year, year)
        per_indicator[code] += 1
        per_country[country] += 1
        per_year[year] += 1
        if value == "":
            empty += 1
        else:
            non_empty += 1
            try:
                float(value)
            except ValueError:
                value_errors += 1
expected_per_indicator = len(country_codes) * len(years) if years else 0
expected_per_country = len(selected_codes) * len(years) if years else 0
expected_per_year = len(selected_codes) * len(country_codes)
print("rows:", rows)
print("non_empty:", non_empty)
print("empty:", empty)
print("duplicate_pk:", duplicate_pk)
print("unique_pk:", len(pairs))
print("indicators:", len(indicators))
print("countries:", len(countries))
print("years:", len(years))
print("min_year:", min_year)
print("max_year:", max_year)
print("value_errors:", value_errors)
print("year_errors:", year_errors)
print("missing selected indicators:", len(selected_codes - indicators))
print("extra indicators:", len(indicators - selected_codes))
print("countries not in WDICountry:", len(countries - country_codes))
print("expected per indicator:", expected_per_indicator)
print("expected per country:", expected_per_country)
print("expected per year:", expected_per_year)
print(
    "all indicator counts OK:",
    all(per_indicator.get(c) == expected_per_indicator for c in selected_codes),
)
print(
    "all country counts OK:", all(per_country.get(c) == expected_per_country for c in country_codes)
)
print("all year counts OK:", all(per_year.get(y) == expected_per_year for y in range(1960, 2026)))
print("value_errors/0:", value_errors == 0)
print("year_errors/0:", year_errors == 0)
print("duplicates/0:", duplicate_pk == 0)
