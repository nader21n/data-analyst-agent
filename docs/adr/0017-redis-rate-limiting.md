# ADR 0017: Distributed rate limiting with Redis

Status: Implemented (Redis backend; in-memory fallback when no REDIS_URL).

- `app/rate_limit.py` chooses `RedisRateLimiter` when `REDIS_URL` is set, otherwise in-memory.
- Key: first `X-Forwarded-For` IP when present, otherwise `client.host`.
- Fixed window: 5 requests per 60 seconds. Redis `INCR` + `EXPIRE`; excess returns 429 with `Retry-After`.
- Redis errors return 503 (fail closed) rather than allowing traffic.
- Tests use `fakeredis` for the Redis backend and the existing in-memory tests for the fallback.
- Caveat: fixed window can allow a small burst at window boundaries. Sliding-window Redis would need a more atomic script/structure.
- Compose includes a local Redis service; `REDIS_URL` is optional and should be set in production for distributed limits.

## Live check

2026-12-20: `REDIS_URL=redis://127.0.0.1:6379/0`, 5 allowed / 6th blocked, separate key allowed; test cleaned up its keys.
