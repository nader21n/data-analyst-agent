# ADR 0006: Data shape — sparse WDI observations from 1990

- Status: Accepted (implemented and verified 2026-12-17)
- Date: 2026-12-17
- Deciders: Nader Walid; reviewer
- Supersedes: ADR 0002 decision 3 (coverage), decision 7 (measured size), and decision 9 (wide view shape)

## Context

WDI is a wide panel, but a full cross-product of countries × indicators × years is mostly empty. Loading the full grid would create a large table with millions of NULL rows and would not reflect what is actually observed. The earlier ADR 0002 described the data as 1990-to-latest coverage and a full wide view; the real loaded data is sparse: only observed (country, indicator, year) pairs exist, with no NULL placeholder rows.

The current load has:

- 969,272 non-NULL observations
- 0 NULL values
- years 1990–2025
- 0 pre-1990 rows
- 122 MB database size
- 240 MB WAL after reload
- total ~362 MB, under the Supabase 500 MB limit

The local sparse database was about 172 MB before reload; Supabase was about 359 MB before reload. The reload produced 969,272 rows, 0 NULLs, 1990–2025, and 0 pre-1990 rows.

## Decision

1. Store only observed observations: `(country_iso3, indicator_code, year)` PK, `value NOT NULL`. No full grid, no NULL rows.
2. Treat a missing row as “not observed”, not as zero. A separate `coverage` table records, per country/indicator, the first/last observed year and observed year count.
3. Keep a `year_spine` from 1990 to the max year (36 years through 2025) for queries that need the calendar.
4. Build `v_country_year` as a materialized view with 30 indicator columns plus `country_iso3`, `country_name`, and `year` (33 columns), 9,540 rows, 265 countries. Refresh it after data changes.
5. Add `countries.short_name` and a `country_aliases` table for English/Arabic aliases. The alias loader is idempotent; `country_aliases` is wiped by the loader’s country truncate, so reload it after `load_wdi.py`.
6. Keep flags on `countries`: MENA 23, Arab League 22, GCC 6.
7. Index strategy: keep `observations_pkey`; add `observations_indicator_year_inc_idx` on `(indicator_code, year) INCLUDE (country_iso3, value)`; drop the old single-column indexes (`country_iso3`, `value`, `indicator_code`, `year`) unless a future query needs them. Measured top-5 improvement: 1,894.2 ms → 885.9 ms; `EGY/2020`: 0.662 ms → 0.285 ms.
8. Rebuild path: raw WDI zip + manifest sha256 → `build_long_format.py` → `load_wdi.py` → `scripts/load_country_aliases.py` → `db/coverage.sql` → `scripts/build_views.py` → `db/views.sql` → `ANALYZE`. `pg_dump` is unavailable on this host, so the rebuild path is the raw source, not a dump.
9. CI uses the tiny synthetic fixture; live data is verified separately with `pytest -m supabase` (11 passed on 2026-12-17). CI must apply `db/flags.sql`, `db/coverage.sql`, `build_views.py`, and `db/views.sql` after the seed so CI exercises the same data-shape objects.
10. Reload plan: drop old indexes, `TRUNCATE` outside a transaction, load, reload aliases, recompute coverage/views, recreate indexes if needed, post-check size/WAL/slots. Stop if the DB is near or above 500 MB.

## Consequences

- Fewer rows and much less index/heap overhead; the live DB dropped from ~359 MB to 122 MB.
- A missing pair is explicit: `coverage` shows whether it is a true gap or a load gap. `observations` cannot be confused with a zero.
- `v_country_year` is sparse: 9,540 rows, not 17,490 full-grid rows. Queries must filter; a full `count(*)` can be expensive.
- `load_wdi.py` truncates `countries` with `CASCADE`, which wipes `country_aliases`; run the alias loader after every reload.
- The old single-column indexes were removed; if a future query needs them, measure and add a targeted index rather than restoring all.
- WAL can grow during reload; 240 MB after reload is high enough to monitor, but the DB+WAL total was ~362 MB, under the 500 MB limit.
- `pg_dump` is unavailable; the raw zip + manifest is the rebuild path. The reload plan is in `docs/supabase-reload-plan.md`.
- CI fixture remains small; live data verification is manual/live only.

## Alternatives considered

- Full grid: every country × indicator × year, including NULLs. Rejected: ~2.1M+ rows mostly NULL, more size, no analytical benefit, and it hides missing data behind NULLs.
- Wide view only: no sparse base table. Rejected: the view would still need a base table; the view is materialized for speed.
- Keep all old indexes. Rejected: measured gains and size savings; the composite index replaced them.
- No coverage table. Rejected: it makes “missing” distinguishable from “not loaded” and is needed for honest answers.

## Open questions / UNVERIFIED

- Supabase disk accounting: whether the 500 MB limit counts WAL. The reload is at ~362 MB total (122 MB DB + 240 MB WAL); monitor.
- Whether the old index removal is safe for every future query. Evidence is only for the current query set.
- Exact WDI release date: manifest says 2026-11-11; the source page’s latest release is UNVERIFIED.