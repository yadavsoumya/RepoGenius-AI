"""Workspace storage, metadata extraction, and safe file reading service."""

from collections import Counter
import ctypes
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
import logging
import os
from pathlib import Path, PurePosixPath
import stat
import time
import uuid
import zipfile

from fastapi import HTTPException, UploadFile

from app.core.config import BACKEND_DIR, get_settings
from app.core.constants import (
    DEFAULT_MAX_SINGLE_FILE_BYTES,
    DEFAULT_MAX_UNCOMPRESSED_BYTES,
    detect_language,
    is_sensitive_filename,
)
from app.services.file_security import (
    ExtractedFileRecord,
    is_ignored_or_binary_path,
    resolve_safe_child,
    safe_extract_zip,
)

logger = logging.getLogger("repogenius.workspace")

_READ_CHUNK_SIZE = 64 * 1024
# Windows winnt.h bit 29 indicates a reparse point that redirects to another named path
_NAME_SURROGATE_BIT = 0x20000000
_REPARSE_LINK_TAGS = frozenset(
    tag
    for tag in (
        getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003),
        getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C),
        0xA000001D,  # IO_REPARSE_TAG_LX_SYMLINK
    )
    if tag
)
_WINDOWS_RETRY_WINERRORS = frozenset((5, 32))


def _is_reparse_link_or_symlink(path: Path, st: os.stat_result | None = None) -> bool:
    """Return True for POSIX symlinks or Windows name-surrogate reparse points (symlinks/junctions)."""
    try:
        lstat_res = st if st is not None else os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(lstat_res.st_mode):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if callable(isjunction):
        try:
            if isjunction(path):
                return True
        except OSError:
            pass
    file_attrs = getattr(lstat_res, "st_file_attributes", 0)
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    if file_attrs & reparse_attr:
        tag = getattr(lstat_res, "st_reparse_tag", 0)
        # Cloud storage reparse tags (e.g. OneDrive IO_REPARSE_TAG_CLOUD) have bit 29 == 0
        if tag in _REPARSE_LINK_TAGS or bool(tag & _NAME_SURROGATE_BIT):
            return True
    return False


def ensure_writable_path(target: Path, st: os.stat_result | None = None) -> None:
    """Clear read-only bits on normal or OneDrive cloud entries, never on symlinks/junctions."""
    try:
        lstat_res = st if st is not None else os.lstat(target)
    except FileNotFoundError:
        return
    if _is_reparse_link_or_symlink(target, lstat_res):
        return

    new_mode = stat.S_IMODE(lstat_res.st_mode) | stat.S_IWRITE | stat.S_IRUSR
    if stat.S_ISDIR(lstat_res.st_mode):
        new_mode |= stat.S_IEXEC
    try:
        os.chmod(target, new_mode)
    except (FileNotFoundError, NotImplementedError):
        return

    if os.name == "nt":
        readonly_attr = getattr(stat, "FILE_ATTRIBUTE_READONLY", 0x1)
        try:
            post_attrs = getattr(os.lstat(target), "st_file_attributes", 0)
        except FileNotFoundError:
            return
        if post_attrs & readonly_attr:
            ctypes.windll.kernel32.SetFileAttributesW(
                os.fspath(target),
                post_attrs & ~readonly_attr,
            )


def _run_with_windows_retry(func, path: Path, attempts: int = 4, delay_sec: float = 0.04) -> None:
    """Execute unlink/rmdir, clearing ReadOnly attributes and retrying transient Windows locks."""
    for attempt in range(attempts):
        try:
            func(path)
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            is_retryable = isinstance(exc, PermissionError) or (
                getattr(exc, "winerror", None) in _WINDOWS_RETRY_WINERRORS
            )
            if not is_retryable or attempt == attempts - 1:
                raise
            ensure_writable_path(path)
            time.sleep(delay_sec * (attempt + 1))


def _validate_removal_boundary(target_dir: Path, allowed_root: Path) -> Path:
    """Verify target_dir is strictly within allowed_root with no intervening symlink/junction."""
    lexical_root = Path(os.path.abspath(allowed_root))
    lexical_target = Path(os.path.abspath(target_dir))
    if not lexical_target.is_relative_to(lexical_root) or lexical_target == lexical_root:
        raise HTTPException(status_code=400, detail="Invalid workspace path: escapes workspace root.")

    rel = lexical_target.relative_to(lexical_root)
    probe = lexical_root
    for segment in rel.parts:
        probe = probe / segment
        if os.path.lexists(probe) and _is_reparse_link_or_symlink(probe):
            raise HTTPException(
                status_code=400,
                detail="Invalid workspace path: symlinks and junctions are not allowed.",
            )

    resolved_root = lexical_root.resolve()
    resolved_target = lexical_target.resolve(strict=False)
    if not resolved_target.is_relative_to(resolved_root) or resolved_target == resolved_root:
        raise HTTPException(status_code=400, detail="Invalid workspace path: escapes workspace root.")
    return lexical_target


