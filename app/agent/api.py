import asyncio
import hashlib
import hmac
import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any

from app.agent.executor import Executor
from app.agent.graph import run_agent
from app.agent.heavy import is_heavy_sql
from app.agent.nodes import (
    MAX_REPAIRS,
    answer,
    error,
    execute,
    generate,
    guard,
    normalize,
    refuse,
    repair,
    repair_limit,
)
from app.agent.postgres_executor import PostgresExecutor
from app.approvals import (
    ApprovalRequest,
    ApprovalStatus,
    ApprovalStore,
    get_approval_store,
    sha256_hex,
)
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


async def _acquire_slot(
    request: Request,
    slot: asyncio.Semaphore,
    *,
    timeout: float | None = None,
) -> bool:
    try:
        await asyncio.wait_for(
            slot.acquire(),
            timeout=get_settings().approval_slot_wait_seconds if timeout is None else timeout,
        )
        return True
    except TimeoutError:
        return False


async def _pending_count(store: ApprovalStore, principal_hash: str | None) -> tuple[int, int]:
    if hasattr(store, "pending_count"):
        total = await store.pending_count()
        per_key = await store.pending_count(principal_hash)
        return total, per_key
    return 0, 0


async def _wait_for_approval(
    store: ApprovalStore,
    approval_id: str,
    poll_interval: float = 0.5,
) -> ApprovalRequest:
    while True:
        approval = await store.get(approval_id)
        if approval is not None and approval.status in {
            ApprovalStatus.approved,
            ApprovalStatus.denied,
            ApprovalStatus.expired,
        }:
            return approval
        await asyncio.sleep(poll_interval)


