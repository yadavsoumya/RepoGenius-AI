"""Safe workspace transformation, AST import path rewriting, diffing, and snapshot reset."""

from datetime import datetime, timezone
import difflib
import json
import logging
from pathlib import Path, PurePosixPath
import posixpath
import shutil

from fastapi import HTTPException

from app.core.config import get_settings
from app.core.constants import detect_language, is_sensitive_filename
from app.services.code_parser import _EXT_TO_TS_LANG, _get_parser, _node_text, parse_source_file
from app.services.dependency_service import _resolve_import_target
from app.services.file_security import (
    is_ignored_or_binary_path,
    resolve_safe_child,
    validate_relative_path,
)
from app.services.gemini_service import (
    get_or_generate_project_understanding,
    propose_organization,
    propose_reconstruction,
)
from app.services.workspace_service import _get_workspace_dirs, get_workspace_tree, safe_remove_tree

logger = logging.getLogger("repogenius.transform")


def _snapshot_files(snapshot_dir: Path) -> list[str]:
    if not snapshot_dir.is_dir():
        return []
    files: list[str] = []
    for path in snapshot_dir.rglob("*"):
        if path.is_file() and not path.is_symlink():
            rel = PurePosixPath(*path.relative_to(snapshot_dir).parts)
            if not is_ignored_or_binary_path(rel):
                files.append(rel.as_posix())
    return sorted(files)


def _active_snapshot_dir(project_id: str) -> tuple[Path, Path, Path, Path]:
    workspace_dir, original_dir, meta_file = _get_workspace_dirs(project_id)
    if not workspace_dir.is_dir() or not meta_file.is_file():
        raise HTTPException(status_code=404, detail="Project workspace not found.")
    working_dir = workspace_dir / "working"
    active_dir = working_dir if working_dir.is_dir() else original_dir
    return workspace_dir, original_dir, working_dir, active_dir


def _state_path(workspace_dir: Path) -> Path:
    return workspace_dir / "transform_state.json"


def _load_transform_state(workspace_dir: Path, original_files: list[str]) -> dict:
    path = _state_path(workspace_dir)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("lineage"), dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "mode": None,
        "applied_at": None,
        "lineage": {rel: rel for rel in original_files},
        "rewritten_imports": [],
        "operations": [],
    }


def _collect_project_roots(all_files: list[str]) -> list[str]:
    top_dirs = sorted({PurePosixPath(p).parts[0] for p in all_files if "/" in p})
    roots = [""] + [d for d in top_dirs if d]
    second_dirs = sorted(
        {
            f"{PurePosixPath(p).parts[0]}/{PurePosixPath(p).parts[1]}"
            for p in all_files
            if len(PurePosixPath(p).parts) >= 3
        }
    )
    roots.extend(second_dirs)
    return roots


def _validate_single_operation(
    active_dir: Path,
    existing_set: set[str],
    old_raw: str,
    new_raw: str,
) -> tuple[str, str]:
    old_rel = validate_relative_path(old_raw).as_posix()
    new_rel = validate_relative_path(new_raw).as_posix()

    if is_sensitive_filename(old_rel) or is_sensitive_filename(new_rel):
        raise HTTPException(
            status_code=400,
            detail=f"Sensitive files cannot be moved or modified ('{old_rel}').",
        )

    if old_rel not in existing_set:
        raise HTTPException(
            status_code=400,
            detail=f"Source file does not exist in workspace: '{old_rel}'.",
        )

    resolve_safe_child(active_dir, old_rel)
    resolve_safe_child(active_dir, new_rel)
    return old_rel, new_rel


