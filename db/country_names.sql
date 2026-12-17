BEGIN;

ALTER TABLE public.countries
    ADD COLUMN IF NOT EXISTS short_name text;

CREATE TABLE IF NOT EXISTS public.country_aliases (
    alias text NOT NULL,
    iso3 char(3) NOT NULL,
    language text NOT NULL,
    is_preferred boolean NOT NULL DEFAULT false,
    PRIMARY KEY (alias, language),
    CONSTRAINT country_aliases_iso3_fk FOREIGN KEY (iso3)
      REFERENCES public.countries (iso3),
    CONSTRAINT country_aliases_language_ck
      CHECK (language IN ('en', 'ar'))
);

CREATE INDEX IF NOT EXISTS country_aliases_lower_alias_idx
    ON public.country_aliases (lower(alias), language);

COMMENT ON COLUMN public.countries.short_name IS
    'Common English short name; the long official name remains in countries.name.';
COMMENT ON TABLE public.country_aliases IS
    'English and Arabic aliases for resolving country names to iso3.';
COMMENT ON COLUMN public.country_aliases.alias IS
    'Name variant, e.g. Egypt or مصر.';
COMMENT ON COLUMN public.country_aliases.language IS
    'Language code: en or ar.';
COMMENT ON COLUMN public.country_aliases.is_preferred IS
    'True for the preferred display alias for this language.';

COMMIT;