"""Supabase PostgreSQL persistence and private Storage helper service."""

import json
import logging
from pathlib import Path
import re
from typing import Any

from fastapi import HTTPException

from app.core.config import get_settings

logger = logging.getLogger("repogenius.supabase")

_UPLOADS_BUCKET = "repo-uploads"
_EXPORTS_BUCKET = "repo-exports"
_FILE_BATCH_SIZE = 200
_SECRET_REDACTION_RE = re.compile(
    r"(sb_(?:secret|publishable)_[A-Za-z0-9_-]+|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9._-]+|Bearer\s+\S+)",
    re.IGNORECASE,
)


def _redact_secrets(text: str) -> str:
    return _SECRET_REDACTION_RE.sub("[REDACTED]", text)


def _describe_supabase_error(exc: Exception) -> tuple[str | None, str]:
    """Extract sanitized PostgREST / Storage error code, message, and hint without leaking secrets."""
    code = getattr(exc, "code", None)
    message = getattr(exc, "message", None)
    hint = getattr(exc, "hint", None)
    details = getattr(exc, "details", None)

    if message is None and exc.args and isinstance(exc.args[0], dict):
        payload = exc.args[0]
        code = code or payload.get("code")
        message = payload.get("message")
        hint = hint or payload.get("hint")
        details = details or payload.get("details")

    code_str = str(code) if code is not None else None
    parts: list[str] = [type(exc).__name__]
    if code_str:
        parts.append(f"code={code_str}")
    if message:
        parts.append(f"message={_redact_secrets(str(message))}")
    elif str(exc):
        parts.append(_redact_secrets(str(exc)[:300]))
    if hint:
        parts.append(f"hint={_redact_secrets(str(hint))}")
    if details:
        parts.append(f"details={_redact_secrets(str(details)[:200])}")
    return code_str, " | ".join(parts)


def is_supabase_persistence_configured() -> bool:
    """Return True when Supabase URL and service_role key are configured on backend."""
    settings = get_settings()
    return bool(settings.is_supabase_url_configured and settings.is_supabase_service_role_configured)


def _get_admin_client():
    settings = get_settings()
    if not is_supabase_persistence_configured():
        return None
    from supabase import create_client

    return create_client(
        settings.SUPABASE_URL.strip(),
        settings.SUPABASE_SERVICE_ROLE_KEY.strip(),
    )


def upload_zip_to_storage(
    bucket: str,
    object_path: str,
    zip_bytes: bytes,
    raise_on_error: bool = False,
) -> str | None:
    """Upload a private ZIP archive into Supabase Storage if configured."""
    client = _get_admin_client()
    if client is None:
        return None
    try:
        client.storage.from_(bucket).upload(
            path=object_path,
            file=zip_bytes,
            file_options={"content-type": "application/zip", "upsert": "true"},
        )
        return f"{bucket}/{object_path}"
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Supabase Storage upload failed (%s): %s", bucket, desc)
        if raise_on_error:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to upload repository archive to private bucket '{bucket}'.",
            ) from exc
        return None


def download_zip_from_storage(bucket: str, object_path: str) -> bytes | None:
    """Download a private ZIP archive from Supabase Storage if configured."""
    client = _get_admin_client()
    if client is None:
        return None
    try:
        return client.storage.from_(bucket).download(object_path)
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Supabase Storage download failed (%s): %s", bucket, desc)
        return None


def _strip_bucket_prefix(bucket: str, stored_path: str) -> str:
    prefix = f"{bucket}/"
    return stored_path[len(prefix) :] if stored_path.startswith(prefix) else stored_path


def download_stored_archive(stored_path: str | None, default_bucket: str) -> bytes | None:
    """Download a stored archive using a `<bucket>/<object_path>` reference."""
    if not stored_path:
        return None
    if "/" in stored_path and stored_path.split("/", 1)[0] in (_UPLOADS_BUCKET, _EXPORTS_BUCKET):
        bucket, rel_obj = stored_path.split("/", 1)
    else:
        bucket, rel_obj = default_bucket, _strip_bucket_prefix(default_bucket, stored_path)
    return download_zip_from_storage(bucket, rel_obj)


