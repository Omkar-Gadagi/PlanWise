"""Application settings, read from environment variables (and a local .env file)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

AIProvider = Literal["none", "openai_compatible", "gemini"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # None (or empty) means "no database": only the plan-JSON endpoint works.
    database_url: str | None = None

    # Comma-separated so it is easy to set in a .env file or docker-compose.
    cors_origins: str = "http://localhost:5173,http://localhost:5175"

    # Used by the executor in Phase 3.
    statement_timeout_ms: int = Field(default=5000, ge=100, le=60_000)

    # Largest accepted request body. A plan JSON may be up to 2 MB; the extra 16 KB leaves
    # room for the JSON wrapper around it ({"plan": ..., "ai": ...}).
    max_body_bytes: int = 2 * 1024 * 1024 + 16 * 1024

    # Optional AI explanation (Phase 4). Off unless AI_PROVIDER is set.
    ai_provider: AIProvider = "none"
    # SecretStr: printing the settings (or a log line, or an error) shows '**********'.
    # The real value is only read with .get_secret_value() where the HTTP header is built.
    ai_api_key: SecretStr | None = None
    ai_model: str = ""
    ai_base_url: str = ""  # openai_compatible only; default https://api.openai.com/v1
    ai_timeout_seconds: float = Field(default=20.0, gt=0, le=120)

    @property
    def ai_enabled(self) -> bool:
        return self.ai_provider != "none"

    @property
    def database_configured(self) -> bool:
        return bool(self.database_url and self.database_url.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached so the environment is read once. Tests replace it via dependency_overrides."""
    return Settings()
