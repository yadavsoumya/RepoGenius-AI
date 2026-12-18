"""Clean repository ZIP export service excluding internal workspace metadata."""

from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import zipfile

from fastapi import HTTPException

from app.services.analysis_cache import get_cached_project_understanding
from app.services.dependency_service import get_project_dependencies
from app.services.supabase_service import upload_zip_to_storage
from app.services.transform_service import get_diff
from app.services.workspace_service import _get_snapshot_context, get_workspace_tree

INTERNAL_METADATA_FILES: frozenset[str] = frozenset(
    {
        "meta.json",
        "analysis_cache.json",
        "transform_state.json",
        "dependencies.json",
    }
)


def _safe_zip_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-.")
    return f"{cleaned or 'repogenius-project'}-export.zip"


def _render_report_markdown(project_id: str, meta: dict, active_snapshot: str) -> str:
    summary = meta.get("summary", {})
    languages = summary.get("detected_languages", [])
    frameworks = summary.get("detected_frameworks", [])
    warnings = summary.get("sensitive_warnings", [])

    deps = None
    try:
        deps = get_project_dependencies(project_id)
    except HTTPException:
        deps = None

    understanding_entry = get_cached_project_understanding(project_id)
    understanding = understanding_entry.get("data") if understanding_entry else None
    diff = get_diff(project_id)

    lines = [
        f"# RepoGenius AI Report — {meta.get('name', 'Project')}",
        "",
        f"- **Project ID**: `{project_id}`",
        f"- **Exported Snapshot**: `{active_snapshot}`",
        f"- **Generated At**: `{datetime.now(timezone.utc).isoformat()}`",
        f"- **Source Files**: {summary.get('file_count', 0)}",
        "",
        "## Detected Stack",
        "",
    ]

    if frameworks:
        lines.append(f"- **Frameworks / Tooling**: {', '.join(frameworks)}")
    if languages:
        lang_str = ", ".join(f"{item['language']} ({item['file_count']})" for item in languages)
        lines.append(f"- **Languages**: {lang_str}")
    if not frameworks and not languages:
        lines.append("- No language or framework manifests detected.")

    lines.extend(["", "## Sensitive File Notices", ""])
    if warnings:
        for warn in warnings:
            lines.append(f"- `{warn['path']}`: {warn['reason']}")
    else:
        lines.append("- No sensitive files flagged.")

    lines.extend(["", "## Dependency Analysis", ""])
    if deps:
        lines.extend(
            [
                f"- **AST Parsed Files**: {deps.get('parsed_file_count', 0)}",
                f"- **Internal Dependency Edges**: {len(deps.get('edges', []))}",
                f"- **Entry Points**: {', '.join(f'`{p}`' for p in deps.get('entry_points', [])) or 'None'}",
                f"- **Orphan Files**: {', '.join(f'`{p}`' for p in deps.get('orphan_files', [])) or 'None'}",
                f"- **Circular Dependencies**: {len(deps.get('circular_dependencies', []))}",
            ]
        )
        for cycle in deps.get("circular_dependencies", []):
            lines.append(f"  - Cycle: `{' -> '.join(cycle)}`")
    else:
        lines.append("- Dependency analysis has not been run yet.")

    lines.extend(["", "## AI Architecture Overview", ""])
    if understanding:
        lines.append(understanding.get("architecture_summary", ""))
        flows = understanding.get("key_flows", [])
        if flows:
            lines.extend(["", "### Key Flows", ""])
            for flow in flows:
                lines.append(f"- {flow}")
        spots = understanding.get("structural_weak_spots", [])
        if spots:
            lines.extend(["", "### Structural Weak Spots", ""])
            for spot in spots:
                lines.append(f"- {spot}")
    else:
        lines.append("- AI project understanding has not been generated for this workspace.")

    lines.extend(["", "## Organize / Reconstruct Changes", ""])
    if diff.get("has_working_snapshot"):
        lines.extend(
            [
                f"- **Mode**: `{diff.get('mode')}`",
                f"- **Moved Files**: {diff.get('moved_count', 0)}",
                f"- **Modified Files**: {diff.get('modified_count', 0)}",
                f"- **Rewritten Imports**: {diff.get('import_rewrites_count', 0)}",
                "",
            ]
        )
        for entry in diff.get("files", []):
            lines.append(f"- `{entry['old_path']}` -> `{entry['new_path']}` ({entry['change_type']})")
    else:
        lines.append("- No Organize or Reconstruct changes applied (`original/` exported unchanged).")

    lines.append("")
    return "\n".join(lines)


def build_export_zip(
    project_id: str,
    include_report: bool = True,
    user_id: str | None = None,
) -> tuple[bytes, str]:
    """Package active snapshot (working/ if present else original/) into a clean ZIP."""
    _workspace_dir, target_dir, active_snapshot, _has_working, _mode = _get_snapshot_context(
        project_id, snapshot="auto"
    )
    meta = get_workspace_tree(project_id, snapshot=active_snapshot)

    excluded = set(INTERNAL_METADATA_FILES)
    if include_report:
        excluded.add("REPOGENIUS_REPORT.md")

    from app.services.workspace_service import package_snapshot_zip_bytes

    base_zip_bytes = package_snapshot_zip_bytes(target_dir, exclude_names=frozenset(excluded))
    buf = BytesIO(base_zip_bytes)
    if include_report:
        with zipfile.ZipFile(buf, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            report_md = _render_report_markdown(project_id, meta, active_snapshot)
            zf.writestr("REPOGENIUS_REPORT.md", report_md.encode("utf-8"))

    zip_bytes = buf.getvalue()
    filename = _safe_zip_filename(meta.get("name", "project"))

    if user_id:
        upload_zip_to_storage("repo-exports", f"{user_id}/{project_id}/{filename}", zip_bytes)

    return zip_bytes, filename