def delete_storage_object(bucket: str, object_path: str) -> None:
    """Remove a single object path from a Supabase Storage bucket."""
    client = _get_admin_client()
    if client is None:
        return
    cleaned = _strip_bucket_prefix(bucket, object_path)
    try:
        client.storage.from_(bucket).remove([cleaned])
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Supabase Storage delete skipped/failed (%s): %s", bucket, desc)


def delete_project_storage_prefix(
    user_id: str,
    project_id: str,
    raise_on_error: bool = False,
) -> None:
    """Remove all objects stored under `{user_id}/{project_id}/` in uploads and exports buckets."""
    client = _get_admin_client()
    if client is None:
        return
    prefix = f"{user_id}/{project_id}"
    for bucket in (_UPLOADS_BUCKET, _EXPORTS_BUCKET):
        try:
            entries = client.storage.from_(bucket).list(prefix) or []
            paths = [
                f"{prefix}/{entry['name']}"
                for entry in entries
                if isinstance(entry, dict) and entry.get("name")
            ]
            if paths:
                client.storage.from_(bucket).remove(paths)
        except Exception as exc:
            if raise_on_error:
                _raise_persistence_http_error(f"storage cleanup ({bucket})", exc)
            _code, desc = _describe_supabase_error(exc)
            logger.warning("Supabase Storage cleanup failed (%s): %s", bucket, desc)


def _raise_persistence_http_error(action: str, exc: Exception) -> None:
    code, desc = _describe_supabase_error(exc)
    logger.error("Supabase %s failed: %s", action, desc)
    if code == "42501":
        raise HTTPException(
            status_code=502,
            detail=(
                "Failed to persist project record to Supabase PostgreSQL: database permission "
                "denied (42501). Ensure SQL GRANT privileges on schema public tables are "
                "applied to service_role."
            ),
        ) from exc
    if code == "23503":
        raise HTTPException(
            status_code=502,
            detail=(
                "Failed to persist project record to Supabase PostgreSQL: authenticated user "
                "reference could not be matched (23503)."
            ),
        ) from exc
    raise HTTPException(
        status_code=502,
        detail="Failed to persist project record to Supabase PostgreSQL.",
    ) from exc


