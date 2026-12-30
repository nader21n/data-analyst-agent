import pytest
from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
from app.cache import NullCache, get_cache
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


@pytest.fixture()
def client():
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )
    app.dependency_overrides[get_executor] = lambda: FakeExecutor(
        [ExecutionResult(rows=(("EGY",),))]
    )
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    rate_limiter = InMemoryRateLimiter(limit=1000, window_seconds=60)
    app.dependency_overrides[get_rate_limiter] = lambda: rate_limiter
    app.dependency_overrides[get_cache] = lambda: NullCache()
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
    assert body["status"] == "OK"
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
    assert body["status"] == "GUARD_REFUSED"
    assert body["refusal_reason"] == "RELATION_NOT_ALLOWED"
    assert executor.calls == []


def test_ask_passes_schema_context_to_llm() -> None:
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",),))])
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    rate_limiter = InMemoryRateLimiter(limit=1000, window_seconds=60)
    app.dependency_overrides[get_rate_limiter] = lambda: rate_limiter
    app.dependency_overrides[get_cache] = lambda: NullCache()

    with TestClient(app) as test_client:
        response = test_client.post(
            "/ask",
            json={"question": "countries with schema"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    assert response.status_code == 200
    user_content = next(message.content for message in llm.calls[0] if message.role == "user")
    assert "Schema context:" in user_content
    assert "countries(id, name)" in user_content


class DictCache:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self.data[key] = value


def test_ask_rate_limit_returns_429():
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )
    app.dependency_overrides[get_executor] = lambda: FakeExecutor(
        [ExecutionResult(rows=(("EGY",),))]
    )
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    rate_limiter = InMemoryRateLimiter(limit=2, window_seconds=60)
    app.dependency_overrides[get_rate_limiter] = lambda: rate_limiter

    with TestClient(app) as test_client:
        for _ in range(2):
            response = test_client.post(
                "/ask",
                json={"question": "countries"},
                headers={"Authorization": "Bearer test-key-1"},
            )
            assert response.status_code == 200
        limited = test_client.post(
            "/ask",
            json={"question": "countries"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    assert limited.status_code == 429
    assert "Retry-After" in limited.headers
    assert limited.json()["detail"]["error"] == "rate_limit_exceeded"


def test_ask_uses_first_forwarded_for_ip():
    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT name FROM countries LIMIT 10"]
    )
    app.dependency_overrides[get_executor] = lambda: FakeExecutor(
        [ExecutionResult(rows=(("EGY",),))]
    )
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    rate_limiter = InMemoryRateLimiter(limit=1, window_seconds=60)
    app.dependency_overrides[get_rate_limiter] = lambda: rate_limiter

    with TestClient(app) as test_client:
        first = test_client.post(
            "/ask",
            json={"question": "countries"},
            headers={
                "Authorization": "Bearer test-key-1",
                "X-Forwarded-For": "203.0.113.9, 10.0.0.1",
            },
        )
        second = test_client.post(
            "/ask",
            json={"question": "countries"},
            headers={
                "Authorization": "Bearer test-key-1",
                "X-Forwarded-For": "203.0.113.10, 10.0.0.1",
            },
        )

    assert first.status_code == 200
    assert second.status_code == 200


def test_ask_rejects_questions_over_500_chars():
    rate_limiter = InMemoryRateLimiter(limit=1000, window_seconds=60)
    app.dependency_overrides[get_rate_limiter] = lambda: rate_limiter
    with TestClient(app) as test_client:
        response = test_client.post(
            "/ask",
            json={"question": "x" * 501},
            headers={"Authorization": "Bearer test-key-1"},
        )

    assert response.status_code == 422


def test_ask_cache_hit_skips_execution():
    cache = DictCache()
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",),))])
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    app.dependency_overrides[get_cache] = lambda: cache
    rate_limiter = InMemoryRateLimiter(limit=1000, window_seconds=60)
    app.dependency_overrides[get_rate_limiter] = lambda: rate_limiter

    with TestClient(app) as test_client:
        first = test_client.post(
            "/ask",
            json={"question": "countries"},
            headers={"Authorization": "Bearer test-key-1"},
        )
        second = test_client.post(
            "/ask",
            json={"question": "countries"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    assert first.status_code == 200
    assert first.json()["cached"] is False
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert len(executor.calls) == 1
    assert len(llm.calls) == 1
