# data-analyst-agent

A text-to-SQL analyst agent: ask a business question in plain language, get the SQL, rows, and a trace.

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![License](https://img.shields.io/badge/License-Proprietary-lightgrey)

**Status:** PR #16 (SSE + approval) and PR #17 (test isolation) are merged. The live deployment works with an API key. This is a portfolio-grade agent, not a multi-tenant production service.

**Live:** [Open API docs](https://data-analyst-agent-qchd.onrender.com/docs) · [Repository](https://github.com/nader21n/data-analyst-agent)

**Why it exists.** A natural-language interface to data is only useful when the SQL is safe, the results are inspectable, and the cost/complexity of heavy queries is visible. This project combines a deterministic SQL guard, a read-only database role, a LangGraph agent, and an approval step for expensive queries — with measured behavior instead of claims.

## Table of contents

- [Why it exists](#why-it-exists)
- [Live and API docs](#live-and-api-docs)
- [Architecture](#architecture)
- [Features](#features)
- [Quickstart](#quickstart)
- [API](#api)
- [Streaming and approval](#streaming-and-approval)
- [Evaluation](#evaluation)
- [Database and data](#database-and-data)
- [SQL guard](#sql-guard)
- [Deployment](#deployment)
- [Testing](#testing)
- [Project layout](#project-layout)
- [Design decisions and trade-offs](#design-decisions-and-trade-offs)
- [Limitations](#limitations)
- [License](#license)

## Live and API docs

- Base URL: `https://data-analyst-agent-qchd.onrender.com`
- Swagger UI: `/docs`
- OpenAPI: `/openapi.json`
- Public health: `/health`
- Protected checks: `/protected/ping`, `/health/db`
- `/docs` and `/openapi.json` stay public for the portfolio demo.

All data routes require an API key:

```text
Authorization: Bearer <API_KEY>
```

Keys come from `API_KEYS` as a comma-separated list. They must be at least 32 characters unless `ENV=test`. The app keeps only SHA-256 digests in memory and compares against every configured key with `secrets.compare_digest`, without early exit. Missing/invalid keys return the same generic `401 Unauthorized` with `WWW-Authenticate: Bearer`; the key is never echoed or logged.

In production, send keys only over HTTPS. Rotate by changing `API_KEYS` and redeploying. There is one shared key, no identity/per-user revocation, and no rate limiting until Redis-backed rate limiting is enabled.

## Architecture

![data-analyst-agent architecture diagram](docs/architecture.svg)

The diagram shows the request path: client -> FastAPI -> LangGraph -> SQL guard -> read-only Postgres, with optional approval and Redis for heavy queries.

```text
Client (Swagger / SSE)
  |
  v
FastAPI
  |-- POST /ask          (JSON, no approval gate)
  |-- POST /ask/stream   (SSE, approval for heavy SQL)
  |
  v
LangGraph agent
  |-- generate -> repair -> normalize
  |-- SQL guard (sqlglot, fail-closed)
  |-- execute (Postgres agent_readonly, READ ONLY, timeout, row cap)
  `-- optional approval for heavy SQL
         |
         +--> Redis (optional, for multi-instance pending state)
         |
         v
SSE: start, sql, approval_required, rows, done/error
```

Request flow:

1. The agent generates SQL, repairs it if the guard rejects it, and re-normalizes the final SQL.
2. The SQL guard parses the SQL, checks the allowlist, functions, limits, and warnings. If rejected, the agent repairs up to the configured limit.
3. Only the normalized SQL returned by the guard is executed.
4. The database role is read-only, runs in a `READ ONLY` transaction, and has a statement timeout and row cap.
5. `/ask/stream` emits phase events instead of LLM tokens. Heavy SQL pauses before execution and returns an opaque `approval_id`; approval is a cost confirmation, not authorization.

> **Approval is a cost confirmation step, not authorization.** The same API key that requests the query can approve it. `POST /ask` has no approval gate and can execute after the SQL guard; `/ask/stream` only adds a pre-execution pause for heavy SQL. The security boundary is the SQL guard, read-only role, `READ ONLY` transaction, statement timeout, and row cap. Approval does not replace any of those.

## Features

- **Deterministic SQL guard** with `sqlglot`, fail-closed behavior, reason codes, and normalized SQL execution.
- **Read-only database path**: `agent_readonly`, `READ ONLY` transaction, statement timeout, and row cap.
- **LangGraph agent** with generation, repair, normalization, guard, and execution nodes.
- **SSE streaming** with phase events (`start`, `sql`, `approval_required`, `rows`, `done`).
- **Heavy-query approval** with SQL hash + principal/request hash + question hash; no question text stored.
- **Re-guard before execution** after approval; hash mismatch or guard rejection executes nothing.
- **Concurrency cap of 2** for `/ask` and `/ask/stream`; heavy streams release the slot while waiting.
- **Pending-approval limits** (global/per-key), cleanup, and cancellation on disconnect/stream cancellation.
- **Optional Redis** for multi-instance pending approvals and rate limiting.
- **Measured guard benchmark** and heavy-rule analysis.
- **Tests** for binding, tampering, concurrency, cleanup, disconnect, and approval flows.

## Quickstart

Prerequisites: Python 3.11, PostgreSQL 17 with the schema/roles/seed applied, a Supabase read-only DSN, and an optional Groq key. `DATABASE_URL_ADMIN` stays local; only `DATABASE_URL_READONLY` goes to the app.

### 1. Environment

PowerShell:

```powershell
python -m venv .venv311
.\.venv311\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create `.env` (ignored by git):

```env
ENV=local
API_KEYS=*** key>
DATABASE_URL_READONLY=<read-only DSN>
GROQ_API_KEY=*** optional>
```

`DATABASE_URL_ADMIN` is for local migrations/seed only. URL-encode special characters in passwords. `scripts/run_with_env.py` loads `.env` into the process without printing values.

### 2. Run

```powershell
python scripts/run_with_env.py uvicorn app.main:app --reload
```

Open:

- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8000/docs`

For database setup and the read-only role, see `db/README.md` and `docs/adr/0004-database-access-model.md`.

### 3. Smoke test

```powershell
curl.exe -i http://127.0.0.1:8000/protected/ping -H "Authorization: Bearer <YOUR_API_KEY>"
```

Do not put a real key in shell history; use a placeholder or a git-ignored env file.

## API

| Endpoint | Purpose | Auth | Notes |
|---|---|---|---|
| `POST /ask` | Ask a question, run the agent, return JSON | Bearer | No approval gate; executes after the SQL guard |
| `POST /ask/stream` | Stream phase events over SSE | Bearer | Heavy SQL may pause for approval |
| `POST /approvals/{approval_id}/approve` | Approve a pending heavy query | Bearer | Re-checks hash and re-runs the guard |
| `POST /approvals/{approval_id}/deny` | Deny a pending heavy query | Bearer | No execution |
| `GET /health` | Public health | No | Returns `{"status":"ok"}` |
| `GET /protected/ping` | Auth smoke check | Bearer | 401 without key, 200 with key |
| `GET /health/db` | Database health | Bearer | 200 when read-only DB is reachable |

`/ask` returns a JSON `AskResponse` with the actual fields:

`status`, `cached`, `sql`, `rows`, `truncated`, `refusal_reason`, `repairs`, `error`.

`status` comes from the pipeline (`OK`, `TRUNCATED`, `GUARD_REFUSED`, `EXECUTION_ERROR`, etc.); it is not forced into a normalized lowercase enum. `truncated` is a flag; `refusal_reason` carries guard/repair reasons; `error` carries execution errors.

`/ask/stream` emits SSE events: `start`, `sql`, `approval_required`, `rows`, `done`, and error/denied states. Approval IDs are opaque and one-time; unknown/expired/terminal approvals return 404/410/409 respectively and never resume execution.

Pending limits return `429` + `Retry-After: 1` at entry when the limit is reached; a mid-stream limit emits `PENDING_APPROVALS` without executing. The concurrency cap returns `503` + `Retry-After: 1` when no slot is available.

## Streaming and approval

`POST /ask/stream` emits phase events (`start`, `sql`, `approval_required`, `rows`, `done`) instead of LLM tokens. Heavy SQL pauses before execution and returns an opaque `approval_id`; the client calls `POST /approvals/{approval_id}/approve` or `/deny` with the same bearer auth. Denied/expired streams do not execute.

Approval records store normalized SQL, its SHA-256, the SHA-256 of the requesting principal/request id, and a question hash; they do not store the question text. On approve, the SQL hash is re-checked with constant-time comparison, the guard is re-run, and only SQL that passes the fresh guard is executed. If the hash or guard check fails, nothing executes.

Privacy: pending SQL and hashes live in the store until TTL/expiry. If Redis is hosted by a third party (for example Upstash), that provider can see the stored SQL/hashes during the TTL.

`/ask` and `/ask/stream` share a concurrency cap of 2. Heavy streams release the agent slot while waiting and reacquire it before execution. Pending approvals have configurable global/per-key limits and are canceled on disconnect/stream cancellation.

## Evaluation

### SQL guard

- `tests/data/sql_attacks.jsonl`: 98 attacks, 100% blocked with expected reasons.
- `tests/data/sql_valid.jsonl`: 58 valid queries, all allowed.
- Benchmark: 100 queries × 25 iterations; p50 **0.439 ms**, p95 **1.855 ms**, max **94.166 ms** (cold/compile outlier).
- Defense-in-depth checks run valid queries as `agent_readonly`, bypass the guard for destructive samples, and expect `42501`; `pg_sleep` is expected to hit `57014` under the statement timeout.

### Heavy detection

- Valid corpus: **24/58 = 41.4%** heavy.
- Dev gold SQLs: **2/18 = 11.1%** heavy.
- Combined: **26/76 = 34.2%**.
- `EXPLAIN` costs were measured for all 76 valid queries, but cost alone was not adopted as a replacement: heavy min **0.2**, light max **17508.72**, and a cost threshold of 100 gave 18 TP / 12 FP / 8 FN. The deterministic detector remains the gate.

### Approval and concurrency

- Real Redis tests: SQL tamper returns `APPROVAL_HASH_MISMATCH`; SQL + hash tamper returns `GUARD_REFUSED`; no execution.
- Pending memory: approximately **563.1 bytes** per pending approval (`tracemalloc`, 50 pending).
- Concurrency cap: 2; excess returns `503` + `Retry-After: 1`.
- Pending limits: global/per-key; excess returns `429` + `Retry-After: 1`.
- Disconnect/stream cancellation cancels the pending approval; cleanup runs periodically.

### Test status

CI runs on `pull_request` and `push` to main with Python 3.11, a Postgres 17 service, `ENV=test`, a dummy `API_KEYS`, the schema/roles/seed applied, and:

```powershell
python -m pytest -ra -m "not supabase"
```

The required CI check is named `test`; all `not supabase` tests must pass. Locally, `pytest -q` can also run database tests against Supabase; `tests/test_readonly.py` has 6 unmarked tests that use `DATABASE_URL_READONLY` locally but the Postgres service container in CI. They assert `>= 5` countries and `>= 30` observations, not an exact 5-country fixture, so they work with the live 265-economy database.

## Database and data

- `agent_readonly` is SELECT-only, with `statement_timeout` 5s and a connection limit of 20.
- `countries` has **265** rows: 48 aggregates, 22 Arab League members, 6 GCC members, and 23 MENA economies; sources are in `curation/flag_sources.csv`.
- `observations` is sparse: **969,272** non-NULL rows, **0 NULLs**, **1990–2025**, **0 pre-1990** rows. A missing row means “not observed”, not zero.
- The dataset has **122** indicators.
- `coverage` has **29,748** country/indicator/year-gap rows; `year_spine` has **36** years (1990–2025).
- `country_aliases` has **459** aliases; **268** countries have `short_name`. Aliases are English/Arabic; the loader is idempotent.
- `v_country_year` is a materialized view with 30 indicator columns plus `country_iso3`/`country_name`/`year` (33 columns) and **9,540** rows (265 countries × 36 years, only observed combinations). Refresh it after data changes.
- Index strategy: `observations_pkey` plus `observations_indicator_year_inc_idx (indicator_code, year) INCLUDE (country_iso3, value)`. The old single-column indexes were dropped.
- Reload path and rollback: `docs/supabase-reload-plan.md`.
- Data shape decisions: `docs/adr/0006-data-shape.md`; access model: ADR 0004.
- Future tables/views inherit read access through default privileges; the read-only test proves a new table/view is SELECT-able by `agent_readonly` and not by `anon`/`authenticated`.

See `docs/adr/0004-database-access-model.md` and `db/README.md`.

## SQL guard

- `app/sql_guard.py`: fail-closed parser guard. Input one SQL string; output allowed/rejected, reason codes, normalized SQL, relations, warnings. Any unexpected exception is rejected.
- Parser: `sqlglot` (MIT, pure Python). `pglast` was rejected because it is GPL-3.0-or-later and incompatible with this proprietary repo. `sqlglot` parses/validates the AST; the guard returns re-rendered normalized SQL and the caller executes that normalized string. Residual parser-differential risk is recorded in ADR 0008.
- Allowlist: only `public.countries`, `country_aliases`, `coverage`, `dataset_metadata`, `indicators`, `observations`, `v_country_year`, `year_spine`; CTE names defined in the query are allowed. A test fails when the allowlist drifts from the catalog.
- Functions: deny by default; allow aggregates, window, math, string, date, COALESCE/NULLIF/GREATEST/LEAST, percentile_cont/disc, corr, stddev; no `generate_series`; no anonymous functions; safe casts only, no `reg*`.
- Limits: max 4,000 chars, 4 subquery depth, 6 joins (comma joins count), `LIMIT 200` (`FETCH FIRST n` treated as `LIMIT n`), `OFFSET <= 1000`; warns on `CROSS JOIN`, `COMMA_JOIN`, and unfiltered `observations` scans. Recursive CTEs, `TABLESAMPLE`, and unquoted `current_role`/`user` are rejected; unquoted identifiers fold to lowercase, quoted identifiers stay case-sensitive. `ANY/ALL` accepts only a literal `ARRAY[...]` constructor; functions/subqueries inside are rejected.
- Logs: reason code, SHA-256 prefix, length only; no SQL, prompts/answers, or secrets. Tests assert this.
- `scripts/bench_sql_guard.py`: benchmark described above.
- Details: `docs/adr/0008-sql-guard.md`.

## Deployment

Runtime: Docker; health check: `/health`.

Environment variables for Render:

- `ENV=render`
- `API_KEYS=<new key>` — generate without printing; paste directly into Render.
- `DATABASE_URL_READONLY=<read-only DSN>` — never add `DATABASE_URL_ADMIN` to Render.
- Optional: `REDIS_URL` + `APPROVAL_BACKEND=redis` for multi-instance pending approvals and Redis rate limiting.
- Optional: `GROQ_API_KEY` / `GOOGLE_API_KEY` for the LLM path; without a key, the app can start but `/ask` cannot generate SQL.

Free Render services spin down after 15 minutes idle; the first request can take about a minute (cold start). The app reads `$PORT`; the Dockerfile listens on `0.0.0.0:$PORT`.

Live: `https://data-analyst-agent-qchd.onrender.com` — verified with an API key on 2026-12-30.

Key rotation:

- Generate a new key **without displaying it** and write it directly to git-ignored `.env.render`.
- Update Render `API_KEYS`, redeploy, clear the clipboard. The old key is dead.
- Never type keys in the terminal. Always use `https://`.
- `scripts/live_check.py` reads `RENDER_API_KEY` from `.env.render`, refuses non-`https` URLs, and prints five statuses: `/health`, `/protected/ping` no key, `/protected/ping` key, `/health/db` no key, `/health/db` key.
- `scripts/live_sse_check.py` exercises `/ask/stream` and approval; use a heavy aggregation question.

## Testing

```powershell
.\.venv311\Scripts\python.exe -m pytest -m "not supabase" -q
```

The full suite can run Supabase-backed tests locally; CI excludes them and uses a Postgres 17 service. The required CI check is `test`.

Test areas: SQL guard, data shape, API/auth/rate limits, approval binding/tamper, Redis approval, concurrency cap, pending limits, disconnect cancellation, cleanup, and cache isolation.

## Project layout

```text
app/
  agent/
    api.py            /ask, /ask/stream, AskResponse, approval flow
    graph.py          LangGraph flow
    nodes.py          generate/repair/execute/guard/refuse/answer
    heavy.py          heavy SQL detection
    executor.py       executor protocol/results
  approval_redis.py   Redis approval store + hashes/TTL
  approval_router.py  approve/deny endpoints
  approvals.py        approval store protocol + memory store
  cache.py            Redis/Null ask cache
  config.py           settings/validation
  db.py               read-only pool/schema access
  postgres_executor.py
  rate_limit.py       in-memory/Redis rate limiting
  sql_guard.py        fail-closed SQL guard
  sse.py              SSE event helper
db/                   schema, roles, seed/read-only setup
docs/
  adr/                architecture decisions (0002-0011)
  approval-flow.md    approval semantics/live checks
  deploy.md           deployment notes
  production-approval-runbook.md
scripts/
  bench_sql_guard.py
  llm_smoke.py
  live_check.py       five live health checks
  live_sse_check.py   /ask/stream + approval
  real_redis_tamper_check.py
  approval_multi_instance_check.py
tests/
  test_sql_guard.py, test_agent_api.py, test_approval_*.py,
  test_heavy_sql.py, test_sse_stream.py, ...
data/sql_attacks.jsonl, data/sql_valid.jsonl
```

## Design decisions and trade-offs

- **SQL guard before execution, normalized SQL only.** The guard is a parser/allowlist layer, not a substitute for the database role. `sqlglot` was chosen over GPL `pglast` for license compatibility.
- **Approval is a cost confirmation, not authorization.** `/ask` has no approval gate. Approval adds a pre-execution pause for heavy SQL; the security layers remain the guard, read-only role, `READ ONLY` transaction, timeout, and row cap.
- **Approval hashes, not question text.** The store stores SQL hash, principal/request hash, and question hash. Pending SQL/hashes still exist in the store/provider until TTL.
- **Memory store by default; Redis for multi-instance.** Memory is simpler for a single instance but loses pending approvals on restart/spin-down.
- **Deterministic heavy detector first; EXPLAIN cost as evidence.** The detector is predictable and testable; cost alone had false positives/negatives on the measured corpus.
- **Concurrency cap 2 and pending limits** protect the database and the agent; excess gets 503/429 with `Retry-After`.
- **Test isolation for the Redis cache.** The schema-context test now overrides `get_cache` with `NullCache` so a cached response cannot make `llm.calls` empty.

## Limitations

- Shared API key, no per-user identity or fine-grained revocation.
- `/ask` has no approval gate; approval is not a security boundary.
- Memory approval store loses pending approvals on restart/spin-down; use Redis for multi-instance.
- Heavy detector flags 41.4% of the valid corpus; approval cost is intentional for expensive queries.
- SSE emits phase events, not LLM token streaming in v1.
- Free-tier cold starts and model/rate limits are outside the app's control.
- No multi-user/multi-tenant isolation; no demo video is included.

## License

Proprietary — “All rights reserved”. Copyright (c) 2026 Nader Walid. This source code is publicly visible for portfolio evaluation only. No permission is granted to copy, modify, distribute, sublicense or use this software, in whole or in part, without prior written permission from the copyright holder.

Third-party data (World Bank WDI, CC BY 4.0) and third-party dependencies remain under their own licenses.

World Bank World Development Indicators (WDI) are used under CC BY 4.0. Attribution: “Source: World Bank, World Development Indicators (https://datatopics.worldbank.org/world-development-indicators/), July 2026 Quarterly Update. Licensed under CC BY 4.0. Modifications: curated subset, schema, and processing by data-analyst-agent.” See `docs/adr/0002-dataset-world-bank-wdi.md` and `docs/adr/0003-source-license.md`. Attribution wording is proposed and subject to legal review.