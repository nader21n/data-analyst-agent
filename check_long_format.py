import csv

SELECTED = "curation/wdi_selected.csv"
VALUES = "data/processed/wdi_raw/WDICSV.csv"
COUNTRIES = "data/processed/wdi_raw/WDICountry.csv"
with open(COUNTRIES, newline="", encoding="utf-8-sig") as f:
    country_rows = list(csv.DictReader(f))
metadata_codes = {
    (r.get("Country Code") or "").strip()
    for r in country_rows
    if (r.get("Country Code") or "").strip()
}
with open(SELECTED, newline="", encoding="utf-8-sig") as f:
    selected_rows = list(csv.DictReader(f))
selected_codes = [(r.get("code") or "").strip() for r in selected_rows]
selected_set = set(selected_codes)
with open(VALUES, newline="", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    year_cols = [c for c in reader.fieldnames if c.isdigit()]
    selected_country_codes = set()
    non_null = 0
    seen_selected = set()
    for row in reader:
        code = (row.get("Indicator Code") or "").strip()
        country = (row.get("Country Code") or "").strip()
        if code in selected_set:
            seen_selected.add(code)
            selected_country_codes.add(country)
            for y in year_cols:
                v = (row.get(y) or "").strip()
                if v and v != "..":
                    non_null += 1
missing_selected = sorted(selected_set - seen_selected)
not_in_metadata = sorted(selected_country_codes - metadata_codes)
print("selected indicators:", len(selected_set))
print("selected found in WDICSV:", len(seen_selected))
print("missing selected codes:", len(missing_selected))
print("missing codes sample:", missing_selected[:10])
print("year columns:", len(year_cols))
print("distinct country codes in selected data:", len(selected_country_codes))
print("distinct country codes in WDICountry:", len(metadata_codes))
print("selected country codes not in WDICountry:", len(not_in_metadata))
print("examples not in metadata:", not_in_metadata[:10])
print("non-null cells for selected indicators:", non_null)
print(
    "full grid rows (selected x metadata countries x years):",
    len(selected_set) * len(metadata_codes) * len(year_cols),
)
print("non-null-only rows:", non_null)
