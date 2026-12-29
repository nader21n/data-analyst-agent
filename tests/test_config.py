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


def test_rejects_short_keys_outside_test(monkeypatch, tmp_path):
    _isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("API_KEYS", "short-key")

    with pytest.raises(ValidationError, match="at least 32"):
        get_settings()


def test_accepts_short_keys_in_test(monkeypatch, tmp_path):
    _isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setenv("API_KEYS", "short-key")

    settings = get_settings()

    assert settings.api_key_count == 1
    assert len(settings.api_key_digests) == 1


def test_accepts_multiple_keys(monkeypatch, tmp_path):
    _isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setenv("API_KEYS", "short-key, another-key ")
    get_settings.cache_clear()

    settings = get_settings()

    assert settings.api_key_count == 2
    assert len(settings.api_key_digests) == 2


def test_validation_error_does_not_echo_secrets(monkeypatch, tmp_path):
    _isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ENV", "local")
    monkeypatch.setenv("API_KEYS", "abcdefghijklmnopqrst")
    monkeypatch.setenv("DATABASE_URL_ADMIN", "postgresql://u:***@h/db")
    get_settings.cache_clear()

    with pytest.raises(ValidationError) as exc_info:
        get_settings()

    text = str(exc_info.value)
    assert "abcdefghijklmnopqrst" not in text
    assert "dummy-pass-123" not in text


def test_redis_backend_requires_redis_url(monkeypatch, tmp_path):
    _isolate_env(monkeypatch, tmp_path)
    monkeypatch.setenv("ENV", "test")
    monkeypatch.setenv("API_KEYS", "test-key")
    monkeypatch.setenv("APPROVAL_BACKEND", "redis")
    monkeypatch.delenv("REDIS_URL", raising=False)

    with pytest.raises(ValidationError, match="redis_url"):
        get_settings()
