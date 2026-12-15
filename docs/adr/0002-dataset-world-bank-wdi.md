# ADR 0002: Dataset — World Bank World Development Indicators (WDI)

- Status: Accepted (design; implementation in PR #4)
- Date: 2026-12-14
- Deciders: Nader Walid; reviewer

## Context

`data-analyst-agent` needs real, current, cross-country data for an “Arab and emerging markets: economy and digital adoption” niche. The World Bank’s World Development Indicators (WDI) is the chosen source: it is the World Bank’s premier compilation of cross-country comparable development data. The WDI home page states it contains about 1,400 time series indicators for 217 economies and more than 40 country groups, with data for many indicators going back more than 50 years (https://datatopics.worldbank.org/world-development-indicators/).

- Source page: https://datatopics.worldbank.org/world-development-indicators/
- Bulk data: download the bulk CSV/Excel files from the WDI page in the World Bank Data Catalog under “Data & Resources” (linked from the WDI user guide). Do not rely on a CSV zip linked from the release notes.
- Release: the July 2026 Quarterly Update is the release that first included 2025 national accounts and population data. Do not hard-code a specific download date. Record the exact release date of the file actually downloaded in `dataset_metadata`. Whether a newer release exists is UNVERIFIED.
- License: WDI is CC BY 4.0 by default; commercial use is allowed with attribution. Some indicators come from third parties and may carry extra terms. Each selected indicator must be checked on data.worldbank.org before inclusion.
- Legal points: the default CC BY 4.0 position is reviewer-verified, but per-indicator third-party terms, redistribution eligibility, and the exact attribution wording are **UNVERIFIED** until checked. This ADR is not legal advice.

## Decision

1. Use WDI, not a synthetic dataset. Build a curated subset of about **100–150 indicators**, not the full WDI.
2. Themes: economy; trade and investment; digital adoption (internet users, mobile and broadband subscriptions, secure servers, ICT exports, R&D); people and education; finance; labor; infrastructure and energy.
3. Coverage: all economies, **1990 to the latest year** available per indicator.
4. Source and reproducibility: download from the official WDI source/bulk files; record the exact release date of the file actually downloaded, build date, row counts, source URL, and script version in `dataset_metadata`. Raw files and built dumps are **not committed**; a script rebuilds the data from the official source.
5. Licensing: include only indicators whose license/source allows redistribution. Check each selected indicator on data.worldbank.org. Keep a curation manifest with `code`, `name`, `theme`, `unit`, `source_organization`, `license_note`, `redistribution_allowed` (yes/no), `restrictions`, `checked_on`. Any indicator with extra restrictions is excluded and listed with the reason.
6. CI: CI uses only a tiny synthetic fixture with the same schema/roles. The real WDI data is not loaded in CI.
7. Size: measure the loaded size after the build and keep it **well under** the Supabase free 500MB limit. The 500MB limit is from the project brief; the actual loaded size is **359 MB** measured 2026-12-15. If the subset approaches the limit, reduce indicators or years.
8. Schema:
   - `countries`: `iso3` (PK), `name`, `region`, `income_group`, `lending_category`, `is_aggregate`, plus flags `is_arab_league`, `is_gcc`, `is_mena` built from a cited public source. Sources: official League of Arab States member states page (22), official GCC About Us page (6), and World Bank Country and Lending Groups (23 MENA economies); access date 2026-12-15; mapping rules in `curation/flag_sources.csv`.
   - `indicators`: `code` (PK), `name`, `theme`, `unit`, `definition`, `source_organization`, `license_note`.
   - `observations`: `country_iso3` (FK → countries), `indicator_code` (FK → indicators), `year`, `value`; PK `(country_iso3, indicator_code, year)`; indexes for country, indicator, year, and value queries.
   - `dataset_metadata`: WDI release date of the downloaded file, build date, row counts, source URL, script version, and notes.
9. Wide view: `v_country_year` with about **30 key indicators** as columns, pivoted from `observations`; the exact list is defined in the curation manifest. Implemented as 30 indicator columns plus `country_iso3`, `country_name`, and `year` (33 columns), 17,490 rows; manifest in `curation/v_country_year_indicators.csv`; SQL in `db/views.sql`.
10. Documentation: `COMMENT ON TABLE` and `COMMENT ON COLUMN` for everything in the schema. The agent will read these comments to write better SQL.
11. Missing values: keep `NULL` for missing values; never fill or impute them. Document known gaps and coverage limits in the data dictionary/README.
12. Attribution: include the required WDI attribution wherever the data or derived outputs are published. Proposed attribution: “Source: World Bank, World Development Indicators (https://datatopics.worldbank.org/world-development-indicators/), July 2026 Quarterly Update. Licensed under CC BY 4.0. Modifications: curated subset, schema, and processing by data-analyst-agent.” The exact legal wording is **UNVERIFIED**; confirm with World Bank/CC BY 4.0 guidance before publication.
13. Dataset metadata: record the exact release of the downloaded file, build date, row counts, source URL, script version, and any exclusions.

## Consequences

- Real, current, cross-country data instead of a synthetic sample.
- Curation and legal review cost: per-indicator license checks, exclusion list, attribution, and data dictionary.
- Reproducibility: raw data is not in Git; the build script must be deterministic and record its inputs.
- Size: must be measured and kept well under 500MB; the measured size is **359 MB** (2026-12-15).
- CI stays fast and reproducible with a tiny fixture; real data is only loaded locally/manual or in a controlled pipeline.
- Legal points remain UNVERIFIED until per-indicator checks and legal review.
- NULLs preserve gaps; downstream queries must handle missing values explicitly.

## Alternatives considered

- Olist (2016–2018, CC BY-NC-SA 4.0): real Brazilian e-commerce data, but the license is non-commercial and the niche/period is narrower.
- Inside Airbnb (CC BY 4.0, narrower niche): real listing/market data, but it is city/market-focused, not a macro economy-and-digital-adoption panel.
- LinkedIn job postings (scraped, unclear license): potentially useful labor-market signal, but the license/terms are unclear and scraping/redistribution is not safe.
- Chinook (music store, unclear license lineage): a convenient relational sample, but it is not real economic data and its license lineage is unclear.
- Synthetic data: kept only as the tiny CI fixture; not suitable for real analysis or evaluation.

## Open questions / UNVERIFIED

- Exact WDI release of the file we download; whether a newer release exists. (Downloaded release: 2026-11-11.)
- Per-indicator licenses/terms and redistribution eligibility.
- Required attribution wording and legal review.
- Cited sources/versions for `is_arab_league`, `is_gcc`, and `is_mena`. (Accessed 2026-12-15; see `curation/flag_sources.csv`.)
- The final ~30-indicator list for `v_country_year`. (30 selected; see `curation/v_country_year_indicators.csv`.)
- Actual loaded size vs. the 500MB limit. (359 MB; see ADR 0002 decision 7.)