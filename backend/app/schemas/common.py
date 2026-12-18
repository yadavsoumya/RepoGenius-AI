"""Common Pydantic schemas for health checks and structured API errors."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Standard service liveness payload."""

    status: Literal["ok"] = "ok"
    service: str
    environment: str
    timestamp: str


class ConfigHealthResponse(BaseModel):
    """Boolean configuration status for optional external services (never exposes secrets)."""

    status: Literal["ok"] = "ok"
    gemini_configured: bool
    supabase_configured: bool
    supabase_url_configured: bool
    supabase_anon_key_configured: bool
    supabase_service_role_configured: bool


class ErrorDetail(BaseModel):
    """Structured error body returned by global exception handlers."""

    code: str
    message: str
    status_code: int
    path: str | None = None


class ErrorResponse(BaseModel):
    """Top-level error response envelope."""

    status: Literal["error"] = "error"
    error: ErrorDetail
