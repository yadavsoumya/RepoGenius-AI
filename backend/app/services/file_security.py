"""Security validators and safe archive extraction for untrusted uploaded code."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

from fastapi import HTTPException

from app.core.constants import (
    BINARY_EXTENSIONS,
    DEFAULT_MAX_COMPRESSION_RATIO,
    DEFAULT_MAX_SINGLE_FILE_BYTES,
    DEFAULT_MAX_UNCOMPRESSED_BYTES,
    DEFAULT_MAX_ZIP_ENTRIES,
    IGNORED_DIRS,
    is_sensitive_filename,
)

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_READ_CHUNK_SIZE = 64 * 1024


@dataclass(frozen=True)
class ExtractedFileRecord:
    """Metadata for a single safely persisted source file."""

    rel_path: str
    size_bytes: int
    is_sensitive: bool


@dataclass(frozen=True)
class ZipExtractionResult:
    """Outcome summary returned after safely extracting a ZIP archive."""

    kept_files: list[ExtractedFileRecord]
    skipped_noise_count: int


def validate_relative_path(raw_path: str) -> PurePosixPath:
    """Validate and normalize a relative file path, rejecting any traversal or absolute forms."""
    if not raw_path or "\x00" in raw_path:
        raise HTTPException(status_code=400, detail="Invalid file path.")

    normalized = raw_path.replace("\\", "/").strip()
    if not normalized:
        raise HTTPException(status_code=400, detail="Invalid file path.")

    if normalized.startswith("/") or _WINDOWS_DRIVE_RE.match(normalized):
        raise HTTPException(
            status_code=400,
            detail="Invalid path: absolute paths are not allowed.",
        )

    parts = [part for part in normalized.split("/") if part != ""]
    if not parts:
        raise HTTPException(status_code=400, detail="Invalid file path.")

    for part in parts:
        if part in (".", "..") or ":" in part:
            raise HTTPException(
                status_code=400,
                detail="Invalid path: path traversal is not allowed.",
            )

    return PurePosixPath(*parts)


def is_ignored_or_binary_path(rel_path: PurePosixPath) -> bool:
    """Return True if any directory segment is ignored or the extension is binary."""
    if any(part in IGNORED_DIRS for part in rel_path.parts[:-1]):
        return True
    return rel_path.suffix.lower() in BINARY_EXTENSIONS


def resolve_safe_child(base_dir: Path, raw_rel_path: str) -> tuple[PurePosixPath, Path]:
    """Resolve a user-supplied relative path safely inside base_dir."""
    rel_path = validate_relative_path(raw_rel_path)
    resolved_base = base_dir.resolve()
    target = (resolved_base / Path(*rel_path.parts)).resolve(strict=False)

    if not target.is_relative_to(resolved_base) or target == resolved_base:
        raise HTTPException(status_code=400, detail="Invalid path: escapes workspace root.")

    # Reject symlinks anywhere along the existing subpath
    probe = resolved_base
    for segment in rel_path.parts:
        probe = probe / segment
        if probe.exists() and probe.is_symlink():
            raise HTTPException(status_code=400, detail="Invalid path: symlinks are not allowed.")

    return rel_path, target


def _check_zip_member_security(
    info: zipfile.ZipInfo,
    max_single_file_bytes: int,
    max_compression_ratio: float,
) -> None:
    """Validate ZIP member attributes against symlinks, special files, and zip bombs."""
    unix_mode = (info.external_attr >> 16) & 0o170000
    if unix_mode != 0:
        if stat.S_ISLNK(unix_mode):
            raise HTTPException(
                status_code=400,
                detail=f"Rejected archive: symbolic link '{info.filename}' is not allowed.",
            )
        if not info.is_dir() and not stat.S_ISREG(unix_mode):
            raise HTTPException(
                status_code=400,
                detail=f"Rejected archive: non-regular file '{info.filename}' is not allowed.",
            )

    if info.file_size > max_single_file_bytes:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Rejected archive: file '{info.filename}' exceeds single-file size limit "
                f"({max_single_file_bytes // (1024 * 1024)} MB)."
            ),
        )

    if info.compress_size == 0 and info.file_size > 64 * 1024:
        raise HTTPException(
            status_code=400,
            detail="Rejected archive: suspicious compression ratio detected.",
        )

    if info.compress_size > 0 and info.file_size > 64 * 1024:
        ratio = info.file_size / info.compress_size
        if ratio > max_compression_ratio:
            raise HTTPException(
                status_code=400,
                detail="Rejected archive: excessive compression ratio (potential zip bomb).",
            )


def safe_extract_zip(
    zip_bytes: bytes,
    dest_dir: Path,
    max_file_count: int,
    max_single_file_bytes: int = DEFAULT_MAX_SINGLE_FILE_BYTES,
    max_uncompressed_bytes: int = DEFAULT_MAX_UNCOMPRESSED_BYTES,
    max_compression_ratio: float = DEFAULT_MAX_COMPRESSION_RATIO,
) -> ZipExtractionResult:
    """Safely extract regular source files from an untrusted ZIP archive into dest_dir."""
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)

    try:
        zf = zipfile.ZipFile(BytesIO(zip_bytes), "r")
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid ZIP archive.") from exc

    kept_files: list[ExtractedFileRecord] = []
    skipped_noise_count = 0
    total_uncompressed_bytes = 0
    seen_paths: set[str] = set()

    with zf:
        infos = zf.infolist()
        if len(infos) > max(DEFAULT_MAX_ZIP_ENTRIES, max_file_count * 4):
            raise HTTPException(
                status_code=400,
                detail="Rejected archive: archive contains too many entries.",
            )

        for info in infos:
            raw_name = info.filename
            if info.is_dir():
                # Still validate directory names for traversal/symlinks
                _check_zip_member_security(info, max_single_file_bytes, max_compression_ratio)
                cleaned_dir = raw_name.rstrip("/\\")
                if cleaned_dir:
                    validate_relative_path(cleaned_dir)
                continue

            _check_zip_member_security(info, max_single_file_bytes, max_compression_ratio)
            rel_path, target_path = resolve_safe_child(dest_resolved, raw_name)
            rel_posix = rel_path.as_posix()

            if rel_posix in seen_paths:
                raise HTTPException(
                    status_code=400,
                    detail=f"Rejected archive: duplicate entry '{rel_posix}'.",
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

            # Final containment check right before disk write
            resolved_target = target_path.resolve(strict=False)
            if not resolved_target.is_relative_to(dest_resolved):
                raise HTTPException(status_code=400, detail="Invalid archive target path.")

            resolved_target.parent.mkdir(parents=True, exist_ok=True)
            written_bytes = 0
            try:
                with zf.open(info, "r") as src_stream, resolved_target.open("wb") as out_stream:
                    while True:
                        chunk = src_stream.read(_READ_CHUNK_SIZE)
                        if not chunk:
                            break
                        written_bytes += len(chunk)
                        total_uncompressed_bytes += len(chunk)

                        if written_bytes > max_single_file_bytes:
                            raise HTTPException(
                                status_code=400,
                                detail=(
                                    f"Rejected archive: '{rel_posix}' exceeds actual "
                                    f"uncompressed file size limit."
                                ),
                            )
                        if total_uncompressed_bytes > max_uncompressed_bytes:
                            raise HTTPException(
                                status_code=400,
                                detail="Rejected archive: total uncompressed size limit exceeded.",
                            )
                        if (
                            info.compress_size > 0
                            and written_bytes > 64 * 1024
                            and (written_bytes / info.compress_size) > max_compression_ratio
                        ):
                            raise HTTPException(
                                status_code=400,
                                detail="Rejected archive: runtime zip bomb ratio exceeded.",
                            )
                        out_stream.write(chunk)
            except zipfile.BadZipFile as exc:
                raise HTTPException(
                    status_code=400, detail="Corrupted entry encountered inside ZIP archive."
                ) from exc

            kept_files.append(
                ExtractedFileRecord(
                    rel_path=rel_posix,
                    size_bytes=written_bytes,
                    is_sensitive=is_sensitive_filename(rel_posix),
                )
            )

    return ZipExtractionResult(kept_files=kept_files, skipped_noise_count=skipped_noise_count)
