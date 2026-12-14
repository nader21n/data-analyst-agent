# ADR ( Architecture Decision Record ) 0001: Tech stack for data-analyst-agent

- Status: Accepted
- Date: 2026-12-14
- Deciders: Nader Walid Saleh

## Context

`data-analyst-agent` is a text-to-SQL analyst API: a user asks a business question in plain language, a LangGraph agent writes SQL, a guard validates it, and it runs against Supabase Postgres with a read-only role. The project must stay free, deploy on Render, and mirror real AI-engineer work. Phase 1 is a walking skeleton (FastAPI + Postgres + API-key auth + CI + Docker), not the agent yet.

## Decision

- **Python 3.11** everywhere: local venv, CI (`setup-python@3.11`), Docker (`python:3.11-slim`), and `requires-python = ">=3.11,<3.12"` in `pyproject.toml`.
- **FastAPI** for the HTTP API: async, typed, OpenAPI docs, common for AI backends.
- **Pydantic + pydantic-settings** for config and models; fail fast when required env vars are missing.
- **Supabase Postgres** (free) as the database. The agent uses a read-only role (`agent_readonly`): SELECT only, no DDL/DML, `statement_timeout` ~5s. Admin/seed/role setup uses a separate admin URL.
- **LangGraph** later (Phase 2) for the agent workflow. Not in Phase 1.
- **Groq** main LLM, **Google AI Studio** backup. All LLM calls in `app/llm.py` so switching is one line.
- **Upstash Redis** (free) for cache and rate limiting (Phase 5).
- **Langfuse Cloud Hobby** for tracing (Phase 5), sampled because a trace is ~7 units and Hobby is 50K units/month.
- **Render free** web service (Docker): 512MB RAM, sleeps after 15 min idle, ~1 min wake-up.
- **pytest + ruff + GitHub Actions** for tests/CI. CI runs on `pull_request` and `push` to main with no secrets. DB tests use a Postgres service container; Supabase-marked tests are skipped in CI.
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
- Local dev uses docker-compose Postgres; CI uses a service container with the same schema/seed/roles.
- Supabase-marked tests run locally/manual, not in CI.
- Free tiers have cold-start/pause trade-offs; document them in deployment docs.

## Alternatives considered

- Local-only / no hosting: simpler, but no live demo.
- Paid hosting/DB: more reliable, but violates the free-only constraint.
- One DB role for app and agent: simpler, but loses the read-only safety boundary.
