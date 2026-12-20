import math
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

RATE_LIMIT = 5
RATE_WINDOW_SECONDS = 60.0


class RateLimiter:
    def __init__(
        self, limit: int = RATE_LIMIT, window_seconds: float = RATE_WINDOW_SECONDS
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                retry = max(1, math.ceil(self._window - (now - hits[0])))
                return False, retry
            hits.append(now)
            return True, 0


_rate_limiter: RateLimiter | None = None


def _limiter() -> RateLimiter:
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter()
    return _rate_limiter


def reset_rate_limiter() -> None:
    global _rate_limiter
    _rate_limiter = None


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",", 1)[0].strip()
        if first:
            return first
    if request.client is not None:
        return request.client.host
    return "unknown"


def require_rate_limit(request: Request) -> None:
    allowed, retry_after = _limiter().allow(client_ip(request))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
