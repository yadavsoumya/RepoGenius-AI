"""Supabase JWT verification, isolated Guest JWTs, and per-project ownership enforcement."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import logging
import secrets
import uuid

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel

from app.core.config import get_settings

logger = logging.getLogger("repogenius.auth")

_bearer_scheme = HTTPBearer(auto_error=False)
_GUEST_ISSUER = "repogenius-guest"
_EPHEMERAL_PROCESS_GUEST_SECRET = secrets.token_bytes(32)


class AuthenticatedUser(BaseModel):
    """Authenticated user or temporary guest identity extracted from verified Bearer JWT."""

    id: str
    email: str | None = None
    role: str = "authenticated"
    is_guest: bool = False
    expires_at: str | None = None


def _get_guest_signing_key() -> bytes:
    """Derive a domain-separated HS256 signing key dedicated exclusively to guest JWTs."""
    settings = get_settings()
    base_secret = (settings.GUEST_SESSION_SECRET or settings.SUPABASE_JWT_SECRET or "").strip()
    if base_secret:
        return hmac.new(base_secret.encode("utf-8"), b"repogenius-guest-jwt-v1", hashlib.sha256).digest()
    return _EPHEMERAL_PROCESS_GUEST_SECRET


def create_guest_session_token() -> tuple[str, str, str]:
    """Mint a signed, short-lived temporary guest JWT and return (token, guest_id, expires_at_iso)."""
    settings = get_settings()
    guest_uuid = str(uuid.uuid4())
    guest_id = f"guest:{guest_uuid}"
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.GUEST_SESSION_TTL_MINUTES)

    token = jwt.encode(
        {
            "sub": guest_id,
            "jti": guest_uuid,
            "role": "guest",
            "iss": _GUEST_ISSUER,
            "iat": int(now.timestamp()),
            "exp": int(expires.timestamp()),
        },
        _get_guest_signing_key(),
        algorithm="HS256",
    )
    return token, guest_id, expires.isoformat()


def _try_verify_guest_token(token: str) -> AuthenticatedUser | None:
    """Verify a server-issued guest token cleanly, rejecting expired guest sessions explicitly."""
    try:
        payload = jwt.decode(
            token,
            _get_guest_signing_key(),
            algorithms=["HS256"],
            issuer=_GUEST_ISSUER,
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=401,
            detail="Guest session has expired. Start a new guest session or sign in.",
        ) from exc
    except jwt.InvalidTokenError:
        # Not trusted: read only to say what is wrong. The usual cause is another copy of the server.
        try:
            claims = jwt.decode(token, options={"verify_signature": False})
        except jwt.InvalidTokenError:
            return None
        if claims.get("iss") == _GUEST_ISSUER:
            raise HTTPException(status_code=401, detail="Guest session not found. Start a new guest session.")
        return None

    user_id = payload.get("sub")
    if payload.get("role") != "guest" or not isinstance(user_id, str) or not user_id.startswith("guest:"):
        return None

    exp_ts = payload.get("exp")
    expires_at = (
        datetime.fromtimestamp(int(exp_ts), tz=timezone.utc).isoformat()
        if isinstance(exp_ts, (int, float))
        else None
    )
    return AuthenticatedUser(
        id=user_id,
        email=None,
        role="guest",
        is_guest=True,
        expires_at=expires_at,
    )


def _verify_token_with_jwt_secret(token: str, secret: str) -> AuthenticatedUser:
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail="Invalid authentication token.") from exc

    if payload.get("iss") == _GUEST_ISSUER or payload.get("role") == "guest":
        raise HTTPException(status_code=401, detail="Invalid authentication token.")

    user_id = payload.get("sub")
    if not user_id or not isinstance(user_id, str) or user_id.startswith("guest:"):
        raise HTTPException(status_code=401, detail="Invalid authentication token subject.")

    return AuthenticatedUser(
        id=user_id,
        email=payload.get("email"),
        role=str(payload.get("role") or "authenticated"),
        is_guest=False,
    )


def _verify_token_with_supabase_api(token: str) -> AuthenticatedUser:
    settings = get_settings()
    key = (settings.SUPABASE_ANON_KEY or settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
    if not settings.SUPABASE_URL or not key:
        raise HTTPException(
            status_code=503,
            detail=(
                "Supabase authentication is not configured. Set SUPABASE_JWT_SECRET "
                "or SUPABASE_URL + SUPABASE_ANON_KEY in backend/.env."
            ),
        )

    from supabase import create_client

    try:
        client = create_client(settings.SUPABASE_URL.strip(), key)
        user_resp = client.auth.get_user(token)
        user_obj = getattr(user_resp, "user", None)
    except Exception as exc:
        logger.warning("Supabase token verification failed: %s", type(exc).__name__)
        raise HTTPException(status_code=401, detail="Invalid or expired Supabase token.") from exc

    if user_obj is None or not getattr(user_obj, "id", None):
        raise HTTPException(status_code=401, detail="Invalid or expired Supabase token.")

    return AuthenticatedUser(
        id=str(user_obj.id),
        email=getattr(user_obj, "email", None),
        role=str(getattr(user_obj, "role", None) or "authenticated"),
        is_guest=False,
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    """Validate Authorization: Bearer <jwt> and return the authenticated or guest user."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials.strip():
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide a valid Bearer token.",
        )

    token = credentials.credentials.strip()
    guest_user = _try_verify_guest_token(token)
    if guest_user is not None:
        return guest_user

    settings = get_settings()
    if settings.is_supabase_jwt_configured and settings.SUPABASE_JWT_SECRET:
        return _verify_token_with_jwt_secret(token, settings.SUPABASE_JWT_SECRET.strip())

    return _verify_token_with_supabase_api(token)


