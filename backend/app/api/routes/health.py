"""Health check endpoints for RepoGenius AI API."""

from datetime import datetime, timezone

from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.common import ConfigHealthResponse, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def get_health() -> HealthResponse:
    """Return service liveness metadata and current UTC ISO timestamp."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        environment=settings.APP_ENV,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get(
    "/health/config",
    response_model=ConfigHealthResponse,
    summary="Optional service configuration flags",
)
def get_health_config() -> ConfigHealthResponse:
    """Return boolean flags showing whether optional external integrations are configured."""
    settings = get_settings()
    return ConfigHealthResponse(
        status="ok",
        gemini_configured=settings.is_gemini_configured,
        supabase_configured=settings.is_supabase_configured,
        supabase_url_configured=settings.is_supabase_url_configured,
        supabase_anon_key_configured=settings.is_supabase_anon_key_configured,
        supabase_service_role_configured=settings.is_supabase_service_role_configured,
    )
