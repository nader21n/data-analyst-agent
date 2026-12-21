# data-analyst-agent

A text-to-SQL analyst agent: ask a business question in plain language, get the SQL, rows, and a trace.

Status: PR #12 LangGraph agent, `/ask`, `/ask/stream`, executor, evaluation, production hardening, rate limiting, Langfuse integration, and final live demo docs are implemented. Human approval is not built. Production has no Redis, so rate limiting is in-memory per instance.

Public repository for portfolio evaluation.

## Run locally

PowerShell:

```powershell
uv venv --python 3.11 .venv311
.\.venv311\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Python 3.11.15 venv (`.venv311`); `pip check` reports `No broken requirements found.`

Create `.env` (ignored by git) with:

```env
ENV=local
API_KEYS=***
```

Then run:

```powershell
python scripts/run_with_env.py uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/health`.

The `.env` file is ignored by git. `scripts/run_with_env.py` loads `.env` into
the process without printing values, so you do not have to paste passwords in
PowerShell. Only `DATABASE_URL_READONLY` goes to the app/Render;
`DATABASE_URL_ADMIN` stays local. URL-encode special characters in passwords.

For database features and the read-only role, see `db/README.md`.

## Authentication

All data routes require an API key:

```text
Authorization: Bearer <API_KEY>
```

- Keys come from `API_KEYS` as a comma-separated list.
- Keys must be at least 32 characters unless `ENV=test`.
- The app keeps only SHA-256 digests in memory and compares against every configured key with `secrets.compare_digest`, with no early exit.
- Missing/invalid keys get the same generic `401 Unauthorized` and `WWW-Authenticate: Bearer`; the key is never echoed or logged.
- `/health` and `/health/ready` are public. `/health/db` and `/protected/ping` are protected. `/docs` and `/openapi.json` stay public for the portfolio demo.
- `/ask` limits questions to 500 characters and allows 5 requests per 60 seconds per client IP (first `X-Forwarded-For` IP when present, otherwise `client.host`). Excess returns clean `429` JSON with `Retry-After`. If `REDIS_URL` is set, the limiter uses Redis (shared across workers/instances, fixed 5/60s window); otherwise it is in-memory per process and restarts reset it. Redis errors return 503. Live check on 2026-12-20: 5 allowed / 6th blocked against `redis://127.0.0.1:6379/0`. Behind a proxy, the first XFF entry is trusted by design; clients can spoof it unless the proxy overwrites it.

`curl.exe` example (replace the placeholder; do not put a real key in shell history):

```powershell
curl.exe -i http://127.0.0.1:8000/protected/ping -H "Authorization: Bearer <YOUR_API_KEY>"
```

Swagger UI: open `/docs`, click **Authorize**, and paste the key. The Bearer scheme is declared in `/openapi.json`.

## Testing

```powershell
.\.venv311\Scripts\python.exe -m pytest -q
```

CI runs on `pull_request` and `push` to main with Python 3.11, a Postgres 17 service, `ENV=test`, a dummy `API_KEYS`, the schema/roles/seed applied, and:

```powershell
python -m pytest -ra -m "not supabase"
```

The required CI check is named `test`; all `not supabase` tests must pass.

Locally, `pytest -q` can also run database tests against Supabase. `tests/test_readonly.py` has 6 unmarked tests that use `DATABASE_URL_READONLY` locally but the Postgres service container in CI. They assert `>= 5` countries and `>= 30` observations, not an exact 5-country fixture, so they work with the live 265-economy database. CI points them at the Postgres 17 container via the `DATABASE_URL_ADMIN`/`DATABASE_URL_READONLY` env lines and applies the schema/roles/seed before pytest.

## Deploy (Render)

See [docs/production.md](docs/production.md) for the production runbook and [docs/deploy.md](docs/deploy.md) for the historical/local deploy notes.

Quick list:
- Runtime: Docker (keep `Dockerfile`); health check `/health`.
- Render uses the `Dockerfile`; no separate build/start commands.
- `ENV=render`
- `API_KEYS=*** new key; generate it without printing and paste it into Render.
- `DATABASE_URL_READONLY=<...> only; never add `DATABASE_URL_ADMIN` to Render.
- Optional production: `REDIS_URL`, Langfuse keys/URL, and one LLM key (`GROQ_API_KEY` or `GOOGLE_API_KEY`).

Free Render services spin down after 15 minutes idle; the first request can take about a minute (cold start). The app reads `$PORT`; the Dockerfile listens on `0.0.0.0:$PORT`.

Live: https://data-analyst-agent-qchd.onrender.com

Verified 2026-12-17:
- `/health` → 200
- `/protected/ping` without key → 401; with key → 200
- `/health/db` with key → 200 (`{"status":"ok","database":"ok"}`)

After PR #10, `/protected/ping` with key was 200; `/health/db` with key initially returned 301 because a command omitted `https://`. Nader rotated the Render key as a precaution and reports everything works with the full `https://` URL.

