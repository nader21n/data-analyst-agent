# data-analyst-agent

A text-to-SQL analyst agent: ask a business question in plain language, get the SQL, rows, and a trace.

Status: PR #9 data shape is implemented; the LangGraph agent is not built yet.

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
- `/health` is public. `/health/db` and `/protected/ping` are protected. `/docs` and `/openapi.json` stay public for the portfolio demo.
- In production, send keys only over HTTPS. Rotate by changing `API_KEYS` and redeploying; there is one shared key, no identity/per-user revocation, and no rate limiting until Phase 5 (Redis).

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

See [docs/deploy.md](docs/deploy.md) for the full Render setup.

Quick list:
- Runtime: Docker; health check: `/health`.
- `ENV=render`
- `API_KEYS=*** new key; generate it without printing and paste it into Render.
- `DATABASE_URL_READONLY=<DATABASE_URL_READONLY> only; never add `DATABASE_URL_ADMIN` to Render.

Free Render services spin down after 15 minutes idle; the first request can take about a minute (cold start). The app reads `$PORT`; the Dockerfile listens on `0.0.0.0:$PORT`.

Live: https://data-analyst-agent-qchd.onrender.com

Verified 2026-12-17:
- `/health` → 200
- `/protected/ping` without key → 401; with key → 200
- `/health/db` with key → 200 (`{"status":"ok","database":"ok"}`)

## LLM layer

- `app/llm.py`: interface, result, typed errors, Fake LLM.
- `app/llm_clients.py`: httpx OpenAI-compatible clients for Groq and Google, plus fallback on timeout/429/5xx.
- Defaults: Groq `openai/gpt-oss-120b` primary; Google `gemini-3.5-flash-lite` backup.
- Keys are optional at startup; `ENV=render` starts without them. `require_llm_api_key` raises only on use.
- `app/schema_context.py`: reads tables/views/matviews, column types, PK/FK, and `COMMENT ON` as `agent_readonly`, with a 12k-char budget and `approx_tokens = chars // 4`.
- `scripts/llm_smoke.py`: manual real smoke; not collected by CI. It prints provider/model/tokens/latency and a short reply only.
- Smoke 2026-12-18: Groq `730.28 ms` (76/64/140), Google `516.22 ms` (6/1/7), fallback Groq `413.48 ms` (76/57/133).
- Google `gemini-4-hydrogen` timed out; `gemini-2.5-flash` returned 404 for new users; `gemini-3.5-flash-lite` works.
- Details: `docs/adr/0007-llm-layer.md`.

## Database access

- `agent_readonly` is SELECT-only, with `statement_timeout` 5s and a
  connection limit of 20.
- `countries` has 265 rows: 48 aggregates, 22 Arab League members, 6 GCC
  members, and 23 MENA economies; sources are in `curation/flag_sources.csv`.
- `observations` is sparse: **969,272** non-NULL rows, **0 NULLs**,
  **1990–2025**, **0 pre-1990** rows. A missing row means “not observed”, not zero.
- `coverage` has **29,743** country/indicator/year-gap rows and `year_spine`
  has **36** years (1990–2025).
- `country_aliases` has **456** aliases; **265** countries have `short_name`.
  Aliases are English/Arabic; the loader is idempotent.
- `v_country_year` is a **materialized view** with 30 indicator columns plus
  `country_iso3`/`country_name`/`year` (33 columns) and **9,540 rows**
  (265 countries × 36 years, only observed combinations). Refresh it after data changes.
- Index strategy: `observations_pkey` plus
  `observations_indicator_year_inc_idx (indicator_code, year) INCLUDE
  (country_iso3, value)`. The old single-column indexes were dropped.
- Size after reload: **122 MB** database, **240 MB** WAL (~**362 MB** total),
  under the 500 MB Supabase limit.
- Reload path and rollback: `docs/supabase-reload-plan.md`.
- Data shape decisions: `docs/adr/0006-data-shape.md`; access model: ADR 0004.
- Future tables/views inherit read access through default privileges; the
  read-only test proves a new table/view is SELECT-able by
  `agent_readonly` and not by `anon`/`authenticated`.
- See `docs/adr/0004-database-access-model.md` and `db/README.md`.

## License

Proprietary — "All rights reserved". Copyright (c) 2026 Nader Walid. This source code is publicly visible for portfolio evaluation only. No permission is granted to copy, modify, distribute, sublicense or use this software, in whole or in part, without prior written permission from the copyright holder.

Third-party data (World Bank WDI, CC BY 4.0) and third-party dependencies remain under their own licenses.

World Bank World Development Indicators (WDI) are used under CC BY 4.0. Attribution: "Source: World Bank, World Development Indicators (https://datatopics.worldbank.org/world-development-indicators/), July 2026 Quarterly Update. Licensed under CC BY 4.0. Modifications: curated subset, schema, and processing by data-analyst-agent." See docs/adr/0002-dataset-world-bank-wdi.md and docs/adr/0003-source-license.md. Attribution wording is proposed and subject to legal review.
