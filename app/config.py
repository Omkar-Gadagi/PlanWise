"""Application settings, read from environment variables (and a local .env file)."""

from functools import cached_property, lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.security.auth import ApiKey, Role, parse_api_keys

AIProvider = Literal["none", "openai_compatible", "gemini"]

DEMO_PASSWORD = "planwise_reader_pw"  # public: it is in docker/postgres/init.sql


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # A validation error normally prints the input, which here includes the DB password.
        hide_input_in_errors=True,
    )

    # "production" turns unsafe combinations into startup errors (see _fail_closed).
    environment: Literal["development", "production"] = "development"
    log_format: Literal["text", "json"] = "text"

    # None (or empty) means "no database": only the plan-JSON endpoint works.
    # repr=False: printing the settings must not print the password.
    database_url: str | None = Field(default=None, repr=False)

    # Comma-separated so it is easy to set in a .env file or docker-compose.
    cors_origins: str = "http://localhost:5173,http://localhost:5175"

    # ---- Authentication. Empty api_keys = off (local use only). See app/security/auth.py ----
    api_keys: str = Field(default="", repr=False)
    # What callers WITHOUT a key may do while auth is on: nothing, or analyze pasted plans.
    anonymous_role: Literal["none", "viewer"] = "none"

    # ---- Rate limits, per minute and per caller (key name, or IP address without a key) ----
    rate_limit_per_minute: int = Field(default=60, ge=1)
    execute_limit_per_minute: int = Field(default=20, ge=1)  # EXPLAIN ANALYZE
    ai_limit_per_minute: int = Field(default=10, ge=1)

    statement_timeout_ms: int = Field(default=5000, ge=100, le=60_000)

    # Largest accepted request body. A plan JSON may be up to 2 MB; the extra 16 KB leaves
    # room for the JSON wrapper around it ({"plan": ..., "ai": ...}).
    max_body_bytes: int = 2 * 1024 * 1024 + 16 * 1024

    # Optional AI explanation. Off unless AI_PROVIDER is set.
    ai_provider: AIProvider = "none"
    # SecretStr: printing the settings (or a log line, or an error) shows '**********'.
    # The real value is only read with .get_secret_value() where the HTTP header is built.
    ai_api_key: SecretStr | None = None
    ai_model: str = ""
    ai_base_url: str = ""  # openai_compatible only; default https://api.openai.com/v1
    ai_timeout_seconds: float = Field(default=20.0, gt=0, le=120)

    @cached_property
    def keys(self) -> tuple[ApiKey, ...]:
        return parse_api_keys(self.api_keys)

    @property
    def auth_enabled(self) -> bool:
        return bool(self.keys)

    @property
    def anonymous(self) -> Role | None:
        """Role of a caller without a key."""
        if not self.auth_enabled:
            return Role.OPERATOR
        return Role.VIEWER if self.anonymous_role == "viewer" else None

    @property
    def ai_enabled(self) -> bool:
        return self.ai_provider != "none"

    @property
    def database_configured(self) -> bool:
        return bool(self.database_url and self.database_url.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def _fail_closed(self) -> Self:
        _ = self.keys  # a malformed API_KEYS must stop the server in every environment
        if self.environment == "production":
            if (self.database_configured or self.ai_enabled) and not self.auth_enabled:
                raise ValueError(
                    "ENVIRONMENT=production with a database or AI provider needs API_KEYS: "
                    "otherwise anybody could run SQL or spend your AI credits. "
                    "Create a key with: python -m app.cli create-key"
                )
            if DEMO_PASSWORD in (self.database_url or ""):
                raise ValueError("ENVIRONMENT=production must not use the public demo password")
            if "*" in self.cors_origin_list:
                raise ValueError("ENVIRONMENT=production must not allow every CORS origin")
        return self


@lru_cache
def get_settings() -> Settings:
    """Cached so the environment is read once. Tests replace it via dependency_overrides."""
    return Settings()
