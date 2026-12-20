import asyncio
import os

import pytest
import redis.asyncio as redis_async
from app.rate_limit import RedisRateLimiter

REDIS_URL = os.getenv("REDIS_URL")

pytestmark = pytest.mark.skipif(not REDIS_URL, reason="REDIS_URL not set")


def _cleanup() -> None:
    async def run() -> None:
        client = redis_async.from_url(REDIS_URL, decode_responses=True)
        try:
            async for key in client.scan_iter("ratelimit:live-test:*"):
                await client.delete(key)
        finally:
            await client.aclose()

    asyncio.run(run())


def test_redis_live_five_then_blocked() -> None:
    _cleanup()

    async def scenario() -> None:
        limiter = RedisRateLimiter.from_url(REDIS_URL)
        try:
            for _ in range(5):
                allowed, retry = await limiter.allow("live-test-ip")
                assert allowed is True
                assert retry == 0
            allowed, retry = await limiter.allow("live-test-ip")
            assert allowed is False
            assert retry > 0
            assert (await limiter.allow("live-test-other"))[0] is True
        finally:
            await limiter.aclose()

    asyncio.run(scenario())
    _cleanup()
