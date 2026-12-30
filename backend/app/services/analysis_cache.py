"""SHA-256 keyed cache for Gemini file explanations and project architecture understanding."""

import hashlib
import json
from pathlib import Path

from app.services.workspace_service import _get_workspace_dirs


def compute_sha256(text: str) -> str:
    """Compute SHA-256 hex digest of UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _cache_path(project_id: str) -> Path:
    workspace_dir, _original_dir, _meta_file = _get_workspace_dirs(project_id)
    return workspace_dir / "analysis_cache.json"


def _load_cache(project_id: str) -> dict:
    path = _cache_path(project_id)
    if not path.is_file():
        return {"understanding": None, "files": {}, "claims": None}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "understanding": data.get("understanding"),
                "files": data.get("files") if isinstance(data.get("files"), dict) else {},
                "claims": data.get("claims"),
            }
    except (OSError, json.JSONDecodeError):
        pass
    return {"understanding": None, "files": {}, "claims": None}


def _save_cache(project_id: str, cache: dict) -> None:
    path = _cache_path(project_id)
    path.write_text(json.dumps(cache, indent=2), encoding="utf-8")


def get_cached_file_explanation(project_id: str, rel_path: str, content_sha256: str) -> dict | None:
    """Return cached file explanation if SHA-256 matches current file content."""
    cache = _load_cache(project_id)
    entry = cache["files"].get(rel_path)
    if not isinstance(entry, dict):
        return None
    if entry.get("sha256") != content_sha256 or not isinstance(entry.get("data"), dict):
        return None
    return entry


def set_cached_file_explanation(
    project_id: str,
    rel_path: str,
    content_sha256: str,
    model: str,
    data: dict,
) -> None:
    """Persist file explanation keyed by path and content SHA-256."""
    cache = _load_cache(project_id)
    cache["files"][rel_path] = {
        "sha256": content_sha256,
        "model": model,
        "data": data,
    }
    _save_cache(project_id, cache)


def get_cached_project_understanding(project_id: str, fingerprint: str | None = None) -> dict | None:
    """Return cached project understanding when available and matching fingerprint (if supplied)."""
    cache = _load_cache(project_id)
    entry = cache.get("understanding")
    if not isinstance(entry, dict) or not isinstance(entry.get("data"), dict):
        return None
    if fingerprint is not None and entry.get("fingerprint") != fingerprint:
        return None
    return entry


def set_cached_project_understanding(
    project_id: str,
    fingerprint: str,
    model: str,
    data: dict,
) -> None:
    """Persist project-wide understanding in analysis_cache.json."""
    cache = _load_cache(project_id)
    cache["understanding"] = {
        "fingerprint": fingerprint,
        "model": model,
        "data": data,
    }
    _save_cache(project_id, cache)


def get_cached_claims(project_id: str, fingerprint: str) -> dict | None:
    """Return the cached claim report if it was made from exactly this code."""
    entry = _load_cache(project_id).get("claims")
    if not isinstance(entry, dict) or entry.get("fingerprint") != fingerprint:
        return None
    return entry if isinstance(entry.get("data"), dict) else None


def set_cached_claims(project_id: str, fingerprint: str, model: str, data: dict) -> None:
    """Persist the claim report in analysis_cache.json."""
    cache = _load_cache(project_id)
    cache["claims"] = {"fingerprint": fingerprint, "model": model, "data": data}
    _save_cache(project_id, cache)
