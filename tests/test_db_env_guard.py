import pytest

from db_env import require_db_env


def test_requires_db_env_in_ci(monkeypatch):
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("DATABASE_URL_ADMIN", raising=False)
    monkeypatch.delenv("DATABASE_URL_READONLY", raising=False)

    with pytest.raises(pytest.fail.Exception):
        require_db_env()


def test_skips_db_env_outside_ci(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("DATABASE_URL_ADMIN", raising=False)
    monkeypatch.delenv("DATABASE_URL_READONLY", raising=False)

    with pytest.raises(pytest.skip.Exception):
        require_db_env()
