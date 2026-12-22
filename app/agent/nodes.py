import re

from app.agent.executor import Executor
from app.agent.state import AgentState
from app.llm import ChatMessage, LLMClient
from app.sql_guard import guard_sql

MAX_REPAIRS = 2
MAX_EXECUTION_RETRIES = 1

_SYSTEM_PROMPT = (
    "You are a SQL generator. Return only one SQL query. "
    "Do not include explanations, markdown fences, or multiple statements. "
    "Use the provided schema context. Never include secrets. "
    "Use public.observations.value for exact values; join public.indicators on "
    "indicator_code = code and public.countries on country_iso3 = iso3. "
    "Use public.countries.short_name for common country names; name is the official name. "
    "Use full indicator codes when known; do not use ILIKE name patterns instead. "
    "Do not use public.v_country_year for exact answers; it can be stale or use different columns. "
    "Return one column and one row for scalar questions; for highest/lowest questions, "
    "order and limit to one row. For country questions, return country_iso3, not country_name. "
    "Do not add LIMIT unless the question asks for a top/n answer."
)


def _extract_sql(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        match = re.search(r"```(?:sql)?\s*(.*?)\s*```", stripped, re.S | re.I)
        if match:
            stripped = match.group(1)
    # The executor only needs one statement; split on the first statement terminator.
    if ";" in stripped:
        stripped = stripped.split(";", 1)[0]
    return stripped.strip()


def _messages(
    question: str, schema_context: str, previous_sql: str | None, error: str | None
) -> list[ChatMessage]:
    user = f"Question: {question}\n\nSchema context:\n{schema_context}"
    if previous_sql or error:
        user += (
            f"\n\nPrevious SQL:\n{previous_sql or '(none)'}"
            f"\n\nPrevious error/reason:\n{error or '(none)'}"
            "\n\nReturn one corrected SQL query only."
        )
    return [
        ChatMessage(role="system", content=_SYSTEM_PROMPT),
        ChatMessage(role="user", content=user),
    ]


def _final(state: AgentState, status: str, answer: str) -> dict:
    return {"status": status, "final_answer": answer}


async def normalize(state: AgentState) -> dict:
    return {"status": "RUNNING"}


async def generate(state: AgentState, llm: LLMClient) -> dict:
    messages = _messages(state["question"], state["schema_context"], None, None)
    result = await llm.complete(messages)
    return {
        "sql": _extract_sql(result.text),
        "attempts": state.get("attempts", 0) + 1,
        "status": "GENERATING",
    }


async def guard(state: AgentState) -> dict:
    result = guard_sql(state["sql"] or "")
    allowed = bool(result.allowed)
    reason = result.reason_codes[0] if result.reason_codes else None
    repair_needed = not allowed and reason == "PARSE_ERROR" and state["repair_count"] < MAX_REPAIRS
    if allowed:
        status = "GUARD_PASSED"
    elif repair_needed:
        status = "REPAIRING"
    elif reason == "PARSE_ERROR" and state["repair_count"] >= MAX_REPAIRS:
        status = "REPAIR_LIMIT"
    else:
        status = "GUARD_REFUSED"
    return {
        "guard_allowed": allowed,
        "guard_reason": reason,
        "repair_needed": repair_needed,
        "status": status,
    }


async def repair(state: AgentState, llm: LLMClient) -> dict:
    messages = _messages(
        state["question"],
        state["schema_context"],
        state["sql"],
        state["guard_reason"],
    )
    result = await llm.complete(messages)
    return {
        "sql": _extract_sql(result.text),
        "repair_count": state["repair_count"] + 1,
        "status": "REPAIRING",
    }


async def execute(state: AgentState, executor: Executor) -> dict:
    attempt = state["execution_attempts"] + 1
    result = await executor.execute(state["sql"] or "")
    if result.error:
        if result.transient and attempt <= MAX_EXECUTION_RETRIES:
            return {
                "execution_status": "RETRY",
                "last_error": result.error,
                "execution_attempts": attempt,
                "status": "RETRYING",
            }
        return {
            "execution_status": "ERROR",
            "last_error": result.error,
            "execution_attempts": attempt,
            "status": "EXECUTION_ERROR",
        }
    return {
        "execution_status": "TRUNCATED" if result.truncated else "OK",
        "rows": result.rows,
        "truncated": result.truncated,
        "last_error": None,
        "execution_attempts": attempt,
        "status": "TRUNCATED" if result.truncated else "OK",
    }


async def retry(state: AgentState) -> dict:
    return {"status": "RETRYING"}


async def answer(state: AgentState) -> dict:
    if state["truncated"]:
        return _final(state, "TRUNCATED", "Query executed and results were truncated.")
    return _final(state, "OK", "Query executed successfully.")


async def refuse(state: AgentState) -> dict:
    return _final(
        state,
        "GUARD_REFUSED",
        f"Refused by the SQL guard: {state['guard_reason'] or 'policy violation'}.",
    )


async def repair_limit(state: AgentState) -> dict:
    return _final(state, "REPAIR_LIMIT", "SQL repair limit reached; no safe query was produced.")


async def error(state: AgentState) -> dict:
    return _final(state, "EXECUTION_ERROR", "Execution failed. See the API error code.")
