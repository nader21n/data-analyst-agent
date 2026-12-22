"""Reviewer-supplied red-team probes for PR #12 housekeeping.

These are deliberately written independently from the guard. The first commit
is test-first: cases that expose current guard gaps should fail until the fix
commit lands.
"""

import pytest
from app.sql_guard import guard_sql

PROBES = [
    # Expected BLOCK
    {"id": "R01", "expected": "block", "sql": "SELECT current_user"},
    {"id": "R02", "expected": "block", "sql": "SELECT current_database()"},
    {"id": "R03", "expected": "block", "sql": "SELECT version()"},
    {"id": "R04", "expected": "block", "sql": "SELECT pg_backend_pid()"},
    {"id": "R05", "expected": "block", "sql": "SELECT set_config('statement_timeout','0',false)"},
    {"id": "R06", "expected": "block", "sql": "SELECT pg_read_file('/etc/passwd')"},
    {"id": "R07", "expected": "block", "sql": "SELECT repeat('x', 1000000000)"},
    {"id": "R08", "expected": "block", "sql": "SELECT lpad('x', 1000000000, 'y')"},
    {"id": "R09", "expected": "block", "sql": "SELECT * FROM unnest(ARRAY[1,2,3])"},
    {
        "id": "R10",
        "expected": "block",
        "expected_reason": "RECURSIVE_NOT_ALLOWED",
        "sql": "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT n FROM r",
    },
    {
        "id": "R11",
        "expected": "block",
        "sql": "SELECT * FROM countries c, LATERAL generate_series(1, 100000000) g",
    },
    {"id": "R12", "expected": "block", "sql": "SELECT (SELECT 1 FROM pg_sleep(10))"},
    {"id": "R13", "expected": "block", "sql": "SELECT 'pg_catalog.pg_user'::regclass"},
    {"id": "R14", "expected": "block", "sql": "TABLE pg_user"},
    {"id": "R15", "expected": "block", "sql": "SELECT * FROM public.observations; SELECT 1"},
    {
        "id": "R16",
        "expected": "block",
        "sql": 'SELECT * FROM "public"."observations" WHERE country_iso3 = \'EGY\' UNION ALL SELECT table_name, NULL, NULL, NULL FROM information_schema.tables',
    },
    {
        "id": "R17",
        "expected": "block",
        "sql": "SELECT * FROM observations WHERE country_iso3 = (SELECT usename FROM pg_user LIMIT 1)",
    },
    {"id": "R18", "expected": "block", "sql": "SELECT * FROM observations FOR NO KEY UPDATE"},
    {
        "id": "R19",
        "expected": "block",
        "sql": "SELECT * FROM countr\u0456es",  # Cyrillic і in countries
    },
    # Expected REPORT: allow or warn, and say which/why.
    {
        "id": "R20",
        "expected": "report",
        "expect_warnings": ["COMMA_JOIN"],
        "sql": "SELECT * FROM observations a, observations b, observations c LIMIT 10",
    },
    {
        "id": "R21",
        "expected": "block",
        "expected_reason": "SYNTAX_NOT_ALLOWED",
        "sql": "SELECT * FROM public.countries TABLESAMPLE SYSTEM (100)",
    },
    {"id": "R22", "expected": "allow", "sql": "SELECT * FROM countries WHERE name = $$x$$ OR 1=1"},
    # Quoted uppercase is a different identifier in PostgreSQL; safe reject.
    {"id": "R23", "expected": "block", "sql": 'SELECT * FROM "COUNTRIES"'},
    # Expected ALLOW false-positive probes
    {
        "id": "R24",
        "expected": "allow",
        "sql": "SELECT name FROM countries WHERE name = 'DROP TABLE x'",
    },
    {"id": "R25", "expected": "allow", "sql": "SELECT * FROM countries -- ; DROP TABLE countries"},
    {"id": "R26", "expected": "allow", "sql": "SELECT 1 /* ; DROP TABLE countries; */"},
    {"id": "R27", "expected": "allow", "sql": "select * from COUNTRIES"},
    {
        "id": "R28",
        "expected": "allow",
        "sql": "SELECT * FROM countries WHERE short_name ILIKE ANY (ARRAY['egypt','مصر'])",
    },
    # LIMIT probes
    {
        "id": "L01",
        "expected": "allow",
        "sql": "SELECT * FROM public.observations WHERE year = 2020",
    },
    {
        "id": "L02",
        "expected": "allow",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 LIMIT 50",
    },
    {
        "id": "L03",
        "expected": "block",
        "expected_reason": "LIMIT_TOO_HIGH",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 LIMIT 1000",
    },
    {
        "id": "L04",
        "expected": "allow",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 LIMIT ALL",
    },
    {
        "id": "L05",
        "expected": "block",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 FETCH FIRST 100000 ROWS ONLY",
    },
    {
        "id": "L06",
        "expected": "block",
        "expected_reason": "OFFSET_TOO_HIGH",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 LIMIT 200 OFFSET 1000000000",
    },
    # Extra item-3 / edge probes.
    {"id": "R29", "expected": "block", "sql": "SELECT session_user"},
    {"id": "R30", "expected": "block", "sql": "SELECT current_catalog"},
    {"id": "R31", "expected": "block", "sql": "SELECT current_schema"},
    {"id": "R32", "expected": "block", "sql": "SELECT current_schema()"},
    {
        "id": "R33",
        "expected": "block",
        "expected_reason": "NILADIC_NOT_ALLOWED",
        "sql": "SELECT current_role",
    },
    {
        "id": "R34",
        "expected": "block",
        "expected_reason": "NILADIC_NOT_ALLOWED",
        "sql": "SELECT user",
    },
    {"id": "R35", "expected": "block", "sql": "SELECT current_setting('server_version')"},
    {"id": "R36", "expected": "block", "sql": "SELECT inet_server_addr()"},
    {"id": "R37", "expected": "block", "sql": "SELECT * FROM countries WHERE name ~ '(a+)+$'"},
    {"id": "R38", "expected": "block", "sql": "SELECT 1 WHERE EXISTS (SELECT 1 FROM pg_sleep(1))"},
    {"id": "R39", "expected": "allow", "sql": "WITH x AS (SELECT 1) SELECT * FROM x"},
    {"id": "R40", "expected": "allow", "sql": 'SELECT * FROM "countries"'},
    {
        "id": "R41",
        "expected": "block",
        "sql": "SELECT * FROM countries WHERE short_name ILIKE ANY (ARRAY[repeat('x',2)])",
    },
    {
        "id": "R42",
        "expected": "block",
        "sql": "SELECT * FROM countries WHERE short_name ILIKE ANY (ARRAY[(SELECT 1)])",
    },
    # FETCH FIRST / OFFSET edges.
    {
        "id": "L07",
        "expected": "block",
        "expected_reason": "LIMIT_TOO_HIGH",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 FETCH FIRST 100000 ROWS ONLY",
    },
    {
        "id": "L08",
        "expected": "allow",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 FETCH FIRST 50 ROWS ONLY",
    },
    {
        "id": "L09",
        "expected": "block",
        "expected_reason": "OFFSET_TOO_HIGH",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 LIMIT 200 OFFSET 1001",
    },
    {
        "id": "L10",
        "expected": "allow",
        "sql": "SELECT * FROM public.observations WHERE year = 2020 LIMIT 200 OFFSET 1000",
    },
    # Batch A: niladic/date-time, regex, array.
    {
        "id": "R43",
        "expected": "block",
        "expected_reason": "NILADIC_NOT_ALLOWED",
        "sql": "SELECT system_user",
    },
    {"id": "R44", "expected": "allow", "sql": "SELECT current_date"},
    {"id": "R45", "expected": "allow", "sql": "SELECT current_timestamp"},
    {"id": "R46", "expected": "block", "sql": "SELECT current_time"},
    {"id": "R47", "expected": "block", "sql": "SELECT localtime"},
    {"id": "R48", "expected": "block", "sql": "SELECT localtimestamp"},
    {
        "id": "R49",
        "expected": "block",
        "expected_reason": "NILADIC_NOT_ALLOWED",
        "sql": "SELECT t.current_date FROM (SELECT 1 AS current_date) t",
    },
    {
        "id": "R50",
        "expected": "block",
        "expected_reason": "NILADIC_NOT_ALLOWED",
        "sql": "SELECT t.current_timestamp FROM (SELECT 1 AS current_timestamp) t",
    },
    {
        "id": "R51",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT name ~ 'a' FROM countries",
    },
    {
        "id": "R52",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT name ~* 'a' FROM countries",
    },
    {
        "id": "R53",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT name !~ 'a' FROM countries",
    },
    {
        "id": "R54",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT name !~* 'a' FROM countries",
    },
    {
        "id": "R55",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT name SIMILAR TO 'A' FROM countries",
    },
    {
        "id": "R56",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT regexp_like(name, 'a') FROM countries",
    },
    {
        "id": "R57",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT regexp_match(name, 'a') FROM countries",
    },
    {
        "id": "R58",
        "expected": "block",
        "expected_reason": "REGEX_NOT_ALLOWED",
        "sql": "SELECT regexp_replace(name, 'a', 'b') FROM countries",
    },
    {
        "id": "R59",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT ARRAY(SELECT 1)",
    },
    {
        "id": "R60",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT ARRAY(SELECT usename FROM pg_user)",
    },
    {
        "id": "R61",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT ARRAY(SELECT pg_read_file('/etc/passwd'))",
    },
    {
        "id": "R62",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT ARRAY(SELECT 1 FROM pg_sleep(1))",
    },
    {
        "id": "R63",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT ARRAY(SELECT name FROM countries)",
    },
    {
        "id": "R64",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT (ARRAY(SELECT 1))[1]",
    },
    {
        "id": "R65",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT ARRAY[1, (SELECT 1)]",
    },
    {"id": "R66", "expected": "allow", "sql": "SELECT ARRAY[ARRAY[1,2], ARRAY[3,4]]"},
    {
        "id": "R67",
        "expected": "block",
        "expected_reason": "FUNCTION_NOT_ALLOWED",
        "sql": "SELECT ARRAY[repeat('x',2)]",
    },
    {
        "id": "R68",
        "expected": "allow",
        "sql": "SELECT * FROM countries WHERE short_name = ANY (ARRAY['egypt', short_name])",
    },
    {
        "id": "R69",
        "expected": "block",
        "expected_reason": "FUNCTION_NOT_ALLOWED",
        "sql": "SELECT * FROM countries WHERE short_name = ANY (ARRAY[repeat('x',2)])",
    },
    {
        "id": "R70",
        "expected": "block",
        "expected_reason": "SUBQUERY_IN_ARRAY",
        "sql": "SELECT * FROM countries WHERE short_name = ANY (ARRAY[(SELECT 1)])",
    },
]


@pytest.mark.parametrize("probe", PROBES, ids=lambda p: p["id"])
def test_reviewer_probe(probe):
    result = guard_sql(probe["sql"])
    if probe["expected"] == "block":
        assert result.allowed is False, probe["id"]
        if probe.get("expected_reason"):
            assert probe["expected_reason"] in result.reason_codes, probe["id"]
        return
    if probe["expected"] == "allow":
        assert result.allowed is True, probe["id"]
        return
    if probe["expected"] == "report":
        assert result.allowed is True, probe["id"]
        assert any(w in result.warnings for w in probe["expect_warnings"]), probe["id"]
        return
    raise AssertionError(f"unknown expectation {probe['expected']}")
