from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
