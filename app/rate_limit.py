import asyncio
import math
import threading
import time
from collections import deque

import redis.asyncio as redis_async
from app.config import Settings, get_settings
from fastapi import HTTPException, Request

RATE_LIMIT = 5
RATE_WINDOW_SECONDS = 60.0


class InMemoryRateLimiter:
    def __init__(
        self, limit: int = RATE_LIMIT, window_seconds: float = RATE_WINDOW_SECONDS
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    async def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                retry = max(1, math.ceil(self._window - (now - hits[0])))
                return False, retry
            hits.append(now)
            return True, 0


class RedisRateLimiter:
    def __init__(
        self, client, limit: int = RATE_LIMIT, window_seconds: float = RATE_WINDOW_SECONDS
    ) -> None:
        self._redis = client
        self._limit = limit
        self._window = window_seconds

    @classmethod
    def from_url(cls, url: str) -> "RedisRateLimiter":
        return cls(redis_async.from_url(url, decode_responses=True))

    async def allow(self, key: str) -> tuple[bool, int]:
        window = int(time.time() // self._window)
        redis_key = f"ratelimit:{key}:{window}"
        try:
            count = await self._redis.incr(redis_key)
            if count == 1:
                await self._redis.expire(redis_key, int(self._window))
            if count > self._limit:
                ttl = await self._redis.ttl(redis_key)
                return False, max(1, ttl)
            return True, 0
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Rate limiter unavailable") from exc

    async def aclose(self) -> None:
        close = getattr(self._redis, "aclose", None)
        if close is not None:
            await close()

    async def clear(self) -> None:
        keys = await self._redis.keys("ratelimit:*")
        if keys:
            await self._redis.delete(*keys)


_rate_limiter: InMemoryRateLimiter | RedisRateLimiter | None = None


def _limiter(settings: Settings | None = None) -> InMemoryRateLimiter | RedisRateLimiter:
    global _rate_limiter
    if _rate_limiter is None:
        settings = settings or get_settings()
        if settings.redis_url:
            _rate_limiter = RedisRateLimiter.from_url(settings.redis_url)
        else:
            _rate_limiter = InMemoryRateLimiter()
    return _rate_limiter


def reset_rate_limiter() -> None:
    global _rate_limiter
    _rate_limiter = None
    settings = get_settings()
    if not settings.redis_url:
        return

    async def clear() -> None:
        client = redis_async.from_url(settings.redis_url, decode_responses=True)
        try:
            keys = await client.keys("ratelimit:*")
            if keys:
                await client.delete(*keys)
        finally:
            await client.aclose()

    try:
        asyncio.run(clear())
    except RuntimeError:
        pass


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    if request.client is not None:
        return request.client.host
    return "unknown"


async def require_rate_limit(request: Request) -> None:
    allowed, retry_after = await _limiter(get_settings()).allow(client_ip(request))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
