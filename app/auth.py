import hashlib
import secrets

from app.config import get_settings
from fastapi import HTTPException, Request
from fastapi.security import HTTPBearer

bearer_scheme = HTTPBearer(auto_error=False)


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Unauthorized",
        headers={"WWW-Authenticate": "Bearer"},
    )


def matches_any_key(presented: str, digests: tuple[bytes, ...]) -> bool:
    """Compare against every key without short-circuiting."""
    presented_digest = _digest(presented)
    matched = False
    for digest in digests:
        matched |= secrets.compare_digest(presented_digest, digest)
    return matched


async def require_api_key(request: Request) -> None:
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        raise _unauthorized()

    header = headers[0].strip()
    parts = header.split(None, 1)
    if len(parts) != 2:
        raise _unauthorized()

    scheme, token = parts[0], parts[1].strip()
    if scheme.lower() != "bearer" or not token or any(char.isspace() for char in token):
        raise _unauthorized()

    settings = get_settings()
    if not matches_any_key(token, settings.api_key_digests):
        raise _unauthorized()
