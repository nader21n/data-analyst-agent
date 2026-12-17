import os

import pytest


def require_db_env(*, module_level: bool = False) -> tuple[str, str]:
    admin = os.getenv("DATABASE_URL_ADMIN")
    readonly = os.getenv("DATABASE_URL_READONLY")
    if os.getenv("CI", "").lower() == "true" and (not admin or not readonly):
        pytest.fail("DATABASE_URL_ADMIN/READONLY missing in CI", pytrace=False)
    if not admin or not readonly:
        pytest.skip("DATABASE_URL_ADMIN/READONLY not set", allow_module_level=module_level)
    return admin, readonly
