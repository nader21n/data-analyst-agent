import asyncio

from app.rate_limit import RedisRateLimiter
from fakeredis import aioredis as fake_aioredis


def test_redis_rate_limit_five_then_blocked() -> None:
    async def scenario() -> None:
        client = fake_aioredis.FakeRedis(decode_responses=True)
        limiter = RedisRateLimiter(client)
        try:
            for _ in range(5):
                allowed, retry = await limiter.allow("203.0.113.9")
                assert allowed is True
                assert retry == 0
            allowed, retry = await limiter.allow("203.0.113.9")
            assert allowed is False
            assert retry > 0
        finally:
            await limiter.aclose()

    asyncio.run(scenario())


def test_redis_rate_limit_separate_keys() -> None:
    async def scenario() -> None:
        client = fake_aioredis.FakeRedis(decode_responses=True)
        limiter = RedisRateLimiter(client)
        try:
            for _ in range(5):
                assert (await limiter.allow("203.0.113.9"))[0] is True
            assert (await limiter.allow("198.51.100.1"))[0] is True
        finally:
            await limiter.aclose()

    asyncio.run(scenario())
