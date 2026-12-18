"""Check the live Render service. Reads the key from .env.render, never prints it.

Refuses any non-https base URL before making a request.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

BASE_URL = os.getenv("RENDER_BASE_URL", "https://data-analyst-agent-qchd.onrender.com").rstrip("/")
CHECKS = (
    ("/health", False, 200),
    ("/protected/ping", False, 401),
    ("/protected/ping", True, 200),
    ("/health/db", False, 401),
    ("/health/db", True, 200),
)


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

    failed = False
    # Render cold starts can take ~60s; allow one retry on transport errors/status 0.
    with httpx.Client(timeout=60.0, follow_redirects=False) as client:
        for path, with_key, expected in CHECKS:
            headers = {"Authorization": f"Bearer {key}"} if with_key else {}
            status = 0
            for attempt in range(2):
                try:
                    response = client.get(BASE_URL + path, headers=headers)
                    status = response.status_code
                    break
                except httpx.HTTPError:
                    status = 0
                    if attempt == 0:
                        time.sleep(1)
            print(f"{path} key={'yes' if with_key else 'no'} status={status}")
            if status != expected:
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
