import pytest
from app.config import get_settings
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _isolate_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("API_KEYS", raising=False)
    get_settings.cache_clear()


def test_fails_fast_when_env_missing(monkeypatch, tmp_path):
    _isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("API_KEYS", "test-key")

    with pytest.raises(ValidationError):
        get_settings()


def test_fails_fast_when_api_keys_missing(monkeypatch, tmp_path):
    _isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ENV", "test")

    with pytest.raises(ValidationError):
        get_settings()


def test_accepts_valid_values(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setenv("API_KEYS", "test-key")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.env == "test"
    assert settings.api_keys == "test-key"
