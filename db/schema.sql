-- db/schema.sql
-- Apply with the admin URL:
--   psql "$DATABASE_URL_ADMIN" -v ON_ERROR_STOP=1 -f db/schema.sql
--
-- Core WDI schema. The wide v_country_year view is added in PR #6
-- together with the curation manifest.
BEGIN;
CREATE TABLE IF NOT EXISTS countries (
    iso3 char(3) PRIMARY KEY,
    name text NOT NULL,
    short_name text,
    region text,
    income_group text,
    lending_category text,
    is_aggregate boolean NOT NULL DEFAULT false,
    is_arab_league boolean NOT NULL DEFAULT false,
    is_gcc boolean NOT NULL DEFAULT false,
    is_mena boolean NOT NULL DEFAULT false
);
COMMENT ON TABLE countries IS 'One row per economy/group; iso3 is the WDI/UN M49 code.';
COMMENT ON COLUMN countries.iso3 IS 'Three-letter ISO 3166-1 alpha-3 code or aggregate code.';
COMMENT ON COLUMN countries.name IS 'Official economy/group name.';
COMMENT ON COLUMN countries.region IS 'World Bank region.';
COMMENT ON COLUMN countries.income_group IS 'World Bank income group.';
COMMENT ON COLUMN countries.lending_category IS 'World Bank lending category.';
COMMENT ON COLUMN countries.is_aggregate IS 'True for aggregate/group rows, not a single economy.';
COMMENT ON COLUMN countries.is_arab_league IS 'True for Arab League members, from the cited membership source.';
COMMENT ON COLUMN countries.is_gcc IS 'True for GCC members, from the cited member list.';
COMMENT ON COLUMN countries.is_mena IS 'True for MENA economies, from the cited classification source.';
CREATE TABLE IF NOT EXISTS indicators (
    code text PRIMARY KEY,
    name text NOT NULL,
    theme text,
    unit text,
    definition text,
    source_organization text,
    license_note text
);
COMMENT ON TABLE indicators IS 'One row per WDI indicator code; code is the stable key.';
COMMENT ON COLUMN indicators.code IS 'WDI indicator code (for example SP.POP.TOTL).';
COMMENT ON COLUMN indicators.name IS 'Indicator name.';
COMMENT ON COLUMN indicators.theme IS 'Thematic category.';
COMMENT ON COLUMN indicators.unit IS 'Unit or display format.';
COMMENT ON COLUMN indicators.definition IS 'Definition/notes from the source metadata.';
COMMENT ON COLUMN indicators.source_organization IS 'Organization that produced the indicator.';
COMMENT ON COLUMN indicators.license_note IS 'License/source terms for this indicator.';
CREATE TABLE IF NOT EXISTS observations (
    country_iso3 char(3) NOT NULL,
    indicator_code text NOT NULL,
    year integer NOT NULL,
    value double precision,
    PRIMARY KEY (country_iso3, indicator_code, year),
    FOREIGN KEY (country_iso3) REFERENCES countries (iso3),
    FOREIGN KEY (indicator_code) REFERENCES indicators (code),
    CHECK (year >= 1900)
);
COMMENT ON TABLE observations IS 'Long-format panel: one row per country/indicator/year.';
COMMENT ON COLUMN observations.country_iso3 IS 'Country/aggregate code; FK to countries.iso3.';
COMMENT ON COLUMN observations.indicator_code IS 'Indicator code; FK to indicators.code.';
COMMENT ON COLUMN observations.year IS 'Observation year.';
COMMENT ON COLUMN observations.value IS 'Observed value; NULL means missing, never imputed.';
CREATE INDEX IF NOT EXISTS observations_country_iso3_idx ON observations (country_iso3);
CREATE INDEX IF NOT EXISTS observations_indicator_code_idx ON observations (indicator_code);
CREATE INDEX IF NOT EXISTS observations_year_idx ON observations (year);
CREATE INDEX IF NOT EXISTS observations_value_idx ON observations (value);
CREATE TABLE IF NOT EXISTS dataset_metadata (
    id integer PRIMARY KEY CHECK (id = 1),
    wdi_release_date date,
    build_date date NOT NULL DEFAULT CURRENT_DATE,
    row_count integer,
    source_url text,
    script_version text,
    notes text
);
COMMENT ON TABLE dataset_metadata IS 'Single-row metadata for the current dataset build.';
COMMENT ON COLUMN dataset_metadata.id IS 'Always 1; singleton metadata row.';
COMMENT ON COLUMN dataset_metadata.wdi_release_date IS 'Exact release date of the downloaded WDI file, if known.';
COMMENT ON COLUMN dataset_metadata.build_date IS 'Build date.';
COMMENT ON COLUMN dataset_metadata.row_count IS 'Row count in observations at build time.';
COMMENT ON COLUMN dataset_metadata.source_url IS 'Source URL for the downloaded file.';
COMMENT ON COLUMN dataset_metadata.script_version IS 'Build script version.';
COMMENT ON COLUMN dataset_metadata.notes IS 'Build notes/exclusions.';

CREATE TABLE IF NOT EXISTS country_aliases (
    alias text NOT NULL,
    iso3 char(3) NOT NULL,
    language text NOT NULL,
    is_preferred boolean NOT NULL DEFAULT false,
    PRIMARY KEY (alias, language),
    CONSTRAINT country_aliases_iso3_fk FOREIGN KEY (iso3)
      REFERENCES countries (iso3),
    CONSTRAINT country_aliases_language_ck
      CHECK (language IN ('en', 'ar'))
);

CREATE INDEX IF NOT EXISTS country_aliases_lower_alias_idx
    ON country_aliases (lower(alias), language);

COMMIT;