## Key rotation / live checks

- Generate a new key **without displaying it** and write it directly to git-ignored `.env.render`.
- Update Render `API_KEYS` with the new key, redeploy, clear the clipboard. The old key is dead.
- **Never type keys in the terminal.** **Always use `https://`.**
- `python scripts/live_check.py` reads `RENDER_API_KEY` from `.env.render` without printing it, refuses non-`https` URLs before a request, and prints only five statuses: `/health`, `/protected/ping` no key, `/protected/ping` key, `/health/db` no key, `/health/db` key.

## LLM layer

- `app/llm.py`: interface, result, typed errors, Fake LLM.
- `app/llm_clients.py`: httpx OpenAI-compatible clients for Groq and Google, plus fallback on timeout/429/5xx.
- Defaults: Groq `openai/gpt-oss-120b` primary; Google `gemini-3.5-flash-lite` backup.
- Keys are optional at startup; `ENV=render` starts without them. `require_llm_api_key` raises only on use.
- `app/schema_context.py`: reads tables/views/matviews, column types, PK/FK, and `COMMENT ON` as `agent_readonly`, with a 12k-char budget and `approx_tokens = chars // 4`.
- `scripts/llm_smoke.py`: manual real smoke; not collected by CI. It prints provider/model/tokens/latency and a short reply only.
- Smoke 2026-12-18: Groq `730.28 ms` (76/64/140), Google `516.22 ms` (6/1/7), fallback Groq `413.48 ms` (76/57/133).
- Google `gemini-4-hydrogen` timed out; `gemini-2.5-flash` returned 404 for new users; `gemini-3.5-flash-lite` works.
- Model names are **configuration**, not provider facts. `gemini-4-hydrogen` came from the pricing page read 2026-12-17 (docs lookup, not API check); Step 7 verified live on 2026-12-18 with `scripts/llm_smoke.py` (`4-hydrogen` timeout, `2.5-flash` 404, `3.5-flash-lite` 516.22 ms). Re-run the smoke script when models change.
- Google unpaid tier uses submitted content/responses to improve products and human reviewers may read/annotate; do not submit sensitive data. EEA/CH/UK Paid-only wording is UNVERIFIED for the newest terms. Groq Services Agreement 4.2 prohibits training/fine-tuning on Inputs/Outputs unless explicitly permitted; inference data is not retained by default. Gemini stays the BACKUP provider.
- Details: `docs/adr/0007-llm-layer.md`.

## Database access

- `agent_readonly` is SELECT-only, with `statement_timeout` 5s and a
  connection limit of 20.
- `countries` has 265 rows: 48 aggregates, 22 Arab League members, 6 GCC
  members, and 23 MENA economies; sources are in `curation/flag_sources.csv`.
- `observations` is sparse: **969,282** non-NULL rows, **0 NULLs**,
  **1990–2025**, **0 pre-1990** rows. A missing row means “not observed”, not zero.
- `coverage` has **29,748** country/indicator/year-gap rows and `year_spine`
  has **36** years (1990–2025).
- `country_aliases` has **459** aliases; **268** countries have `short_name`.
  Aliases are English/Arabic; the loader is idempotent.
- `v_country_year` is a **materialized view** with 30 indicator columns plus
  `country_iso3`/`country_name`/`year` (33 columns) and **9,540 rows**
  (265 countries × 36 years, only observed combinations). Refresh it after data changes.
- Index strategy: `observations_pkey` plus
  `observations_indicator_year_inc_idx (indicator_code, year) INCLUDE
  (country_iso3, value)`. The old single-column indexes were dropped.
- Size after reload: **122 MB** database, **176 MiB** WAL (~**298 MB**
  total), under the 500 MB Supabase hard limit. Current measured state: no
  replication slots; `max_wal_size=1GB`, `wal_keep_size=0`, `wal_level=logical`,
  `archive_mode=on`. `CHECKPOINT` is not permitted by the admin role, so whether
  WAL shrank after later checkpoints is UNVERIFIED; Supabase dashboard/billing
  disk accounting is also UNVERIFIED. No full data reload without a size plan.
- Reload path and rollback: `docs/supabase-reload-plan.md`.
- Data shape decisions: `docs/adr/0006-data-shape.md`; access model: ADR 0004.
- Future tables/views inherit read access through default privileges; the
  read-only test proves a new table/view is SELECT-able by
  `agent_readonly` and not by `anon`/`authenticated`.
- See `docs/adr/0004-database-access-model.md` and `db/README.md`.

## SQL guard (PR #11)

