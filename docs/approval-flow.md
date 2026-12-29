# SSE approval flow (PR #16)

This is the v1 behavior on `feat/pr16-sse-approval`. Default is `memory` for single-instance/local use; set `APPROVAL_BACKEND=redis` and `REDIS_URL` for multi-instance.

## Flow

1. Client sends `POST /ask/stream` with the bearer token and a question up to 500 characters.
2. The server runs `normalize -> generate -> SQL guard`.
3. If the SQL is light, the stream emits `start`, `sql`, `rows`, and `done`.
4. If the SQL is heavy, the stream emits `start`, `sql`, then `approval_required` with an opaque `approval_id`, `reason=heavy_sql`, and `expires_in`.
5. The stream waits for an approve/deny decision. The client can call the approval endpoint from a separate request:
   - `POST /approvals/{approval_id}/approve`
   - `POST /approvals/{approval_id}/deny`
6. On approve, the stream executes the approved SQL and emits `rows` + `done`.
7. On deny or expiry, the stream emits `denied` or `approval_expired` + `done`; no SQL execution happens.

## Events

```text
event: start
data: {"request_id":"..."}

event: sql
data: {"sql":"SELECT ..."}

event: approval_required
data: {"approval_id":"...","reason":"heavy_sql","expires_in":300}

event: rows
data: {"rows":[["..."]],"truncated":false}

event: done
data: {"status":"OK","repairs":0}
```

Deny/expiry uses `event: denied` or `event: approval_expired` followed by `done`.

## Heavy-query rule

`app/agent/heavy.py` uses `sqlglot` and flags conservative cases:

- joins,
- aggregate functions,
- `GROUP BY`,
- subqueries,
- unions,
- window functions,
- SQL length above the threshold.

The rule is intentionally conservative; a false positive means an extra approval, not an execution bypass.

## Store and limits

- Approval IDs are opaque (`secrets.token_urlsafe(24)`).
- Default TTL: 300 seconds, configurable via `approval_ttl_seconds`.
- States: `pending`, `approved`, `denied`, `expired`.
- Approval is one-time: a second approve/deny returns an error, not a second execution.
- Missing/expired/terminal approvals do not resume execution.
- Default store: in-memory, single-instance. With `APPROVAL_BACKEND=redis`, `RedisApprovalStore` uses Redis hashes + TTL and WATCH/MULTI retry for atomic approve/deny.
- Pending limits: `max_pending_approvals` (global) and `max_pending_approvals_per_key`. `/ask/stream` returns `429` + `Retry-After: 1` at entry when either limit is reached; if the limit is hit mid-stream, it emits `PENDING_APPROVALS` + `done` and does not execute.
- `/ask` has no approval gate and is not subject to the pending-approval limit.
- Concurrency cap: 2 for `/ask` and `/ask/stream`; excess returns `503` + `Retry-After: 1`. Heavy streams release the slot while waiting for approval.

## Security/operations

- `/ask/stream` and `/approvals/*` use the existing bearer/API-key auth and rate limiting where configured.
- Do not buffer SSE at the proxy; set `X-Accel-Buffering: no` where applicable.
- Allow the stream/proxy timeout to cover the approval TTL.
- Do not log the SQL/question or secrets.
- Multi-instance: set `APPROVAL_BACKEND=redis` with a shared Redis. The store is atomic via WATCH/MULTI/retry and uses Redis TTL/expiry. The `ApprovalStore` protocol is the extension point.

## Real multi-instance check

The repo includes a two-instance check using a real Redis and no Docker Compose file:

```powershell
docker run -d --name data-analyst-redis -p 6379:6379 redis:7
.venv311\Scripts\python.exe scripts/approval_multi_instance_check.py
```

It starts the app on 8101 and 8102, streams a heavy query on 8101, and drives the approval from 8102. `--mode all` checks:
- approve: stream completes with `rows` + `done`;
- deny: stream completes with `denied` + `done` and no executor call;
- double approve: second approve returns `409`.

Expiry is covered by the Redis store unit test (`tests/test_approval_redis.py`) because Redis may delete the key after TTL and the endpoint then returns `404`/`410`.

## Tests

```powershell
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
.venv311\Scripts\python.exe -m pytest tests/test_approval_integration.py -q
.venv311\Scripts\python.exe -m pytest -m "not supabase" -q
.venv311\Scripts\ruff.exe check app tests
.venv311\Scripts\ruff.exe format --check app tests
```
