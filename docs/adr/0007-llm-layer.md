# ADR 0007: LLM layer — Groq primary / Google backup

- Status: Accepted (implemented 2026-12-18)
- Date: 2026-12-18
- Deciders: Nader Walid; reviewer
- Scope: LLM config/interface/clients/Fake LLM/schema context builder/manual smoke. No agent, no `/ask`, no model-output SQL execution in this PR.

## Context

The app needs a real LLM path for future SQL generation, but PR #10 must not start exposing an agent. The live Render service has no LLM keys, so settings must be optional and the app must start with `ENV=render` without keys.

Provider facts checked from official pages on 2026-12-17:

- Groq:
  - OpenAI-compatible base URL: `https://api.groq.com/openai/v1`.
  - `openai/gpt-oss-120b`: 131k context, 65,536 max completion, ~500 tok/s.
  - `openai/gpt-oss-20b`: 131k context, 65,536 max completion, ~1000 tok/s.
  - Official rate-limit page shows 10 RPM / 100 RPD / 8K TPM / 200K TPD for gpt-oss; model page shows Developer-plan 1K RPM / 250K TPM. Exact account limits are in Groq Console/headers; do not hardcode.
  - Structured outputs: `json_schema`/`strict: true` on gpt-oss-20b/120b and qwen3.8-27b; `json_object` is JSON-only, not schema-guaranteed.
  - Data: inference data not retained by default; retention only for batch/fine-tuning or reliability/abuse (up to 30 days); ZDR available.
- Google AI Studio / Gemini:
  - OpenAI-compatible base URL: `https://generativelanguage.googleapis.com/v1beta/openai`.
  - Free general-purpose model at check time was `gemini-4-hydrogen`; however smoke on 2026-12-18 timed out at 20s and 60s.
  - `gemini-2.5-flash` returned 404: "no longer available to new users"; Google recommended `gemini-3.5-flash-lite`.
  - `gemini-3.5-flash-lite` worked: `516 ms`, prompt=6, completion=1, total=7.
  - Model names are **configuration**, not provider facts. `gemini-4-hydrogen` came from the Google Gemini API pricing page read on **2026-12-17**; that was a docs lookup, not an API/availability check. Step 7 verified live on **2026-12-18** with `scripts/llm_smoke.py`: `gemini-4-hydrogen` timed out at 20s and 60s; `gemini-2.5-flash` returned 404 (not available to new users); `gemini-3.5-flash-lite` worked (516.22 ms, 6/1/7). Re-run `scripts/llm_smoke.py` when models/limits change.
    - Google free content may be used to improve products for some models; paid does not. **Gemini stays the BACKUP provider.**
    - Google Terms (Gemini API Additional Terms, effective 2026-03-23): Unpaid Services use submitted content and responses to provide/improve/develop products and ML; **human reviewers may read/annotate/process**; do not submit sensitive/confidential/personal data. One version says EEA/Switzerland/UK users get Paid Services data terms even on unpaid quota; **UNVERIFIED whether the newest version keeps this**.
    - Groq (Groq Services Agreement 4.2, read 2026-12-18): Groq is not permitted to use Inputs/Outputs for training/fine-tuning unless explicitly granted permission/instructed. Inference data is not retained by default; retained only for retention-required features or reliability/abuse (up to 30 days); ZDR available. Source: `https://console.groq.com/docs/legal/services-agreement` and `https://console.groq.com/docs/your-data`.
    - Google free-tier RPM/RPD/TPM is project/model-specific; the published page does not give a single Hydrogen table. Do not hardcode.

## Decision

1. Use one `httpx`-based OpenAI-compatible client per provider, not official SDKs, to keep the Render image small and tests mockable.
2. Primary: Groq `openai/gpt-oss-120b`. Backup: Google `gemini-3.5-flash-lite`.
3. Fallback on timeout, 429, or 5xx; no fallback on 401/403/400. Retries/backoff/caching are PR #14, not here.
4. Settings are optional. The app starts with `ENV=render` and no keys. `require_llm_api_key` raises `LLMNotConfigured` only when a provider is used without a key.
5. `LLMResult` includes text/provider/model/prompt/completion tokens/latency. `FakeLLM` is deterministic and records calls.
6. Typed errors: not configured, timeout, rate limit, auth, bad response. `LLMBadResponseError` carries status code.
7. Logging: provider/model/attempt/status/tokens/latency only. No keys, prompts, answers, or `Authorization` headers.
8. Schema context reads tables/views/matviews, column types, PK/FK, and `COMMENT ON` text as `agent_readonly`, with a 12k-char budget and `approx_tokens = chars // 4`.
9. Smoke script is manual (`scripts/llm_smoke.py`), not CI; it prints a short reply, tokens, and latency only.

## Consequences

- Fewer dependencies than official SDKs; easy `httpx.MockTransport` tests.
- Fallback verified: bad Groq base URL → Groq backup in ~331–413 ms.
- Google `gemini-3.5-flash-lite` is the current working model; `gemini-4-hydrogen` timed out and `gemini-2.5-flash` is 404 for new users. Re-check model availability if the provider changes the catalog.
- Google unpaid-tier data-use is VERIFIED from the 2026-03-23 terms; the EEA/CH/UK Paid-only wording is UNVERIFIED for the newest version. Groq data-use is VERIFIED from the Services Agreement/your-data pages.
- No agent/SQL execution yet; `/ask` waits for the SQL guard and LangGraph PRs.

## Smoke results (2026-12-18, 60s Google timeout)

- Groq: ok, `openai/gpt-oss-120b`, prompt=76, completion=64, total=140, latency=730.28 ms.
- Google: ok, `gemini-3.5-flash-lite`, prompt=6, completion=1, total=7, latency=516.22 ms.
- Fallback (wrong Groq base URL): ok, Groq, prompt=76, completion=57, total=133, latency=413.48 ms.
- Earlier smoke: Groq 469.59 ms / 76/56/132; fallback 387.93 ms / 76/41/117; Google timeout at 20s and 60s for `gemini-4-hydrogen`.

## Open questions / UNVERIFIED

- Whether the newest Gemini terms keep the EEA/Switzerland/UK Paid-only wording for unpaid quota.
- Exact Groq account limits vs page plan labels.
- Whether to add provider-specific timeouts (Google may need >20s in some conditions).
- `gemini-4-hydrogen` availability/recheck; it is not the default now. `scripts/llm_smoke.py` is the check.