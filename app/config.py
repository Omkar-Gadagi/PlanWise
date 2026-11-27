"""Application settings, read from environment variables (and a local .env file)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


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
