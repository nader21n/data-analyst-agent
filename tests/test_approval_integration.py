import asyncio
import json

import fakeredis.aioredis as fakeredis
import httpx
from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.approval_redis import RedisApprovalStore
from app.approvals import InMemoryApprovalStore, get_approval_store
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import InMemoryRateLimiter, get_rate_limiter
from fastapi.testclient import TestClient  # noqa: F401  (kept for local parity)


class FakeExecutor:
    def __init__(self, results: list[ExecutionResult]) -> None:
        self.results = results
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        if not self.results:
            raise AssertionError("FakeExecutor exhausted")
        return self.results.pop(0)


class AutoApproveStore:
    def __init__(self) -> None:
        self.store = InMemoryApprovalStore(default_ttl_seconds=60)

    async def create(
        self,
        sql: str,
        requesting_principal_hash: str,
        question_hash: str,
        ttl_seconds: int | None = None,
    ):
        return await self.store.create(
            sql,
            requesting_principal_hash,
            question_hash,
            ttl_seconds=ttl_seconds or 60,
        )

    async def get(self, approval_id: str):
        approval = await self.store.get(approval_id)
        if approval is not None and approval.status.value == "pending":
            return await self.store.approve(approval_id, resolved_by="test")
        return approval

    async def approve(self, approval_id: str, resolved_by: str | None = None):
        return await self.store.approve(approval_id, resolved_by)

    async def deny(self, approval_id: str, resolved_by: str | None = None):
        return await self.store.deny(approval_id, resolved_by)


class DenyStore:
    def __init__(self) -> None:
        self.store = InMemoryApprovalStore(default_ttl_seconds=60)

    async def create(
        self,
        sql: str,
        requesting_principal_hash: str,
        question_hash: str,
        ttl_seconds: int | None = None,
    ):
        return await self.store.create(
            sql,
            requesting_principal_hash,
            question_hash,
            ttl_seconds=ttl_seconds or 60,
        )

    async def get(self, approval_id: str):
        approval = await self.store.get(approval_id)
        if approval is not None and approval.status.value == "pending":
            return await self.store.deny(approval_id, resolved_by="test")
        return approval

    async def approve(self, approval_id: str, resolved_by: str | None = None):
        return await self.store.approve(approval_id, resolved_by)

    async def deny(self, approval_id: str, resolved_by: str | None = None):
        return await self.store.deny(approval_id, resolved_by)


def _extract_events(buffer: str) -> tuple[list[tuple[str, dict]], str]:
    events = []
    while "\n\n" in buffer:
        block, buffer = buffer.split("\n\n", 1)
        event = None
        data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = json.loads(line.removeprefix("data: "))
        if event is not None:
            events.append((event, data or {}))
    return events, buffer


async def _run_stream(
    *,
    llm,
    executor,
    store,
    approve: bool,
) -> tuple[list[tuple[str, dict]], httpx.AsyncClient, dict]:
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name, country)"
    app.dependency_overrides[get_rate_limiter] = lambda: InMemoryRateLimiter(
        limit=1000, window_seconds=60
    )
    app.dependency_overrides[get_approval_store] = lambda: store

    events: list[tuple[str, dict]] = []
    buffer = ""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        request = client.build_request(
            "POST",
            "/ask/stream",
            json={"question": "aggregate"},
            headers={"Authorization": "Bearer test-key-1"},
        )
        response = await client.send(request, stream=True)
        try:
            async for chunk in response.aiter_text():
                buffer += chunk
                parsed, buffer = _extract_events(buffer)
                events.extend(parsed)
                if events and events[-1][0] == "approval_required":
                    approval_id = events[-1][1]["approval_id"]
                    endpoint = "/approve" if approve else "/deny"
                    approval_response = await client.post(
                        f"/approvals/{approval_id}{endpoint}",
                        headers={"Authorization": "Bearer test-key-1"},
                    )
                    assert approval_response.status_code == 200
                if events and events[-1][0] == "done":
                    break
        finally:
            await response.aclose()
    return events, client, {}


def test_stream_approve_completes_execution() -> None:
    llm = FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"])
    executor = FakeExecutor([ExecutionResult(rows=(("1",),))])
    store = AutoApproveStore()

    events, _, _ = asyncio.run(_run_stream(llm=llm, executor=executor, store=store, approve=True))

    assert [event for event, _ in events] == [
        "start",
        "sql",
        "approval_required",
        "rows",
        "done",
    ]
    assert events[3][1]["rows"] == [["1"]]
    assert executor.calls == ["SELECT country, COUNT(*) FROM countries GROUP BY country"]


def test_stream_deny_does_not_execute() -> None:
    llm = FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"])
    executor = FakeExecutor([ExecutionResult(rows=(("1",),))])
    store = DenyStore()

    events, _, _ = asyncio.run(_run_stream(llm=llm, executor=executor, store=store, approve=False))

    assert "rows" not in [event for event, _ in events]
    assert any(event == "denied" for event, _ in events)
    assert events[-1][0] == "done"
    assert executor.calls == []


class RedisAutoApproveStore:
    def __init__(self, redis: fakeredis.FakeRedis, ttl_seconds: int = 60) -> None:
        self.store = RedisApprovalStore(redis, default_ttl_seconds=ttl_seconds)

    async def create(
        self,
        sql: str,
        requesting_principal_hash: str,
        question_hash: str,
        ttl_seconds: int | None = None,
    ):
        return await self.store.create(
            sql,
            requesting_principal_hash,
            question_hash,
            ttl_seconds=ttl_seconds or 60,
        )

    async def get(self, approval_id: str):
        approval = await self.store.get(approval_id)
        if approval is not None and approval.status.value == "pending":
            return await self.store.approve(approval_id, resolved_by="test")
        return approval

    async def approve(self, approval_id: str, resolved_by: str | None = None):
        return await self.store.approve(approval_id, resolved_by)

    async def deny(self, approval_id: str, resolved_by: str | None = None):
        return await self.store.deny(approval_id, resolved_by)


def test_stream_approve_with_redis_store() -> None:
    redis = fakeredis.FakeRedis(decode_responses=True)
    store = RedisAutoApproveStore(redis)
    llm = FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"])
    executor = FakeExecutor([ExecutionResult(rows=(("1",),))])

    events, _, _ = asyncio.run(_run_stream(llm=llm, executor=executor, store=store, approve=True))

    assert [event for event, _ in events] == [
        "start",
        "sql",
        "approval_required",
        "rows",
        "done",
    ]
    assert events[3][1]["rows"] == [["1"]]
    assert executor.calls == ["SELECT country, COUNT(*) FROM countries GROUP BY country"]
