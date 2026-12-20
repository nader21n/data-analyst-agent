import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from app.agent.executor import Executor
from app.agent.graph import run_agent, run_agent_stream
from app.agent.postgres_executor import PostgresExecutor
from app.auth import bearer_scheme, require_api_key
from app.config import get_settings
from app.llm import LLMClient, LLMNotConfigured
from app.llm_clients import build_llm_client
from app.observability import get_tracer
from app.rate_limit import require_rate_limit
from app.schema_context import build_schema_context
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

logger = logging.getLogger("app.agent.api")
router = APIRouter()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


class AskResponse(BaseModel):
    status: str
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


def _update_span(span: Any, output: Any) -> None:
    if span is not None and hasattr(span, "update_output"):
        span.update_output(output)


def _rows(value: tuple[tuple, ...] | list[tuple]) -> list[list[Any]] | None:
    if not value:
        return None
    return [list(row) for row in value]


@router.post(
    "/ask/stream",
    dependencies=[Depends(require_api_key), Depends(bearer_scheme), Depends(require_rate_limit)],
)
async def ask_stream(
    payload: AskRequest,
    request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    executor: Annotated[Executor, Depends(get_executor)],
    schema_context: Annotated[str, Depends(get_schema_context)],
) -> StreamingResponse:
    tracer = get_tracer(get_settings())

    async def events():
        try:
            with tracer.trace("ask_stream", input={"question": payload.question}) as span:
                async for chunk in run_agent_stream(
                    llm,
                    executor,
                    question=payload.question,
                    schema_context=schema_context,
                    request_id=getattr(request.state, "request_id", ""),
                ):
                    yield f"data: {json.dumps(chunk, ensure_ascii=False, default=str)}\n\n"
                _update_span(span, {"status": "streamed"})
        except Exception:
            logger.exception("ask_stream_failed")
            yield 'event: error\ndata: {"error":"stream_failed"}\n\n'
        else:
            yield "event: done\ndata: {}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post(
    "/ask",
    dependencies=[Depends(require_api_key), Depends(bearer_scheme), Depends(require_rate_limit)],
)
async def ask(
    payload: AskRequest,
    request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    executor: Annotated[Executor, Depends(get_executor)],
    schema_context: Annotated[str, Depends(get_schema_context)],
) -> AskResponse:
    tracer = get_tracer(get_settings())
    with tracer.trace("ask", input={"question": payload.question}) as span:
        try:
            state = await run_agent(
                llm,
                executor,
                question=payload.question,
                schema_context=schema_context,
                request_id=getattr(request.state, "request_id", ""),
            )
            _update_span(span, {"status": state["status"]})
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
