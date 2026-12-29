import asyncio
from datetime import UTC, datetime, timedelta

import httpx
from app.agent.api import (
    AskRequest,
    AskResponse,
    ask,
    get_executor,
    get_llm,
    get_schema_context,
    stream_ask,
)
from app.agent.executor import ExecutionResult
from app.approvals import InMemoryApprovalStore, sha256_hex
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import InMemoryRateLimiter, get_rate_limiter
from fastapi import HTTPException
from starlette.requests import Request


class SlowExecutor:
    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        if self.delay:
            await asyncio.sleep(self.delay)
        return ExecutionResult(rows=(("1",),))


def _prepare(store, limiter=None, slots: int = 2) -> None:
    from app.approvals import get_approval_store

    app.state.approval_store = store
    app.dependency_overrides[get_approval_store] = lambda: store
    app.state.rate_limiter = limiter or InMemoryRateLimiter(limit=1000, window_seconds=60)
    app.dependency_overrides[get_rate_limiter] = lambda: app.state.rate_limiter
    app.state.agent_slots = asyncio.Semaphore(slots)
    app.dependency_overrides[get_llm] = lambda: FakeLLM(responses=["SELECT 1"])
    app.dependency_overrides[get_executor] = lambda: SlowExecutor()
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name, country)"


def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer test-key-1"}


def test_pending_count_and_cancel() -> None:
    store = InMemoryApprovalStore(default_ttl_seconds=60)

    async def run() -> None:
        ids = []
        for i in range(3):
            created = await store.create(
                "SELECT 1",
                "principal-hash",
                f"question-{i}",
            )
            ids.append(created.approval_id)
        assert await store.pending_count() == 3
        assert await store.pending_count("principal-hash") == 3
        assert await store.cancel(ids[0]) is True
        assert await store.pending_count() == 2
        assert await store.pending_count("principal-hash") == 2
        assert await store.cancel(ids[0]) is False

    asyncio.run(run())


def test_cleanup_expired() -> None:
    now = {"value": datetime(2026, 1, 1, tzinfo=UTC)}
    store = InMemoryApprovalStore(default_ttl_seconds=60, clock=lambda: now["value"])

    async def run() -> None:
        await store.create("SELECT 1", "p", "q1")
        now["value"] += timedelta(seconds=61)
        assert await store.cleanup_expired() == 1
        assert await store.pending_count() == 0

    asyncio.run(run())


class DictAskCache:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def set(self, key: str, value: str, ttl: int | None = None) -> None:
        self.data[key] = value


def _request(request_id: str) -> Request:
    from app.main import app

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/ask",
        "headers": [(b"authorization", b"Bearer test-key-1")],
        "app": app,
    }
    request = Request(scope)
    request.state.request_id = request_id
    return request


def test_concurrent_ask_cap_returns_503_direct() -> None:

    _prepare(InMemoryApprovalStore(default_ttl_seconds=60))
    slot = asyncio.Semaphore(2)
    app.state.agent_slots = slot
    executor = SlowExecutor(delay=0.8)
    cache = DictAskCache()
    llm = FakeLLM(responses=["SELECT 1", "SELECT 2", "SELECT 3"])

    async def run() -> None:
        responses = await asyncio.gather(
            *[
                ask(
                    AskRequest(question=f"q{i}"),
                    _request(f"direct-cap-{i}"),
                    llm,
                    executor,
                    "countries(id, name, country)",
                    cache,
                )
                for i in range(3)
            ],
            return_exceptions=True,
        )
        oks = [r for r in responses if isinstance(r, AskResponse)]
        errors = [r for r in responses if isinstance(r, HTTPException)]
        assert len(oks) == 2
        assert len(errors) == 1
        assert errors[0].status_code == 503
        assert errors[0].headers.get("Retry-After") == "1"

    asyncio.run(run())


def test_pending_limit_returns_429_and_normal_ask_ok() -> None:
    store = InMemoryApprovalStore(default_ttl_seconds=60)
    _prepare(store)

    async def run() -> None:
        for i in range(3):
            await store.create("SELECT 1", sha256_hex("test-key-1"), f"q{i}")

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            limited = await client.post(
                "/ask/stream",
                json={"question": "SELECT 1"},
                headers={"Authorization": "Bearer test-key-1"},
            )
            normal = await client.post(
                "/ask",
                json={"question": "normal"},
                headers={"Authorization": "Bearer test-key-1"},
            )
        assert limited.status_code == 429
        assert limited.headers.get("Retry-After") == "1"
        assert normal.status_code == 200
        assert normal.json()["status"] == "OK"

    asyncio.run(run())


def test_three_pending_streams_do_not_block_normal_ask() -> None:
    async def run() -> None:
        _prepare(InMemoryApprovalStore(default_ttl_seconds=60))
        slot = asyncio.Semaphore(2)
        app.state.agent_slots = slot
        FakeLLM(
            responses=[
                "SELECT country, COUNT(*) FROM countries GROUP BY country",
                "SELECT country, COUNT(*) FROM countries GROUP BY country",
                "SELECT country, COUNT(*) FROM countries GROUP BY country",
            ]
        )
        normal_llm = FakeLLM(responses=["SELECT 1"])
        executor = SlowExecutor(delay=0.05)
        cache = DictAskCache()
        generators: list[object] = []
        holds: list[asyncio.Event] = []

        async def pending(i: int) -> None:
            await slot.acquire()
            request = Request(
                {
                    "type": "http",
                    "method": "POST",
                    "path": "/ask/stream",
                    "headers": [(b"authorization", b"Bearer test-key-1")],
                    "app": app,
                }
            )
            request.state.request_id = f"pending-{i}"
            generator = stream_ask(
                AskRequest(question=f"pending {i}"),
                request,
                FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"]),
                SlowExecutor(delay=0.05),
                "countries(id, name, country)",
                InMemoryApprovalStore(default_ttl_seconds=60),
                slot,
            )
            generators.append(generator)
            async for chunk in generator:
                if "event: approval_required" in chunk:
                    hold = asyncio.Event()
                    holds.append(hold)
                    hold.set()
                    continue

        tasks = [asyncio.create_task(pending(i)) for i in range(3)]
        for _ in range(100):
            if len(holds) == 3:
                break
            await asyncio.sleep(0.02)
        assert len(holds) == 3

        response = await ask(
            AskRequest(question="normal"),
            _request("normal-after-pending"),
            normal_llm,
            executor,
            "countries(id, name, country)",
            cache,
        )
        assert response.status == "OK"

        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for generator in generators:
            await generator.aclose()

    asyncio.run(run())