def validate_operations(
    active_dir: Path,
    existing_files: list[str],
    raw_operations: list[dict],
    strict: bool = True,
) -> tuple[list[dict], list[str]]:
    """Validate move operations against traversal, missing sources, sensitive files, and collisions."""
    existing_set = set(existing_files)
    validated: list[dict] = []
    rejected: list[str] = []
    seen_sources: set[str] = set()
    seen_targets: set[str] = set()

    for idx, op in enumerate(raw_operations, start=1):
        old_raw = str(op.get("old_path", ""))
        new_raw = str(op.get("new_path", ""))
        try:
            old_rel, new_rel = _validate_single_operation(active_dir, existing_set, old_raw, new_raw)
            if old_rel == new_rel:
                if strict:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Operation for '{old_rel}' has identical source and destination paths.",
                    )
                continue
            if old_rel in seen_sources:
                raise HTTPException(
                    status_code=400,
                    detail=f"Duplicate source file in plan: '{old_rel}'.",
                )
            if new_rel in seen_targets:
                raise HTTPException(
                    status_code=400,
                    detail=f"Destination collision: multiple files target '{new_rel}'.",
                )
            seen_sources.add(old_rel)
            seen_targets.add(new_rel)
            validated.append(
                {
                    "id": op.get("id") or f"op-{idx}",
                    "old_path": old_rel,
                    "new_path": new_rel,
                    "reason": str(op.get("reason") or ""),
                    "risk_level": op.get("risk_level") or "low",
                }
            )
        except HTTPException as exc:
            if strict:
                raise
            rejected.append(f"Skipped '{old_raw}' -> '{new_raw}': {exc.detail}")

    unmoved_files = existing_set - seen_sources
    final_valid: list[dict] = []
    for op in validated:
        if op["new_path"] in unmoved_files:
            msg = f"Destination '{op['new_path']}' collides with an existing unmoved file."
            if strict:
                raise HTTPException(status_code=400, detail=msg)
            rejected.append(f"Skipped '{op['old_path']}' -> '{op['new_path']}': {msg}")
            continue
        final_valid.append(op)

    return final_valid, rejected


def _compute_js_ts_import_spec(
    raw_spec: str,
    importer_new: str,
    target_old: str,
    target_new: str,
) -> str:
    """Compute the updated JS/JSX/TS/TSX import specifier after file moves."""
    importer_dir = PurePosixPath(importer_new).parent.as_posix()
    start_dir = "." if importer_dir in ("", ".") else importer_dir

    old_suffix = PurePosixPath(target_old).suffix
    new_suffix = PurePosixPath(target_new).suffix
    spec_suffix = PurePosixPath(raw_spec).suffix
    had_explicit_ext = bool(spec_suffix and spec_suffix.lower() in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".json"))

    def format_target_stem(path_str: str) -> str:
        p = PurePosixPath(path_str)
        if had_explicit_ext:
            # Preserve .js extension style in TS ESM imports if original used .js for a .ts target
            if spec_suffix == ".js" and old_suffix in (".ts", ".tsx") and new_suffix in (".ts", ".tsx"):
                return p.with_suffix(".js").as_posix()
            return p.as_posix()
        if p.stem == "index" and not raw_spec.rstrip("/").endswith("/index"):
            parent = p.parent.as_posix()
            return parent if parent not in ("", ".") else "index"
        return p.with_suffix("").as_posix()

    if raw_spec.startswith("@/") or raw_spec.startswith("~/"):
        prefix = raw_spec[:2]
        if target_new.startswith("src/"):
            formatted = format_target_stem(target_new[4:])
            return f"{prefix}{formatted}"

    if raw_spec.startswith("src/") and target_new.startswith("src/"):
        return format_target_stem(target_new)

    formatted_target = format_target_stem(target_new)
    rel = posixpath.relpath(formatted_target, start=start_dir)
    if not rel.startswith("."):
        rel = f"./{rel}"
    return rel


def _python_module_parts(rel_path: str) -> list[str]:
    p = PurePosixPath(rel_path)
    if p.name == "__init__.py":
        return list(p.parent.parts)
    return list(p.with_suffix("").parts)


def _compute_python_relative_module(
    importer_new: str,
    target_new: str,
    is_bare_dot_form: bool = False,
) -> str:
    """Compute exact Python relative import module (`from .pkg import sym`) between two new paths."""
    src_dir = PurePosixPath(importer_new).parent.as_posix()
    src_parts = [] if src_dir in ("", ".") else list(PurePosixPath(src_dir).parts)
    tgt_parts = _python_module_parts(target_new)

    common = 0
    for a, b in zip(src_parts, tgt_parts):
        if a == b:
            common += 1
        else:
            break

    up_levels = len(src_parts) - common
    dots = "." * (up_levels + 1)
    if is_bare_dot_form:
        # `from . import foo` -> prefix is parent package of `foo`
        pkg_parts = tgt_parts[common:-1]
        return f"{dots}{'.'.join(pkg_parts)}"
    return f"{dots}{'.'.join(tgt_parts[common:])}"


