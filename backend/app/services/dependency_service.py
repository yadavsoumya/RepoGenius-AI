"""Repository import resolution, directed dependency graph, and cycle/orphan analysis."""

import json
import logging
from pathlib import Path, PurePosixPath

from fastapi import HTTPException

from app.services.code_parser import parse_source_file
from app.services.workspace_service import (
    _get_snapshot_context,
    _get_workspace_dirs,
    ensure_writable_path,
    get_workspace_tree,
)

logger = logging.getLogger("repogenius.dependencies")

_JS_TS_EXTENSIONS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".json")
_ENTRY_BASENAMES = frozenset(
    {
        "main.py",
        "app.py",
        "manage.py",
        "server.py",
        "index.js",
        "index.jsx",
        "index.ts",
        "index.tsx",
        "main.js",
        "main.jsx",
        "main.ts",
        "main.tsx",
        "app.js",
        "app.jsx",
        "app.ts",
        "app.tsx",
        "main.java",
        "application.java",
    }
)


def _flatten_file_paths(tree_nodes: list[dict]) -> list[str]:
    paths: list[str] = []
    for node in tree_nodes:
        if node.get("type") == "file":
            paths.append(node["path"])
        elif node.get("children"):
            paths.extend(_flatten_file_paths(node["children"]))
    return sorted(paths)


def _resolve_js_ts_candidate(candidate_posix: str, all_files_set: set[str]) -> str | None:
    """Resolve JS/TS path including extension probing, ESM .js->.ts mapping, and index barrels."""
    cleaned = candidate_posix.lstrip("/")
    if cleaned in all_files_set:
        return cleaned

    # Handle TypeScript ESM imports written as `./foo.js` pointing to `./foo.ts` or `./foo.tsx`
    for ext in (".js", ".jsx", ".mjs", ".cjs"):
        if cleaned.endswith(ext):
            stem = cleaned[: -len(ext)]
            for ts_ext in (".ts", ".tsx", ".js", ".jsx"):
                if f"{stem}{ts_ext}" in all_files_set:
                    return f"{stem}{ts_ext}"

    for ext in _JS_TS_EXTENSIONS:
        with_ext = f"{cleaned}{ext}"
        if with_ext in all_files_set:
            return with_ext

    for ext in (".js", ".jsx", ".ts", ".tsx"):
        barrel = f"{cleaned}/index{ext}"
        if barrel in all_files_set:
            return barrel

    return None


def _normalize_posix_parts(parts: list[str]) -> str | None:
    stack: list[str] = []
    for part in parts:
        if not part or part == ".":
            continue
        if part == "..":
            if not stack:
                return None
            stack.pop()
        else:
            stack.append(part)
    return "/".join(stack)


def _resolve_import_target(
    source_path: str,
    raw_import: str,
    language: str,
    all_files: list[str],
    all_files_set: set[str],
    project_roots: list[str],
) -> str | None:
    """Resolve a raw import string to an actual repository file path, or None if external."""
    source_dir = PurePosixPath(source_path).parent
    raw = raw_import.strip()
    if not raw:
        return None

    # 1. JavaScript / TypeScript / JSX / TSX
    if language in ("javascript", "jsx", "typescript", "tsx"):
        if raw.startswith("."):
            base_parts = list(source_dir.parts) if str(source_dir) != "." else []
            joined = _normalize_posix_parts(base_parts + raw.split("/"))
            if joined:
                return _resolve_js_ts_candidate(joined, all_files_set)
            return None

        if raw.startswith("@/") or raw.startswith("~/"):
            sub = raw[2:]
            for root in ("src", "app", ""):
                candidate = f"{root}/{sub}".strip("/")
                resolved = _resolve_js_ts_candidate(candidate, all_files_set)
                if resolved:
                    return resolved
            return None

        if raw.startswith("src/"):
            return _resolve_js_ts_candidate(raw, all_files_set)

        # Also support sibling/root-relative non-bare paths like `components/Header` under known roots
        if "/" in raw and not raw.startswith("@"):
            for root in project_roots:
                candidate = f"{root}/{raw}".strip("/") if root else raw
                resolved = _resolve_js_ts_candidate(candidate, all_files_set)
                if resolved:
                    return resolved
        return None

    # 2. Python
    if language == "python":
        if raw.startswith("."):
            dots = len(raw) - len(raw.lstrip("."))
            remainder = raw[dots:].replace(".", "/")
            base_parts = list(source_dir.parts) if str(source_dir) != "." else []
            up_levels = max(0, dots - 1)
            if up_levels > len(base_parts):
                return None
            anchor = base_parts[: len(base_parts) - up_levels]
            rel_target = "/".join(anchor + ([remainder] if remainder else []))
            for candidate in (f"{rel_target}.py", f"{rel_target}/__init__.py"):
                cleaned = candidate.lstrip("/")
                if cleaned in all_files_set:
                    return cleaned
            return None

        mod_path = raw.replace(".", "/")
        for root in project_roots:
            base = f"{root}/{mod_path}".strip("/") if root else mod_path
            for candidate in (f"{base}.py", f"{base}/__init__.py"):
                if candidate in all_files_set:
                    return candidate
        return None

    # 3. Java
    if language == "java":
        if raw.endswith(".*"):
            return None
        expected_suffix = "/" + raw.replace(".", "/") + ".java"
        plain_rel = raw.replace(".", "/") + ".java"
        for fpath in all_files:
            if fpath == plain_rel or fpath.endswith(expected_suffix):
                return fpath
        return None

    return None