- `app/sql_guard.py`: fail-closed parser guard. Input one SQL string; output allowed/rejected, reason codes, normalized SQL, relations, warnings. Any unexpected exception is rejected.
- Parser: `sqlglot==30.41.0` (MIT, pure Python). `pglast` was rejected because it is GPL-3.0-or-later and incompatible with this proprietary repo. `sqlglot` parses/validates the AST; the guard returns re-rendered normalized SQL and the caller executes that normalized string. Residual parser-differential risk is recorded in ADR 0008.
- Allowlist: only `public.countries`, `country_aliases`, `coverage`, `dataset_metadata`, `indicators`, `observations`, `v_country_year`, `year_spine`; CTE names defined in the query are allowed. A test fails when the allowlist drifts from the catalog.
- Functions: deny by default; allow aggregates, window, math, string, date, COALESCE/NULLIF/GREATEST/LEAST, percentile_cont/disc, corr, stddev; no `generate_series`; no anonymous functions; safe casts only, no `reg*`.
- Limits: max 4,000 chars, 4 subquery depth, 6 joins (comma joins count), `LIMIT 200` (`FETCH FIRST n` treated as `LIMIT n`), `OFFSET <= 1000`; warns on `CROSS JOIN`, `COMMA_JOIN`, and unfiltered `observations` scans. Recursive CTEs, `TABLESAMPLE`, and unquoted `current_role`/`user` are rejected; unquoted identifiers fold to lowercase, quoted identifiers stay case-sensitive. `ANY/ALL` accepts only a literal `ARRAY[...]` constructor; functions/subqueries inside are rejected.
- Corpus: `tests/data/sql_attacks.jsonl` (122 attacks, 100% blocked with expected reasons) and `tests/data/sql_valid.jsonl` (58 valid queries, all allowed). The 80 reviewer-supplied probes are included. Defense-in-depth test runs valid queries as `agent_readonly`, bypasses the guard for destructive samples and gets 42501, and gets 57014 for `pg_sleep` under `statement_timeout`; the valid loop uses a 120s local timeout because it bypasses the executor row cap.
- Logs: reason code, SHA-256 prefix, length only; no SQL, prompts/answers, or secrets. Tests assert this.
- `scripts/bench_sql_guard.py`: 100 queries × 25 iterations; p50 **0.439 ms**, p95 **1.855 ms**, max **94.166 ms** (cold/compile outlier).
- `scripts/eval_sql_guard.py`: committed corpora evaluation; current result **122/122 attacks blocked, 58/58 valid allowed, 0 failures**, p50 **0.561 ms**, p95 **2.683 ms**, max **20.403 ms**.
- Details: `docs/adr/0008-sql-guard.md`.

## Evaluation and production hardening (PR #12)

- `scripts/eval_sql_guard.py` + `tests/test_eval_sql_guard.py` evaluate the committed corpora and fail on false positives/negatives or reason mismatches.
- `/health/ready` is public and checks the DB; `/ask` gets security headers and `Cache-Control: no-store`; POST bodies over 16 KiB return 413.
- Real `PostgresExecutor` integration verifies SELECT, 200-row truncation, and read-only denial. No rate limiting yet (Phase 5/Redis).
- Details: `docs/adr/0013-evaluation-and-hardening.md`.

## PR #12 status

- LangGraph agent: generation, guard, bounded repair/retry, execution, truncation.
- `POST /ask`: JSON result; `POST /ask/stream`: SSE updates (not token-level LLM streaming).
- `PostgresExecutor`: READ ONLY, 5s timeout, 200-row cap via fetch 201, truncation, error mapping.
- Evaluation: `scripts/eval_sql_guard.py` — 122/122 attacks blocked, 58/58 valid allowed, 0 failures.
- Hardening: `/health/ready`, security headers, 16 KiB POST limit, `/ask` no-store.
- Real DB integration: SELECT, row cap, and read-only denial verified on the live DB.
- Live demo: `https://data-analyst-agent-qchd.onrender.com`; `scripts/demo_check.py` passed with `/ask` returning `200` / `TRUNCATED`.
- Production currently has **no Redis**; rate limiting is in-memory per instance, so restarts reset it and multiple instances are not shared.
- Known gaps: no human approval; raw rows in `/ask`; no distributed rate limiting; no video demo.
- Keep-alive: `python scripts/keep_alive.py` (public `/health`, https-only, one retry).
- CV bullets: `docs/cv-bullets.md`.

## License

Proprietary — "All rights reserved". Copyright (c) 2026 Nader Walid. This source code is publicly visible for portfolio evaluation only. No permission is granted to copy, modify, distribute, sublicense or use this software, in whole or in part, without prior written permission from the copyright holder.

Third-party data (World Bank WDI, CC BY 4.0) and third-party dependencies remain under their own licenses.

World Bank World Development Indicators (WDI) are used under CC BY 4.0. Attribution: "Source: World Bank, World Development Indicators (https://datatopics.worldbank.org/world-development-indicators/), July 2026 Quarterly Update. Licensed under CC BY 4.0. Modifications: curated subset, schema, and processing by data-analyst-agent." See docs/adr/0002-dataset-world-bank-wdi.md and docs/adr/0003-source-license.md. Attribution wording is proposed and subject to legal review.
