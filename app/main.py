import asyncio
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

import redis.asyncio
from app.agent.api import router as agent_router
from app.approval_redis import RedisApprovalStore
from app.approval_router import router as approval_router
from app.approvals import InMemoryApprovalStore
from app.auth import bearer_scheme, require_api_key
from app.config import get_settings
from app.db import close_readonly_pool, fetch_one
from app.rate_limit import InMemoryRateLimiter, RedisRateLimiter
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

logger = logging.getLogger("app")
logger.handlers[:] = []
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(message)s"))
logger.addHandler(handler)
logger.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    redis_client = (
        redis.asyncio.from_url(settings.redis_url, decode_responses=True)
        if settings.redis_url
        else None
    )
    app.state.redis = redis_client
    if settings.approval_backend == "redis":
        app.state.approval_store = RedisApprovalStore(
            redis_client,
            default_ttl_seconds=settings.approval_ttl_seconds,
        )
    else:
        app.state.approval_store = InMemoryApprovalStore(
            default_ttl_seconds=settings.approval_ttl_seconds
        )
    app.state.rate_limiter = (
        RedisRateLimiter(
            redis_client,
            limit=settings.rate_limit_per_minute,
            window_seconds=settings.rate_limit_window_seconds,
        )
        if redis_client is not None
        else InMemoryRateLimiter(
            limit=settings.rate_limit_per_minute,
            window_seconds=settings.rate_limit_window_seconds,
        )
    )
    app.state.agent_slots = asyncio.Semaphore(settings.max_concurrent_requests)

    async def cleanup_loop() -> None:
        while True:
            try:
                await app.state.approval_store.cleanup_expired()
            except Exception:
                logger.warning("approval cleanup failed", exc_info=True)
            await asyncio.sleep(settings.pending_cleanup_interval_seconds)

    cleanup_task = asyncio.create_task(cleanup_loop())
    try:
        yield
    finally:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass
        close_readonly_pool()
        if redis_client is not None:
            await redis_client.aclose()


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.info(
            json.dumps(
                {
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
                ensure_ascii=False,
            )
        )
        response.headers["x-request-id"] = request_id
        return response


app = FastAPI(title="data-analyst-agent", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestIDMiddleware)
app.include_router(agent_router)
app.include_router(approval_router)

settings = get_settings()
logger.info(
    json.dumps(
        {
            "event": "startup",
            "env": settings.env,
            "api_key_count": settings.api_key_count,
        },
        ensure_ascii=False,
    )
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get(
    "/protected/ping",
    dependencies=[Depends(require_api_key), Depends(bearer_scheme)],
)
def protected_ping() -> dict[str, str]:
    return {"status": "ok", "auth": "ok"}


@app.get(
    "/health/db",
    dependencies=[Depends(require_api_key), Depends(bearer_scheme)],
)
def health_db() -> JSONResponse:
    try:
        fetch_one("SELECT 1")
    except Exception:
        logger.warning("health/db unavailable")
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "unavailable"},
        )
    return JSONResponse({"status": "ok", "database": "ok"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
