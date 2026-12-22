from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ExecutionResult:
    rows: tuple[tuple, ...] = ()
    truncated: bool = False
    error: str | None = None
    transient: bool = False


class Executor(Protocol):
    async def execute(self, sql: str) -> ExecutionResult: ...
