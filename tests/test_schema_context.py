import os

import psycopg
import pytest
from app.schema_context import build_schema_context

from db_env import validate_test_admin_url

ADMIN_URL = os.getenv("TEST_DATABASE_URL_ADMIN") or ""
READONLY_URL = os.getenv("DATABASE_URL_READONLY") or ""
FIXTURE_SCHEMA = "schema_context_fixture"

pytestmark = [
    pytest.mark.supabase,
    pytest.mark.skipif(
        not ADMIN_URL or not READONLY_URL,
        reason="TEST_DATABASE_URL_ADMIN/DATABASE_URL_READONLY not set",
    ),
]
if ADMIN_URL:
    validate_test_admin_url(ADMIN_URL)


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

    assert (
        context.text
        == """schema_context_fixture.countries (table)
  COMMENT: Countries fixture
  CONSTRAINTS: PRIMARY KEY (iso3)
  - iso3 character(3) NOT NULL: ISO code
  - name text NOT NULL

schema_context_fixture.observations (table)
  COMMENT: Observations fixture
  CONSTRAINTS: PRIMARY KEY (country_iso3, year) | FOREIGN KEY (country_iso3) REFERENCES schema_context_fixture.countries(iso3)
  - country_iso3 character(3) NOT NULL
  - year integer NOT NULL
  - value double precision"""
    )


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
