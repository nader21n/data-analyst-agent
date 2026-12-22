import asyncio

import fakeredis.aioredis
from app.rate_limit import InMemoryRateLimiter, RedisRateLimiter


def test_in_memory_limiter_fixed_window():
    limiter = InMemoryRateLimiter(limit=2, window_seconds=60)
    assert asyncio.run(limiter.hit("ip")) == (True, 0)
    assert asyncio.run(limiter.hit("ip")) == (True, 0)
    allowed, retry_after = asyncio.run(limiter.hit("ip"))
    assert allowed is False
    assert retry_after > 0


def test_redis_limiter_uses_fakeredis():
    async def scenario():
        client = fakeredis.aioredis.FakeRedis(decode_responses=True)
        try:
            limiter = RedisRateLimiter(client, limit=2, window_seconds=60)
            assert await limiter.hit("ip") == (True, 0)
            assert await limiter.hit("ip") == (True, 0)
            allowed, retry_after = await limiter.hit("ip")
            assert allowed is False
            assert retry_after > 0
        finally:
            await client.aclose()

    asyncio.run(scenario())
