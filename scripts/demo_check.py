"""Live demo check for the deployed data-analyst-agent.

Reads RENDER_API_KEY from .env.render and never prints it.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

BASE_URL = os.getenv("RENDER_BASE_URL", "https://data-analyst-agent-qchd.onrender.com").rstrip("/")


def call(path: str, *, key: str | None, payload: dict | None = None) -> tuple[int, str]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json"}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        BASE_URL + path, data=data, headers=headers, method="POST" if data is not None else "GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def main() -> int:
    load_dotenv(Path(".env.render").resolve(), override=False)
    api_key = os.getenv("RENDER_API_KEY")
    if not api_key:
        print("missing RENDER_API_KEY in .env.render")
        return 2

    failures = 0

    def check(name: str, status: int, expected: int) -> None:
        nonlocal failures
        ok = status == expected
        print(f"{name}: status={status} expected={expected} {'OK' if ok else 'FAIL'}")
        if not ok:
            failures += 1

    status, body = call("/health", key=None)
    check("GET /health", status, 200)

    status, body = call("/protected/ping", key=None)
    check("GET /protected/ping no key", status, 401)

    status, body = call("/protected/ping", key=api_key)
    check("GET /protected/ping with key", status, 200)

    status, body = call("/health/db", key=None)
    check("GET /health/db no key", status, 401)

    status, body = call("/health/db", key=api_key)
    check("GET /health/db with key", status, 200)

    status, body = call("/ask", key=api_key, payload={"question": "countries"})
    print("POST /ask status", status)
    if status == 200:
        try:
            payload = json.loads(body)
            print("POST /ask status_field", payload.get("status"))
        except json.JSONDecodeError:
            print("POST /ask body is not JSON")
        failures += 0
    else:
        print("POST /ask body", body[:500])
        failures += 1

    print("DEMO_OK" if failures == 0 else "DEMO_FAILED")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
