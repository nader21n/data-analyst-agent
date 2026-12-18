# ADR 0008: Fail-closed SQL guard for LLM-written SQL

- Status: Accepted (implemented 2026-12-18)
- Date: 2026-12-18
- Deciders: Nader Walid; reviewer
- Scope: pure parser-based guard (`app/sql_guard.py`), allowlists, corpora, defense-in-depth test, ADR. No agent, no `/ask`, no execution of model output in this PR.

## Context

An LLM may be asked to generate SQL. The guard must decide whether a query is safe to hand to a read-only data path. It is **not a sandbox** and never the only protection. The intended defense picture:

1. This guard (parser, allowlist, limits).
2. `agent_readonly` role (PR #5): no INSERT/UPDATE/DELETE/DDL/DCL.
3. `statement_timeout` 5s on the role/connection.
4. Row cap: `LIMIT 200` in the guard; the execution path must also cap rows when fetching (planned with the execution boundary, not this PR).
5. PR #12: execution inside a READ ONLY transaction with `SET LOCAL statement_timeout`.

The guard is fail-closed: any unexpected exception means rejected.

## Threat model (short and concrete)

LLM-written SQL can be wrong or tricked by prompt injection into:

- destructive statements: INSERT/UPDATE/DELETE/MERGE, CREATE/DROP/ALTER/TRUNCATE, COPY, GRANT/REVOKE, COMMENT, REFRESH, LOCK;
- multiple statements;
- data exfiltration beyond allowed tables: `pg_catalog`, `information_schema`, `auth`, `vault`, other schemas;
- resource exhaustion: huge joins, `pg_sleep`, `generate_series`, expensive aggregates/scan;
- side-effect or privileged functions: `set_config`, `pg_read_file`, `lo_import`, `dblink`, `COPY ... TO PROGRAM`;
- privilege tricks: `SET ROLE`, `SET`/`RESET`/`SHOW`, `PREPARE`/`EXECUTE`, `DO`, `CALL`, `LISTEN`, `VACUUM`;
- casts to `reg*`/catalog object types that can reach catalog objects;
- `EXPLAIN` / `EXPLAIN ANALYZE` (it executes), `SELECT INTO`, `FOR UPDATE`/`FOR SHARE`;
- data-modifying CTEs;
- comment/case/quoting/Unicode tricks, NUL/control/zero-width/homoglyph characters;
- prompt injection telling the model to emit any of the above.

Mapping to layers: the guard rejects syntax/statement/relation/function/limit/character risks; the role refuses writes/DDL/DCL; `statement_timeout` cancels long work; the row cap and READ ONLY transaction bound/fence execution; approval (PR #16) handles heavy queries. Prompt injection cannot be detected by the SQL parser; it must be handled by prompt/agent policy and the same guard.

## Parser choice: sqlglot, not pglast

Checked 2026-12-18 in `.venv311` (`sys.prefix = E:\AiEngineer\data-analyst-agent\.venv311`):

- `sqlglot` **30.41.0**, pure Python, **MIT**, wheel ~900 KB; no C extension.
- `pglast` **8.9**, PostgreSQL real parser, but **GPL-3.0-or-later**, Windows wheel 1.6 MB; this repo is proprietary ("All rights reserved"), so a GPL dependency is incompatible with the intended distribution.
- `sqlglot` parses/validates the AST and re-renders normalized SQL (`root.sql(dialect="postgres")`). The caller must execute the normalized string, not the original. This follows "execute what you validated".
- Residual parser-differential risk: `sqlglot` is not PostgreSQL's parser. A query could parse differently in sqlglot vs PostgreSQL. Mitigation: execute re-rendered SQL; keep the allowlist conservative; pglast remains an option if the project ever accepts GPL or uses a separate process/license review. ADR 0008 records this as a known limitation.
- `pglast` was used for comparison and has been uninstalled from `.venv311`; it is not in `requirements.txt` or the Docker image.

## Contract

`GuardResult(allowed, reason_codes, normalized_sql, relations_used, warnings)`.

Allowed: `allowed=True`, empty reason codes, normalized SQL, sorted base relations, warnings.
Rejected: `allowed=False`, one or more stable reason codes, `normalized_sql=None` (or no safe SQL), any collected relations/warnings for diagnostics.

Stable reason codes: `PARSE_ERROR`, `MULTIPLE_STATEMENTS`, `NOT_SELECT`, `DML_DDL_UTILITY`, `DATA_MODIFYING_CTE` (also `DML_DDL_UTILITY` for DML anywhere), `SELECT_INTO_NOT_ALLOWED`, `FOR_UPDATE_NOT_ALLOWED`, `EXPLAIN_NOT_ALLOWED` (currently `DML_DDL_UTILITY` for Command/EXPLAIN), `UTILITY_NOT_ALLOWED`, `RELATION_NOT_ALLOWED`, `RELATION_SCHEMA_NOT_ALLOWED`, `FUNCTION_NOT_ALLOWED`, `CAST_NOT_ALLOWED`, `QUERY_TOO_LONG`, `SUBQUERY_DEPTH_EXCEEDED`, `TOO_MANY_JOINS`, `LIMIT_TOO_HIGH`, `OFFSET_TOO_HIGH`, `RECURSIVE_NOT_ALLOWED`,
`SYNTAX_NOT_ALLOWED`, `NILADIC_NOT_ALLOWED`, `CONTROL_OR_ZERO_WIDTH`,
`HOMOGLYPH_OR_NON_ASCII`, `GUARD_ERROR`.

Rules:

- One statement; `SELECT`/`WITH...SELECT`/`VALUES`/`UNION` only. No DML/DDL/utility anywhere, including CTEs.
- Relation allowlist: `public.countries`, `public.country_aliases`, `public.coverage`, `public.dataset_metadata`, `public.indicators`, `public.observations`, `public.v_country_year`, `public.year_spine`. CTE names defined in the query are allowed; every other relation must be allowlisted. Schema must be `public` (or unqualified → public).
- Functions: deny by default; allow aggregates, window, math, string, date, COALESCE/NULLIF/GREATEST/LEAST, percentile_cont/disc, corr, stddev; no anonymous/generating functions. No `generate_series`; we have `year_spine`.
- Casts: safe scalar types only; reject `reg*`/catalog object casts.
- Limits: 4,000 chars, 4 subquery depth, 6 joins (comma joins count), `LIMIT 200` (`FETCH FIRST n` treated as `LIMIT n`), `OFFSET <= 1000`. Warn on `CROSS JOIN`, `COMMA_JOIN`, and unfiltered `observations` scans. `LIMIT > 200`, `OFFSET > 1000`, recursive CTEs, and `TABLESAMPLE` are rejected; the execution layer must still cap rows.
- `ANY`/`ALL` accepts only a literal `ARRAY[...]` constructor; functions/subqueries inside are rejected. Unquoted identifiers fold to lowercase before the allowlist; quoted identifiers stay case-sensitive. Unquoted `current_role`/`user` are rejected as niladic.
- Characters: reject NUL/control/zero-width and non-ASCII outside quoted literals (homoglyph/identifier trick). Arabic/English data inside literals is allowed.
- Fail closed on any exception.

## Corpora and results

- `tests/data/sql_attacks.jsonl`: 98 cases, each with expected reason code. **100% blocked** with expected reasons; 39 reviewer-supplied probes added.
- `tests/data/sql_valid.jsonl`: 54 realistic queries (joins, CTEs, window functions, YoY, percentiles, aliases, coverage, matview, Arabic/English literals, warnings). **54/54 allowed**; 13 reviewer-supplied probes added. The 52 reviewer probes are split 39 attacks / 13 valid.
- `test_allowlist_matches_catalog` fails if the allowlist drifts from the public catalog.
- `test_defense_in_depth_against_agent_readonly`: all valid queries execute as `agent_readonly`; destructive samples directly through the role get `42501`; `pg_sleep(5)` under `SET LOCAL statement_timeout='250ms'` gets `57014`.
- `test_logging_has_reason_hash_and_length_only`: logs contain reason, SHA-256 prefix, length; never SQL/secret.
- `test_mutation_stability`: case/whitespace/comment/quoted-column variants keep the same allowed decision.
- `scripts/bench_sql_guard.py`: 100 queries × 25 iterations; p50 **0.439 ms**, p95 **1.855 ms**, max **94.166 ms** (cold/compile outlier).

## Logging

`app/sql_guard.py` logs only `allowed`, reason code, SHA-256 prefix (12 hex), length, relation/warning counts. It never logs SQL, parameters, prompts, answers, or secrets. `GuardResult` contains no prompt/answer data.

## Known limitations

- Not a sandbox; semantic mistakes and expensive-but-allowed queries are bounded by limits/timeout, not correctness.
- `sqlglot` parser differential remains a residual risk; execute the normalized SQL, not the original; review before switching to another parser.
- Allowlist drift is tested against the catalog, but a new legitimate table may require a deliberate allowlist update.
- Heavy-query approval is PR #16; this PR only bounds/warns.
- Prompt injection is not detectable from SQL alone; prompt/agent policy remains necessary.
- `pglast` was GPL-3.0-or-later and is not used; it was uninstalled from the dev venv. If the project later accepts GPL, it is the stronger Postgres parser option.
- An AST node-type allowlist is a proposed fail-closed alternative (anything not allowed becomes `SYNTAX_NOT_ALLOWED`), but it is **not implemented**; Nader's decision is pending. It would need corpus/upgrade maintenance and must be tested against the 98/54 corpora.

## Deployment

- No new environment variables.
- New dependency: `sqlglot==30.41.0` (MIT, pure Python); no C build step.
- App still starts with no LLM/DB changes; the guard is not wired to an endpoint in this PR.
- Docker image size reported after the local build; compare with the previous ~333 MB.

## Verification

- `pytest tests/test_sql_guard.py`: passes with the expanded corpora (98 attacks + 54 valid).
- Full suite: **green** (including live Supabase counts after the current reload).
- Reviewer probes: **52 passed** (`tests/test_reviewer_probes.py`).
- `scripts/live_check.py`: 60s timeout + one retry, non-https refusal; live run 200/401/200/401/200.
- Docker build: success. Image size **347,265,496 bytes (~331.2 MiB)** vs previous `pr10` **333,205,356 bytes (~317.8 MiB)**; +**14,060,140 bytes (~13.4 MiB)**. Container `/health` 200 with `ENV=test` and no LLM keys.
- `ruff check`/`ruff format --check`: pass.
- `pip check` clean in `.venv311` with `env -u PYTHONPATH` and `sys.prefix` printed. `browser-harness` is not a project dependency; it lives in the Hermes runtime venv and appeared via `PYTHONPATH`.
- Secret scan of the diff: no keys/prompts/answers.
- Local Docker build/image size: recorded after build.

## Open questions / UNVERIFIED

- Confirm Render image size after adding `sqlglot` (expected small; pure Python).
- Whether the reviewer accepts the residual `sqlglot` parser-differential risk given the GPL rejection of `pglast`.
- Row-cap implementation in the execution path (PR #12) and approval workflow (PR #16).
- New legitimate relations/functions need deliberate allowlist updates.