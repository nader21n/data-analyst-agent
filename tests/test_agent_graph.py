import asyncio

from app.agent.executor import ExecutionResult
from app.agent.graph import run_agent
from app.llm import FakeLLM


class FakeExecutor:
    def __init__(self, results: list[ExecutionResult]) -> None:
        self.results = results
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        if not self.results:
            raise AssertionError("FakeExecutor exhausted")
        return self.results.pop(0)


def test_ok_path_executes_once() -> None:
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",),))])

    state = asyncio.run(
        run_agent(llm, executor, question="countries", schema_context="countries(id, name)")
    )

    assert state["status"] == "OK"
    assert state["rows"] == (("EGY",),)
    assert state["truncated"] is False
    assert state["repair_count"] == 0
    assert len(executor.calls) == 1


def test_guard_refusal_never_executes() -> None:
    llm = FakeLLM(responses=["SELECT * FROM pg_user"])
    executor = FakeExecutor([ExecutionResult(rows=(("x",),))])

    state = asyncio.run(run_agent(llm, executor, question="users"))

    assert state["status"] == "GUARD_REFUSED"
    assert state["guard_reason"] == "RELATION_NOT_ALLOWED"
    assert executor.calls == []


def test_repairs_once_then_executes() -> None:
    llm = FakeLLM(responses=["SELECT FROM", "SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",),))])

    state = asyncio.run(run_agent(llm, executor, question="countries"))

    assert state["status"] == "OK"
    assert state["repair_count"] == 1
    assert len(executor.calls) == 1


def test_repair_limit_stops_before_execution() -> None:
    llm = FakeLLM(responses=["SELECT FROM", "SELECT FROM", "SELECT FROM"])
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",),))])

    state = asyncio.run(run_agent(llm, executor, question="countries"))

    assert state["status"] == "REPAIR_LIMIT"
    assert state["repair_count"] == 2
    assert executor.calls == []


def test_transient_error_retries_same_sql_once() -> None:
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor(
        [
            ExecutionResult(error="transient", transient=True),
            ExecutionResult(rows=(("EGY",),)),
        ]
    )

    state = asyncio.run(run_agent(llm, executor, question="countries"))

    assert state["status"] == "OK"
    assert state["execution_attempts"] == 2
    assert len(executor.calls) == 2


def test_execution_error_exhausts_retries() -> None:
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor(
        [
            ExecutionResult(error="transient", transient=True),
            ExecutionResult(error="transient", transient=True),
        ]
    )

    state = asyncio.run(run_agent(llm, executor, question="countries"))

    assert state["status"] == "EXECUTION_ERROR"
    assert state["execution_attempts"] == 2
    assert len(executor.calls) == 2


def test_truncation_is_explicit() -> None:
    llm = FakeLLM(responses=["SELECT name FROM countries LIMIT 10"])
    executor = FakeExecutor([ExecutionResult(rows=(("EGY",), ("IRQ",)), truncated=True)])

    state = asyncio.run(run_agent(llm, executor, question="countries"))

    assert state["status"] == "TRUNCATED"
    assert state["truncated"] is True
    assert "truncated" in (state["final_answer"] or "")
