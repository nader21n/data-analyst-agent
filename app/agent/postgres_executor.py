import asyncio
from collections.abc import Callable
from typing import Any

import psycopg
from app.agent.executor import ExecutionResult
from app.db import ensure_readonly_pool

MAX_ROWS = 200
STATEMENT_TIMEOUT = "5s"


class PostgresExecutor:
    def __init__(
        self,
        *,
        pool_factory: Callable[[], Any] = ensure_readonly_pool,
        max_rows: int = MAX_ROWS,
        statement_timeout: str = STATEMENT_TIMEOUT,
    ) -> None:
        self._pool_factory = pool_factory
        self._max_rows = max_rows
        self._statement_timeout = statement_timeout

    async def execute(self, sql: str) -> ExecutionResult:
        if not sql or not sql.strip():
            return ExecutionResult(error="empty_sql", transient=False)
        return await asyncio.to_thread(self._run, sql)

    def _run(self, sql: str) -> ExecutionResult:
        try:
            with self._pool_factory().connection() as conn:
                with conn.transaction():
                    with conn.cursor() as cur:
                        cur.execute("SET TRANSACTION READ ONLY")
                        cur.execute(f"SET LOCAL statement_timeout = '{self._statement_timeout}'")
                        cur.execute(sql)
                        rows = cur.fetchmany(self._max_rows + 1)
                        truncated = len(rows) > self._max_rows
                        return ExecutionResult(
                            rows=tuple(rows[: self._max_rows]),
                            truncated=truncated,
                        )
        except psycopg.errors.QueryCanceled:
            return ExecutionResult(error="query_canceled", transient=False)
        except (psycopg.errors.SerializationFailure, psycopg.errors.DeadlockDetected):
            return ExecutionResult(error="transient_db_error", transient=True)
        except psycopg.errors.InsufficientPrivilege:
            return ExecutionResult(error="permission_denied", transient=False)
        except psycopg.errors.ReadOnlySqlTransaction:
            return ExecutionResult(error="read_only_transaction", transient=False)
        except psycopg.Error as exc:
            return ExecutionResult(error=type(exc).__name__, transient=False)
