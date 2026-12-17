BEGIN;

DROP TABLE IF EXISTS public.coverage CASCADE;

CREATE TABLE public.coverage (
    country_iso3 char(3) NOT NULL,
    indicator_code text NOT NULL,
    first_year integer NOT NULL,
    last_year integer NOT NULL,
    n_years integer NOT NULL,
    PRIMARY KEY (country_iso3, indicator_code),
    CONSTRAINT coverage_country_fk FOREIGN KEY (country_iso3)
      REFERENCES public.countries (iso3),
    CONSTRAINT coverage_indicator_fk FOREIGN KEY (indicator_code)
      REFERENCES public.indicators (code),
    CONSTRAINT coverage_first_last_ck CHECK (first_year <= last_year),
    CONSTRAINT coverage_n_years_ck CHECK (n_years > 0)
);

COMMENT ON TABLE public.coverage IS
    'One row per country/indicator with observed data; first/last year and count of observed years.';
COMMENT ON COLUMN public.coverage.country_iso3 IS
    'Country/aggregate code; FK to countries.iso3.';
COMMENT ON COLUMN public.coverage.indicator_code IS
    'Indicator code; FK to indicators.code.';
COMMENT ON COLUMN public.coverage.first_year IS
    'First year with an observation.';
COMMENT ON COLUMN public.coverage.last_year IS
    'Last year with an observation.';
COMMENT ON COLUMN public.coverage.n_years IS
    'Number of observed years (observations are unique by country/indicator/year).';

INSERT INTO public.coverage
    (country_iso3, indicator_code, first_year, last_year, n_years)
SELECT
    country_iso3,
    indicator_code,
    min(year),
    max(year),
    count(*)
FROM public.observations
GROUP BY country_iso3, indicator_code;

CREATE OR REPLACE VIEW public.year_spine AS
SELECT y::integer AS year
FROM generate_series(1990, 2025) AS y;

COMMENT ON VIEW public.year_spine IS
    'Continuous year spine for 1990-2025; used by coverage/missing-year queries.';

COMMIT;