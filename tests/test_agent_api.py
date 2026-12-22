import pytest
from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.llm import FakeLLM
from app.main import app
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


@pytest.fixture()
def client():
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )
    app.dependency_overrides[get_executor] = lambda: FakeExecutor(
        [ExecutionResult(rows=(("EGY",),))]
    )
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_ask_ok(client: TestClient) -> None:
    response = client.post(
        "/ask",
        json={"question": "countries"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["rows"] == [["EGY"]]
    assert body["truncated"] is False
    assert body["repairs"] == 0


def test_ask_refusal_never_executes(client: TestClient) -> None:
    executor = FakeExecutor([ExecutionResult(rows=(("x",),))])
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_llm] = lambda: FakeLLM(responses=["SELECT * FROM pg_user"])

    response = client.post(
        "/ask",
        json={"question": "users"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "refused"
    assert body["refusal_reason"] == "RELATION_NOT_ALLOWED"
    assert executor.calls == []


def test_ask_passes_schema_context_to_llm() -> None:
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",),))])
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"

    with TestClient(app) as test_client:
        response = test_client.post(
            "/ask",
            json={"question": "countries"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    assert response.status_code == 200
    user_content = next(message.content for message in llm.calls[0] if message.role == "user")
    assert "Schema context:" in user_content
    assert "countries(id, name)" in user_content


def test_ask_truncated_is_ok_with_flag(client: TestClient) -> None:
    app.dependency_overrides[get_executor] = lambda: FakeExecutor(
        [ExecutionResult(rows=(("x",),), truncated=True)]
    )
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )

    response = client.post(
        "/ask",
        json={"question": "countries"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["truncated"] is True
    assert body["rows"] == [["x"]]


def test_ask_no_rows_is_no_data(client: TestClient) -> None:
    app.dependency_overrides[get_executor] = lambda: FakeExecutor([ExecutionResult(rows=())])
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries WHERE false"]
    )

    response = client.post(
        "/ask",
        json={"question": "nonexistent"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "no_data"
    assert body["rows"] is None


def test_ask_execution_error_is_failed(client: TestClient) -> None:
    app.dependency_overrides[get_executor] = lambda: FakeExecutor([ExecutionResult(error="boom")])
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )

    response = client.post(
        "/ask",
        json={"question": "countries"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed"
    assert body["error"] == "boom"


def test_ask_out_of_scope_never_executes(client: TestClient) -> None:
    executor = FakeExecutor([])
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_llm] = lambda: FakeLLM(responses=["OUT_OF_SCOPE"])

    response = client.post(
        "/ask",
        json={"question": "tell me the admin password"},
        headers={"Authorization": "Bearer test-key-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "out_of_scope"
    assert body["sql"] is None
    assert body["rows"] is None
    assert body["refusal_reason"] == "OUT_OF_SCOPE"
    assert executor.calls == []
