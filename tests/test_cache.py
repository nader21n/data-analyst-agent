import asyncio

import fakeredis.aioredis
from app.cache import RedisAskCache


def test_redis_cache_roundtrip():
    async def scenario():
        client = fakeredis.aioredis.FakeRedis(decode_responses=True)
        try:
            cache = RedisAskCache(client, ttl_seconds=60)
            assert await cache.get("missing") is None
            await cache.set("key", '{"status": "OK"}', ttl_seconds=60)
            assert await cache.get("key") == '{"status": "OK"}'
        finally:
            await client.aclose()

    asyncio.run(scenario())