def _compute_python_absolute_module(
    raw_mod: str,
    target_old: str,
    target_new: str,
) -> str:
    """Compute updated non-relative Python module path preserving detected root style."""
    old_parts = _python_module_parts(target_old)
    new_parts = _python_module_parts(target_new)
    raw_parts = raw_mod.split(".")

    # If the original import dropped a leading root folder (e.g. `src` or `backend`)
    if len(old_parts) > len(raw_parts) and old_parts[-len(raw_parts) :] == raw_parts:
        prefix = old_parts[: len(old_parts) - len(raw_parts)]
        if new_parts[: len(prefix)] == prefix:
            return ".".join(new_parts[len(prefix) :])

    return ".".join(new_parts)


def _rewrite_js_ts_bytes(
    importer_old: str,
    importer_new: str,
    source_bytes: bytes,
    ts_lang_name: str,
    language: str,
    all_files: list[str],
    all_files_set: set[str],
    project_roots: list[str],
    move_map: dict[str, str],
) -> tuple[bytes, list[dict]]:
    parser = _get_parser(ts_lang_name)
    tree = parser.parse(source_bytes)
    edits: list[tuple[int, int, bytes]] = []
    rewrites: list[dict] = []

    stack = [tree.root_node]
    string_nodes = []
    while stack:
        node = stack.pop()
        if node.type in ("import_statement", "export_statement"):
            src = node.child_by_field_name("source")
            if src is not None and src.type == "string":
                string_nodes.append(src)
        elif node.type == "call_expression":
            fn_node = node.child_by_field_name("function")
            if _node_text(fn_node, source_bytes).strip() in ("require", "import"):
                args = node.child_by_field_name("arguments")
                if args is not None:
                    first_str = next((c for c in args.children if c.type == "string"), None)
                    if first_str is not None:
                        string_nodes.append(first_str)
        for child in reversed(node.children):
            stack.append(child)

    seen_ranges: set[tuple[int, int]] = set()
    for str_node in string_nodes:
        span = (str_node.start_byte, str_node.end_byte)
        if span in seen_ranges:
            continue
        seen_ranges.add(span)

        raw_literal = _node_text(str_node, source_bytes)
        if len(raw_literal) < 2 or raw_literal[0] not in ("'", '"'):
            continue
        quote = raw_literal[0]
        raw_spec = raw_literal[1:-1]

        target_old = _resolve_import_target(
            source_path=importer_old,
            raw_import=raw_spec,
            language=language,
            all_files=all_files,
            all_files_set=all_files_set,
            project_roots=project_roots,
        )
        if not target_old:
            continue
        target_new = move_map.get(target_old, target_old)
        if importer_new == importer_old and target_new == target_old:
            continue

        new_spec = _compute_js_ts_import_spec(raw_spec, importer_new, target_old, target_new)
        if new_spec != raw_spec:
            edits.append((str_node.start_byte, str_node.end_byte, f"{quote}{new_spec}{quote}".encode("utf-8")))
            rewrites.append(
                {
                    "file_path": importer_new,
                    "old_import": raw_spec,
                    "new_import": new_spec,
                    "target_old_path": target_old,
                    "target_new_path": target_new,
                }
            )

    if not edits:
        return source_bytes, []

    out = bytearray(source_bytes)
    for start_b, end_b, repl in sorted(edits, key=lambda item: item[0], reverse=True):
        out[start_b:end_b] = repl
    return bytes(out), rewrites


def _extract_python_from_sym_specs(node, source_bytes: bytes) -> list[tuple[str, str]]:
    sym_specs: list[tuple[str, str]] = []
    seen_kw = False
    for child in node.children:
        if child.type == "import":
            seen_kw = True
            continue
        if not seen_kw:
            continue
        if child.type == "dotted_name":
            sym_name = _node_text(child, source_bytes)
            if sym_name:
                sym_specs.append((sym_name, sym_name))
        elif child.type == "aliased_import":
            orig = child.child_by_field_name("name") or next(
                (c for c in child.children if c.type == "dotted_name"), None
            )
            sym_name = _node_text(orig, source_bytes)
            full_clause = _node_text(child, source_bytes)
            if sym_name:
                sym_specs.append((sym_name, full_clause))
    return sym_specs


