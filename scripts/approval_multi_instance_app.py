from __future__ import annotations

import os

import redis.asyncio
import uvicorn
from app.agent.api import get_executor, get_llm, get_schema_context
from app.agent.api import router as agent_router
from app.agent.executor import ExecutionResult
from app.approval_redis import RedisApprovalStore
from app.approval_router import router as approval_router
from app.llm import FakeLLM
from app.rate_limit import InMemoryRateLimiter, get_rate_limiter
from fastapi import FastAPI


class FakeExecutor:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        return ExecutionResult(rows=(("1",),))


def build_app() -> FastAPI:
    redis_client = redis.asyncio.from_url(
        os.environ.get("REDIS_URL", "redis://localhost:6379/15"),
        decode_responses=True,
    )
    app = FastAPI(title="approval multi-instance")
    app.state.approval_store = RedisApprovalStore(
        redis_client,
        default_ttl_seconds=int(os.environ.get("APPROVAL_TTL_SECONDS", "300")),
    )
    app.state.executor = FakeExecutor()

    app.dependency_overrides[get_llm] = lambda: FakeLLM(
        responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"]
    )
    app.dependency_overrides[get_executor] = lambda: app.state.executor
    app.dependency_overrides[get_schema_context] = lambda: "countries(id, name, country)"
    app.dependency_overrides[get_rate_limiter] = lambda: InMemoryRateLimiter(
        limit=1000, window_seconds=60
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/debug/executor/calls")
    def executor_calls() -> dict[str, list[str]]:
        return {"calls": list(app.state.executor.calls)}

    @app.get("/debug/store")
    def store() -> dict[str, str]:
        return {"type": type(app.state.approval_store).__name__}

    app.include_router(agent_router)
    app.include_router(approval_router)
    return app


app = build_app()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8001")))
