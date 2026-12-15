# يقرا ملفات WDI المحلية، ويكتب:
#   curation/wdi_candidates.csv
#   curation/wdi_coverage.csv
import csv
import os
from collections import Counter

BASE = "data/processed/wdi_raw"
OUT = "curation"
os.makedirs(OUT, exist_ok=True)
THEMES = {
    "Economy",
    "Trade and investment",
    "Digital adoption / ICT",
    "People and education",
    "Finance",
    "Labor",
    "Infrastructure and energy",
}


def theme_for(topic):
    t = (topic or "").strip()
    if not t:
        return "Economy"
    if t.startswith("Economic Policy & Debt"):
        return "Economy"
    if t.startswith("Private Sector & Trade"):
        if "Private infrastructure investment" in t:
            return "Infrastructure and energy"
        if "Business environment" in t:
            return "Economy"
        return "Trade and investment"
    if t.startswith("Social Protection & Labor"):
        return "Labor"
    if t.startswith(("Health", "Education", "Gender", "Poverty")):
        return "People and education"
    if t.startswith("Financial Sector"):
        return "Finance"
    if t.startswith("Infrastructure"):
        if "Transportation" in t:
            return "Infrastructure and energy"
        return "Digital adoption / ICT"
    if t.startswith("Public Sector"):
        if "Defense & arms trade" in t:
            return "Trade and investment"
        return "Economy"
    if t.startswith("Policy & institutions"):
        return "Economy"
    if t.startswith("Environment"):
        if "Energy production & use" in t or "Emissions" in t or "Freshwater" in t:
            return "Infrastructure and energy"
        if "Density & urbanization" in t:
            return "People and education"
        return "Economy"
    if t == "Trade":
        return "Trade and investment"
    if t == "Health":
        return "People and education"
    return "Economy"


# 1) candidates من WDISeries.csv
with open(os.path.join(BASE, "WDISeries.csv"), newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))
candidate_fields = [
    "code",
    "name",
    "topic",
    "unit",
    "license_type",
    "notes_from_original_source",
    "related_source_links",
    "theme",
]
candidates = []
for r in rows:
    candidates.append(
        {
            "code": (r.get("Series Code") or "").strip(),
            "name": r.get("Indicator Name", ""),
            "topic": r.get("Topic", ""),
            "unit": r.get("Unit of measure", ""),
            "license_type": r.get("License Type", ""),
            "notes_from_original_source": r.get("Notes from original source", ""),
            "related_source_links": r.get("Related source links", ""),
            "theme": theme_for(r.get("Topic", "")),
        }
    )
candidates.sort(key=lambda x: (x["theme"], x["code"]))
with open(os.path.join(OUT, "wdi_candidates.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=candidate_fields)
    w.writeheader()
    w.writerows(candidates)
# 2) coverage من WDICSV.csv
stats = {}
with open(os.path.join(BASE, "WDICSV.csv"), newline="", encoding="utf-8-sig") as f:
    reader = csv.DictReader(f)
    years = [c for c in reader.fieldnames if c.isdigit()]
    for row in reader:
        code = (row.get("Indicator Code") or "").strip()
        country = (row.get("Country Code") or "").strip()
        s = stats.setdefault(code, {"non_null_count": 0, "latest_year": 0, "countries": set()})
        for y in years:
            v = (row.get(y) or "").strip()
            if v and v != "..":
                s["non_null_count"] += 1
                yi = int(y)
                if yi > s["latest_year"]:
                    s["latest_year"] = yi
                s["countries"].add(country)
# كل مؤشر في WDISeries يظهر في coverage، حتى لو مفيهاش بيانات
for r in rows:
    code = (r.get("Series Code") or "").strip()
    stats.setdefault(code, {"non_null_count": 0, "latest_year": 0, "countries": set()})
coverage_fields = ["code", "non_null_count", "latest_year", "countries_with_data"]
coverage = []
for code in sorted(stats):
    s = stats[code]
    coverage.append(
        {
            "code": code,
            "non_null_count": s["non_null_count"],
            "latest_year": s["latest_year"] if s["latest_year"] else "",
            "countries_with_data": len(s["countries"]),
        }
    )
with open(os.path.join(OUT, "wdi_coverage.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=coverage_fields)
    w.writeheader()
    w.writerows(coverage)
# 3) checks
codes_c = [x["code"] for x in candidates]
codes_v = [x["code"] for x in coverage]
themes = {x["theme"] for x in candidates}
print("candidates rows:", len(candidates))
print("coverage rows:", len(coverage))
print("theme counts:", dict(sorted(Counter(x["theme"] for x in candidates).items())))
print("coverage sum:", sum(x["non_null_count"] for x in coverage))
print("candidates match metadata:", set(codes_c) == {r["Series Code"].strip() for r in rows})
print("coverage match metadata:", set(codes_v) == {r["Series Code"].strip() for r in rows})
print("duplicate candidate codes:", len(codes_c) - len(set(codes_c)))
print("duplicate coverage codes:", len(codes_v) - len(set(codes_v)))
print("invalid themes:", sorted(themes - THEMES))
