import hashlib
from functools import cached_property, lru_cache
from typing import Literal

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

    @cached_property
    def api_key_digests(self) -> tuple[bytes, ...]:
        return tuple(
            hashlib.sha256(key.encode("utf-8")).digest() for key in _split_api_keys(self.api_keys)
        )

    @property
    def api_key_count(self) -> int:
        return len(_split_api_keys(self.api_keys))


@lru_cache
def get_settings() -> Settings:
    return Settings()
