import csv
from collections import defaultdict

SRC = "curation/wdi_worklist.csv"
OUT = "curation/wdi_shortlist.csv"

with open(SRC, newline="", encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

groups = defaultdict(list)
for r in rows:
    groups[r["theme"]].append(r)

out = []
for _theme, items in groups.items():
    items.sort(key=lambda x: (-int(x["non_null_count"]), x["code"]))
    for i, r in enumerate(items[:30], 1):
        r = dict(r)
        r["shortlist_rank"] = str(i)
        r["shortlist"] = "yes"
        out.append(r)

out.sort(key=lambda x: (x["theme"], int(x["shortlist_rank"])))

with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) + ["shortlist_rank", "shortlist"])
    w.writeheader()
    w.writerows(out)

print("shortlist rows:", len(out))
print("themes:", len(groups))
for theme in sorted(groups):
    print(theme, min(30, len(groups[theme])))
