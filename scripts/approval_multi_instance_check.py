from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys

import httpx
import redis.asyncio

BASE = {
    "ENV": "test",
    "API_KEYS": "test-key-1",
    "REDIS_URL": "redis://localhost:6379/15",
    "APPROVAL_TTL_SECONDS": "300",
}


def _parse_events(buffer: str) -> tuple[list[tuple[str, dict]], str]:
    events = []
    while "\n\n" in buffer:
        block, buffer = buffer.split("\n\n", 1)
        event = None
        data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                event = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = json.loads(line.removeprefix("data: "))
        if event is not None:
            events.append((event, data or {}))
    return events, buffer


async def _wait_health(url: str) -> None:
    async with httpx.AsyncClient() as client:
        for _ in range(50):
            try:
                response = await client.get(f"{url}/health")
                if response.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.1)
    raise RuntimeError(f"health check failed: {url}")


async def main() -> None:
    redis_client = redis.asyncio.from_url(BASE["REDIS_URL"], decode_responses=True)
    await redis_client.flushdb()
    await redis_client.aclose()

    env = os.environ.copy()
    env.update(BASE)

    processes = [
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "--app-dir",
                "scripts",
                "approval_multi_instance_app:app",
                "--port",
                str(port),
            ],
            env=env,
        )
        for port in (8001, 8002)
    ]

    try:
        await _wait_health("http://127.0.0.1:8001")
        await _wait_health("http://127.0.0.1:8002")

        events: list[tuple[str, dict]] = []
        buffer = ""
        async with httpx.AsyncClient(timeout=10) as client:
            request = client.build_request(
                "POST",
                "http://127.0.0.1:8001/ask/stream",
                json={"question": "aggregate"},
                headers={"Authorization": "Bearer test-key-1"},
            )
            response = await client.send(request, stream=True)
            try:
                async for chunk in response.aiter_text():
                    buffer += chunk
                    parsed, buffer = _parse_events(buffer)
                    events.extend(parsed)
                    if events and events[-1][0] == "approval_required":
                        approval_id = events[-1][1]["approval_id"]
                        approve = await client.post(
                            f"http://127.0.0.1:8002/approvals/{approval_id}/approve",
                            headers={"Authorization": "Bearer test-key-1"},
                        )
                        assert approve.status_code == 200, approve.text
                    if events and events[-1][0] == "done":
                        break
            finally:
                await response.aclose()

        names = [event for event, _ in events]
        assert names == ["start", "sql", "approval_required", "rows", "done"], names
        assert events[3][1]["rows"] == [["1"]]
        print("MULTI_INSTANCE_OK")
        print(json.dumps({"events": names, "rows": events[3][1]["rows"]}, ensure_ascii=False))
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    asyncio.run(main())
