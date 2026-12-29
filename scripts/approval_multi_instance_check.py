from __future__ import annotations

import argparse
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
}
SQL = "SELECT country, COUNT(*) FROM countries GROUP BY country"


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


async def _start_instances(ttl_seconds: int) -> list[subprocess.Popen]:
    env = os.environ.copy()
    env.update(BASE)
    env["APPROVAL_TTL_SECONDS"] = str(ttl_seconds)
    return [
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
        for port in (8101, 8102)
    ]


async def _stop_instances(processes: list[subprocess.Popen]) -> None:
    for process in processes:
        process.terminate()
    for process in processes:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


async def _executor_calls(client: httpx.AsyncClient) -> list[str]:
    response = await client.get("http://127.0.0.1:8101/debug/executor/calls")
    response.raise_for_status()
    return response.json()["calls"]


async def _run_case(
    mode: str,
    ttl_seconds: int,
) -> None:
    redis_client = redis.asyncio.from_url(BASE["REDIS_URL"], decode_responses=True)
    await redis_client.flushdb()

    processes = await _start_instances(ttl_seconds)
    try:
        await _wait_health("http://127.0.0.1:8101")
        await _wait_health("http://127.0.0.1:8102")
        events: list[tuple[str, dict]] = []
        buffer = ""
        async with httpx.AsyncClient(timeout=15) as client:
            request = client.build_request(
                "POST",
                "http://127.0.0.1:8101/ask/stream",
                json={"question": "aggregate"},
                headers={"Authorization": "Bearer test-key-1"},
            )
            response = await client.send(request, stream=True)
            try:
                async for chunk in response.aiter_text():
                    buffer += chunk
                    parsed, buffer = _parse_events(buffer)
                    events.extend(parsed)
                    if not events or events[-1][0] != "approval_required":
                        continue

                    approval_id = events[-1][1]["approval_id"]
                    if mode == "deny":
                        result = await client.post(
                            f"http://127.0.0.1:8102/approvals/{approval_id}/deny",
                            headers={"Authorization": "Bearer test-key-1"},
                        )
                        assert result.status_code == 200, result.text
                    else:
                        result = await client.post(
                            f"http://127.0.0.1:8102/approvals/{approval_id}/approve",
                            headers={"Authorization": "Bearer test-key-1"},
                        )
                        assert result.status_code == 200, result.text
                    if events and events[-1][0] == "done":
                        break
            finally:
                await response.aclose()

            calls = await _executor_calls(client)

            if mode == "double_approve":
                approval_id = next(
                    data["approval_id"] for event, data in events if event == "approval_required"
                )
                duplicate = await client.post(
                    f"http://127.0.0.1:8102/approvals/{approval_id}/approve",
                    headers={"Authorization": "Bearer test-key-1"},
                )
                assert duplicate.status_code == 409, duplicate.text

        names = [event for event, _ in events]
        if mode == "approve":
            assert names == ["start", "sql", "approval_required", "rows", "done"], names
            assert events[3][1]["rows"] == [["1"]]
            assert calls == [SQL]
        elif mode == "deny":
            assert names == ["start", "sql", "approval_required", "denied", "done"], names
            assert "rows" not in names
            assert calls == []
        elif mode == "expiry":
            assert names == ["start", "sql", "approval_required", "approval_expired", "done"], names
            assert "rows" not in names
            assert calls == []
        elif mode == "double_approve":
            assert names == ["start", "sql", "approval_required", "rows", "done"], names
            assert events[3][1]["rows"] == [["1"]]
            assert calls == [SQL]
        else:
            raise AssertionError(f"unknown mode: {mode}")

        print(f"MULTI_INSTANCE_{mode.upper()}_OK")
        print(json.dumps({"mode": mode, "events": names, "calls": calls}, ensure_ascii=False))
    finally:
        await _stop_instances(processes)
        await redis_client.aclose()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=("approve", "deny", "double_approve", "all"),
        default="approve",
    )
    args = parser.parse_args()
    modes = ("approve", "deny", "double_approve") if args.mode == "all" else (args.mode,)
    for mode in modes:
        ttl = 300
        await _run_case(mode, ttl)


if __name__ == "__main__":
    asyncio.run(main())
