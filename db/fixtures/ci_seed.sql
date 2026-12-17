-- db/fixtures/ci_seed.sql
-- Idempotent tiny synthetic fixture for PR #5 follow-up / PR #6 CI.
-- Apply only with ENV=local or ENV=test via scripts/load_seed.py.
--   python scripts/load_seed.py
--
-- This is NOT real WDI data. It exists to test schema/role/CI.
BEGIN;
INSERT INTO countries (iso3, name, short_name, region, income_group, lending_category, is_aggregate, is_arab_league, is_gcc, is_mena)
VALUES
    ('DZA', 'Algeria', 'Algeria', 'MENA', 'Lower-middle income', 'Middle income', false, true, false, true),
    ('EGY', 'Egypt, Arab Republic of', 'Egypt', 'MENA', 'Lower-middle income', 'Middle income', false, true, false, true),
    ('ARE', 'United Arab Emirates', 'UAE', 'MENA', 'High income', 'High income', false, true, true, true),
    ('SAU', 'Saudi Arabia', 'Saudi Arabia', 'MENA', 'High income', 'High income', false, true, true, true),
    ('ARG', 'Argentina', 'Argentina', 'Latin America & Caribbean', 'High income', 'High income', false, false, false, false)
ON CONFLICT (iso3) DO NOTHING;
INSERT INTO indicators (code, name, theme, unit, definition, source_organization, license_note)
VALUES
    ('SP.POP.TOTL', 'Population, total', 'People', 'persons', 'Synthetic fixture value.', 'World Bank (synthetic)', 'Synthetic CI fixture; not real WDI data.'),
    ('NY.GDP.MKTP.CD', 'GDP, current US$', 'Economy', 'current US$', 'Synthetic fixture value.', 'World Bank (synthetic)', 'Synthetic CI fixture; not real WDI data.'),
    ('IT.NET.USER.ZS', 'Individuals using the Internet (% of population)', 'Digital adoption', '% of population', 'Synthetic fixture value.', 'World Bank (synthetic)', 'Synthetic CI fixture; not real WDI data.')
ON CONFLICT (code) DO NOTHING;
INSERT INTO observations (country_iso3, indicator_code, year, value)
VALUES
    ('DZA', 'SP.POP.TOTL', 2022, 44000000),
    ('DZA', 'SP.POP.TOTL', 2023, 45000000),
    ('DZA', 'NY.GDP.MKTP.CD', 2022, 160000000000),
    ('DZA', 'NY.GDP.MKTP.CD', 2023, 170000000000),
    ('DZA', 'IT.NET.USER.ZS', 2022, 72.5),
    ('DZA', 'IT.NET.USER.ZS', 2023, 75.0),
    ('EGY', 'SP.POP.TOTL', 2022, 105000000),
    ('EGY', 'SP.POP.TOTL', 2023, 107000000),
    ('EGY', 'NY.GDP.MKTP.CD', 2022, 400000000000),
    ('EGY', 'NY.GDP.MKTP.CD', 2023, 420000000000),
    ('EGY', 'IT.NET.USER.ZS', 2022, 72.0),
    ('EGY', 'IT.NET.USER.ZS', 2023, 73.0),
    ('ARE', 'SP.POP.TOTL', 2022, 9500000),
    ('ARE', 'SP.POP.TOTL', 2023, 9800000),
    ('ARE', 'NY.GDP.MKTP.CD', 2022, 500000000000),
    ('ARE', 'NY.GDP.MKTP.CD', 2023, 540000000000),
    ('ARE', 'IT.NET.USER.ZS', 2022, 99.0),
    ('ARE', 'IT.NET.USER.ZS', 2023, 99.5),
    ('SAU', 'SP.POP.TOTL', 2022, 33000000),
    ('SAU', 'SP.POP.TOTL', 2023, 34000000),
    ('SAU', 'NY.GDP.MKTP.CD', 2022, 1000000000000),
    ('SAU', 'NY.GDP.MKTP.CD', 2023, 1100000000000),
    ('SAU', 'IT.NET.USER.ZS', 2022, 99.0),
    ('SAU', 'IT.NET.USER.ZS', 2023, 99.5),
    ('ARG', 'SP.POP.TOTL', 2022, 46000000),
    ('ARG', 'SP.POP.TOTL', 2023, 47000000),
    ('ARG', 'NY.GDP.MKTP.CD', 2022, 600000000000),
    ('ARG', 'NY.GDP.MKTP.CD', 2023, 630000000000),
    ('ARG', 'IT.NET.USER.ZS', 2022, 85.0),
    ('ARG', 'IT.NET.USER.ZS', 2023, 87.0)
ON CONFLICT (country_iso3, indicator_code, year) DO NOTHING;
INSERT INTO dataset_metadata (id, wdi_release_date, build_date, row_count, source_url, script_version, notes)
VALUES (1, NULL, CURRENT_DATE, 30, 'synthetic fixture', 'pr5-seed', 'Tiny synthetic CI fixture; not real WDI data.')
ON CONFLICT (id) DO NOTHING;
COMMIT;