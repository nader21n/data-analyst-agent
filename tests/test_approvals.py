import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from app.approvals import ApprovalError, ApprovalStatus, InMemoryApprovalStore, sha256_hex


def _scenario():
    now = datetime(2026, 1, 1, tzinfo=UTC)

    async def run():
        store = InMemoryApprovalStore(default_ttl_seconds=60, clock=lambda: now)
        created = await store.create(
            "SELECT 1", sha256_hex("principal"), sha256_hex("What is the total?")
        )
        assert created.status is ApprovalStatus.pending
        assert created.expires_at > created.created_at

        got = await store.get(created.approval_id)
        assert got == created

        approved = await store.approve(created.approval_id, resolved_by="tester")
        assert approved.status is ApprovalStatus.approved
        assert approved.resolved_at is not None
        assert approved.resolved_by == "tester"
        return created

    return asyncio.run(run())


def test_create_get_approve():
    _scenario()


def test_double_approve_fails():
    async def run():
        store = InMemoryApprovalStore(default_ttl_seconds=60)
        created = await store.create("select 1", sha256_hex("principal"), sha256_hex("q"))
        await store.approve(created.approval_id)
        with pytest.raises(ApprovalError) as exc:
            await store.approve(created.approval_id)
        assert exc.value.code == "already_terminal"

    asyncio.run(run())


def test_deny_blocks_approve():
    async def run():
        store = InMemoryApprovalStore(default_ttl_seconds=60)
        created = await store.create("select 1", sha256_hex("principal"), sha256_hex("q"))
        denied = await store.deny(created.approval_id)
        assert denied.status is ApprovalStatus.denied

        with pytest.raises(ApprovalError) as exc:
            await store.approve(created.approval_id)
        assert exc.value.code == "already_terminal"

    asyncio.run(run())


def test_expired_cannot_approve():
    now = {"value": datetime(2026, 1, 1, tzinfo=UTC)}

    async def run():
        store = InMemoryApprovalStore(default_ttl_seconds=60, clock=lambda: now["value"])
        created = await store.create("select 1", sha256_hex("principal"), sha256_hex("q"))

        now["value"] += timedelta(seconds=61)
        with pytest.raises(ApprovalError) as exc:
            await store.approve(created.approval_id)
        assert exc.value.code == "expired"

        expired = await store.get(created.approval_id)
        assert expired is not None
        assert expired.status is ApprovalStatus.expired

    asyncio.run(run())


def test_not_found():
    async def run():
        store = InMemoryApprovalStore(default_ttl_seconds=60)
        assert await store.get("missing") is None
        with pytest.raises(ApprovalError) as exc:
            await store.approve("missing")
        assert exc.value.code == "not_found"

    asyncio.run(run())


def test_create_rejects_non_positive_ttl():
    async def run():
        store = InMemoryApprovalStore(default_ttl_seconds=60)
        with pytest.raises(ValueError):
            await store.create("select 1", sha256_hex("principal"), sha256_hex("q"), ttl_seconds=0)

    asyncio.run(run())
