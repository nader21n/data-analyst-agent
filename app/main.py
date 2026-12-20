import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

from app.agent.api import router as agent_router
from app.auth import bearer_scheme, require_api_key
from app.config import get_settings
from app.db import close_readonly_pool, fetch_one
from app.observability import get_tracer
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
    yield
    close_readonly_pool()
    get_tracer().flush()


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

MAX_REQUEST_BODY_BYTES = 16_384


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path == "/ask":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def limit_request_body(request: Request, call_next):
    if request.method == "POST":
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            length = 0
        if length > MAX_REQUEST_BODY_BYTES:
            return JSONResponse({"detail": "payload too large"}, status_code=413)
    return await call_next(request)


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


@app.get("/health/ready")
def health_ready():
    try:
        fetch_one("SELECT 1")
    except Exception:
        logger.warning("health/ready unavailable")
        return JSONResponse(
            status_code=503,
            content={"status": "error", "database": "unavailable"},
        )
    return {"status": "ok", "database": "ok"}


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