def _detect_cycles(adjacency: dict[str, list[str]]) -> list[list[str]]:
    """Detect normalized unique directed cycles via 3-color DFS."""
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited
    stack: list[str] = []
    index_in_stack: dict[str, int] = {}
    cycles: list[list[str]] = []
    seen_canonical: set[tuple[str, ...]] = set()

    def canonicalize(cycle_nodes: list[str]) -> tuple[str, ...]:
        min_idx = min(range(len(cycle_nodes)), key=lambda idx: cycle_nodes[idx])
        rotated = cycle_nodes[min_idx:] + cycle_nodes[:min_idx]
        return tuple(rotated)

    def dfs(node: str) -> None:
        state[node] = 1
        index_in_stack[node] = len(stack)
        stack.append(node)

        for nxt in sorted(adjacency.get(node, [])):
            nxt_state = state.get(nxt, 0)
            if nxt_state == 0:
                dfs(nxt)
            elif nxt_state == 1:
                start_idx = index_in_stack[nxt]
                core = stack[start_idx:]
                canon = canonicalize(core)
                if canon not in seen_canonical:
                    seen_canonical.add(canon)
                    cycles.append(list(canon) + [canon[0]])

        stack.pop()
        index_in_stack.pop(node, None)
        state[node] = 2

    for node in sorted(adjacency.keys()):
        if state.get(node, 0) == 0:
            dfs(node)

    return cycles


def _is_entry_like_filename(rel_path: str) -> bool:
    name = PurePosixPath(rel_path).name.lower()
    if name in _ENTRY_BASENAMES:
        return True
    if name == "__init__.py" or name.endswith(".config.js") or name.endswith(".config.ts"):
        return True
    return name.startswith("test_") or ".test." in name or ".spec." in name


