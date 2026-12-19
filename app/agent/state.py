from typing import TypedDict


class AgentState(TypedDict):
    request_id: str
    question: str
    schema_context: str
    sql: str | None
    guard_allowed: bool
    guard_reason: str | None
    repair_needed: bool
    attempts: int
    repair_count: int
    execution_attempts: int
    execution_status: str | None
    rows: tuple[tuple, ...]
    truncated: bool
    last_error: str | None
    final_answer: str | None
    status: str
