"""Live SSE + approval check for Render.

Reads RENDER_API_KEY from .env.render without printing it and refuses any
non-https base URL. Intended to run after PR #16 is merged/deployed.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

BASE_URL = os.getenv("RENDER_BASE_URL", "https://data-analyst-agent-qchd.onrender.com").rstrip("/")
QUESTION = os.getenv("LIVE_QUESTION", "Count countries by country")


def main() -> int:
    parsed = urlparse(BASE_URL)
    if parsed.scheme != "https" or not parsed.netloc:
        print("refusing non-https base URL", file=sys.stderr)
        return 2

    load_dotenv(Path(".env.render"))
    key = os.getenv("RENDER_API_KEY")
    if not key:
        print("missing RENDER_API_KEY in .env.render", file=sys.stderr)
        return 2

    events: list[tuple[str, dict]] = []
    approval_id: str | None = None

    with httpx.Client(timeout=60.0, follow_redirects=False) as client:
        with client.stream(
            "POST",
            BASE_URL + "/ask/stream",
            json={"question": QUESTION},
            headers={"Authorization": f"Bearer {key}"},
        ) as response:
            if response.status_code != 200:
                print(f"stream status={response.status_code}")
                return 1
            for line in response.iter_lines():
                if not line:
                    continue
                if line.startswith("event: "):
                    event = line.removeprefix("event: ")
                elif line.startswith("data: "):
                    data = json.loads(line.removeprefix("data: "))
                    events.append((event, data))
                    if event == "approval_required":
                        approval_id = data["approval_id"]
                        break
            if approval_id is None:
                print("NO_APPROVAL_REQUIRED")
                return 0
            approve = client.post(
                f"{BASE_URL}/approvals/{approval_id}/approve",
                headers={"Authorization": f"Bearer {key}"},
            )
            print(f"APPROVE_STATUS={approve.status_code}")
            if approve.status_code != 200:
                return 1
            for line in response.iter_lines():
                if line.startswith("data: "):
                    data = json.loads(line.removeprefix("data: "))
                    if "rows" in data or "status" in data:
                        print(f"DONE_DATA={data.get('status')}")
                        break

    print(f"EVENTS={','.join(event for event, _ in events)}")
    return 0 if any(event == "rows" for event, _ in events) else 1


if __name__ == "__main__":
    raise SystemExit(main())
