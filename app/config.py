import hashlib
from functools import cached_property, lru_cache
from typing import Literal

from app.llm import LLMNotConfigured
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _split_api_keys(value: str) -> list[str]:
    keys = [part.strip() for part in value.split(",") if part.strip()]
    if not keys:
        raise ValueError("API_KEYS must contain at least one key")
    return keys


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    env: Literal["local", "test", "render", "production"]
    api_keys: str = Field(..., min_length=1)

    database_url_admin: str | None = None
    database_url_readonly: str | None = None
    redis_url: str | None = None
    groq_api_key: str | None = None
    google_api_key: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None
    langfuse_base_url: str | None = None

    llm_primary_provider: Literal["groq", "google"] = "groq"
    llm_backup_provider: Literal["groq", "google"] = "google"
    groq_model: str = "openai/gpt-oss-120b"
    google_model: str = "gemini-3.5-flash-lite"
    llm_timeout_seconds: float = 20.0
    llm_max_tokens: int = 512

    @field_validator("api_keys")
    @classmethod
    def api_keys_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("API_KEYS must contain at least one key")
        return value

    @model_validator(mode="after")
    def validate_api_keys(self) -> "Settings":
        keys = _split_api_keys(self.api_keys)
        if self.env != "test" and any(len(key) < 32 for key in keys):
            raise ValueError("API keys must be at least 32 characters unless ENV=test")
        return self

    @model_validator(mode="after")
    def validate_llm_settings(self) -> "Settings":
        if self.llm_primary_provider == self.llm_backup_provider:
            raise ValueError("llm_backup_provider must differ from llm_primary_provider")
        if self.llm_timeout_seconds <= 0:
            raise ValueError("llm_timeout_seconds must be greater than 0")
        if self.llm_max_tokens <= 0:
            raise ValueError("llm_max_tokens must be greater than 0")
        return self

    @cached_property
    def api_key_digests(self) -> tuple[bytes, ...]:
        return tuple(
            hashlib.sha256(key.encode("utf-8")).digest() for key in _split_api_keys(self.api_keys)
        )

    @property
    def api_key_count(self) -> int:
        return len(_split_api_keys(self.api_keys))

    def require_llm_api_key(self, provider: str) -> str:
        if provider == "groq":
            if not self.groq_api_key:
                raise LLMNotConfigured("GROQ_API_KEY is not configured")
            return self.groq_api_key
        if provider == "google":
            if not self.google_api_key:
                raise LLMNotConfigured("GOOGLE_API_KEY is not configured")
            return self.google_api_key
        raise ValueError(f"Unknown LLM provider: {provider}")


@lru_cache
def get_settings() -> Settings:
    return Settings()
