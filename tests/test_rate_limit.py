import pytest
from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.llm import FakeLLM
from app.main import app
from app.rate_limit import reset_rate_limiter
from fastapi.testclient import TestClient


class FakeExecutor:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        return ExecutionResult(rows=(("EGY",),))


@pytest.fixture()
def client():
    reset_rate_limiter()
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )
    executor = FakeExecutor()
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    with TestClient(app) as test_client:
        yield test_client, executor
    app.dependency_overrides.clear()
    reset_rate_limiter()


def test_five_per_minute_then_429(client) -> None:
    client, executor = client
    headers = {"Authorization": "Bearer test-key-1"}

    for _ in range(5):
        response = client.post("/ask", json={"question": "countries"}, headers=headers)
        assert response.status_code == 200

    limited = client.post("/ask", json={"question": "countries"}, headers=headers)

    assert limited.status_code == 429
    assert limited.json()["detail"] == "Rate limit exceeded"
    assert int(limited.headers["retry-after"]) > 0
    assert len(executor.calls) == 5


def test_forwarded_for_uses_first_ip(client) -> None:
    client, executor = client
    headers = {"Authorization": "Bearer test-key-1"}

    for _ in range(5):
        response = client.post(
            "/ask",
            json={"question": "countries"},
            headers={**headers, "X-Forwarded-For": "203.0.113.9, 198.51.100.1"},
        )
        assert response.status_code == 200

    limited = client.post(
        "/ask",
        json={"question": "countries"},
        headers={**headers, "X-Forwarded-For": "203.0.113.9, 198.51.100.1"},
    )
    assert limited.status_code == 429

    other = client.post(
        "/ask",
        json={"question": "countries"},
        headers={**headers, "X-Forwarded-For": "198.51.100.1"},
    )
    assert other.status_code == 200
    assert len(executor.calls) == 6


def test_question_limit_is_500(client) -> None:
    client, _ = client
    reset_rate_limiter()
    response = client.post(
        "/ask",
        json={"question": "a" * 501},
        headers={"Authorization": "Bearer test-key-1"},
    )
    assert response.status_code == 422