def analyze_project_dependencies(project_id: str) -> dict:
    """Parse repository source files with Tree-sitter and build the dependency graph."""
    meta = get_workspace_tree(project_id, snapshot="auto")
    workspace_dir, active_dir, _snap_name, _has_working, _mode = _get_snapshot_context(
        project_id, snapshot="auto"
    )
    all_files = _flatten_file_paths(meta.get("tree", []))
    all_files_set = set(all_files)

    # Candidate project roots for non-relative imports (e.g. "", "src", "backend", "app")
    top_dirs = sorted({PurePosixPath(p).parts[0] for p in all_files if "/" in p})
    project_roots = [""] + [d for d in top_dirs if d]
    # Also support two-level roots like backend/app or src/app
    second_dirs = sorted(
        {
            f"{PurePosixPath(p).parts[0]}/{PurePosixPath(p).parts[1]}"
            for p in all_files
            if len(PurePosixPath(p).parts) >= 3
        }
    )
    project_roots.extend(second_dirs)

    parsed_details: dict[str, dict] = {}
    parsed_count = 0
    unparsed_count = 0

    for rel_path in all_files:
        disk_path = active_dir / Path(*PurePosixPath(rel_path).parts)
        parsed = parse_source_file(rel_path, disk_path)
        parsed_details[rel_path] = parsed
        if parsed["parsed"]:
            parsed_count += 1
        else:
            unparsed_count += 1

    adjacency: dict[str, list[str]] = {path: [] for path in all_files}
    reverse_adj: dict[str, list[str]] = {path: [] for path in all_files}
    external_imports_map: dict[str, list[str]] = {path: [] for path in all_files}
    edges: list[dict] = []
    seen_edges: set[tuple[str, str]] = set()

    for rel_path in all_files:
        parsed = parsed_details[rel_path]
        if not parsed["parsed"]:
            continue

        resolved_targets: list[str] = []
        external_targets: list[str] = []
        from_imports_map: dict[str, list[str]] = {}
        for item in parsed.get("from_imports") or []:
            if isinstance(item, dict) and item.get("module"):
                from_imports_map.setdefault(item["module"], []).extend(item.get("names") or [])

        for raw_imp in parsed["imports"]:
            matched_targets: list[str] = []
            direct_target = _resolve_import_target(
                source_path=rel_path,
                raw_import=raw_imp,
                language=parsed["language"],
                all_files=all_files,
                all_files_set=all_files_set,
                project_roots=project_roots,
            )
            if direct_target and direct_target != rel_path:
                matched_targets.append(direct_target)
            elif parsed["language"] == "python" and raw_imp in from_imports_map:
                # Handle namespace-package / relative submodule imports like `from .core import helper`
                for sym in from_imports_map[raw_imp]:
                    sub_target = _resolve_import_target(
                        source_path=rel_path,
                        raw_import=f"{raw_imp}.{sym}",
                        language="python",
                        all_files=all_files,
                        all_files_set=all_files_set,
                        project_roots=project_roots,
                    )
                    if sub_target and sub_target != rel_path and sub_target not in matched_targets:
                        matched_targets.append(sub_target)

            if matched_targets:
                for target in matched_targets:
                    if target not in resolved_targets:
                        resolved_targets.append(target)
                    if (rel_path, target) not in seen_edges:
                        seen_edges.add((rel_path, target))
                        edges.append(
                            {
                                "source": rel_path,
                                "target": target,
                                "raw_import": raw_imp,
                            }
                        )
                        reverse_adj[target].append(rel_path)
            else:
                if raw_imp not in external_targets:
                    external_targets.append(raw_imp)

        adjacency[rel_path] = sorted(resolved_targets)
        external_imports_map[rel_path] = sorted(external_targets)

    for key in reverse_adj:
        reverse_adj[key] = sorted(set(reverse_adj[key]))

    cycles = _detect_cycles(adjacency)

    entry_points: list[str] = []
    orphan_files: list[str] = []
    hub_candidates: list[dict] = []

    for rel_path in all_files:
        parsed = parsed_details[rel_path]
        if not parsed["parsed"]:
            continue

        imports_list = adjacency[rel_path]
        importers_list = reverse_adj[rel_path]
        degree = len(imports_list) + len(importers_list)

        if degree > 0:
            hub_candidates.append(
                {
                    "path": rel_path,
                    "imports_count": len(imports_list),
                    "imported_by_count": len(importers_list),
                    "total_degree": degree,
                }
            )

        basename_lower = PurePosixPath(rel_path).name.lower()
        if basename_lower in _ENTRY_BASENAMES or (len(importers_list) == 0 and len(imports_list) > 0):
            entry_points.append(rel_path)

        if len(importers_list) == 0 and not _is_entry_like_filename(rel_path):
            orphan_files.append(rel_path)

    hub_candidates.sort(key=lambda item: (-item["total_degree"], -item["imported_by_count"], item["path"]))

    files_summary = {
        rel_path: {
            "path": rel_path,
            "language": parsed_details[rel_path]["language"],
            "parsed": parsed_details[rel_path]["parsed"],
            "imports": adjacency[rel_path],
            "imported_by": reverse_adj[rel_path],
            "external_imports": external_imports_map[rel_path],
        }
        for rel_path in all_files
    }

    result = {
        "project_id": meta["project_id"],
        "parsed_file_count": parsed_count,
        "unparsed_file_count": unparsed_count,
        "edges": edges,
        "files": files_summary,
        "entry_points": sorted(dict.fromkeys(entry_points)),
        "orphan_files": sorted(orphan_files),
        "hub_files": hub_candidates[:8],
        "circular_dependencies": cycles,
        "parsed_details": parsed_details,
    }

    deps_file = workspace_dir / "dependencies.json"
    if deps_file.exists():
        ensure_writable_path(deps_file)
    deps_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
    logger.info(
        "Dependency graph built for %s (%s parsed, %s edges, %s cycles)",
        meta["project_id"],
        parsed_count,
        len(edges),
        len(cycles),
    )
    return result


def get_project_dependencies(project_id: str) -> dict:
    """Return persisted dependency graph or compute it on demand."""
    workspace_dir, _original_dir, meta_file = _get_workspace_dirs(project_id)
    if not workspace_dir.is_dir() or not meta_file.is_file():
        raise HTTPException(status_code=404, detail="Project workspace not found.")

    deps_file = workspace_dir / "dependencies.json"
    if deps_file.is_file():
        try:
            return json.loads(deps_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return analyze_project_dependencies(project_id)
