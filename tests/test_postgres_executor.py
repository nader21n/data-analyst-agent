import asyncio

import psycopg
from app.agent.postgres_executor import PostgresExecutor


class _Ctx:
    def __init__(self, value: object) -> None:
        self.value = value

    def __enter__(self) -> object:
        return self.value

    def __exit__(self, *exc: object) -> bool:
        return False


class FakeCursor:
    def __init__(self, rows: list[tuple], error: Exception | None = None) -> None:
        self.rows = rows
        self.error = error
        self.statements: list[str] = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def execute(self, sql: str) -> None:
        self.statements.append(sql)
        if self.error is not None:
            raise self.error

    def fetchmany(self, size: int) -> list[tuple]:
        return self.rows[:size]


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        self._cursor = cursor

    def transaction(self) -> _Ctx:
        return _Ctx(self)

    def cursor(self) -> FakeCursor:
        return self._cursor


class FakePool:
    def __init__(self, cursor: FakeCursor) -> None:
        self._connection = FakeConnection(cursor)

    def connection(self) -> _Ctx:
        return _Ctx(self._connection)


def _executor(
    rows: list[tuple], *, error: Exception | None = None
) -> tuple[PostgresExecutor, FakeCursor]:
    cursor = FakeCursor(rows, error)
    executor = PostgresExecutor(pool_factory=lambda: FakePool(cursor))
    return executor, cursor


def test_executor_read_only_timeout_and_row_cap() -> None:
    rows = [(i,) for i in range(201)]
    executor, cursor = _executor(rows)

    result = asyncio.run(executor.execute("SELECT 1"))

    assert result.error is None
    assert len(result.rows) == 200
    assert result.truncated is True
    assert "SET TRANSACTION READ ONLY" in cursor.statements
    assert "SET LOCAL statement_timeout = '5s'" in cursor.statements


def test_executor_exact_limit_is_not_truncated() -> None:
    rows = [(i,) for i in range(200)]
    executor, cursor = _executor(rows)

    result = asyncio.run(executor.execute("SELECT 1"))

    assert result.error is None
    assert len(result.rows) == 200
    assert result.truncated is False
    assert cursor.statements[-1] == "SELECT 1"


def test_executor_maps_query_canceled() -> None:
    executor, cursor = _executor([], error=psycopg.errors.QueryCanceled("canceled"))

    result = asyncio.run(executor.execute("SELECT pg_sleep(10)"))

    assert result.error == "query_canceled"
    assert result.transient is False
    assert result.rows == ()