def _remove_link_or_junction(entry_path: Path, st: os.stat_result) -> None:
    """Delete only the link or NTFS junction entry itself without touching its target."""
    try:
        os.unlink(entry_path)
    except FileNotFoundError:
        return
    except OSError:
        if stat.S_ISDIR(st.st_mode):
            os.rmdir(entry_path)
            return
        raise


def _remove_tree_entry(entry_path: Path, root_boundary: Path) -> None:
    """Recursively remove a contained directory tree without following symlinks or junctions."""
    lexical_entry = Path(os.path.abspath(entry_path))
    if not lexical_entry.is_relative_to(root_boundary):
        raise HTTPException(status_code=400, detail="Invalid workspace path: escapes deletion root.")

    try:
        st = os.lstat(lexical_entry)
    except FileNotFoundError:
        return

    if _is_reparse_link_or_symlink(lexical_entry, st):
        _remove_link_or_junction(lexical_entry, st)
        return

    if stat.S_ISDIR(st.st_mode):
        ensure_writable_path(lexical_entry, st)
        with os.scandir(lexical_entry) as entries:
            children = [Path(child.path) for child in entries]
        for child_path in children:
            _remove_tree_entry(child_path, root_boundary)
        _run_with_windows_retry(os.rmdir, lexical_entry)
        return

    ensure_writable_path(lexical_entry, st)
    _run_with_windows_retry(os.unlink, lexical_entry)


def safe_remove_tree(
    target_dir: Path,
    *,
    allowed_root: Path | None = None,
    ignore_errors: bool = False,
) -> bool:
    """Safely delete target_dir inside allowed_root, handling Windows ReadOnly and ReparsePoint dirs."""
    boundary_root = allowed_root if allowed_root is not None else _get_workspaces_root()
    validated_target = _validate_removal_boundary(target_dir, boundary_root)
    if not os.path.lexists(validated_target):
        return False

    try:
        _remove_tree_entry(validated_target, validated_target)
        return True
    except HTTPException:
        raise
    except OSError as exc:
        if ignore_errors:
            logger.warning("Best-effort workspace cleanup failed for %s: %s", validated_target.name, exc)
            return False
        raise


def _get_workspaces_root() -> Path:
    settings = get_settings()
    base = Path(settings.TEMP_WORKSPACE_DIR)
    if not base.is_absolute():
        base = BACKEND_DIR / base
    return base.resolve()


def _get_guests_root() -> Path:
    root = _get_workspaces_root()
    guests_root = Path(os.path.abspath(root / "_guests"))
    if os.path.lexists(guests_root) and _is_reparse_link_or_symlink(guests_root):
        raise HTTPException(
            status_code=400,
            detail="Invalid guest workspace root: symlinks and junctions are not allowed.",
        )
    return guests_root.resolve(strict=False)


