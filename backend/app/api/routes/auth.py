"""Guest session issuance and quota status endpoints."""

import os

from fastapi import APIRouter, Depends, Request

from app.core.auth import AuthenticatedUser, create_guest_session_token, get_current_user
from app.core.config import get_settings
from app.schemas.auth import GuestLimits, GuestSessionResponse, GuestStatusResponse
from app.services.guest_rate_limit import (
    consume_guest_session_mint_quota,
    get_guest_ai_usage,
)
from app.services.workspace_service import (
    cleanup_expired_guest_workspaces,
    count_user_guest_workspaces,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _build_guest_limits() -> GuestLimits:
    settings = get_settings()
    return GuestLimits(
        max_upload_mb=settings.GUEST_MAX_UPLOAD_MB,
        max_file_count=settings.GUEST_MAX_FILE_COUNT,
        max_projects=settings.GUEST_MAX_PROJECTS_PER_SESSION,
        ttl_minutes=settings.GUEST_SESSION_TTL_MINUTES,
        ai_max_requests=settings.GUEST_AI_MAX_REQUESTS,
        ai_window_seconds=settings.GUEST_AI_WINDOW_SECONDS,
    )


@router.post(
    "/guest",
    response_model=GuestSessionResponse,
    summary="Issue an isolated temporary guest access session",
)
def start_guest_session(request: Request) -> GuestSessionResponse:
    """Create a short-lived signed guest token with strict upload and AI rate limits."""
    client_host = request.client.host if request.client else "unknown"
    # Vercel sets this header itself. Anywhere else a caller could fake it to dodge the limit.
    if os.environ.get("VERCEL"):
        client_host = request.headers.get("x-vercel-forwarded-for") or client_host
    consume_guest_session_mint_quota(client_host)
    cleanup_expired_guest_workspaces()
    token, guest_id, expires_at = create_guest_session_token()
    return GuestSessionResponse(
        guest_token=token,
        guest_id=guest_id,
        expires_at=expires_at,
        limits=_build_guest_limits(),
    )


@router.get(
    "/guest/status",
    response_model=GuestStatusResponse,
    summary="Return active temporary storage and AI quota usage for current session",
)
def read_guest_status(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> GuestStatusResponse:
    """Inspect active guest workspace count and server-side AI rate-limit allowance."""
    limits = _build_guest_limits()
    if not current_user.is_guest:
        return GuestStatusResponse(
            is_guest=False,
            user_id=current_user.id,
            expires_at=None,
            active_projects=0,
            ai_used=0,
            ai_limit=0,
            ai_remaining=0,
            limits=limits,
        )

    cleanup_expired_guest_workspaces()
    usage = get_guest_ai_usage(current_user.id)
    active_count = count_user_guest_workspaces(current_user.id)
    return GuestStatusResponse(
        is_guest=True,
        user_id=current_user.id,
        expires_at=current_user.expires_at,
        active_projects=active_count,
        ai_used=usage["used"],
        ai_limit=usage["limit"],
        ai_remaining=usage["remaining"],
        limits=limits,
    )
