-- db/flags.sql
-- Apply with the admin URL after schema/roles/seed:
--   python scripts/apply_sql.py db/flags.sql
--
-- Sources/access date: curation/flag_sources.csv (2026-12-15).
-- is_aggregate: World Bank aggregate/group rows have no region (48 rows).
-- is_arab_league: 22 official League of Arab States members.
-- is_gcc: 6 official GCC members.
-- is_mena: 23 World Bank "Middle East & North Africa" region economies.
BEGIN;
UPDATE countries
SET is_aggregate = (region IS NULL);

UPDATE countries
SET is_arab_league = iso3 IN (
    'DZA','BHR','COM','DJI','EGY','IRQ','JOR','KWT','LBN','LBY',
    'MRT','MAR','OMN','PSE','QAT','SAU','SOM','SDN','SYR','TUN',
    'ARE','YEM'
);

UPDATE countries
SET is_gcc = iso3 IN ('ARE','BHR','KWT','OMN','QAT','SAU');

UPDATE countries
SET is_mena = iso3 IN (
    'AFG','DZA','BHR','DJI','EGY','IRN','IRQ','ISR','JOR','KWT',
    'LBN','LBY','MLT','MAR','OMN','PAK','QAT','SAU','SYR','TUN',
    'ARE','PSE','YEM'
);

COMMENT ON COLUMN countries.is_mena IS
    'World Bank Middle East & North Africa region (23 economies), including Iran, Israel, Malta, Afghanistan, and Pakistan.';
COMMENT ON COLUMN countries.is_arab_league IS
    'Official League of Arab States members (22 economies); a different set from MENA.';

COMMIT;