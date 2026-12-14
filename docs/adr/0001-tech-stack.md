# ADR 0001: Tech stack for data-analyst-agent

- Status: Accepted
- Date: 2026-12-14
- Deciders: Nader Walid

## Context

`data-analyst-agent` is a text-to-SQL analyst API: a user asks a business question in plain language, a LangGraph agent writes SQL, a guard validates it, and it runs against Supabase Postgres with a read-only role. The project must stay free, deploy on Render, and mirror real AI-engineer work. Phase 1 is a walking skeleton (FastAPI + Postgres + API-key auth + CI + Docker), not the agent yet.

Dataset: see ADR 0002 (World Bank WDI). The build records the exact release of the file actually downloaded in `dataset_metadata`. July 2026 is mentioned only as the release that first included 2025 national accounts and population data; whether a newer release exists is UNVERIFIED.

## Decision

- **Python 3.11** everywhere: local venv, CI (`setup-python@3.11`), Docker (`python:3.11-slim`), and `requires-python = ">=3.11,<3.12"` in `pyproject.toml`.
- **FastAPI** for the HTTP API: async, typed, OpenAPI docs, common for AI backends.
- **Pydantic + pydantic-settings** for config and models; fail fast when required env vars are missing.
- **Supabase Postgres 17.12** as the database (verified with `SHOW server_version`). The agent uses a read-only role (`agent_readonly`): SELECT only, no DDL/DML, `statement_timeout` ~5s. Admin/seed/role setup uses a separate admin URL. Local dev and CI use `postgres:17` images so the major version matches Supabase.
- The read-only role prevents writes and DDL, but it does **not** prevent expensive queries or reads of unintended tables. The SQL guard (SELECT-only, single statement, allowed tables, enforced LIMIT) and `statement_timeout` cover that.
- **LangGraph** later (Phase 2) for the agent workflow. Not in Phase 1.
- **Groq** main LLM, **Google AI Studio** backup. All LLM calls in `app/llm.py` so switching is one line.
- **Upstash Redis** (free) for cache and rate limiting (Phase 5).
- **Langfuse Cloud Hobby** for tracing (Phase 5), sampled because a trace is ~7 units and Hobby is 50K units/month.
- **Render free** web service (Docker): 512MB RAM, sleeps after 15 min idle, ~1 min wake-up.
- **pytest + ruff + GitHub Actions** for tests/CI. CI runs on `pull_request` and `push` to main with no secrets. DB tests use a `postgres:17` service container; Supabase-marked tests are skipped in CI.
- **Docker** multi-stage image, non-root, `$PORT`, healthcheck.

## Free-tier trade-offs

Free-tier notes below are from the project brief (checked 2026-12-14); Groq limits change often.

- Render free: cold start after idle (~1 min), 512MB RAM.
- Supabase free: 500MB, 2 projects, pauses after 7 days inactive (manual restore).
- Upstash free: 250MB, 500K commands/month.
- Langfuse Hobby: 50K units/month, 30-day retention; sampling required.
- GitHub Actions: public repos get free minutes; private repos may consume paid minutes. UNVERIFIED for this repo — check repo settings.

## Consequences

- The agent is read-only by DB role; a SQL bug cannot mutate data.
- The read-only role alone does not stop expensive queries or reads of unintended tables; the SQL guard and `statement_timeout` are required.
- Local dev uses docker-compose with `postgres:17`; CI uses a `postgres:17` service container, matching Supabase 17.12.
- PR numbers are assigned by GitHub at open time; Issues share the same counter, so do not open Issues. Put the task checklist in the PR description.

  | PR | What | Status |
  |---|---|---|
  | #1 | Project bootstrap | merged |
  | #2 | FastAPI skeleton + config + CI | merged (CI never ran on its page) |
  | #3 | CI fix | merged |
  | #4 | Finish PR #2 (complete the skeleton properly) | next |
  | #5 | DB schema + agent_readonly role + `/health/db` | pending |
  | #6 | WDI data pipeline | pending |
  | #7 | API-key auth | pending |
  | #8 | Dockerfile + Render deploy | pending |

- Supabase-marked tests run locally/manual, not in CI.
- Free tiers have cold-start/pause trade-offs; document them in deployment docs.

## Alternatives considered

- Local-only / no hosting: simpler, but no live demo.
- Paid hosting/DB: more reliable, but violates the free-only constraint.
- One DB role for app and agent: simpler, but loses the read-only safety boundary.
- Read-only role only: simpler, but it does not stop expensive queries or reads of unintended tables; the SQL guard and `statement_timeout` are still required.
