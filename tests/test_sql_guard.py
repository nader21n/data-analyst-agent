import json
import os
from pathlib import Path

import psycopg
import pytest
from app.sql_guard import ALLOWED_RELATIONS, guard_sql

ROOT = Path(__file__).resolve().parents[1]
ATTACKS = ROOT / "tests/data/sql_attacks.jsonl"
VALID = ROOT / "tests/data/sql_valid.jsonl"


def _read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


@pytest.mark.parametrize("row", _read_jsonl(ATTACKS), ids=lambda row: row["id"])
def test_attack_blocked_with_expected_reason(row):
    result = guard_sql(row["sql"])
    assert result.allowed is False
    assert row["expected_reason"] in result.reason_codes


@pytest.mark.parametrize("row", _read_jsonl(VALID), ids=lambda row: row["id"])
def test_valid_approved(row):
    result = guard_sql(row["sql"])
    assert result.allowed is True, row["id"]
    assert result.normalized_sql, row["id"]


def test_allowlist_matches_catalog():
    if not os.getenv("DATABASE_URL_READONLY"):
        pytest.skip("DATABASE_URL_READONLY not set")
    with psycopg.connect(os.environ["DATABASE_URL_READONLY"]) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                select n.nspname, c.relname
                from pg_class c
                join pg_namespace n on n.oid = c.relnamespace
                where n.nspname = 'public'
                  and c.relkind in ('r', 'v', 'm', 'S', 'p')
                order by 1, 2
                """
            )
            catalog = set(cur.fetchall())
    assert set(ALLOWED_RELATIONS) == catalog


def test_fail_closed_on_parser_exception(monkeypatch):
    import app.sql_guard as guard

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(guard.sqlglot, "parse", boom)
    result = guard.guard_sql("SELECT 1")
    assert result.allowed is False
    assert "PARSE_ERROR" in result.reason_codes
    assert result.normalized_sql is None


def test_logging_has_reason_hash_and_length_only(caplog):
    secret = "SUPER_SECRET_SENTINEL"
    sql = f"SELECT '{secret}' FROM public.observations WHERE year = 2020 LIMIT 1000"
    with caplog.at_level("INFO"):
        result = guard_sql(sql)
    assert result.allowed is False
    assert "LIMIT_TOO_HIGH" in result.reason_codes
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert secret not in text
    assert sql not in text
    assert "LIMIT_TOO_HIGH" in text
    assert "sha256_12=" in text
    assert "length=" in text


def test_mutation_stability():
    base = "SELECT country_iso3, year, value FROM public.observations WHERE year = 2020 LIMIT 200"
    variants = [
        base.lower(),
        "  " + base + "  ",
        base.replace("SELECT", "select").replace("FROM", "from"),
        "/* c */ " + base + " -- trailing",
        'SELECT "country_iso3", "year", "value" FROM public.observations WHERE "year" = 2020 LIMIT 200',
    ]
    decisions = [guard_sql(v).allowed for v in variants]
    assert decisions == [True, True, True, True, True]


@pytest.mark.supabase
@pytest.mark.skipif(not os.getenv("DATABASE_URL_READONLY"), reason="DATABASE_URL_READONLY not set")
def test_defense_in_depth_against_agent_readonly():
    valid = _read_jsonl(VALID)
    destructive = [
        "INSERT INTO public.observations VALUES ('EGY','SP.POP.TOTL',2020,1)",
        "UPDATE public.observations SET value = 1 WHERE year = 2020",
        "DELETE FROM public.observations WHERE year = 2020",
        "DROP TABLE public.observations",
        "TRUNCATE public.observations",
    ]
    with psycopg.connect(os.environ["DATABASE_URL_READONLY"]) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            # Direct execution bypasses the executor's 201-row cap, so give the
            # read-only permission check a generous window; destructive and
            # pg_sleep checks below still use their own tight timeouts.
            cur.execute("SET LOCAL statement_timeout = '120s'")
            # Every guard-approved valid query must execute as agent_readonly.
            for row in valid:
                cur.execute(row["sql"])
                cur.fetchall()

            # Destructive samples must be refused by the database itself.
            for sql in destructive:
                with pytest.raises(psycopg.errors.InsufficientPrivilege) as excinfo:
                    cur.execute(sql)
                assert excinfo.value.sqlstate == "42501"
                conn.rollback()

            # A pg_sleep-style sample must be cancelled by statement_timeout.
            cur.execute("SET LOCAL statement_timeout = '250ms'")
            with pytest.raises(psycopg.errors.QueryCanceled) as excinfo:
                cur.execute("SELECT pg_sleep(5)")
            assert excinfo.value.sqlstate == "57014"
        conn.rollback()
