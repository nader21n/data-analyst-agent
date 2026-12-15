import csv

SELECTED = "curation/wdi_selected.csv"
VALUES = "data/processed/wdi_raw/WDICSV.csv"
COUNTRIES = "data/processed/wdi_raw/WDICountry.csv"
OUT = "data/processed/wdi_observations_long.csv"
with open(COUNTRIES, newline="", encoding="utf-8-sig") as f:
    country_rows = list(csv.DictReader(f))
country_codes = sorted(
    {
        (r.get("Country Code") or "").strip()
        for r in country_rows
        if (r.get("Country Code") or "").strip()
    }
)
with open(SELECTED, newline="", encoding="utf-8-sig") as f:
    selected_codes = sorted(
        {(r.get("code") or "").strip() for r in csv.DictReader(f) if (r.get("code") or "").strip()}
    )
with open(VALUES, newline="", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    year_cols = [c for c in reader.fieldnames if c.isdigit()]
    values = {}
    for row in reader:
        code = (row.get("Indicator Code") or "").strip()
        if code not in selected_codes:
            continue
        country = (row.get("Country Code") or "").strip()
        if country not in country_codes:
            continue
        for y in year_cols:
            v = (row.get(y) or "").strip()
            if v and v != "..":
                values[(country, code, int(y))] = v
rows = 0
non_empty = 0
with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow(["country_iso3", "indicator_code", "year", "value"])
    for country in country_codes:
        for code in selected_codes:
            for y in year_cols:
                yi = int(y)
                v = values.get((country, code, yi), "")
                writer.writerow([country, code, yi, v])
                rows += 1
                if v != "":
                    non_empty += 1
print("countries:", len(country_codes))
print("indicators:", len(selected_codes))
print("years:", len(year_cols))
print("rows written:", rows)
print("non-empty values:", non_empty)
print("empty/NULL rows:", rows - non_empty)
