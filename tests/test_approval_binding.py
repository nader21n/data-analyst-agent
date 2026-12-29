import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import fakeredis.aioredis as fakeredis
from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.approval_redis import RedisApprovalStore
from app.approvals import (
    ApprovalStatus,
    InMemoryApprovalStore,
    get_approval_store,
    sha256_hex,
)
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import InMemoryRateLimiter, get_rate_limiter
from fastapi.testclient import TestClient


class FakeExecutor:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        return ExecutionResult(rows=(("1",),))


def _events(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in [part for part in text.split("\n\n") if part.strip()]:
        event = None
        data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = json.loads(line.removeprefix("data: "))
        if event is not None:
            events.append((event, data or {}))
    return events


class TamperingMemoryStore:
    def __init__(self, tamper_sql: str, tamper_hash: bool) -> None:
        self.store = InMemoryApprovalStore(default_ttl_seconds=60)
        self.tamper_sql = tamper_sql
        self.tamper_hash = tamper_hash

    async def create(self, sql, requesting_principal_hash, question_hash, ttl_seconds=None):
        return await self.store.create(
            sql,
            requesting_principal_hash,
            question_hash,
            ttl_seconds=ttl_seconds or 60,
        )

    async def get(self, approval_id: str):
        approval = await self.store.get(approval_id)
        if approval is not None and approval.status is ApprovalStatus.pending:
            if self.tamper_hash:
                approval = replace(
                    approval,
                    sql=self.tamper_sql,
                    sql_hash=sha256_hex(self.tamper_sql),
                )
            else:
                approval = replace(approval, sql=self.tamper_sql)
            self.store._items[approval_id] = approval
            return await self.store.approve(approval_id, resolved_by="test")
        return approval

    async def approve(self, approval_id, resolved_by=None):
        return await self.store.approve(approval_id, resolved_by)

    async def deny(self, approval_id, resolved_by=None):
        return await self.store.deny(approval_id, resolved_by)


class TamperingRedisStore:
    def __init__(self, redis, tamper_sql: str, tamper_hash: bool) -> None:
        self.store = RedisApprovalStore(redis, default_ttl_seconds=60)
        self.redis = redis
        self.tamper_sql = tamper_sql
        self.tamper_hash = tamper_hash

    async def create(self, sql, requesting_principal_hash, question_hash, ttl_seconds=None):
        return await self.store.create(
            sql,
            requesting_principal_hash,
            question_hash,
            ttl_seconds=ttl_seconds or 60,
        )

    async def get(self, approval_id: str):
        approval = await self.store.get(approval_id)
        if approval is not None and approval.status is ApprovalStatus.pending:
            mapping = {"sql": self.tamper_sql}
            if self.tamper_hash:
                mapping["sql_hash"] = sha256_hex(self.tamper_sql)
            await self.redis.hset(f"approval:{approval_id}", mapping=mapping)
            approval = await self.store.get(approval_id)
            return await self.store.approve(approval_id, resolved_by="test")
        return approval

    async def approve(self, approval_id, resolved_by=None):
        return await self.store.approve(approval_id, resolved_by)

    async def deny(self, approval_id, resolved_by=None):
        return await self.store.deny(approval_id, resolved_by)


def _client(llm, executor, store, limiter=None):
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name, country)"
    app.dependency_overrides[get_rate_limiter] = lambda: (
        limiter or InMemoryRateLimiter(limit=1000, window_seconds=60)
    )
    app.dependency_overrides[get_approval_store] = lambda: store
    return TestClient(app)


def _heavy_llm() -> FakeLLM:
    return FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"])


def test_memory_sql_tamper_blocks_execution() -> None:
    executor = FakeExecutor()
    store = TamperingMemoryStore("DELETE FROM countries", tamper_hash=False)
    with _client(_heavy_llm(), executor, store) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "aggregate"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    events = _events(response.text)
    assert events[-1][0] == "done"
    assert events[-1][1]["status"] == "APPROVAL_HASH_MISMATCH"
    assert executor.calls == []


def test_memory_guard_rerun_blocks_disallowed_sql() -> None:
    executor = FakeExecutor()
    store = TamperingMemoryStore("DELETE FROM countries", tamper_hash=True)
    with _client(_heavy_llm(), executor, store) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "aggregate"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    events = _events(response.text)
    assert events[-1][0] == "done"
    assert events[-1][1]["status"] == "GUARD_REFUSED"
    assert executor.calls == []


def test_redis_sql_tamper_blocks_execution() -> None:
    redis = fakeredis.FakeRedis(decode_responses=True)
    executor = FakeExecutor()
    store = TamperingRedisStore(redis, "DELETE FROM countries", tamper_hash=False)
    with _client(_heavy_llm(), executor, store) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "aggregate"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    events = _events(response.text)
    assert events[-1][0] == "done"
    assert events[-1][1]["status"] == "APPROVAL_HASH_MISMATCH"
    assert executor.calls == []


def test_redis_guard_rerun_blocks_disallowed_sql() -> None:
    redis = fakeredis.FakeRedis(decode_responses=True)
    executor = FakeExecutor()
    store = TamperingRedisStore(redis, "DELETE FROM countries", tamper_hash=True)
    with _client(_heavy_llm(), executor, store) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "aggregate"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    events = _events(response.text)
    assert events[-1][0] == "done"
    assert events[-1][1]["status"] == "GUARD_REFUSED"
    assert executor.calls == []


def test_expired_approval_returns_410() -> None:
    now = {"value": datetime(2026, 1, 1, tzinfo=UTC)}
    store = InMemoryApprovalStore(default_ttl_seconds=60, clock=lambda: now["value"])

    async def setup():
        created = await store.create(
            "SELECT 1",
            sha256_hex("principal"),
            sha256_hex("q"),
            ttl_seconds=60,
        )
        now["value"] += timedelta(seconds=61)
        return created.approval_id

    approval_id = asyncio.run(setup())
    with _client(FakeLLM(responses=[]), FakeExecutor(), store) as client:
        response = client.post(
            f"/approvals/{approval_id}/approve",
            headers={"Authorization": "Bearer test-key-1"},
        )
    assert response.status_code == 410


def test_approval_rate_limited() -> None:
    store = InMemoryApprovalStore(default_ttl_seconds=60)

    async def setup():
        created = await store.create(
            "SELECT 1",
            sha256_hex("principal"),
            sha256_hex("q"),
        )
        return created.approval_id

    approval_id = asyncio.run(setup())
    limiter = InMemoryRateLimiter(limit=1, window_seconds=60)
    with _client(FakeLLM(responses=[]), FakeExecutor(), store, limiter=limiter) as client:
        headers = {"Authorization": "Bearer test-key-1"}
        first = client.post(f"/approvals/{approval_id}/approve", headers=headers)
        second = client.post(f"/approvals/{approval_id}/approve", headers=headers)
    assert first.status_code == 200
    assert second.status_code == 429
