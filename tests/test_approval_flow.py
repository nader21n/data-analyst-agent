import asyncio
import json

from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.approvals import InMemoryApprovalStore, get_approval_store, sha256_hex
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import InMemoryRateLimiter, get_rate_limiter
from fastapi.testclient import TestClient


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


def _client(llm, executor, store) -> TestClient:
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name, country)"
    app.dependency_overrides[get_rate_limiter] = lambda: InMemoryRateLimiter(
        limit=1000, window_seconds=60
    )
    app.dependency_overrides[get_approval_store] = lambda: store
    return TestClient(app)


def test_stream_heavy_approval_required_then_approved() -> None:
    llm = FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"])
    executor = FakeExecutor([ExecutionResult(rows=(("1",),))])
    store = AutoApproveStore()
    with _client(llm, executor, store) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "join"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    events = _events(response.text)
    assert [event for event, _ in events] == [
        "start",
        "sql",
        "approval_required",
        "rows",
        "done",
    ]
    assert events[2][1]["reason"] == "heavy_sql"
    assert events[3][1]["rows"] == [["1"]]
    assert executor.calls == ["SELECT country, COUNT(*) FROM countries GROUP BY country"]


def test_stream_heavy_denied_does_not_execute() -> None:
    llm = FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"])
    executor = FakeExecutor([ExecutionResult(rows=(("1",),))])
    store = DenyStore()
    with _client(llm, executor, store) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "join"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    events = _events(response.text)
    assert "rows" not in [event for event, _ in events]
    assert any(event == "denied" for event, _ in events)
    assert events[-1][0] == "done"
    assert executor.calls == []


def test_approval_endpoints_approve_deny_and_conflict() -> None:
    store = InMemoryApprovalStore(default_ttl_seconds=60)

    async def setup() -> tuple[str, str]:
        approved = await store.create("SELECT 1", sha256_hex("principal"), sha256_hex("q1"))
        denied = await store.create("SELECT 2", sha256_hex("principal"), sha256_hex("q2"))
        return approved.approval_id, denied.approval_id

    with TestClient(app) as client:

        async def setup() -> tuple[str, str]:
            store = app.state.approval_store
            approved = await store.create("SELECT 1", sha256_hex("principal"), sha256_hex("q1"))
            denied = await store.create("SELECT 2", sha256_hex("principal"), sha256_hex("q2"))
            return approved.approval_id, denied.approval_id

        approved_id, denied_id = asyncio.run(setup())
        app.dependency_overrides[get_approval_store] = lambda: app.state.approval_store
        headers = {"Authorization": "Bearer test-key-1"}
        missing = client.post(
            f"/approvals/{approved_id}/approve",
            headers=headers,
        )
        assert missing.status_code == 200
        assert missing.json()["status"] == "approved"

        denied = client.post(
            f"/approvals/{denied_id}/deny",
            headers=headers,
        )
        assert denied.status_code == 200
        assert denied.json()["status"] == "denied"

        conflict = client.post(
            f"/approvals/{approved_id}/approve",
            headers=headers,
        )
        assert conflict.status_code == 409

        not_found = client.post(
            "/approvals/missing/approve",
            headers=headers,
        )
        assert not_found.status_code == 404

        no_auth = client.post(f"/approvals/{denied_id}/approve")
        assert no_auth.status_code == 401
