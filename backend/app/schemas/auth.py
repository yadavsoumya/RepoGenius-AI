"""Pydantic schemas for temporary guest authentication and quota inspection."""

from pydantic import BaseModel


class GuestLimits(BaseModel):
    """Server-enforced resource and rate limits for temporary guest sessions."""

    max_upload_mb: int
    max_file_count: int
    max_projects: int
    ttl_minutes: int
    ai_max_requests: int
    ai_window_seconds: int


class GuestSessionResponse(BaseModel):
    """Issued signed guest session token and active guardrails."""

    guest_token: str
    guest_id: str
    expires_at: str
    limits: GuestLimits


class GuestStatusResponse(BaseModel):
    """Live quota and temporary storage status for the current guest session."""

    is_guest: bool
    user_id: str
    expires_at: str | None = None
    active_projects: int = 0
    ai_used: int = 0
    ai_limit: int = 0
    ai_remaining: int = 0
    limits: GuestLimits
