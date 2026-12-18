"""Supabase JWT verification and per-project ownership enforcement."""

import json
import logging

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel

from app.core.config import get_settings

logger = logging.getLogger("repogenius.auth")

_bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    """Authenticated user identity extracted from a verified Supabase Bearer JWT."""

    id: str
    email: str | None = None
    role: str = "authenticated"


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

    user_id = payload.get("sub")
    if not user_id or not isinstance(user_id, str):
        raise HTTPException(status_code=401, detail="Invalid authentication token subject.")

    return AuthenticatedUser(
        id=user_id,
        email=payload.get("email"),
        role=str(payload.get("role") or "authenticated"),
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
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    """Validate Authorization: Bearer <jwt> and return the authenticated user."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials.strip():
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide a valid Bearer token.",
        )

    token = credentials.credentials.strip()
    settings = get_settings()

    if settings.is_supabase_jwt_configured and settings.SUPABASE_JWT_SECRET:
        return _verify_token_with_jwt_secret(token, settings.SUPABASE_JWT_SECRET.strip())

    return _verify_token_with_supabase_api(token)


def verify_project_ownership(project_id: str, current_user: AuthenticatedUser) -> str:
    """Verify the project exists and belongs strictly to current_user.id."""
    from app.services.supabase_service import get_project_record
    from app.services.workspace_service import _get_workspace_dirs, ensure_local_workspace

    workspace_dir, _original_dir, meta_file = _get_workspace_dirs(project_id)
    owner_id: str | None = None
    exists = False
    db_record: dict | None = None

    if workspace_dir.is_dir() and meta_file.is_file():
        exists = True
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            owner_id = meta.get("user_id")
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
