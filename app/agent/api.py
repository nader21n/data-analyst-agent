import logging
from typing import Annotated, Any

from app.agent.executor import Executor
from app.agent.graph import run_agent
from app.agent.postgres_executor import PostgresExecutor
from app.auth import bearer_scheme, require_api_key
from app.llm import LLMClient, LLMNotConfigured
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

logger = logging.getLogger("app.agent.api")
router = APIRouter()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)


class AskResponse(BaseModel):
    status: str
    sql: str | None = None
    rows: list[list[Any]] | None = None
    truncated: bool = False
    refusal_reason: str | None = None
    repairs: int = 0
    error: str | None = None


def get_llm() -> LLMClient:
    raise HTTPException(status_code=503, detail="LLM is not configured")


def get_executor() -> Executor:
    return PostgresExecutor()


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
) -> AskResponse:
    try:
        state = await run_agent(
            llm,
            executor,
            question=payload.question,
            schema_context="",
            request_id=getattr(request.state, "request_id", ""),
        )
    except LLMNotConfigured as exc:
        logger.warning("llm_not_configured: %s", exc)
        return AskResponse(status="EXECUTION_ERROR", error="llm_not_configured")
    except Exception:
        logger.exception("ask_failed")
        return AskResponse(status="EXECUTION_ERROR", error="execution_failed")

    status = state["status"]
    refusal_reason = (
        state.get("guard_reason") if status in {"GUARD_REFUSED", "REPAIR_LIMIT"} else None
    )
    error = state.get("last_error") if status == "EXECUTION_ERROR" else None
    return AskResponse(
        status=status,
        sql=state.get("sql"),
        rows=_rows(state.get("rows") or ()),
        truncated=bool(state.get("truncated")),
        refusal_reason=refusal_reason,
        repairs=int(state.get("repair_count", 0)),
        error=error,
    )