def _rewrite_python_bytes(
    importer_old: str,
    importer_new: str,
    source_bytes: bytes,
    all_files: list[str],
    all_files_set: set[str],
    project_roots: list[str],
    move_map: dict[str, str],
) -> tuple[bytes, list[dict]]:
    parser = _get_parser("python")
    tree = parser.parse(source_bytes)
    edits: list[tuple[int, int, bytes]] = []
    rewrites: list[dict] = []

    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "import_from_statement":
            module_node = node.child_by_field_name("module_name")
            mod_text = _node_text(module_node, source_bytes).strip() if module_node else ""
            if module_node is not None and mod_text:
                direct_target = (
                    None
                    if mod_text.endswith(".")
                    else _resolve_import_target(
                        importer_old, mod_text, "python", all_files, all_files_set, project_roots
                    )
                )
                if direct_target:
                    target_new = move_map.get(direct_target, direct_target)
                    if importer_new != importer_old or target_new != direct_target:
                        if mod_text.startswith("."):
                            new_mod = _compute_python_relative_module(
                                importer_new, target_new, is_bare_dot_form=False
                            )
                        else:
                            new_mod = _compute_python_absolute_module(
                                mod_text, direct_target, target_new
                            )
                        if new_mod != mod_text:
                            edits.append((module_node.start_byte, module_node.end_byte, new_mod.encode("utf-8")))
                            rewrites.append(
                                {
                                    "file_path": importer_new,
                                    "old_import": mod_text,
                                    "new_import": new_mod,
                                    "target_old_path": direct_target,
                                    "target_new_path": target_new,
                                }
                            )
                else:
                    # `from . import a` or namespace-package submodule import `from .core import a`
                    sym_specs = _extract_python_from_sym_specs(node, source_bytes)
                    resolved_lines: list[str] = []
                    any_changed = False
                    sep = "" if mod_text.endswith(".") else "."
                    for sym_name, full_clause in sym_specs:
                        raw_lookup = f"{mod_text}{sep}{sym_name}"
                        target_old = _resolve_import_target(
                            importer_old, raw_lookup, "python", all_files, all_files_set, project_roots
                        )
                        if target_old:
                            target_new = move_map.get(target_old, target_old)
                            if importer_new != importer_old or target_new != target_old:
                                if mod_text.startswith("."):
                                    new_mod = _compute_python_relative_module(
                                        importer_new, target_new, is_bare_dot_form=True
                                    )
                                else:
                                    abs_mod = _compute_python_absolute_module(
                                        raw_lookup, target_old, target_new
                                    )
                                    new_mod = (
                                        abs_mod.rsplit(".", 1)[0]
                                        if "." in abs_mod and abs_mod.rsplit(".", 1)[1] == sym_name
                                        else mod_text
                                    )
                                if new_mod != mod_text:
                                    any_changed = True
                                    rewrites.append(
                                        {
                                            "file_path": importer_new,
                                            "old_import": raw_lookup,
                                            "new_import": f"{new_mod}.{sym_name}" if not new_mod.endswith(".") else f"{new_mod}{sym_name}",
                                            "target_old_path": target_old,
                                            "target_new_path": target_new,
                                        }
                                    )
                                    resolved_lines.append(f"from {new_mod} import {full_clause}")
                                    continue
                        resolved_lines.append(f"from {mod_text} import {full_clause}")

                    if any_changed:
                        indent = " " * node.start_point[1]
                        replacement = f"\n{indent}".join(resolved_lines)
                        edits.append((node.start_byte, node.end_byte, replacement.encode("utf-8")))

        elif node.type == "import_statement":
            # Handle `import mod` or `import mod as alias` for single-item internal moves
            items = [c for c in node.children if c.type in ("dotted_name", "aliased_import")]
            if len(items) == 1:
                item = items[0]
                if item.type == "dotted_name":
                    mod_text = _node_text(item, source_bytes)
                    alias_text = None
                else:
                    orig = item.child_by_field_name("name") or next(
                        (c for c in item.children if c.type == "dotted_name"), None
                    )
                    mod_text = _node_text(orig, source_bytes)
                    alias_node = item.child_by_field_name("alias")
                    alias_text = _node_text(alias_node, source_bytes) if alias_node else None

                target_old = _resolve_import_target(
                    importer_old, mod_text, "python", all_files, all_files_set, project_roots
                )
                if target_old:
                    target_new = move_map.get(target_old, target_old)
                    if target_new != target_old:
                        new_mod = _compute_python_absolute_module(mod_text, target_old, target_new)
                        if new_mod != mod_text:
                            parts = new_mod.split(".")
                            if len(parts) > 1:
                                parent_pkg = ".".join(parts[:-1])
                                leaf_mod = parts[-1]
                                stmt = (
                                    f"from {parent_pkg} import {leaf_mod} as {alias_text}"
                                    if alias_text
                                    else f"from {parent_pkg} import {leaf_mod}"
                                )
                            else:
                                stmt = f"import {new_mod} as {alias_text}" if alias_text else f"import {new_mod}"
                            edits.append((node.start_byte, node.end_byte, stmt.encode("utf-8")))
                            rewrites.append(
                                {
                                    "file_path": importer_new,
                                    "old_import": mod_text,
                                    "new_import": new_mod,
                                    "target_old_path": target_old,
                                    "target_new_path": target_new,
                                }
                            )

        for child in reversed(node.children):
            stack.append(child)

    if not edits:
        return source_bytes, []

    out = bytearray(source_bytes)
    for start_b, end_b, repl in sorted(edits, key=lambda item: item[0], reverse=True):
        out[start_b:end_b] = repl
    return bytes(out), rewrites


