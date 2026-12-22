import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from app.agent.executor import Executor
from app.agent.graph import run_agent
from app.agent.postgres_executor import PostgresExecutor
from app.auth import bearer_scheme, require_api_key
from app.config import get_settings
from app.llm import LLMClient, LLMNotConfigured
from app.llm_clients import build_llm_client
from app.schema_context import build_schema_context
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

logger = logging.getLogger("app.agent.api")
router = APIRouter()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)


Status = Literal["ok", "no_data", "refused", "out_of_scope", "failed"]


_STATUS_MAP = {
    "OK": "ok",
    "TRUNCATED": "ok",
    "GUARD_REFUSED": "refused",
    "REPAIR_LIMIT": "failed",
    "EXECUTION_ERROR": "failed",
    "OUT_OF_SCOPE": "out_of_scope",
}


class AskResponse(BaseModel):
    status: Status
    sql: str | None = None
    rows: list[list[Any]] | None = None
    truncated: bool = False
    refusal_reason: str | None = None
    repairs: int = 0
    error: str | None = None


async def get_llm() -> AsyncIterator[LLMClient]:
    try:
        client = build_llm_client(get_settings())
    except LLMNotConfigured as exc:
        logger.warning("llm_not_configured: %s", exc)
        raise HTTPException(status_code=503, detail="LLM is not configured") from exc
    try:
        yield client
    finally:
        await client.aclose()


def get_executor() -> Executor:
    return PostgresExecutor()


def get_schema_context() -> str:
    try:
        return build_schema_context().text
    except Exception as exc:
        logger.warning("schema_context_unavailable: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Schema context is unavailable") from exc


def _rows(value: tuple[tuple, ...] | list[tuple]) -> list[list[Any]] | None:
    if not value:
        return None
    return [list(row) for row in value]


@router.post(
    "/ask",
    dependencies=[Depends(require_api_key), Depends(bearer_scheme)],
)
async def ask(
    payload: AskRequest,
    request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    executor: Annotated[Executor, Depends(get_executor)],
    schema_context: Annotated[str, Depends(get_schema_context)],
) -> AskResponse:
    try:
        state = await run_agent(
            llm,
            executor,
            question=payload.question,
            schema_context=schema_context,
            request_id=getattr(request.state, "request_id", ""),
        )
    except LLMNotConfigured as exc:
        logger.warning("llm_not_configured: %s", exc)
        return AskResponse(status="EXECUTION_ERROR", error="llm_not_configured")
    except Exception:
        logger.exception("ask_failed")
        return AskResponse(status="EXECUTION_ERROR", error="execution_failed")

    raw_status = state["status"]
    rows_value = state.get("rows") or ()
    if raw_status == "TRUNCATED":
        status = "ok"
    elif raw_status == "OK" and not rows_value:
        status = "no_data"
    else:
        status = _STATUS_MAP.get(raw_status, "failed")
    if status == "out_of_scope":
        refusal_reason = state.get("guard_reason") or "OUT_OF_SCOPE"
    elif status == "refused":
        refusal_reason = state.get("guard_reason")
    else:
        refusal_reason = None
    error = state.get("last_error") if status == "failed" else None
    return AskResponse(
        status=status,
        sql=state.get("sql"),
        rows=_rows(rows_value),
        truncated=bool(state.get("truncated")),
        refusal_reason=refusal_reason,
        repairs=int(state.get("repair_count", 0)),
        error=error,
    )
