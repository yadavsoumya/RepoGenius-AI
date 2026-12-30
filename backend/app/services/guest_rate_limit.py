"""Thread-safe server-side rolling-window rate limiting for Guest sessions."""

from collections import deque
from threading import Lock
import time

from fastapi import HTTPException

from app.core.config import get_settings

_RATE_LIMIT_LOCK = Lock()
_GUEST_AI_WINDOWS: dict[str, deque[float]] = {}
_GUEST_MINT_WINDOWS: dict[str, deque[float]] = {}


def _prune_window(bucket: deque[float], now: float, window_seconds: int) -> None:
    cutoff = now - window_seconds
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()


def consume_guest_session_mint_quota(client_ip: str) -> None:
    """Limit how many fresh guest tokens a single client IP can mint per hour."""
    settings = get_settings()
    key = (client_ip or "unknown").strip() or "unknown"
    now = time.monotonic()
    window = 3600
    limit = settings.GUEST_AUTH_ISSUES_PER_IP_HOUR

    with _RATE_LIMIT_LOCK:
        bucket = _GUEST_MINT_WINDOWS.setdefault(key, deque())
        _prune_window(bucket, now, window)
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=429,
                detail="Too many temporary guest sessions requested. Please sign up or try again later.",
            )
        bucket.append(now)


def consume_guest_ai_quota(guest_id: str) -> dict[str, int]:
    """Consume one guest AI analysis slot or raise HTTP 429 when the window limit is reached."""
    settings = get_settings()
    now = time.monotonic()
    window = settings.GUEST_AI_WINDOW_SECONDS
    limit = settings.GUEST_AI_MAX_REQUESTS

    with _RATE_LIMIT_LOCK:
        bucket = _GUEST_AI_WINDOWS.setdefault(guest_id, deque())
        _prune_window(bucket, now, window)
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Guest AI rate limit reached ({limit} analyses per hour). "
                    "Create a free account to continue using AI explanations and overviews."
                ),
            )
        bucket.append(now)
        used = len(bucket)

    return {
        "used": used,
        "limit": limit,
        "remaining": max(0, limit - used),
        "window_seconds": window,
    }


def get_guest_ai_usage(guest_id: str) -> dict[str, int]:
    """Return remaining uncached guest AI analysis quota in the current rolling window."""
    settings = get_settings()
    now = time.monotonic()
    window = settings.GUEST_AI_WINDOW_SECONDS
    limit = settings.GUEST_AI_MAX_REQUESTS

    with _RATE_LIMIT_LOCK:
        bucket = _GUEST_AI_WINDOWS.get(guest_id)
        if bucket is None:
            used = 0
        else:
            _prune_window(bucket, now, window)
            used = len(bucket)

    return {
        "used": used,
        "limit": limit,
        "remaining": max(0, limit - used),
        "window_seconds": window,
    }


def reset_guest_rate_limits() -> None:
    """Clear in-memory guest rate-limit counters (intended for isolated pytest fixtures)."""
    with _RATE_LIMIT_LOCK:
        _GUEST_AI_WINDOWS.clear()
        _GUEST_MINT_WINDOWS.clear()
