# Production approval runbook

## F — Redis / Upstash

- Use `APPROVAL_BACKEND=redis` and a shared Redis for multi-instance or Render spin-down.
- Upstash supports `WATCH`/`MULTI`/`EXEC` over raw TCP. The HTTP REST API is not a raw command channel; if you use REST, use the SDK transaction/pipeline API instead.
- Set `REDIS_URL` to the Upstash `rediss://` endpoint and `APPROVAL_BACKEND=redis`.
- Memory backend is acceptable only for a single instance that will not spin down mid-flight. Pending approvals are lost on restart/spin-down and streams wait until TTL.
- Keep the PR #14 rate limiter on Redis when running multiple instances.
- Live Upstash check is not part of this commit; it requires the deployment's `REDIS_URL` and a test key.

## G — Render SSE / live check

- Render request limit is 100 minutes; do not rely on a long-lived stream without a heartbeat.
- Send SSE heartbeat comments every 15–30 seconds.
- Set `X-Accel-Buffering: no` where the proxy supports it; Render compresses responses.
- After deploy, run `scripts/live_sse_check.py` with `RENDER_API_KEY` and `RENDER_BASE_URL` in a git-ignored `.env.render`. The script refuses non-https URLs and does not print the key.
- The live Render check is not run in this commit; it requires the deployed URL and key.

## D — heavy-rule measurement

- Valid corpus: 58 queries; heavy rule: 24/58 = 41.4%.
- Dev gold SQLs: 18; heavy: 2/18 = 11.1%.
- Combined: 26/76 = 34.2%.
- `EXPLAIN (FORMAT JSON, COSTS ON)` costs were available for all 76 queries.
- Heavy median cost: 1809.79; light median: 21.65.
- Heavy min: 0.2; light max: 17508.72.
- Cost threshold 100: predicted 30, TP 18, FP 12, FN 8. Cost alone is not a clean replacement.
- Recommendation: keep `is_heavy_sql` as the gate; use cost only as telemetry/future secondary signal, not as a replacement unless Nader decides otherwise.