def compute_import_rewrites_for_moves(
    source_dir: Path,
    existing_files: list[str],
    approved_operations: list[dict],
) -> tuple[dict[str, bytes], list[dict]]:
    """Compute rewritten source file contents and rewrite records across all repo files."""
    existing_set = set(existing_files)
    project_roots = _collect_project_roots(existing_files)
    move_map = {path: path for path in existing_files}
    for op in approved_operations:
        move_map[op["old_path"]] = op["new_path"]

    rewritten_bytes_by_old_path: dict[str, bytes] = {}
    all_rewrites: list[dict] = []

    for old_rel in existing_files:
        if is_sensitive_filename(old_rel):
            continue
        suffix = PurePosixPath(old_rel).suffix.lower()
        ts_lang = _EXT_TO_TS_LANG.get(suffix)
        if ts_lang not in ("python", "javascript", "typescript", "tsx"):
            continue

        disk_path = source_dir / Path(*PurePosixPath(old_rel).parts)
        if not disk_path.is_file():
            continue
        parsed_meta = parse_source_file(old_rel, disk_path)
        if not parsed_meta.get("parsed"):
            continue

        raw_bytes = disk_path.read_bytes()
        new_rel = move_map.get(old_rel, old_rel)

        if ts_lang == "python":
            updated_bytes, file_rewrites = _rewrite_python_bytes(
                importer_old=old_rel,
                importer_new=new_rel,
                source_bytes=raw_bytes,
                all_files=existing_files,
                all_files_set=existing_set,
                project_roots=project_roots,
                move_map=move_map,
            )
        else:
            updated_bytes, file_rewrites = _rewrite_js_ts_bytes(
                importer_old=old_rel,
                importer_new=new_rel,
                source_bytes=raw_bytes,
                ts_lang_name=ts_lang,
                language=detect_language(old_rel),
                all_files=existing_files,
                all_files_set=existing_set,
                project_roots=project_roots,
                move_map=move_map,
            )

        if file_rewrites:
            rewritten_bytes_by_old_path[old_rel] = updated_bytes
            all_rewrites.extend(file_rewrites)

    return rewritten_bytes_by_old_path, all_rewrites