def _validate_project_id(project_id: str) -> str:
    try:
        parsed = uuid.UUID(project_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid project ID format.") from exc
    return str(parsed)


def _resolve_workspace_under_root(root: Path, safe_id: str) -> tuple[Path, Path, Path]:
    lexical_ws = Path(os.path.abspath(root / safe_id))
    if not lexical_ws.is_relative_to(root) or lexical_ws == root:
        raise HTTPException(status_code=400, detail="Invalid project ID.")
    if os.path.lexists(lexical_ws) and _is_reparse_link_or_symlink(lexical_ws):
        raise HTTPException(
            status_code=400,
            detail="Invalid workspace path: symlinks and junctions are not allowed.",
        )
    workspace_dir = lexical_ws.resolve(strict=False)
    if not workspace_dir.is_relative_to(root) or workspace_dir == root:
        raise HTTPException(status_code=400, detail="Invalid project ID.")
    original_dir = workspace_dir / "original"
    meta_file = workspace_dir / "meta.json"
    return workspace_dir, original_dir, meta_file


def _get_workspace_dirs(
    project_id: str,
    *,
    is_guest: bool | None = None,
) -> tuple[Path, Path, Path]:
    safe_id = _validate_project_id(project_id)
    regular_root = _get_workspaces_root()
    guest_root = _get_guests_root()
    if is_guest is True:
        return _resolve_workspace_under_root(guest_root, safe_id)
    if is_guest is False:
        return _resolve_workspace_under_root(regular_root, safe_id)

    regular_dirs = _resolve_workspace_under_root(regular_root, safe_id)
    if os.path.lexists(regular_dirs[0]):
        return regular_dirs
    guest_dirs = _resolve_workspace_under_root(guest_root, safe_id)
    if os.path.lexists(guest_dirs[0]):
        return guest_dirs
    return regular_dirs


def is_guest_workspace_expired(meta: dict | None, workspace_dir: Path) -> bool:
    """Return True if a temporary guest workspace has passed its expiry timestamp or TTL."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    if isinstance(meta, dict) and meta.get("expires_at"):
        try:
            expires_at = datetime.fromisoformat(str(meta["expires_at"]))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            return now >= expires_at
        except ValueError:
            pass
    try:
        mtime = datetime.fromtimestamp(workspace_dir.stat().st_mtime, tz=timezone.utc)
        return now >= mtime + timedelta(minutes=settings.GUEST_SESSION_TTL_MINUTES)
    except OSError:
        return True


def cleanup_expired_guest_workspaces() -> int:
    """Sweep and safely delete expired temporary workspaces under `_guests/`."""
    guests_root = _get_guests_root()
    if not guests_root.is_dir():
        return 0
    removed = 0
    with os.scandir(guests_root) as entries:
        dirs = [Path(entry.path) for entry in entries if entry.is_dir(follow_symlinks=False)]
    for ws_dir in dirs:
        meta = None
        meta_file = ws_dir / "meta.json"
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                meta = None
        if is_guest_workspace_expired(meta, ws_dir):
            if safe_remove_tree(ws_dir, allowed_root=guests_root, ignore_errors=True):
                removed += 1
    return removed


def _iter_guest_project_metas(guest_user_id: str) -> list[dict]:
    cleanup_expired_guest_workspaces()
    guests_root = _get_guests_root()
    if not guests_root.is_dir():
        return []
    metas: list[dict] = []
    with os.scandir(guests_root) as entries:
        dirs = [Path(entry.path) for entry in entries if entry.is_dir(follow_symlinks=False)]
    for ws_dir in dirs:
        meta_file = ws_dir / "meta.json"
        if not meta_file.is_file():
            continue
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not meta.get("is_guest") or meta.get("user_id") != guest_user_id:
            continue
        metas.append(meta)
    return metas


def count_user_guest_workspaces(guest_user_id: str) -> int:
    """Return count of active temporary workspaces belonging to guest_user_id."""
    return len(_iter_guest_project_metas(guest_user_id))


def list_guest_projects(guest_user_id: str) -> dict:
    """List temporary workspaces belonging strictly to guest_user_id (never persisted to Supabase)."""
    items = []
    for meta in _iter_guest_project_metas(guest_user_id):
        summary = meta.get("summary", {})
        items.append(
            {
                "project_id": meta["project_id"],
                "name": meta["name"],
                "status": "temporary",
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
    return {"persistence": "guest", "projects": items}


async def _read_upload_limited(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"Upload exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _detect_frameworks(original_dir: Path, records: list[ExtractedFileRecord]) -> list[str]:
    """Inspect manifest files as plain text/JSON only to infer frameworks/tooling."""
    frameworks: list[str] = []
    seen: set[str] = set()

    def add_fw(name: str) -> None:
        if name not in seen:
            seen.add(name)
            frameworks.append(name)

    # Prefer shallower manifest paths first
    sorted_records = sorted(records, key=lambda rec: (rec.rel_path.count("/"), rec.rel_path))
    for rec in sorted_records:
        basename = PurePosixPath(rec.rel_path).name.lower()
        file_path = original_dir / Path(*PurePosixPath(rec.rel_path).parts)
        if not file_path.is_file() or rec.size_bytes > 512 * 1024:
            continue

        try:
            text = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        if basename == "package.json":
            try:
                pkg = json.loads(text)
            except json.JSONDecodeError:
                continue
            deps = {}
            if isinstance(pkg, dict):
                for key in ("dependencies", "devDependencies"):
                    section = pkg.get(key)
                    if isinstance(section, dict):
                        deps.update(section)
            dep_map = {
                "react": "React",
                "next": "Next.js",
                "vite": "Vite",
                "vue": "Vue",
                "svelte": "Svelte",
                "express": "Express",
                "fastify": "Fastify",
                "@nestjs/core": "NestJS",
                "tailwindcss": "Tailwind CSS",
                "typescript": "TypeScript",
                "prisma": "Prisma",
                "drizzle-orm": "Drizzle ORM",
            }
            for dep_name, label in dep_map.items():
                if dep_name in deps:
                    add_fw(label)

        elif basename in ("requirements.txt", "pyproject.toml"):
            lower = text.lower()
            py_map = {
                "fastapi": "FastAPI",
                "django": "Django",
                "flask": "Flask",
                "pydantic": "Pydantic",
                "sqlalchemy": "SQLAlchemy",
                "pytest": "pytest",
                "uvicorn": "Uvicorn",
            }
            for token, label in py_map.items():
                if token in lower:
                    add_fw(label)

        elif basename == "pom.xml":
            add_fw("Maven")
            if "spring-boot" in text.lower():
                add_fw("Spring Boot")

        elif basename == "cargo.toml":
            add_fw("Cargo / Rust")

        elif basename == "go.mod":
            add_fw("Go Modules")

    return frameworks


def _build_nested_tree(records: list[ExtractedFileRecord]) -> list[dict]:
    """Convert flat normalized file records into a sorted nested folder/file tree."""
    root_children: dict[str, dict] = {}

    for rec in records:
        parts = PurePosixPath(rec.rel_path).parts
        cursor = root_children
        for idx, part in enumerate(parts):
            is_leaf = idx == len(parts) - 1
            current_path = "/".join(parts[: idx + 1])
            if is_leaf:
                cursor[part] = {
                    "name": part,
                    "path": current_path,
                    "type": "file",
                    "size_bytes": rec.size_bytes,
                    "language": detect_language(rec.rel_path),
                    "is_sensitive": rec.is_sensitive,
                }
            else:
                if part not in cursor or cursor[part]["type"] != "folder":
                    cursor[part] = {
                        "name": part,
                        "path": current_path,
                        "type": "folder",
                        "_children_map": {},
                    }
                cursor = cursor[part]["_children_map"]

    def finalize(node_map: dict[str, dict]) -> list[dict]:
        items = list(node_map.values())
        items.sort(key=lambda item: (0 if item["type"] == "folder" else 1, item["name"].lower()))
        result: list[dict] = []
        for item in items:
            if item["type"] == "folder":
                children = finalize(item.pop("_children_map"))
                item["children"] = children
                item["file_count"] = sum(
                    1 if child["type"] == "file" else child["file_count"] for child in children
                )
            result.append(item)
        return result

    return finalize(root_children)


def _derive_project_name(
    explicit_name: str | None,
    source_type: str,
    zip_filename: str | None,
    records: list[ExtractedFileRecord],
) -> str:
    if explicit_name and explicit_name.strip():
        return explicit_name.strip()[:80]
    if source_type == "zip" and zip_filename:
        stem = Path(zip_filename).stem.strip()
        if stem:
            return stem[:80]
    top_folders = {PurePosixPath(rec.rel_path).parts[0] for rec in records if "/" in rec.rel_path}
    if len(top_folders) == 1:
        return next(iter(top_folders))[:80]
    if len(records) == 1:
        return PurePosixPath(records[0].rel_path).name[:80]
    return "uploaded-project"


async def create_workspace_from_upload(
    zip_file: UploadFile | None,
    files: list[UploadFile],
    project_name: str | None = None,
    user_id: str | None = None,
    is_guest: bool = False,
) -> dict:
    """Ingest a ZIP archive or multiple individual files into an isolated temporary workspace."""
    settings = get_settings()
    if is_guest:
        if not user_id:
            raise HTTPException(status_code=401, detail="Valid guest session required.")
        cleanup_expired_guest_workspaces()
        if count_user_guest_workspaces(user_id) >= settings.GUEST_MAX_PROJECTS_PER_SESSION:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Guest sessions allow up to {settings.GUEST_MAX_PROJECTS_PER_SESSION} temporary repositories. "
                    "Delete one or create a free account to save more projects."
                ),
            )
        max_upload_mb = settings.GUEST_MAX_UPLOAD_MB
        max_file_count = settings.GUEST_MAX_FILE_COUNT
        max_uncompressed_bytes = min(DEFAULT_MAX_UNCOMPRESSED_BYTES, max_upload_mb * 2 * 1024 * 1024)
    else:
        max_upload_mb = settings.MAX_UPLOAD_MB
        max_file_count = settings.MAX_FILE_COUNT
        max_uncompressed_bytes = DEFAULT_MAX_UNCOMPRESSED_BYTES
    max_upload_bytes = max_upload_mb * 1024 * 1024

    active_files = [item for item in files if item and item.filename]
    has_zip = zip_file is not None and bool(zip_file.filename)

    if not has_zip and not active_files:
        raise HTTPException(
            status_code=400,
            detail="Provide either a ZIP archive or one or more source files.",
        )

    if has_zip and active_files:
        raise HTTPException(
            status_code=400,
            detail="Upload either a single ZIP archive or individual files, not both.",
        )

    # Support dropping a single .zip file via the generic `files` field as well
    if not has_zip and len(active_files) == 1 and active_files[0].filename.lower().endswith(".zip"):
        zip_file = active_files[0]
        active_files = []
        has_zip = True

    project_id = str(uuid.uuid4())
    boundary_root = _get_guests_root() if is_guest else _get_workspaces_root()
    workspace_dir, original_dir, meta_file = _get_workspace_dirs(project_id, is_guest=is_guest)

    try:
        original_dir.mkdir(parents=True, exist_ok=True)
        skipped_noise_count = 0
        kept_files: list[ExtractedFileRecord] = []

        zip_bytes_for_storage: bytes | None = None

        if has_zip and zip_file is not None:
            if not zip_file.filename or not zip_file.filename.lower().endswith(".zip"):
                raise HTTPException(status_code=400, detail="ZIP upload must have a .zip extension.")
            zip_bytes = await _read_upload_limited(zip_file, max_upload_bytes)
            zip_bytes_for_storage = zip_bytes
            extraction = safe_extract_zip(
                zip_bytes=zip_bytes,
                dest_dir=original_dir,
                max_file_count=max_file_count,
                max_uncompressed_bytes=max_uncompressed_bytes,
            )
            kept_files = extraction.kept_files
            skipped_noise_count = extraction.skipped_noise_count
            source_type = "zip"
            resolved_name = _derive_project_name(project_name, source_type, zip_file.filename, kept_files)
        else:
            total_bytes = 0
            seen_paths: set[str] = set()
            for upload in active_files:
                raw_name = upload.filename or ""
                if raw_name.lower().endswith(".zip"):
                    raise HTTPException(
                        status_code=400,
                        detail="Upload a single ZIP archive by itself instead of mixing with files.",
                    )
                rel_path, target_path = resolve_safe_child(original_dir, raw_name)
                rel_posix = rel_path.as_posix()

                if rel_posix in seen_paths:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Duplicate file path '{rel_posix}' in upload.",
                    )
                seen_paths.add(rel_posix)

                if is_ignored_or_binary_path(rel_path):
                    skipped_noise_count += 1
                    continue

                if len(kept_files) >= max_file_count:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Upload exceeds maximum supported file count ({max_file_count}).",
                    )

                remaining_budget = max_upload_bytes - total_bytes
                if remaining_budget <= 0:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Total upload exceeds maximum allowed size ({max_upload_mb} MB).",
                    )
                file_limit = min(DEFAULT_MAX_SINGLE_FILE_BYTES, remaining_budget)
                data = await _read_upload_limited(upload, file_limit)
                total_bytes += len(data)

                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(data)

                kept_files.append(
                    ExtractedFileRecord(
                        rel_path=rel_posix,
                        size_bytes=len(data),
                        is_sensitive=is_sensitive_filename(rel_posix),
                    )
                )
            source_type = "files"
            resolved_name = _derive_project_name(project_name, source_type, None, kept_files)

        if not kept_files:
            raise HTTPException(
                status_code=400,
                detail="No supported text or source files were found in the upload.",
            )

        if zip_bytes_for_storage is None and user_id and not is_guest:
            from app.services.supabase_service import is_supabase_persistence_configured

            if is_supabase_persistence_configured():
                zip_bytes_for_storage = package_snapshot_zip_bytes(original_dir)

        now_utc = datetime.now(timezone.utc)
        expires_at = (
            (now_utc + timedelta(minutes=settings.GUEST_SESSION_TTL_MINUTES)).isoformat()
            if is_guest
            else None
        )
        meta = _build_workspace_metadata(
            project_id=project_id,
            user_id=user_id,
            name=resolved_name,
            source_type=source_type,
            created_at=now_utc.isoformat(),
            snapshot_dir=original_dir,
            records=kept_files,
            skipped_noise_count=skipped_noise_count,
            is_guest=is_guest,
            expires_at=expires_at,
        )
        meta_file.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        if user_id and not is_guest:
            from app.services.supabase_service import save_project_record

            save_project_record(
                user_id=user_id,
                meta=meta,
                original_zip_bytes=zip_bytes_for_storage,
                file_rows=build_snapshot_file_rows(original_dir, kept_files),
            )

        logger.info(
            "Created %sworkspace %s (%s files kept, %s skipped)",
            "guest " if is_guest else "",
            project_id,
            len(kept_files),
            skipped_noise_count,
        )
        return meta
    except Exception:
        safe_remove_tree(workspace_dir, allowed_root=boundary_root, ignore_errors=True)
        if user_id and not is_guest:
            from app.services.supabase_service import delete_project_record

            delete_project_record(project_id, user_id)
        raise


def _get_snapshot_context(
    project_id: str,
    snapshot: str = "auto",
) -> tuple[Path, Path, str, bool, str | None]:
    """Return (workspace_dir, target_snapshot_dir, active_snapshot_name, has_working, transform_mode)."""
    workspace_dir, original_dir, meta_file = _get_workspace_dirs(project_id)
    if not workspace_dir.is_dir() or not meta_file.is_file():
        raise HTTPException(status_code=404, detail="Project workspace not found.")

    working_dir = workspace_dir / "working"
    has_working = working_dir.is_dir()
    transform_mode = None
    state_file = workspace_dir / "transform_state.json"
    if has_working and state_file.is_file():
        try:
            state_data = json.loads(state_file.read_text(encoding="utf-8"))
            transform_mode = state_data.get("mode")
        except (OSError, json.JSONDecodeError):
            pass

    if snapshot == "working":
        if not has_working:
            raise HTTPException(status_code=404, detail="Working snapshot does not exist yet.")
        return workspace_dir, working_dir, "working", has_working, transform_mode

    if snapshot == "original":
        return workspace_dir, original_dir, "original", has_working, transform_mode

    # "auto": prefer working/ when present
    if has_working:
        return workspace_dir, working_dir, "working", True, transform_mode
    return workspace_dir, original_dir, "original", False, None


def _scan_snapshot_records(snapshot_dir: Path) -> list[ExtractedFileRecord]:
    records: list[ExtractedFileRecord] = []
    for disk_path in snapshot_dir.rglob("*"):
        if not disk_path.is_file() or disk_path.is_symlink():
            continue
        rel = PurePosixPath(*disk_path.relative_to(snapshot_dir).parts)
        if is_ignored_or_binary_path(rel):
            continue
        rel_posix = rel.as_posix()
        records.append(
            ExtractedFileRecord(
                rel_path=rel_posix,
                size_bytes=disk_path.stat().st_size,
                is_sensitive=is_sensitive_filename(rel_posix),
            )
        )
    records.sort(key=lambda rec: rec.rel_path)
    return records


def get_workspace_tree(project_id: str, snapshot: str = "auto") -> dict:
    """Load tree and summary metadata for original/ or working/ snapshot."""
    workspace_dir, target_dir, active_snapshot, has_working, transform_mode = _get_snapshot_context(
        project_id, snapshot=snapshot
    )
    meta_file = workspace_dir / "meta.json"
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Failed to read project metadata.") from exc

    if active_snapshot == "working":
        records = _scan_snapshot_records(target_dir)
        lang_counter = Counter(detect_language(rec.rel_path) for rec in records)
        meta["summary"] = {
            **meta.get("summary", {}),
            "file_count": len(records),
            "total_bytes": sum(rec.size_bytes for rec in records),
            "detected_languages": [
                {"language": lang, "file_count": count}
                for lang, count in lang_counter.most_common()
            ],
            "detected_frameworks": _detect_frameworks(target_dir, records),
            "sensitive_warnings": [
                {
                    "path": rec.rel_path,
                    "reason": "Sensitive credential or environment file detected; treat contents carefully.",
                }
                for rec in records
                if rec.is_sensitive
            ],
        }
        meta["tree"] = _build_nested_tree(records)

    meta["active_snapshot"] = active_snapshot
    meta["has_working_snapshot"] = has_working
    meta["transform_mode"] = transform_mode
    return meta


def read_workspace_file(project_id: str, raw_path: str, snapshot: str = "auto") -> dict:
    """Safely validate path and read a source file inside original/ or working/."""
    _workspace_dir, target_root, _active_name, _has_working, _mode = _get_snapshot_context(
        project_id, snapshot=snapshot
    )

    rel_path, target_path = resolve_safe_child(target_root, raw_path)
    if not target_path.exists() or not target_path.is_file():
        raise HTTPException(status_code=404, detail="Requested file not found in project.")

    size_bytes = target_path.stat().st_size
    if size_bytes > DEFAULT_MAX_SINGLE_FILE_BYTES:
        raise HTTPException(
            status_code=400,
            detail="File is too large to preview directly.",
        )

    raw_bytes = target_path.read_bytes()
    rel_posix = rel_path.as_posix()

    if b"\x00" in raw_bytes[:8192]:
        return {
            "project_id": _validate_project_id(project_id),
            "path": rel_posix,
            "name": rel_path.name,
            "language": "plaintext",
            "size_bytes": len(raw_bytes),
            "line_count": 0,
            "is_binary": True,
            "is_sensitive": is_sensitive_filename(rel_posix),
            "encoding": "binary",
            "content": "",
        }

    try:
        content = raw_bytes.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        # Check if non-UTF-8 text is mostly printable ASCII/Latin-1 vs binary blob
        sample = raw_bytes[:4096]
        control_bytes = sum(1 for byte in sample if byte < 32 and byte not in (9, 10, 13))
        if sample and (control_bytes / len(sample)) > 0.15:
            return {
                "project_id": _validate_project_id(project_id),
                "path": rel_posix,
                "name": rel_path.name,
                "language": "plaintext",
                "size_bytes": len(raw_bytes),
                "line_count": 0,
                "is_binary": True,
                "is_sensitive": is_sensitive_filename(rel_posix),
                "encoding": "binary",
                "content": "",
            }
        content = raw_bytes.decode("latin-1")
        encoding = "latin-1"

    line_count = len(content.splitlines()) if content else 0
    return {
        "project_id": _validate_project_id(project_id),
        "path": rel_posix,
        "name": rel_path.name,
        "language": detect_language(rel_posix),
        "size_bytes": len(raw_bytes),
        "line_count": line_count,
        "is_binary": False,
        "is_sensitive": is_sensitive_filename(rel_posix),
        "encoding": encoding,
        "content": content,
    }


def delete_workspace(
    project_id: str,
    user_id: str | None = None,
    *,
    is_guest: bool = False,
) -> dict:
    """Delete an existing workspace directory and any Supabase record/storage archives."""
    boundary_root = _get_guests_root() if is_guest else _get_workspaces_root()
    workspace_dir, _original_dir, _meta_file = _get_workspace_dirs(project_id, is_guest=is_guest)
    safe_id = _validate_project_id(project_id)
    if not workspace_dir.is_dir():
        if is_guest:
            raise HTTPException(status_code=404, detail="Guest workspace not found or expired.")
        from app.services.supabase_service import get_project_record

        db_record = get_project_record(safe_id)
        if db_record is None:
            raise HTTPException(status_code=404, detail="Project workspace not found.")

    if os.path.lexists(workspace_dir):
        try:
            safe_remove_tree(workspace_dir, allowed_root=boundary_root)
        except OSError as exc:
            logger.error("Failed to remove local workspace %s: %s", safe_id, exc)
            raise HTTPException(
                status_code=500,
                detail="Failed to delete local workspace files cleanly; remote project records were preserved.",
            ) from exc
    if user_id and not is_guest:
        from app.services.supabase_service import delete_project_record

        delete_project_record(safe_id, user_id, raise_on_error=True)
    logger.info("Deleted %sworkspace %s", "guest " if is_guest else "", safe_id)
    return {"status": "ok", "project_id": safe_id, "deleted": True}


def _build_workspace_metadata(
    project_id: str,
    user_id: str | None,
    name: str,
    source_type: str,
    created_at: str,
    snapshot_dir: Path,
    records: list[ExtractedFileRecord],
    skipped_noise_count: int = 0,
    *,
    is_guest: bool = False,
    expires_at: str | None = None,
) -> dict:
    lang_counter = Counter(detect_language(rec.rel_path) for rec in records)
    detected_languages = [
        {"language": lang, "file_count": count}
        for lang, count in lang_counter.most_common()
    ]
    detected_frameworks = _detect_frameworks(snapshot_dir, records)
    sensitive_warnings = [
        {
            "path": rec.rel_path,
            "reason": "Sensitive credential or environment file detected; treat contents carefully.",
        }
        for rec in sorted(records, key=lambda item: item.rel_path)
        if rec.is_sensitive
    ]
    return {
        "project_id": project_id,
        "user_id": user_id,
        "name": name,
        "source_type": source_type,
        "created_at": created_at,
        "is_guest": is_guest,
        "expires_at": expires_at,
        "summary": {
            "file_count": len(records),
            "total_bytes": sum(rec.size_bytes for rec in records),
            "skipped_noise_count": skipped_noise_count,
            "detected_languages": detected_languages,
            "detected_frameworks": detected_frameworks,
            "sensitive_warnings": sensitive_warnings,
        },
        "tree": _build_nested_tree(records),
    }


def build_snapshot_file_rows(
    snapshot_dir: Path,
    records: list[ExtractedFileRecord] | None = None,
) -> list[dict]:
    """Build database-ready file metadata dicts including SHA-256 content hashes."""
    active_records = records if records is not None else _scan_snapshot_records(snapshot_dir)
    rows: list[dict] = []
    for rec in active_records:
        disk_path = snapshot_dir / Path(*PurePosixPath(rec.rel_path).parts)
        content_hash = None
        if disk_path.is_file():
            try:
                content_hash = hashlib.sha256(disk_path.read_bytes()).hexdigest()
            except OSError:
                content_hash = None
        rows.append(
            {
                "path": rec.rel_path,
                "language": detect_language(rec.rel_path),
                "size_bytes": rec.size_bytes,
                "content_hash": content_hash,
                "is_sensitive": rec.is_sensitive,
            }
        )
    return rows


def package_snapshot_zip_bytes(
    snapshot_dir: Path,
    exclude_names: frozenset[str] = frozenset(),
) -> bytes:
    """Package regular files in snapshot_dir into an in-memory ZIP archive."""
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for disk_path in sorted(snapshot_dir.rglob("*")):
            if not disk_path.is_file() or disk_path.is_symlink():
                continue
            rel = PurePosixPath(*disk_path.relative_to(snapshot_dir).parts)
            rel_posix = rel.as_posix()
            if rel.name in exclude_names or rel_posix in exclude_names:
                continue
            zf.write(disk_path, arcname=rel_posix)
    return buf.getvalue()


def ensure_local_workspace(project_id: str, db_record: dict | None = None) -> bool:
    """Hydrate missing local tmp_workspaces/{project_id} from Supabase Storage if available."""
    workspace_dir, original_dir, meta_file = _get_workspace_dirs(project_id, is_guest=False)
    if workspace_dir.is_dir() and meta_file.is_file() and original_dir.is_dir():
        return True

    from app.services.supabase_service import download_stored_archive, get_project_record

    record = db_record or get_project_record(project_id)
    if not record or not record.get("original_storage_path"):
        return False

    orig_bytes = download_stored_archive(record["original_storage_path"], "repo-uploads")
    if not orig_bytes:
        return False

    settings = get_settings()
    try:
        original_dir.mkdir(parents=True, exist_ok=True)
        extraction = safe_extract_zip(
            zip_bytes=orig_bytes,
            dest_dir=original_dir,
            max_file_count=settings.MAX_FILE_COUNT,
        )
        meta = _build_workspace_metadata(
            project_id=project_id,
            user_id=record.get("user_id"),
            name=record.get("name") or "restored-project",
            source_type="zip",
            created_at=str(record.get("created_at") or datetime.now(timezone.utc).isoformat()),
            snapshot_dir=original_dir,
            records=extraction.kept_files,
            skipped_noise_count=extraction.skipped_noise_count,
        )
        meta_file.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        if record.get("working_storage_path"):
            work_bytes = download_stored_archive(record["working_storage_path"], "repo-exports")
            if work_bytes:
                working_dir = workspace_dir / "working"
                safe_extract_zip(
                    zip_bytes=work_bytes,
                    dest_dir=working_dir,
                    max_file_count=settings.MAX_FILE_COUNT,
                )
                from app.services.supabase_service import get_latest_applied_transform_plan

                latest_plan = get_latest_applied_transform_plan(project_id)
                if latest_plan:
                    plan_body = latest_plan.get("plan") or {}
                    state_data = plan_body.get("state")
                    if not isinstance(state_data, dict) or not state_data:
                        state_data = {
                            "mode": latest_plan.get("mode"),
                            "applied_at": latest_plan.get("created_at"),
                            "lineage": {},
                            "rewritten_imports": [],
                            "operations": plan_body.get("operations") or [],
                        }
                    (workspace_dir / "transform_state.json").write_text(
                        json.dumps(state_data, indent=2), encoding="utf-8"
                    )
        logger.info("Hydrated workspace %s from Supabase Storage", project_id)
        return True
    except Exception as exc:
        logger.warning("Failed to hydrate workspace %s from Storage: %s", project_id, type(exc).__name__)
        safe_remove_tree(workspace_dir, allowed_root=_get_workspaces_root(), ignore_errors=True)
        return False
