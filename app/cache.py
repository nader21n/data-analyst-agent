from __future__ import annotations

from typing import Protocol

import redis.asyncio as redis
from app.config import get_settings
from fastapi import Request


class AskCache(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...


class NullCache:
    async def get(self, key: str) -> str | None:
        return None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        return None


class RedisAskCache:
    def __init__(self, client: redis.Redis, *, ttl_seconds: int) -> None:
        self._client = client
        self._ttl = ttl_seconds

    async def get(self, key: str) -> str | None:
        try:
            return await self._client.get(key)
        except Exception:
            return None

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        try:
            await self._client.set(key, value, ex=ttl_seconds)
        except Exception:
            return


def get_cache(request: Request) -> AskCache:
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is None:
        return NullCache()
    return RedisAskCache(redis_client, ttl_seconds=get_settings().cache_ttl_seconds)
