import pytest
from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import reset_rate_limiter
from fastapi.testclient import TestClient


class FakeExecutor:
    def __init__(self, result: ExecutionResult) -> None:
        self.result = result
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        return self.result


@pytest.fixture()
def client():
    reset_rate_limiter()
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )
    app.dependency_overrides[get_executor] = lambda: FakeExecutor(ExecutionResult(rows=(("EGY",),)))
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_ask_stream_emits_done(client) -> None:
    with client.stream(
        "POST",
        "/ask/stream",
        json={"question": "countries"},
        headers={"Authorization": "Bearer test-key-1"},
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    assert "event: done" in body
    assert "OK" in body
