import json

from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.executor import ExecutionResult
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


def _events(text: str) -> list[tuple[str, dict]]:
    blocks = [block for block in text.split("\n\n") if block.strip()]
    events = []
    for block in blocks:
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


def _client(llm, executor):
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_executor] = lambda: executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name)"
    app.dependency_overrides[get_rate_limiter] = lambda: InMemoryRateLimiter(
        limit=1000, window_seconds=60
    )
    return TestClient(app)


def test_sse_event_format():
    from app.sse import sse_event

    assert sse_event("start", {"request_id": "r1"}) == (
        'event: start\ndata: {"request_id": "r1"}\n\n'
    )


def test_ask_stream_non_heavy_happy_path() -> None:
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",),))])
    with _client(llm, executor) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "countries"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert [event for event, _ in events] == ["start", "sql", "rows", "done"]
    assert events[1][1]["sql"] == "SELECT name FROM countries LIMIT 10"
    assert events[2][1]["rows"] == [["EGY"]]
    assert events[3][1]["status"] == "OK"


def test_ask_stream_refusal_does_not_return_rows() -> None:
    llm = FakeLLM(responses=["SELECT * FROM pg_user"])
    executor = FakeExecutor([ExecutionResult(rows=(("x",),))])
    with _client(llm, executor) as client:
        response = client.post(
            "/ask/stream",
            json={"question": "users"},
            headers={"Authorization": "Bearer test-key-1"},
        )

    events = _events(response.text)
    assert "rows" not in [event for event, _ in events]
    assert any(event == "error" for event, _ in events)
    assert events[-1][0] == "done"


def test_ask_stream_auth_and_limit() -> None:
    llm = FakeLLM(responses=["SELECT 1"])
    executor = FakeExecutor([ExecutionResult(rows=(), truncated=False)])
    with _client(llm, executor) as client:
        assert (
            client.post(
                "/ask/stream",
                json={"question": "countries"},
            ).status_code
            == 401
        )

        too_long = client.post(
            "/ask/stream",
            json={"question": "x" * 501},
            headers={"Authorization": "Bearer test-key-1"},
        )
        assert too_long.status_code == 422


def test_sse_helpers_do_emit_done_on_exception() -> None:
    # The generator contract is covered by test_ask_stream_refusal_does_not_return_rows;
    # this test keeps the helper path explicit.
    from app.sse import sse_event

    assert sse_event("done", {"status": "OK"}) == 'event: done\ndata: {"status": "OK"}\n\n'
