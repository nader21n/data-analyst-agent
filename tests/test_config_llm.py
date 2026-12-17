import os
import subprocess
import sys
from pathlib import Path

import pytest
from app.config import LLMNotConfigured, Settings

ROOT = Path(__file__).resolve().parents[1]


def _settings(**overrides) -> Settings:
    values = {
        "_env_file": None,
        "env": "test",
        "api_keys": "x" * 64,
        "groq_api_key": None,
        "google_api_key": None,
    }
    values.update(overrides)
    return Settings(**values)


def test_defaults_without_llm_keys():
    settings = _settings(env="render")
    assert settings.llm_primary_provider == "groq"
    assert settings.llm_backup_provider == "google"
    assert settings.groq_model == "openai/gpt-oss-120b"
    assert settings.google_model == "gemini-3.5-flash-lite"
    assert settings.llm_timeout_seconds == 20.0
    assert settings.llm_max_tokens == 512
    assert settings.groq_api_key is None
    assert settings.google_api_key is None


def test_app_starts_without_llm_keys(tmp_path, monkeypatch):
    env_text = f"ENV=render\nAPI_KEYS={'x' * 64}\n"
    (tmp_path / ".env").write_text(env_text, encoding="utf-8")

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT)
    env["ENV"] = "render"
    env["API_KEYS"] = "x" * 64
    env.pop("GROQ_API_KEY", None)
    env.pop("GOOGLE_API_KEY", None)

    result = subprocess.run(
        [sys.executable, "-c", "from app.main import app; print('app ok')"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "app ok" in result.stdout


def test_llm_providers_must_differ():
    with pytest.raises(ValueError, match="must differ"):
        _settings(llm_primary_provider="groq", llm_backup_provider="groq")


def test_llm_timeouts_and_tokens_must_be_positive():
    with pytest.raises(ValueError, match="greater than 0"):
        _settings(llm_timeout_seconds=0)
    with pytest.raises(ValueError, match="greater than 0"):
        _settings(llm_max_tokens=0)


def test_missing_key_error_only_when_used():
    settings = _settings()
    with pytest.raises(LLMNotConfigured, match="GROQ_API_KEY"):
        settings.require_llm_api_key("groq")
    with pytest.raises(LLMNotConfigured, match="GOOGLE_API_KEY"):
        settings.require_llm_api_key("google")


def test_present_key_is_returned_without_leaking_it():
    settings = _settings(groq_api_key="test-groq-key", google_api_key="test-google-key")
    assert settings.require_llm_api_key("groq") == "test-groq-key"
    assert settings.require_llm_api_key("google") == "test-google-key"


def test_unknown_provider_is_rejected():
    settings = _settings()
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        settings.require_llm_api_key("openai")