def _enrich_plan_operations(
    active_dir: Path,
    existing_files: list[str],
    validated_ops: list[dict],
    deps: dict | None = None,
) -> tuple[list[dict], list[dict]]:
    if not validated_ops:
        return [], []

    _, rewrites = compute_import_rewrites_for_moves(active_dir, existing_files, validated_ops)
    importers_by_target: dict[str, list[str]] = {}
    for rw in rewrites:
        tgt = rw["target_old_path"]
        importers_by_target.setdefault(tgt, [])
        if rw["file_path"] not in importers_by_target[tgt]:
            importers_by_target[tgt].append(rw["file_path"])

    entry_set = set((deps or {}).get("entry_points") or [])
    cycle_nodes = {
        node
        for cycle in ((deps or {}).get("circular_dependencies") or [])
        for node in cycle
    }

    enriched: list[dict] = []
    for op in validated_ops:
        old_path = op["old_path"]
        warnings: list[str] = []
        if old_path in entry_set:
            warnings.append(
                "Entry point file: verify external scripts, package manifests, or launch commands."
            )
        if old_path in cycle_nodes:
            warnings.append(
                "Participates in a circular dependency cycle; verify relative imports after moving."
            )
        if op.get("risk_level") == "high" and not warnings:
            warnings.append("High-impact move flagged for careful review before applying.")

        enriched.append(
            {
                **op,
                "affected_importers": sorted(importers_by_target.get(old_path, [])),
                "conflict_warning": " | ".join(warnings) if warnings else None,
            }
        )
    return enriched, rewrites


def generate_organize_plan(project_id: str) -> dict:
    """Call Gemini to propose an Organize Mode structure plan and enrich with rewrite previews."""
    workspace_dir, _orig, _working, active_dir = _active_snapshot_dir(project_id)
    meta = get_workspace_tree(project_id, snapshot="auto")
    existing_files = _snapshot_files(active_dir)

    from app.services.dependency_service import analyze_project_dependencies

    deps = analyze_project_dependencies(project_id)
    understanding = None
    try:
        understanding_res = get_or_generate_project_understanding(project_id)
        understanding = understanding_res.get("understanding")
    except HTTPException as exc:
        if exc.status_code == 503:
            raise
        # Continue planning even if optional understanding cache wasn't generated separately
        understanding = None

    summary = meta.get("summary", {})
    detected_stack = {
        "languages": summary.get("detected_languages", []),
        "frameworks": summary.get("detected_frameworks", []),
    }
    dep_summary = {
        "entry_points": deps.get("entry_points", []),
        "hub_files": deps.get("hub_files", []),
        "orphan_files": deps.get("orphan_files", [])[:20],
        "circular_dependencies": deps.get("circular_dependencies", []),
    }

    settings = get_settings()
    plan = propose_organization(
        project_name=meta["name"],
        detected_stack=detected_stack,
        folder_tree=meta.get("tree", []),
        dependency_summary=dep_summary,
        project_understanding=understanding,
    )
    raw_ops = [op.model_dump() for op in plan.operations]
    validated, rejected = validate_operations(active_dir, existing_files, raw_ops, strict=False)
    enriched, rewrites = _enrich_plan_operations(active_dir, existing_files, validated, deps=deps)

    return {
        "project_id": meta["project_id"],
        "model": settings.GEMINI_MODEL,
        "summary": plan.summary,
        "operations": enriched,
        "import_rewrites_preview": rewrites,
        "rejected_suggestions": rejected,
    }


