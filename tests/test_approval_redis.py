import asyncio
import time

import fakeredis.aioredis as fakeredis
import pytest
from app.approval_redis import RedisApprovalStore
from app.approvals import ApprovalError, ApprovalStatus, sha256_hex


def _run(coro):
    return asyncio.run(coro)


def _store(ttl_seconds: int = 60) -> tuple[fakeredis.FakeRedis, RedisApprovalStore]:
    redis = fakeredis.FakeRedis(decode_responses=True)
    return redis, RedisApprovalStore(redis, default_ttl_seconds=ttl_seconds)


def test_redis_store_lifecycle() -> None:
    _, store = _store()

    async def run():
        created = await store.create(
            "SELECT 1", sha256_hex("principal"), sha256_hex("q"), ttl_seconds=60
        )
        assert created.status is ApprovalStatus.pending

        got = await store.get(created.approval_id)
        assert got is not None
        assert got.approval_id == created.approval_id
        assert got.sql == "SELECT 1"

        approved = await store.approve(created.approval_id, resolved_by="tester")
        assert approved.status is ApprovalStatus.approved
        assert approved.resolved_by == "tester"

    _run(run())


def test_redis_approve_twice_fails() -> None:
    _, store = _store()

    async def run():
        created = await store.create("SELECT 1", sha256_hex("principal"), sha256_hex("q"))
        await store.approve(created.approval_id)
        with pytest.raises(ApprovalError) as exc:
            await store.approve(created.approval_id)
        assert exc.value.code == "already_terminal"

    _run(run())


def test_redis_deny_blocks_approve() -> None:
    _, store = _store()

    async def run():
        created = await store.create("SELECT 1", sha256_hex("principal"), sha256_hex("q"))
        denied = await store.deny(created.approval_id)
        assert denied.status is ApprovalStatus.denied
        with pytest.raises(ApprovalError) as exc:
            await store.approve(created.approval_id)
        assert exc.value.code == "already_terminal"

    _run(run())


def test_redis_not_found() -> None:
    _, store = _store()

    async def run():
        assert await store.get("missing") is None
        with pytest.raises(ApprovalError) as exc:
            await store.approve("missing")
        assert exc.value.code == "not_found"

    _run(run())


def test_redis_expiry() -> None:
    redis, store = _store(ttl_seconds=60)

    async def run():
        created = await store.create(
            "SELECT 1", sha256_hex("principal"), sha256_hex("q"), ttl_seconds=60
        )
        keys = await redis.keys("approval:*")
        await redis.hset(keys[0], "expires_at", str(time.time() - 1))
        expired = await store.get(created.approval_id)
        assert expired is not None
        assert expired.status is ApprovalStatus.expired
        with pytest.raises(ApprovalError) as exc:
            await store.approve(created.approval_id)
        assert exc.value.code == "expired"

    _run(run())


def test_redis_concurrent_approve_one_wins() -> None:
    _, store = _store()

    async def run():
        created = await store.create("SELECT 1", sha256_hex("principal"), sha256_hex("q"))
        results = await asyncio.gather(
            store.approve(created.approval_id),
            store.approve(created.approval_id),
            return_exceptions=True,
        )
        assert sum(isinstance(item, ApprovalError) for item in results) == 1
        assert (
            sum(
                item.status is ApprovalStatus.approved
                for item in results
                if hasattr(item, "status")
            )
            == 1
        )

    _run(run())
