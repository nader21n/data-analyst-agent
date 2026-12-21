"""Call /ask using the key from .env. Prints status/body only, never the key."""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv


def main() -> int:
    load_dotenv(Path(".env").resolve(), override=False)
    keys = [k.strip() for k in os.getenv("API_KEYS", "").split(",") if k.strip()]
    if not keys:
        print("api_keys_missing")
        return 2

    api_key = keys[0]
    base = os.getenv("ASK_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    request = urllib.request.Request(
        base + "/ask",
        data=json.dumps({"question": "countries"}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    print("api_keys_count", len(keys))
    print("api_key_length", len(api_key))
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read().decode("utf-8", "replace")
            print("status", response.status)
            print("body", body[:1000])
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        print("status", exc.code)
        print("body", body[:1000])
        return 1
    except Exception as exc:
        print("request_failed", type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