def generate_reconstruct_plan(project_id: str) -> dict:
    """Call Gemini to propose a Reconstruct Mode structural reorganization plan."""
    _workspace_dir, _orig, _working, active_dir = _active_snapshot_dir(project_id)
    meta = get_workspace_tree(project_id, snapshot="auto")
    existing_files = _snapshot_files(active_dir)

    from app.services.dependency_service import analyze_project_dependencies

    deps = analyze_project_dependencies(project_id)
    summary = meta.get("summary", {})
    detected_stack = {
        "languages": summary.get("detected_languages", []),
        "frameworks": summary.get("detected_frameworks", []),
    }
    dep_summary = {
        "parsed_file_count": deps.get("parsed_file_count", 0),
        "edge_count": len(deps.get("edges", [])),
        "entry_points": deps.get("entry_points", []),
        "hub_files": deps.get("hub_files", []),
    }

    settings = get_settings()
    plan = propose_reconstruction(
        project_name=meta["name"],
        detected_stack=detected_stack,
        folder_tree=meta.get("tree", []),
        dependency_summary=dep_summary,
        circular_deps=deps.get("circular_dependencies", []),
        orphan_files=deps.get("orphan_files", []),
    )
    raw_ops = [op.model_dump() for op in plan.operations]
    validated, rejected = validate_operations(active_dir, existing_files, raw_ops, strict=False)
    enriched, rewrites = _enrich_plan_operations(active_dir, existing_files, validated, deps=deps)

    return {
        "project_id": meta["project_id"],
        "model": settings.GEMINI_MODEL,
        "rationale": plan.rationale,
        "operations": enriched,
        "recommendations": [rec.model_dump() for rec in plan.recommendations],
        "import_rewrites_preview": rewrites,
        "rejected_suggestions": rejected,
    }


def apply_plan(project_id: str, approved_operations: list[dict], mode: str) -> dict:
    """Copy original/ -> working/ (if absent), execute approved moves & import rewrites."""
    if mode not in ("organize", "reconstruct"):
        raise HTTPException(status_code=400, detail="Mode must be 'organize' or 'reconstruct'.")

    workspace_dir, original_dir, working_dir, active_dir = _active_snapshot_dir(project_id)
    existing_files = _snapshot_files(active_dir)
    validated_ops, _ = validate_operations(active_dir, existing_files, approved_operations, strict=True)

    original_files = _snapshot_files(original_dir)
    state = _load_transform_state(workspace_dir, original_files)

    # Compute AST import rewrites BEFORE moving files so paths match `active_dir`
    rewritten_bytes_map, new_rewrites = compute_import_rewrites_for_moves(
        active_dir, existing_files, validated_ops
    )

    # Create working/ snapshot cleanly from original/ if not yet present
    if not working_dir.is_dir():
        shutil.copytree(original_dir, working_dir)

    # Read moved file payloads into memory first so swaps / chain moves never clobber data
    staged_payloads: dict[str, bytes] = {}
    for op in validated_ops:
        old_rel = op["old_path"]
        _, old_disk = resolve_safe_child(working_dir, old_rel)
        staged_payloads[old_rel] = rewritten_bytes_map.get(old_rel, old_disk.read_bytes())

    # Apply updated imports to unmoved files inside working/
    moved_sources = {op["old_path"] for op in validated_ops}
    rewritten_unmoved_count = 0
    for old_rel, updated_bytes in rewritten_bytes_map.items():
        if old_rel in moved_sources:
            continue
        _, target_disk = resolve_safe_child(working_dir, old_rel)
        target_disk.write_bytes(updated_bytes)
        rewritten_unmoved_count += 1

    # Remove old moved source paths from working/ (and clean empty parent folders)
    for op in validated_ops:
        _, old_disk = resolve_safe_child(working_dir, op["old_path"])
        if old_disk.exists():
            old_disk.unlink()
        parent = old_disk.parent
        while parent != working_dir and parent.is_dir():
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    # Write moved payloads to their new destinations inside working/
    lineage = dict(state.get("lineage", {}))
    updated_lineage = dict(lineage)
    for op in validated_ops:
        old_rel = op["old_path"]
        new_rel = op["new_path"]
        orig_origin = lineage.get(old_rel, old_rel)
        updated_lineage.pop(old_rel, None)
        updated_lineage[new_rel] = orig_origin

        _, new_disk = resolve_safe_child(working_dir, new_rel)
        new_disk.parent.mkdir(parents=True, exist_ok=True)
        new_disk.write_bytes(staged_payloads[old_rel])

    merged_rewrites = list(state.get("rewritten_imports", [])) + new_rewrites
    new_state = {
        "mode": mode,
        "applied_at": datetime.now(timezone.utc).isoformat(),
        "lineage": updated_lineage,
        "rewritten_imports": merged_rewrites,
        "operations": list(state.get("operations", [])) + validated_ops,
    }
    _state_path(workspace_dir).write_text(json.dumps(new_state, indent=2), encoding="utf-8")

    # Refresh dependency cache against working/ snapshot
    from app.services.dependency_service import analyze_project_dependencies

    analyze_project_dependencies(project_id)

    diff = get_diff(project_id)
    rewritten_file_count = len({rw["file_path"] for rw in new_rewrites})
    logger.info(
        "Applied %s plan to %s (%s moves, %s files with rewritten imports)",
        mode,
        project_id,
        len(validated_ops),
        rewritten_file_count,
    )
    return {
        "project_id": project_id,
        "mode": mode,
        "has_working_snapshot": True,
        "applied_moves_count": len(validated_ops),
        "rewritten_files_count": rewritten_file_count,
        "diff": diff,
    }


