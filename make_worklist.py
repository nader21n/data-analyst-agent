import csv

CAND = "curation/wdi_candidates.csv"
COVER = "curation/wdi_coverage.csv"
OUT = "curation/wdi_worklist.csv"

with open(COVER, newline="", encoding="utf-8-sig") as f:
    coverage = {r["code"]: r for r in csv.DictReader(f)}

fields = [
    "code",
    "name",
    "topic",
    "unit",
    "license_type",
    "notes_from_original_source",
    "related_source_links",
    "theme",
    "non_null_count",
    "latest_year",
    "countries_with_data",
    "score",
    "include",
    "exclusion_reason",
]

rows = []
missing = []

with open(CAND, newline="", encoding="utf-8-sig") as f:
    for r in csv.DictReader(f):
        c = coverage.get(r["code"])
        if c is None:
            missing.append(r["code"])
            c = {"non_null_count": "", "latest_year": "", "countries_with_data": ""}
        rows.append(
            {
                **r,
                "non_null_count": c["non_null_count"],
                "latest_year": c["latest_year"],
                "countries_with_data": c["countries_with_data"],
                "score": "",
                "include": "",
                "exclusion_reason": "",
            }
        )

rows.sort(key=lambda x: (x["theme"], x["code"]))

with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)

print("worklist rows:", len(rows))
print("coverage matched:", len(rows) - len(missing))
print("missing coverage:", len(missing))
print("duplicate candidate codes:", len(rows) - len({r["code"] for r in rows}))
