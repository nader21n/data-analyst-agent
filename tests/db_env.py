import os
from urllib.parse import urlparse

import pytest

LOCAL_TEST_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}


def validate_test_admin_url(url: str) -> None:
    """Refuse a non-local test admin URL; CI service host is allowed."""
    host = (urlparse(url).hostname or "").lower()
    if host not in LOCAL_TEST_HOSTS:
        raise ValueError(
            "TEST_DATABASE_URL_ADMIN must be localhost/127.0.0.1/::1 or the CI service host"
        )


def require_test_admin_url() -> str:
    url = os.getenv("TEST_DATABASE_URL_ADMIN") or ""
    if not url:
        pytest.skip("TEST_DATABASE_URL_ADMIN not set", allow_module_level=False)
    validate_test_admin_url(url)
    return url


def require_db_env(*, module_level: bool = False) -> tuple[str, str]:
    admin = os.getenv("DATABASE_URL_ADMIN")
    readonly = os.getenv("DATABASE_URL_READONLY")
    if os.getenv("CI", "").lower() == "true" and (not admin or not readonly):
        pytest.fail("DATABASE_URL_ADMIN/READONLY missing in CI", pytrace=False)
    if not admin or not readonly:
        pytest.skip("DATABASE_URL_ADMIN/READONLY not set", allow_module_level=module_level)
    return admin, readonly