def require_registered_user(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Block guest sessions from accessing persistent or advanced features."""
    if current_user.is_guest:
        raise HTTPException(
            status_code=403,
            detail="Create an account or sign in to save projects and access Organize, Reconstruct, or ZIP Export.",
        )
    return current_user


def verify_project_ownership(project_id: str, current_user: AuthenticatedUser) -> str:
    """Verify the project exists within the caller's isolation boundary and belongs to current_user.id."""
    from app.services.supabase_service import get_project_record
    from app.services.workspace_service import (
        _get_guests_root,
        _get_workspace_dirs,
        cleanup_expired_guest_workspaces,
        ensure_local_workspace,
        is_guest_workspace_expired,
        safe_remove_tree,
    )

    if current_user.is_guest:
        cleanup_expired_guest_workspaces()
        workspace_dir, _original_dir, meta_file = _get_workspace_dirs(project_id, is_guest=True)
        if not workspace_dir.is_dir() or not meta_file.is_file():
            raise HTTPException(status_code=404, detail="Guest workspace not found or expired.")
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=500, detail="Failed to verify workspace ownership.") from exc

        if not meta.get("is_guest"):
            raise HTTPException(status_code=403, detail="Access denied: you do not own this repository.")
        if is_guest_workspace_expired(meta, workspace_dir):
            safe_remove_tree(workspace_dir, allowed_root=_get_guests_root(), ignore_errors=True)
            raise HTTPException(status_code=404, detail="Guest workspace has expired.")
        if meta.get("user_id") != current_user.id:
            raise HTTPException(
                status_code=403,
                detail="Access denied: you do not own this repository.",
            )
        return project_id

    workspace_dir, _original_dir, meta_file = _get_workspace_dirs(project_id, is_guest=False)
    owner_id: str | None = None
    exists = False
    db_record: dict | None = None

    if workspace_dir.is_dir() and meta_file.is_file():
        exists = True
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if meta.get("is_guest"):
                raise HTTPException(
                    status_code=403,
                    detail="Access denied: you do not own this repository.",
                )
            owner_id = meta.get("user_id")
        except HTTPException:
            raise
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=500, detail="Failed to verify workspace ownership.") from exc

    if not exists:
        db_record = get_project_record(project_id)
        if db_record is not None:
            exists = True
            owner_id = db_record.get("user_id")

    if not exists:
        raise HTTPException(status_code=404, detail="Project workspace not found.")

    if not owner_id or owner_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Access denied: you do not own this repository.",
        )

    if db_record is not None and not meta_file.is_file():
        ensure_local_workspace(project_id, db_record=db_record)

    return project_id
