# ADR 0011: SSE Streaming and Human Approval for Heavy Queries

- Status: Implemented
- Date: 2026-12-25
- Implemented: 2026-12-26
- Deciders: Nader
- Related: PR #16, `/ask`, SQL guard, executor

## Context

`POST /ask` currently runs the agent and returns a final JSON result. It does not stream progress and it always executes the generated SQL after guard approval.

There is a need to improve latency/UX and to add a human gate for potentially heavy queries. A simple JSON endpoint is not enough when the user needs to see progress or approve before execution.

## Decision

1. Add `POST /ask/stream` using Server-Sent Events (SSE). It is a POST request because it carries a question payload; the client should use `fetch` with a `ReadableStream`, not `EventSource` (which cannot send custom headers).
2. Stream phase events, not LLM tokens, in v1. The agent will emit phase transitions; token-level streaming is out of scope unless a later ADR approves it.
3. Non-heavy queries stream the normal path and execute after SQL guard.
4. Heavy queries pause before execution and emit `approval_required` with an opaque `approval_id`.
5. Approval is one-time and expires. The client calls `POST /approvals/{approval_id}/approve` or `/deny` with the same bearer auth.
6. If approved, the stream resumes execution and returns rows/results. If denied or expired, no execution happens and the stream ends with `denied` or `approval_expired`.
7. Keep the existing `/ask` JSON endpoint for compatibility.
8. Use an in-memory approval store for single-instance/local use and a Redis-backed store for multi-instance deployments. A Redis pub/sub or polling mechanism is required for multi-instance stream continuation.
9. Apply the existing auth, rate limiting, and 500-character request limit to the streaming endpoint.
10. Do not cache approval/stream flows. Caching remains for non-streaming `/ask` where appropriate.

## Heavy-query criteria (v1)

Use a conservative, inspectable rule before execution:

- SQL contains multiple relations/joins, aggregation, subqueries, or unions; or
- SQL exceeds a configurable size/complexity threshold; or
- The user explicitly marks the request as heavy (optional later).

Do not use post-execution row count as the only trigger in v1, because the point is to approve before doing the work. If row-count-based approval is required later, use a bounded probe or estimate and document it.

## SSE event shape (v1)

Examples:

```text
event: start
data: {"request_id":"..."}

event: sql
data: {"sql":"SELECT ..."}

event: approval_required
data: {"approval_id":"...","reason":"heavy_sql","expires_in":300}

event: rows
data: {"rows":[["..."]]}

event: done
data: {"status":"OK"}
```

A denied or expired approval emits a terminal `denied` or `approval_expired` event followed by `done`; no `approved` event is emitted in v1. The `rows`/done pair is the successful terminal outcome. Errors should be terminal events such as `error` followed by `done`, or a single `error` event with a terminal flag.

## Approval is cost confirmation, not authorization

Approval is a **cost confirmation** step: the same API key that requests the query can approve it. It is **not a security boundary** and it does **not** authorize the caller. `POST /ask` has no approval gate and can execute after the SQL guard; `/ask/stream` only adds a pre-execution pause for heavy SQL.

The security boundary is the existing stack: SQL guard, read-only database role, `READ ONLY` transaction, statement timeout, and row cap. Approval must not be described as replacing any of those.

The approval record stores the normalized SQL, its SHA-256, the SHA-256 of the requesting principal/request id, and a question hash. It does **not** store the question text. On approve, the stored SQL hash is re-checked with constant-time comparison, the guard is re-run, and only SQL that passes the fresh guard is executed. If the hash or guard check fails, nothing executes.

Privacy: pending SQL and hashes remain in the store until TTL/expiry. If Redis is hosted by a third party (for example Upstash), that provider can see the stored SQL/hashes during the TTL.

## Approval store

- Approval id: `secrets.token_urlsafe(24)` or equivalent opaque value.
- TTL: 300 seconds default, configurable.
- States: `pending`, `approved`, `denied`, `expired`.
- Approve/deny are idempotent-ish: second approve after terminal state returns an error, not a second execution.
- Store the SQL and hashes needed to resume, but avoid logging secrets or sensitive values; do not store the question text.
- Pending approvals have configurable global/per-key limits; streams do not hold an agent slot while waiting. A canceled/disconnected stream cancels its pending approval.
- Multi-instance: Redis-backed store plus pub/sub or polling; document the trade-off.

## Security/operational notes

- Keep SQL guard before execution; approval is an additional cost gate, not a replacement.
- Approval is not a security boundary: `/ask` has no approval gate, and the same API key can approve.
- The security layers are the SQL guard, read-only role, `READ ONLY` transaction, statement timeout, and row cap.
- Do not enable proxy response buffering for SSE; set `X-Accel-Buffering: no` where applicable.
- Set server/proxy timeouts that allow a pending approval to wait up to the approval TTL.
- Client disconnects clean up pending approvals; pending approvals have global/per-key limits.
- Rate limiting applies per request/IP; long-lived streams need an explicit policy.

## Non-goals for v1

- LLM token-by-token streaming.
- SSO/user identity beyond the existing API key.
- Multi-tenant approval policies.
- Automatic approval based on row count before execution.

## Consequences

- Adds an SSE endpoint and approval state, plus tests for event order, approval gating, expiry, denial, and auth/rate limits.
- Requires a clear streaming client example using `fetch`/`ReadableStream`.
- Multi-instance: use `APPROVAL_BACKEND=redis` with a shared Redis; the Redis store uses TTL + WATCH/MULTI retry. The default remains in-memory for single-instance/local use.
- Heavy-query false positives/negatives must be monitored and tuned only through a new ADR/run, not silently.

## Implementation status

v1 is implemented on `feat/pr16-sse-approval`:

- `POST /ask/stream` emits `start`, `sql`, `approval_required` for heavy SQL, then `rows` + `done`; denied/expired paths emit `denied`/`approval_expired` + `done` without execution.
- `/approvals/{approval_id}/approve` and `/deny` use the existing bearer auth, the PR #14 rate limiter, and an in-memory store by default (`APPROVAL_BACKEND=redis` for multi-instance).
- Approvals store normalized SQL + SHA-256 + principal/request hash + question hash; no question text. Approve re-checks the hash and re-runs the guard before execution.
- `is_heavy_sql` uses `sqlglot` for joins, aggregates, `GROUP BY`, subqueries, unions, window functions, and SQL length. On the 58-query valid corpus it flags 24/58 (41.4%); on the 18 dev gold SQLs it flags 2/18 (11.1%).
- `/ask` and `/ask/stream` share a concurrency cap of 2. Heavy streams release the slot while waiting and reacquire before execution. Pending approvals have global/per-key limits and are canceled on disconnect/stream cancellation.
- Integration tests cover approval binding/tamper for memory and Redis stores, fresh guard execution, pending limits, disconnect cancellation, concurrency cap, and cleanup.

## Rollout

1. Add ADR and approval store/tests.
2. Add `/ask/stream` for non-heavy queries.
3. Add heavy detection + approval pause/approve/deny.
4. Add integration tests and docs/client example.
5. CI green; PR review; human merge.

## Multi-instance note

The v1 approval store is in-memory and single-instance. Multi-instance deployments need a Redis-backed store with atomic approve/deny and TTL/expiry handling; the `ApprovalStore` protocol is the extension point. This limitation is documented in `docs/approval-flow.md`.
