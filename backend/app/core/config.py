"""Typed application configuration loaded from environment variables and backend/.env."""

from functools import lru_cache
import json
from pathlib import Path
import secrets
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE_PATH = BACKEND_DIR / ".env"

DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def _has_value(value: str | None) -> bool:
    return bool(value and value.strip())


class Settings(BaseSettings):
    """Application settings sourced from backend/.env and process environment."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE_PATH,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    APP_NAME: str = "RepoGenius AI API"
    APP_ENV: str = "development"
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_CORS_ORIGINS)
    )
    MAX_UPLOAD_MB: int = Field(default=25, ge=1)
    MAX_FILE_COUNT: int = Field(default=500, ge=1)
    TEMP_WORKSPACE_DIR: str = "./tmp_workspaces"

    # Server-enforced Guest Mode ("Try Without Login") limits & ephemeral secret
    GUEST_SESSION_SECRET: str | None = None
    GUEST_SESSION_TTL_MINUTES: int = Field(default=120, ge=5)
    GUEST_MAX_UPLOAD_MB: int = Field(default=5, ge=1)
    GUEST_MAX_FILE_COUNT: int = Field(default=50, ge=1)
    GUEST_MAX_PROJECTS_PER_SESSION: int = Field(default=2, ge=1)
    GUEST_AI_WINDOW_SECONDS: int = Field(default=3600, ge=60)
    GUEST_AI_MAX_REQUESTS: int = Field(default=5, ge=1)
    GUEST_AUTH_ISSUES_PER_IP_HOUR: int = Field(default=20, ge=1)

    # Optional integrations configured in later phases
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    SUPABASE_URL: str | None = None
    SUPABASE_ANON_KEY: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: str | None = None
    SUPABASE_JWT_SECRET: str | None = None

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Parse comma-separated or JSON-array CORS origins into a clean list."""
        if value is None:
            return list(DEFAULT_CORS_ORIGINS)
        if isinstance(value, list):
            origins = [str(item).strip() for item in value if str(item).strip()]
            return origins or list(DEFAULT_CORS_ORIGINS)
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return list(DEFAULT_CORS_ORIGINS)
            if raw.startswith("["):
                parsed = json.loads(raw)
                origins = [str(item).strip() for item in parsed if str(item).strip()]
                return origins or list(DEFAULT_CORS_ORIGINS)
            origins = [item.strip() for item in raw.split(",") if item.strip()]
            return origins or list(DEFAULT_CORS_ORIGINS)
        raise ValueError("CORS_ORIGINS must be a comma-separated string or list of origins.")

    @property
    def is_gemini_configured(self) -> bool:
        """Return whether a non-empty Gemini API key is configured."""
        return _has_value(self.GEMINI_API_KEY)

    @property
    def is_supabase_url_configured(self) -> bool:
        """Return whether a Supabase project URL is configured."""
        return _has_value(self.SUPABASE_URL)

    @property
    def is_supabase_anon_key_configured(self) -> bool:
        """Return whether a Supabase anon key is configured."""
        return _has_value(self.SUPABASE_ANON_KEY)

    @property
    def is_supabase_service_role_configured(self) -> bool:
        """Return whether a Supabase service role key is configured."""
        return _has_value(self.SUPABASE_SERVICE_ROLE_KEY)

    @property
    def is_supabase_jwt_configured(self) -> bool:
        """Return whether a Supabase JWT secret is configured."""
        return _has_value(self.SUPABASE_JWT_SECRET)

    @property
    def is_supabase_configured(self) -> bool:
        """Return whether Supabase URL and at least one API key are configured."""
        return self.is_supabase_url_configured and (
            self.is_supabase_anon_key_configured or self.is_supabase_service_role_configured
        )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