def get_diff(project_id: str) -> dict:
    """Compare original/ vs working/ snapshots and return real unified diffs."""
    workspace_dir, original_dir, working_dir, _active = _active_snapshot_dir(project_id)
    if not working_dir.is_dir():
        return {
            "project_id": project_id,
            "has_working_snapshot": False,
            "mode": None,
            "applied_at": None,
            "moved_count": 0,
            "modified_count": 0,
            "import_rewrites_count": 0,
            "files": [],
        }

    original_files = _snapshot_files(original_dir)
    working_files = _snapshot_files(working_dir)
    state = _load_transform_state(workspace_dir, original_files)
    lineage: dict[str, str] = state.get("lineage", {})

    rewrites_by_file: dict[str, list[dict]] = {}
    for rw in state.get("rewritten_imports", []):
        rewrites_by_file.setdefault(rw["file_path"], []).append(rw)

    diffs: list[dict] = []
    moved_count = 0
    modified_count = 0

    for work_rel in working_files:
        orig_rel = lineage.get(work_rel, work_rel)
        orig_disk = original_dir / Path(*PurePosixPath(orig_rel).parts)
        work_disk = working_dir / Path(*PurePosixPath(work_rel).parts)

        orig_text = orig_disk.read_text(encoding="utf-8", errors="replace") if orig_disk.is_file() else ""
        work_text = work_disk.read_text(encoding="utf-8", errors="replace") if work_disk.is_file() else ""

        is_moved = orig_rel != work_rel
        is_modified = orig_text != work_text
        if not is_moved and not is_modified:
            continue

        if is_moved and is_modified:
            change_type = "moved_and_modified"
            moved_count += 1
            modified_count += 1
        elif is_moved:
            change_type = "moved"
            moved_count += 1
        else:
            change_type = "modified"
            modified_count += 1

        unified = ""
        if is_modified:
            unified_lines = list(
                difflib.unified_diff(
                    orig_text.splitlines(keepends=True),
                    work_text.splitlines(keepends=True),
                    fromfile=f"original/{orig_rel}",
                    tofile=f"working/{work_rel}",
                )
            )
            unified = "".join(unified_lines)

        diffs.append(
            {
                "old_path": orig_rel,
                "new_path": work_rel,
                "change_type": change_type,
                "rewritten_imports": rewrites_by_file.get(work_rel, []),
                "unified_diff": unified,
            }
        )

    return {
        "project_id": project_id,
        "has_working_snapshot": True,
        "mode": state.get("mode"),
        "applied_at": state.get("applied_at"),
        "moved_count": moved_count,
        "modified_count": modified_count,
        "import_rewrites_count": len(state.get("rewritten_imports", [])),
        "files": diffs,
    }


def reset_working(project_id: str) -> dict:
    """Safely delete working/ snapshot and transform state, reverting to original/."""
    workspace_dir, _original_dir, working_dir, _active = _active_snapshot_dir(project_id)
    if working_dir.is_dir():
        safe_remove_tree(working_dir, allowed_root=workspace_dir)
    state_file = _state_path(workspace_dir)
    if state_file.exists() or state_file.is_symlink():
        safe_remove_tree(state_file, allowed_root=workspace_dir)

    from app.services.dependency_service import analyze_project_dependencies

    analyze_project_dependencies(project_id)
    logger.info("Reset working snapshot for %s", project_id)
    return {
        "status": "ok",
        "project_id": project_id,
        "has_working_snapshot": False,
    }
