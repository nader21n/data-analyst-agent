# ADR 0015: Per-IP rate limiting for /ask

Status: Implemented (in-memory, per-process).

## Contract

- `POST /ask` and `POST /ask/stream`: 5 requests per 60 seconds per client IP.
- Key: first IP in `X-Forwarded-For` when present, otherwise `request.client.host`.
- Excess returns `429` with `{"detail":"Rate limit exceeded"}` and `Retry-After` seconds.
- `/ask` question max length: 500 characters (Pydantic 422 above that).
- Sliding window with a lock; no external dependency.

## Limits / caveats

- In-memory per process: restarts reset counters; multiple workers/instances do not share state.
- Behind a proxy, the first XFF entry is trusted by design; clients can spoof it unless the proxy overwrites it.
- No distributed rate limiting yet; that needs Redis/Phase 5.