def save_project_record(
    user_id: str,
    meta: dict[str, Any],
    original_zip_bytes: bytes | None = None,
    file_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Persist parent project row first, then dependent files, then private storage archive."""
    client = _get_admin_client()
    if client is None:
        return None

    project_id = meta["project_id"]
    summary = meta.get("summary", {})

    initial_row = {
        "id": project_id,
        "user_id": user_id,
        "name": meta["name"],
        "status": "uploading",
        "detected_stack": {
            "languages": summary.get("detected_languages", []),
            "frameworks": summary.get("detected_frameworks", []),
        },
        "file_count": summary.get("file_count", 0),
        "original_storage_path": None,
    }
    try:
        res = client.table("projects").upsert(initial_row).execute()
        created_row = res.data[0] if res.data else initial_row
    except Exception as exc:
        _raise_persistence_http_error("project creation", exc)

    try:
        if file_rows is not None:
            save_project_files(
                project_id=project_id,
                files=file_rows,
                snapshot_type="original",
                raise_on_error=True,
            )

        original_storage_path = None
        if original_zip_bytes:
            storage_rel = f"{user_id}/{project_id}/original.zip"
            original_storage_path = upload_zip_to_storage(
                _UPLOADS_BUCKET,
                storage_rel,
                original_zip_bytes,
                raise_on_error=True,
            )

        final_update = {
            "status": "ready",
            "original_storage_path": original_storage_path,
        }
        upd = (
            client.table("projects")
            .update(final_update)
            .eq("id", project_id)
            .eq("user_id", user_id)
            .execute()
        )
        if upd.data:
            return upd.data[0]
        return {**created_row, **final_update}
    except HTTPException:
        delete_project_record(project_id, user_id)
        raise
    except Exception as exc:
        delete_project_record(project_id, user_id)
        _raise_persistence_http_error("project finalization", exc)


def update_project_working_storage(
    project_id: str,
    user_id: str,
    working_zip_bytes: bytes | None = None,
    status: str = "transformed",
) -> None:
    """Update working storage archive, working_storage_path, and status in Supabase."""
    client = _get_admin_client()
    if client is None:
        return

    working_rel = f"{user_id}/{project_id}/working.zip"
    working_path: str | None = None
    if working_zip_bytes:
        working_path = upload_zip_to_storage(_EXPORTS_BUCKET, working_rel, working_zip_bytes)
    elif status == "ready":
        delete_storage_object(_EXPORTS_BUCKET, working_rel)

    update_fields: dict[str, Any] = {"status": status}
    if working_zip_bytes or status == "ready":
        update_fields["working_storage_path"] = working_path

    try:
        client.table("projects").update(update_fields).eq("id", project_id).eq(
            "user_id", user_id
        ).execute()
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to update project working status in Supabase: %s", desc)


def save_project_files(
    project_id: str,
    files: list[dict[str, Any]],
    snapshot_type: str = "original",
    raise_on_error: bool = False,
) -> None:
    """Replace file metadata rows for a given project and snapshot_type."""
    client = _get_admin_client()
    if client is None:
        return
    try:
        client.table("project_files").delete().eq("project_id", project_id).eq(
            "snapshot_type", snapshot_type
        ).execute()
        if files:
            rows = [
                {
                    "project_id": project_id,
                    "path": item["path"],
                    "language": item.get("language", "plaintext"),
                    "size_bytes": item.get("size_bytes", 0),
                    "content_hash": item.get("content_hash"),
                    "is_sensitive": bool(item.get("is_sensitive", False)),
                    "snapshot_type": snapshot_type,
                }
                for item in files
            ]
            for start in range(0, len(rows), _FILE_BATCH_SIZE):
                client.table("project_files").insert(rows[start : start + _FILE_BATCH_SIZE]).execute()
    except Exception as exc:
        if raise_on_error:
            _raise_persistence_http_error("project_files insert", exc)
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to sync project_files to Supabase: %s", desc)


def delete_project_files_snapshot(project_id: str, snapshot_type: str) -> None:
    """Remove all `project_files` rows for a specific snapshot_type (e.g. 'working')."""
    save_project_files(project_id, files=[], snapshot_type=snapshot_type)


def save_dependency_edges(project_id: str, edges: list[dict[str, Any]]) -> None:
    """Persist resolved internal dependency edges for project_id."""
    client = _get_admin_client()
    if client is None:
        return
    try:
        client.table("dependency_edges").delete().eq("project_id", project_id).execute()
        if edges:
            rows = [
                {
                    "project_id": project_id,
                    "source_path": edge["source"],
                    "target_path": edge["target"],
                    "import_type": "internal",
                }
                for edge in edges
            ]
            for start in range(0, len(rows), _FILE_BATCH_SIZE):
                client.table("dependency_edges").insert(
                    rows[start : start + _FILE_BATCH_SIZE]
                ).execute()
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to save dependency_edges to Supabase: %s", desc)


def save_ai_analysis(
    project_id: str,
    analysis_type: str,
    result: dict[str, Any],
    file_path: str | None = None,
    content_hash: str | None = None,
) -> None:
    """Persist a Gemini file explanation or project understanding result."""
    client = _get_admin_client()
    if client is None:
        return
    try:
        client.table("ai_analyses").insert(
            {
                "project_id": project_id,
                "file_path": file_path,
                "content_hash": content_hash,
                "analysis_type": analysis_type,
                "result": result,
            }
        ).execute()
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to save ai_analyses to Supabase: %s", desc)


def save_transform_plan(
    project_id: str,
    mode: str,
    status: str,
    plan: dict[str, Any],
    diff_summary: dict[str, Any] | None = None,
) -> None:
    """Persist an Organize or Reconstruct plan/apply/reset event."""
    client = _get_admin_client()
    if client is None:
        return
    try:
        client.table("transform_plans").insert(
            {
                "project_id": project_id,
                "mode": mode,
                "status": status,
                "plan": plan,
                "diff_summary": diff_summary or {},
            }
        ).execute()
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to save transform_plans to Supabase: %s", desc)


def get_latest_applied_transform_plan(project_id: str) -> dict[str, Any] | None:
    """Fetch the most recent applied transform plan for hydrating working state."""
    client = _get_admin_client()
    if client is None:
        return None
    try:
        res = (
            client.table("transform_plans")
            .select("*")
            .eq("project_id", project_id)
            .eq("status", "applied")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to read latest transform plan from Supabase: %s", desc)
        return None


def get_project_record(project_id: str) -> dict[str, Any] | None:
    """Fetch a single project row from Supabase when persistence is configured."""
    client = _get_admin_client()
    if client is None:
        return None
    try:
        res = client.table("projects").select("*").eq("id", project_id).limit(1).execute()
        return res.data[0] if res.data else None
    except Exception as exc:
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to read project from Supabase: %s", desc)
        return None


def list_user_projects(user_id: str, workspaces_root: Path) -> dict[str, Any]:
    """List saved projects belonging strictly to user_id."""
    client = _get_admin_client()
    if client is not None:
        try:
            res = (
                client.table("projects")
                .select("id,name,status,detected_stack,file_count,created_at,updated_at")
                .eq("user_id", user_id)
                .order("updated_at", desc=True)
                .execute()
            )
            items = [
                {
                    "project_id": row["id"],
                    "name": row["name"],
                    "status": row.get("status", "ready"),
                    "file_count": row.get("file_count", 0),
                    "detected_stack": row.get("detected_stack") or {},
                    "created_at": row.get("created_at"),
                    "updated_at": row.get("updated_at"),
                }
                for row in (res.data or [])
            ]
            return {"persistence": "supabase", "projects": items}
        except Exception as exc:
            _raise_persistence_http_error("list user projects", exc)

    # Local fallback scoped strictly by meta.json["user_id"] == user_id
    items: list[dict[str, Any]] = []
    if workspaces_root.is_dir():
        for ws_dir in workspaces_root.iterdir():
            if not ws_dir.is_dir():
                continue
            meta_file = ws_dir / "meta.json"
            if not meta_file.is_file():
                continue
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if meta.get("user_id") != user_id:
                continue
            summary = meta.get("summary", {})
            has_working = (ws_dir / "working").is_dir()
            items.append(
                {
                    "project_id": meta["project_id"],
                    "name": meta["name"],
                    "status": "transformed" if has_working else "ready",
                    "file_count": summary.get("file_count", 0),
                    "detected_stack": {
                        "languages": summary.get("detected_languages", []),
                        "frameworks": summary.get("detected_frameworks", []),
                    },
                    "created_at": meta.get("created_at"),
                    "updated_at": meta.get("created_at"),
                }
            )
    items.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return {"persistence": "local", "projects": items}


def delete_project_record(
    project_id: str,
    user_id: str,
    raise_on_error: bool = False,
) -> None:
    """Remove project storage archives and PostgreSQL row if configured."""
    client = _get_admin_client()
    if client is None:
        return
    delete_project_storage_prefix(user_id, project_id, raise_on_error=raise_on_error)
    try:
        client.table("projects").delete().eq("id", project_id).eq("user_id", user_id).execute()
    except Exception as exc:
        if raise_on_error:
            _raise_persistence_http_error("project deletion", exc)
        _code, desc = _describe_supabase_error(exc)
        logger.warning("Failed to delete project record from Supabase: %s", desc)
