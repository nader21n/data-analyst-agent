import asyncio
from datetime import UTC, datetime, timedelta

from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.approvals import InMemoryApprovalStore
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import InMemoryRateLimiter, get_rate_limiter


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
    app.state.approval_store = store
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
