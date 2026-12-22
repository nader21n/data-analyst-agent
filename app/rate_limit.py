from __future__ import annotations

import asyncio
import math
import time
from typing import Annotated, Protocol

import redis.asyncio as redis
from fastapi import Depends, HTTPException, Request


class RateLimiter(Protocol):
    async def hit(self, key: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        ...


class InMemoryRateLimiter:
    """Per-process fixed-window limiter; use Redis for multi-instance deployments."""

    def __init__(self, *, limit: int, window_seconds: int) -> None:
        self._limit = limit
        self._window = window_seconds
        self._windows: dict[str, tuple[float, int]] = {}
        self._lock = asyncio.Lock()

    async def hit(self, key: str) -> tuple[bool, int]:
        async with self._lock:
            now = time.monotonic()
            start, count = self._windows.get(key, (now, 0))
            if now - start >= self._window:
                start, count = now, 0
            if count >= self._limit:
                retry_after = max(1, math.ceil(start + self._window - now))
                self._windows[key] = (start, count)
                return False, retry_after
            self._windows[key] = (start, count + 1)
            return True, 0


class RedisRateLimiter:
    def __init__(self, client: redis.Redis, *, limit: int, window_seconds: int) -> None:
        self._client = client
        self._limit = limit
        self._window = window_seconds

    async def hit(self, key: str) -> tuple[bool, int]:
        redis_key = f"ratelimit:{key}"
        async with self._client.pipeline(transaction=True) as pipe:
            await pipe.incr(redis_key)
            await pipe.expire(redis_key, self._window)
            count, ttl = await pipe.execute()
        if int(count) > self._limit:
            retry_after = max(1, int(ttl) // 1000 if ttl and ttl > 0 else self._window)
            return False, retry_after
        return True, 0


def get_rate_limiter(request: Request) -> RateLimiter:
    limiter = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        raise RuntimeError("rate limiter is not initialized")
    return limiter


def client_key(request: Request) -> str:
    forwarded = request.headers.getlist("x-forwarded-for")
    if forwarded:
        first = forwarded[0].split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


async def enforce_rate_limit(
    request: Request,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> None:
    allowed, retry_after = await limiter.hit(client_key(request))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail={"error": "rate_limit_exceeded"},
            headers={"Retry-After": str(retry_after)},
        )
