"""Ping a public /health URL to keep a free Render service warm. Prints status only."""

from __future__ import annotations

import argparse
import os
import urllib.error
import urllib.request


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--url", default=os.getenv("RENDER_URL", "https://data-analyst-agent-qchd.onrender.com")
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--retries", type=int, default=1)
    args = parser.parse_args()

    if not args.url.startswith("https://"):
        print("refusing non-https URL")
        return 2

    last = "unknown"
    for attempt in range(args.retries + 1):
        try:
            with urllib.request.urlopen(
                args.url.rstrip("/") + "/health", timeout=args.timeout
            ) as response:
                last = str(response.status)
                if 200 <= response.status < 300:
                    print(last)
                    return 0
        except urllib.error.HTTPError as exc:
            last = str(exc.code)
        except Exception:
            last = "error"
        if attempt < args.retries:
            import time

            time.sleep(1)
    print(last)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
