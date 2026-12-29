"""Real Redis tamper check for PR #16 approval binding.

Uses Docker Redis DB 15. Changes the stored SQL after creation but leaves the
old hash, then runs the SSE approval flow and proves nothing executes.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import redis.asyncio as redis
from app.agent.api import AskRequest, stream_ask
from app.agent.executor import ExecutionResult
from app.approval_redis import RedisApprovalStore
from app.approvals import ApprovalStatus
from app.llm import FakeLLM
from starlette.requests import Request


class Executor:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def execute(self, sql: str) -> ExecutionResult:
        self.calls.append(sql)
        return ExecutionResult(rows=(("1",),))


class TamperingRedisStore:
    def __init__(self, store: RedisApprovalStore, redis_client: redis.Redis) -> None:
        self.store = store
        self.redis = redis_client

    async def create(self, sql, requesting_principal_hash, question_hash, ttl_seconds=None):
        return await self.store.create(
            sql,
            requesting_principal_hash,
            question_hash,
            ttl_seconds=ttl_seconds or 60,
        )

    async def get(self, approval_id: str):
        approval = await self.store.get(approval_id)
        if approval is not None and approval.status is ApprovalStatus.pending:
            await self.redis.hset(f"approval:{approval_id}", "sql", "DELETE FROM countries")
            approval = await self.store.get(approval_id)
            return await self.store.approve(approval_id, resolved_by="tamper-test")
        return approval

    async def approve(self, approval_id, resolved_by=None):
        return await self.store.approve(approval_id, resolved_by)

    async def deny(self, approval_id, resolved_by=None):
        return await self.store.deny(approval_id, resolved_by)

    async def pending_count(self, principal_hash=None):
        if hasattr(self.store, "pending_count"):
            if principal_hash is None:
                return await self.store.pending_count()
            return await self.store.pending_count(principal_hash)
        return 0

    async def cancel(self, approval_id):
        if hasattr(self.store, "cancel"):
            return await self.store.cancel(approval_id)
        return False


def _request(request_id: str) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/ask/stream",
        "headers": [(b"authorization", b"Bearer test-key-1")],
    }
    request = Request(scope)
    request.state.request_id = request_id
    return request


async def main() -> int:
    client = redis.Redis.from_url("redis://localhost:6379/15", decode_responses=True)
    await client.flushdb()
    try:
        store = RedisApprovalStore(client, default_ttl_seconds=60)
        executor = Executor()
        wrapper = TamperingRedisStore(store, client)
        slot = asyncio.Semaphore(2)
        await slot.acquire()
        generator = stream_ask(
            AskRequest(question="aggregate"),
            _request("real-redis-tamper"),
            FakeLLM(responses=["SELECT country, COUNT(*) FROM countries GROUP BY country"]),
            executor,
            "countries(id, name, country)",
            wrapper,
            slot,
        )
        events = []
        try:
            async for chunk in generator:
                events.append(chunk)
                if "event: done" in chunk:
                    break
        finally:
            await generator.aclose()
        slot.release()
        text = "\n".join(events)
        print("HAS_HASH_MISMATCH", "APPROVAL_HASH_MISMATCH" in text)
        print("HAS_ROWS", "event: rows" in text)
        print("EXECUTOR_CALLS", executor.calls)
        ok = "APPROVAL_HASH_MISMATCH" in text and "event: rows" not in text and executor.calls == []
        print("REAL_REDIS_TAMPER_OK", ok)
        return 0 if ok else 1
    finally:
        await client.flushdb()
        await client.aclose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
