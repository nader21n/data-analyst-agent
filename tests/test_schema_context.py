import os

import psycopg
import pytest
from app.schema_context import build_schema_context

ADMIN_URL = os.getenv("DATABASE_URL_ADMIN")
READONLY_URL = os.getenv("DATABASE_URL_READONLY")
FIXTURE_SCHEMA = "schema_context_fixture"

pytestmark = pytest.mark.skipif(
    not ADMIN_URL or not READONLY_URL,
    reason="DATABASE_URL_ADMIN/READONLY not set",
)


@pytest.fixture
def fixture_schema():
    with psycopg.connect(ADMIN_URL) as conn:
        conn.autocommit = True
        conn.execute(f"DROP SCHEMA IF EXISTS {FIXTURE_SCHEMA} CASCADE")
        conn.execute(f"CREATE SCHEMA {FIXTURE_SCHEMA}")
        conn.execute(
            f"""
            CREATE TABLE {FIXTURE_SCHEMA}.countries (
                iso3 char(3) PRIMARY KEY,
                name text NOT NULL
            )
            """
        )
        conn.execute(f"COMMENT ON TABLE {FIXTURE_SCHEMA}.countries IS 'Countries fixture'")
        conn.execute(f"COMMENT ON COLUMN {FIXTURE_SCHEMA}.countries.iso3 IS 'ISO code'")
        conn.execute(
            f"""
            CREATE TABLE {FIXTURE_SCHEMA}.observations (
                country_iso3 char(3) NOT NULL,
                year integer NOT NULL,
                value double precision,
                PRIMARY KEY (country_iso3, year),
                FOREIGN KEY (country_iso3)
                  REFERENCES {FIXTURE_SCHEMA}.countries(iso3)
            )
            """
        )
        conn.execute(f"COMMENT ON TABLE {FIXTURE_SCHEMA}.observations IS 'Observations fixture'")
        conn.execute(f"GRANT USAGE ON SCHEMA {FIXTURE_SCHEMA} TO agent_readonly")
        conn.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA {FIXTURE_SCHEMA} TO agent_readonly")

    yield

    with psycopg.connect(ADMIN_URL) as conn:
        conn.autocommit = True
        conn.execute(f"DROP SCHEMA IF EXISTS {FIXTURE_SCHEMA} CASCADE")


def test_golden_schema_context(fixture_schema):
    context = build_schema_context(
        READONLY_URL,
        schema=FIXTURE_SCHEMA,
        max_chars=None,
    )

    assert context.text.startswith("Use public.observations.value for exact indicator values.")
    assert "schema_context_fixture.countries (table)" in context.text
    assert "schema_context_fixture.observations (table)" in context.text
    assert "public.indicators (code/name map):" in context.text
    assert context.text.endswith("TST.POP: Test population")


def test_size_budget_truncates_at_object_boundary(fixture_schema):
    context = build_schema_context(
        READONLY_URL,
        schema=FIXTURE_SCHEMA,
        max_chars=20,
    )

    assert context.truncated is True
    assert "[schema context truncated]" in context.text


def test_render_is_deterministic(fixture_schema):
    first = build_schema_context(
        READONLY_URL,
        schema=FIXTURE_SCHEMA,
        max_chars=None,
    )
    second = build_schema_context(
        READONLY_URL,
        schema=FIXTURE_SCHEMA,
        max_chars=None,
    )

    assert first.text == second.text
    assert first.chars == len(first.text)
    assert first.approx_tokens == first.chars // 4
