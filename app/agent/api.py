import hashlib
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from app.agent.executor import Executor
from app.agent.graph import run_agent
from app.agent.postgres_executor import PostgresExecutor
from app.auth import bearer_scheme, require_api_key
from app.cache import AskCache, get_cache
from app.config import get_settings
from app.llm import LLMClient, LLMNotConfigured
from app.llm_clients import build_llm_client
from app.rate_limit import enforce_rate_limit
from app.schema_context import build_schema_context
from app.sse import sse_event
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.responses import StreamingResponse

logger = logging.getLogger("app.agent.api")
router = APIRouter()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


class AskResponse(BaseModel):
    status: str
    cached: bool = False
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


def _cache_key(question: str, schema_context: str) -> str:
    settings = get_settings()
    schema_hash = hashlib.sha256(schema_context.encode("utf-8")).hexdigest()[:16]
    payload = json.dumps(
        {
            "question": question.strip(),
            "schema": schema_hash,
            "primary": settings.llm_primary_provider,
            "models": [settings.groq_model, settings.google_model],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return "ask:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def stream_ask(
    payload: AskRequest,
    request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    executor: Annotated[Executor, Depends(get_executor)],
    schema_context: Annotated[str, Depends(get_schema_context)],
) -> AsyncIterator[str]:
    request_id = getattr(request.state, "request_id", "")
    yield sse_event("start", {"request_id": request_id})

    try:
        state = await run_agent(
            llm,
            executor,
            question=payload.question,
            schema_context=schema_context,
            request_id=request_id,
        )
    except Exception:
        logger.exception("ask_stream_failed")
        yield sse_event("error", {"status": "EXECUTION_ERROR", "message": "execution_failed"})
        yield sse_event("done", {"status": "EXECUTION_ERROR"})
        return

    status = state.get("status")
    yield sse_event("sql", {"sql": state.get("sql")})

    if status == "OK":
        yield sse_event(
            "rows",
            {
                "rows": _rows(state.get("rows") or ()) or [],
                "truncated": bool(state.get("truncated")),
            },
        )
    else:
        reason = state.get("guard_reason") or state.get("last_error")
        yield sse_event("error", {"status": status, "reason": reason})

    yield sse_event(
        "done",
        {"status": status, "repairs": int(state.get("repair_count", 0))},
    )


@router.post(
    "/ask",
    dependencies=[
        Depends(require_api_key),
        Depends(bearer_scheme),
        Depends(enforce_rate_limit),
    ],
)
async def ask(
    payload: AskRequest,
    request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    executor: Annotated[Executor, Depends(get_executor)],
    schema_context: Annotated[str, Depends(get_schema_context)],
    cache: Annotated[AskCache, Depends(get_cache)],
) -> AskResponse:
    cache_key = _cache_key(payload.question, schema_context)
    cached = await cache.get(cache_key)
    if cached is not None:
        return AskResponse.model_validate_json(cached).model_copy(update={"cached": True})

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

    status = state["status"]
    refusal_reason = (
        state.get("guard_reason") if status in {"GUARD_REFUSED", "REPAIR_LIMIT"} else None
    )
    error = state.get("last_error") if status == "EXECUTION_ERROR" else None
    response = AskResponse(
        status=status,
        sql=state.get("sql"),
        rows=_rows(state.get("rows") or ()),
        truncated=bool(state.get("truncated")),
        refusal_reason=refusal_reason,
        repairs=int(state.get("repair_count", 0)),
        error=error,
    )
    if response.status in {"OK", "GUARD_REFUSED"}:
        await cache.set(cache_key, response.model_dump_json(), get_settings().cache_ttl_seconds)
    return response


@router.post(
    "/ask/stream",
    dependencies=[
        Depends(require_api_key),
        Depends(bearer_scheme),
        Depends(enforce_rate_limit),
    ],
)
async def ask_stream(
    payload: AskRequest,
    request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    executor: Annotated[Executor, Depends(get_executor)],
    schema_context: Annotated[str, Depends(get_schema_context)],
) -> StreamingResponse:
    return StreamingResponse(
        stream_ask(payload, request, llm, executor, schema_context),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