async def stream_ask(
    payload: AskRequest,
    request: Request,
    llm: Annotated[LLMClient, Depends(get_llm)],
    executor: Annotated[Executor, Depends(get_executor)],
    schema_context: Annotated[str, Depends(get_schema_context)],
    approval_store: Annotated[ApprovalStore, Depends(get_approval_store)],
    slot: asyncio.Semaphore,
) -> AsyncIterator[str]:
    request_id = getattr(request.state, "request_id", "")
    principal = request_id or request.headers.get("authorization", "")
    principal_hash = sha256_hex(principal)
    slot_held = True
    yield sse_event("start", {"request_id": request_id})

    try:
        state: dict[str, Any] = {
            "question": payload.question,
            "schema_context": schema_context,
            "request_id": request_id,
            "approved": False,
            "approval_id": None,
            "approval_status": None,
            "execution_attempts": 0,
            "repair_count": 0,
        }
        state.update(await normalize(state))

        while True:
            state.update(await generate(state, llm))
            state.update(await guard(state))

            if not state.get("guard_allowed"):
                if state.get("repair_needed") and state.get("repair_count", 0) < MAX_REPAIRS:
                    state.update(await repair(state, llm))
                    continue
                if state.get("status") == "REPAIR_LIMIT":
                    state.update(await repair_limit(state))
                else:
                    state.update(await refuse(state))
                yield sse_event(
                    "error",
                    {
                        "status": state.get("status"),
                        "reason": state.get("guard_reason") or state.get("last_error"),
                    },
                )
                yield sse_event(
                    "done",
                    {"status": state.get("status"), "repairs": int(state.get("repair_count", 0))},
                )
                return

            yield sse_event("sql", {"sql": state.get("sql")})

            heavy = is_heavy_sql(state.get("sql") or "")
            if heavy and not state.get("approved"):
                if not state.get("approval_id"):
                    settings = get_settings()
                    total_pending, per_key_pending = await _pending_count(
                        approval_store,
                        principal_hash,
                    )
                    if (
                        total_pending >= settings.max_pending_approvals
                        or per_key_pending >= settings.max_pending_approvals_per_key
                    ):
                        yield sse_event(
                            "error",
                            {
                                "status": "PENDING_APPROVALS",
                                "reason": "approval_limit_reached",
                            },
                        )
                        yield sse_event("done", {"status": "PENDING_APPROVALS"})
                        return
                    approval = await approval_store.create(
                        state["sql"],
                        requesting_principal_hash=principal_hash,
                        question_hash=sha256_hex(payload.question),
                        ttl_seconds=settings.approval_ttl_seconds,
                    )
                else:
                    approval = await approval_store.get(state["approval_id"])
                    if approval is None:
                        yield sse_event("error", {"status": "APPROVAL_NOT_FOUND"})
                        yield sse_event("done", {"status": "APPROVAL_NOT_FOUND"})
                        return
                state["approval_id"] = approval.approval_id
                state["approval_status"] = approval.status.value
                expires_in = max(
                    0,
                    int((approval.expires_at - datetime.now(UTC)).total_seconds()),
                )
                yield sse_event(
                    "approval_required",
                    {
                        "approval_id": approval.approval_id,
                        "reason": "heavy_sql",
                        "expires_in": expires_in,
                    },
                )
                slot.release()
                slot_held = False
                resolved = await _wait_for_approval(
                    approval_store,
                    approval.approval_id,
                )
                if resolved is None:
                    yield sse_event("approval_expired", {"status": "expired"})
                    yield sse_event("done", {"status": "expired"})
                    return
                state["approval_status"] = resolved.status.value
                if resolved.status is not ApprovalStatus.approved:
                    event = (
                        "denied" if resolved.status is ApprovalStatus.denied else "approval_expired"
                    )
                    yield sse_event(event, {"status": resolved.status.value})
                    yield sse_event("done", {"status": resolved.status.value})
                    return

                if not hmac.compare_digest(resolved.sql_hash, sha256_hex(resolved.sql)):
                    yield sse_event(
                        "error",
                        {"status": "APPROVAL_HASH_MISMATCH", "reason": "stored_sql_hash"},
                    )
                    yield sse_event("done", {"status": "APPROVAL_HASH_MISMATCH"})
                    return

                candidate = dict(state)
                candidate["sql"] = resolved.sql
                candidate["repair_count"] = 0
                fresh = await guard(candidate)
                if not fresh.get("guard_allowed"):
                    yield sse_event(
                        "error",
                        {
                            "status": "GUARD_REFUSED",
                            "reason": fresh.get("guard_reason"),
                        },
                    )
                    yield sse_event("done", {"status": "GUARD_REFUSED"})
                    return

                if not await _acquire_slot(request, slot):
                    yield sse_event(
                        "error",
                        {"status": "BUSY", "reason": "agent_slot_timeout"},
                    )
                    yield sse_event("done", {"status": "BUSY"})
                    return
                slot_held = True
                state["sql"] = resolved.sql
                state.update(fresh)
                state["approved"] = True
            result = await execute(state, executor)
            state.update(result)

            if result.get("execution_status") == "RETRY":
                continue

            if result.get("execution_status") in {"OK", "TRUNCATED"}:
                state.update(await answer(state))
                yield sse_event(
                    "rows",
                    {
                        "rows": _rows(state.get("rows") or ()) or [],
                        "truncated": bool(state.get("truncated")),
                    },
                )
                yield sse_event(
                    "done",
                    {
                        "status": state.get("status"),
                        "repairs": int(state.get("repair_count", 0)),
                    },
                )
                return

            state.update(await error(state))
            yield sse_event(
                "error",
                {
                    "status": state.get("status"),
                    "reason": state.get("last_error"),
                },
            )
            yield sse_event(
                "done",
                {"status": state.get("status"), "repairs": int(state.get("repair_count", 0))},
            )
            return
    except Exception:
        logger.exception("ask_stream_failed")
        yield sse_event("error", {"status": "EXECUTION_ERROR", "message": "execution_failed"})
        yield sse_event("done", {"status": "EXECUTION_ERROR"})
    finally:
        if (
            state.get("approval_id")
            and state.get("approval_status") == "pending"
            and not state.get("approved")
        ):
            cancel = getattr(approval_store, "cancel", None)
            if cancel is not None:
                try:
                    await cancel(state["approval_id"])
                except Exception:
                    logger.warning("approval cancellation failed", exc_info=True)
        if slot_held:
            slot.release()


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

    slot = getattr(request.app.state, "agent_slots", None)
    if slot is None or not await _acquire_slot(request, slot):
        raise HTTPException(
            status_code=503,
            detail={"error": "busy"},
            headers={"Retry-After": "1"},
        )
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
    finally:
        slot.release()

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
    approval_store: Annotated[ApprovalStore, Depends(get_approval_store)],
) -> StreamingResponse:
    authorization = request.headers.get("authorization", "")
    principal_hash = sha256_hex(authorization.removeprefix("Bearer "))
    total_pending, per_key_pending = await _pending_count(approval_store, principal_hash)
    if (
        total_pending >= get_settings().max_pending_approvals
        or per_key_pending >= get_settings().max_pending_approvals_per_key
    ):
        raise HTTPException(
            status_code=429,
            detail={"error": "pending_approvals_exceeded"},
            headers={"Retry-After": "1"},
        )

    slot = getattr(request.app.state, "agent_slots", None)
    if slot is None or not await _acquire_slot(request, slot):
        raise HTTPException(
            status_code=503,
            detail={"error": "busy"},
            headers={"Retry-After": "1"},
        )

    async def generator():
        async for chunk in stream_ask(
            payload,
            request,
            llm,
            executor,
            schema_context,
            approval_store,
            slot,
        ):
            yield chunk

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
