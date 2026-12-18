"""Read-only Tree-sitter AST parser for Python, JS/JSX, TS/TSX, and Java."""

from functools import lru_cache
from pathlib import Path, PurePosixPath

import tree_sitter as ts
import tree_sitter_java as ts_java
import tree_sitter_javascript as ts_javascript
import tree_sitter_python as ts_python
import tree_sitter_typescript as ts_typescript

from app.core.constants import detect_language

_MAX_AST_FILE_BYTES = 1024 * 1024  # 1 MB guard

_EXT_TO_TS_LANG: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
}


@lru_cache(maxsize=8)
def _get_parser(ts_lang_name: str) -> ts.Parser:
    if ts_lang_name == "python":
        lang = ts.Language(ts_python.language())
    elif ts_lang_name == "javascript":
        lang = ts.Language(ts_javascript.language())
    elif ts_lang_name == "typescript":
        lang = ts.Language(ts_typescript.language_typescript())
    elif ts_lang_name == "tsx":
        lang = ts.Language(ts_typescript.language_tsx())
    elif ts_lang_name == "java":
        lang = ts.Language(ts_java.language())
    else:
        raise ValueError(f"Unsupported Tree-sitter language: {ts_lang_name}")
    return ts.Parser(lang)


def _node_text(node: ts.Node | None, source_bytes: bytes) -> str:
    if node is None:
        return ""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _strip_quotes(text: str) -> str:
    stripped = text.strip()
    if len(stripped) >= 2 and stripped[0] in ("'", '"', "`") and stripped[-1] == stripped[0]:
        return stripped[1:-1]
    return stripped


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def _walk_nodes(root: ts.Node):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        for child in reversed(node.children):
            stack.append(child)


def _extract_python_from_statement(
    node: ts.Node, source_bytes: bytes
) -> tuple[list[str], dict | None]:
    """Extract raw module imports and `(module, names)` pairs for submodule resolution."""
    module_node = node.child_by_field_name("module_name")
    module_text = _node_text(module_node, source_bytes).strip()
    if not module_text:
        return [], None

    imported_names: list[str] = []
    seen_import_kw = False
    for part in node.children:
        if part.type == "import":
            seen_import_kw = True
            continue
        if not seen_import_kw:
            continue
        if part.type == "dotted_name":
            imported_names.append(_node_text(part, source_bytes).strip())
        elif part.type == "aliased_import":
            orig = part.child_by_field_name("name") or next(
                (c for c in part.children if c.type == "dotted_name"), None
            )
            if orig is not None:
                imported_names.append(_node_text(orig, source_bytes).strip())

    if module_text.endswith("."):
        if imported_names:
            return [f"{module_text}{sym}" for sym in imported_names], None
        return [module_text], None

    from_entry = {"module": module_text, "names": imported_names} if imported_names else None
    return [module_text], from_entry


def _extract_python_ast(
    root: ts.Node, source_bytes: bytes
) -> tuple[list[str], list[str], list[str], list[str], list[dict]]:
    imports: list[str] = []
    from_imports: list[dict] = []
    exports: list[str] = []
    functions: list[str] = []
    classes: list[str] = []

    for child in root.children:
        node = child
        if node.type == "decorated_definition":
            inner = next(
                (c for c in node.children if c.type in ("function_definition", "class_definition")),
                None,
            )
            if inner is not None:
                node = inner

        if node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            name = _node_text(name_node, source_bytes)
            if name:
                functions.append(name)
                if not name.startswith("_"):
                    exports.append(name)

        elif node.type == "class_definition":
            name_node = node.child_by_field_name("name")
            name = _node_text(name_node, source_bytes)
            if name:
                classes.append(name)
                if not name.startswith("_"):
                    exports.append(name)

    for node in _walk_nodes(root):
        if node.type == "import_statement":
            for part in node.children:
                if part.type == "dotted_name":
                    imports.append(_node_text(part, source_bytes))
                elif part.type == "aliased_import":
                    mod = part.child_by_field_name("name") or next(
                        (c for c in part.children if c.type == "dotted_name"), None
                    )
                    if mod is not None:
                        imports.append(_node_text(mod, source_bytes))
        elif node.type == "import_from_statement":
            mods, from_entry = _extract_python_from_statement(node, source_bytes)
            imports.extend(mods)
            if from_entry is not None:
                from_imports.append(from_entry)

    return _dedupe(imports), _dedupe(exports), _dedupe(functions), _dedupe(classes), from_imports


def _extract_js_ts_ast(root: ts.Node, source_bytes: bytes) -> tuple[list[str], list[str], list[str], list[str]]:
    imports: list[str] = []
    exports: list[str] = []
    functions: list[str] = []
    classes: list[str] = []

    def inspect_decl(decl: ts.Node, is_exported: bool = False) -> None:
        if decl.type in ("function_declaration", "generator_function_declaration"):
            name = _node_text(decl.child_by_field_name("name"), source_bytes)
            if name:
                functions.append(name)
                if is_exported:
                    exports.append(name)
        elif decl.type in ("class_declaration", "abstract_class_declaration"):
            name = _node_text(decl.child_by_field_name("name"), source_bytes)
            if name:
                classes.append(name)
                if is_exported:
                    exports.append(name)
        elif decl.type in ("interface_declaration", "type_alias_declaration", "enum_declaration"):
            name = _node_text(decl.child_by_field_name("name"), source_bytes)
            if name and is_exported:
                exports.append(name)
        elif decl.type in ("lexical_declaration", "variable_declaration"):
            for child in decl.children:
                if child.type == "variable_declarator":
                    var_name = _node_text(child.child_by_field_name("name"), source_bytes)
                    val_node = child.child_by_field_name("value")
                    if var_name and is_exported:
                        exports.append(var_name)
                    if var_name and val_node is not None and val_node.type in (
                        "arrow_function",
                        "function_expression",
                        "function",
                    ):
                        functions.append(var_name)

    for child in root.children:
        if child.type == "import_statement":
            src = child.child_by_field_name("source")
            if src is not None:
                imports.append(_strip_quotes(_node_text(src, source_bytes)))
        elif child.type == "export_statement":
            src = child.child_by_field_name("source")
            if src is not None:
                imports.append(_strip_quotes(_node_text(src, source_bytes)))
            decl = child.child_by_field_name("declaration")
            if decl is not None:
                inspect_decl(decl, is_exported=True)
            else:
                for sub in child.children:
                    if sub.type == "export_clause":
                        for spec in sub.children:
                            if spec.type == "export_specifier":
                                alias = spec.child_by_field_name("alias") or spec.child_by_field_name("name")
                                if alias is not None:
                                    exports.append(_node_text(alias, source_bytes))
                    elif sub.type == "identifier":
                        exports.append(_node_text(sub, source_bytes))
                    elif sub.type in ("function_declaration", "class_declaration"):
                        inspect_decl(sub, is_exported=True)
        else:
            inspect_decl(child, is_exported=False)

    # Walk for require('...') and dynamic import('...') calls anywhere in module
    for node in _walk_nodes(root):
        if node.type == "call_expression":
            fn_node = node.child_by_field_name("function")
            fn_name = _node_text(fn_node, source_bytes).strip()
            if fn_name in ("require", "import"):
                args = node.child_by_field_name("arguments")
                if args is not None:
                    first_str = next((c for c in args.children if c.type == "string"), None)
                    if first_str is not None:
                        imports.append(_strip_quotes(_node_text(first_str, source_bytes)))

    return _dedupe(imports), _dedupe(exports), _dedupe(functions), _dedupe(classes)


def _extract_java_ast(root: ts.Node, source_bytes: bytes) -> tuple[list[str], list[str], list[str], list[str]]:
    imports: list[str] = []
    exports: list[str] = []
    functions: list[str] = []
    classes: list[str] = []

    for node in _walk_nodes(root):
        if node.type == "import_declaration":
            raw = _node_text(node, source_bytes).strip()
            cleaned = raw.removeprefix("import").strip()
            if cleaned.startswith("static "):
                cleaned = cleaned.removeprefix("static ").strip()
            cleaned = cleaned.rstrip(";").strip()
            if cleaned:
                imports.append(cleaned)
        elif node.type in ("class_declaration", "interface_declaration", "enum_declaration", "record_declaration"):
            name = _node_text(node.child_by_field_name("name"), source_bytes)
            if name:
                classes.append(name)
                mods = next((c for c in node.children if c.type == "modifiers"), None)
                if mods is not None and "public" in _node_text(mods, source_bytes):
                    exports.append(name)
        elif node.type == "method_declaration":
            name = _node_text(node.child_by_field_name("name"), source_bytes)
            if name:
                functions.append(name)

    return _dedupe(imports), _dedupe(exports), _dedupe(functions), _dedupe(classes)


def parse_source_file(rel_path: str, file_path: Path) -> dict:
    """Parse a repository source file using Tree-sitter and extract AST symbols safely."""
    suffix = PurePosixPath(rel_path).suffix.lower()
    detected_lang = detect_language(rel_path)
    ts_lang_name = _EXT_TO_TS_LANG.get(suffix)

    if ts_lang_name is None:
        return {
            "path": rel_path,
            "language": detected_lang,
            "parsed": False,
            "reason": f"AST parser not configured for '{detected_lang}' files.",
            "imports": [],
            "exports": [],
            "functions": [],
            "classes": [],
        }

    try:
        size_bytes = file_path.stat().st_size
        if size_bytes > _MAX_AST_FILE_BYTES:
            return {
                "path": rel_path,
                "language": detected_lang,
                "parsed": False,
                "reason": "File exceeds 1 MB AST parsing limit.",
                "imports": [],
                "exports": [],
                "functions": [],
                "classes": [],
            }
        source_bytes = file_path.read_bytes()
        if b"\x00" in source_bytes[:4096]:
            return {
                "path": rel_path,
                "language": detected_lang,
                "parsed": False,
                "reason": "Binary content skipped by AST parser.",
                "imports": [],
                "exports": [],
                "functions": [],
                "classes": [],
            }

        parser = _get_parser(ts_lang_name)
        tree = parser.parse(source_bytes)
        root = tree.root_node

        from_imports: list[dict] = []
        if ts_lang_name == "python":
            imports, exports, functions, classes, from_imports = _extract_python_ast(root, source_bytes)
        elif ts_lang_name in ("javascript", "typescript", "tsx"):
            imports, exports, functions, classes = _extract_js_ts_ast(root, source_bytes)
        elif ts_lang_name == "java":
            imports, exports, functions, classes = _extract_java_ast(root, source_bytes)
        else:
            imports, exports, functions, classes = [], [], [], []

        return {
            "path": rel_path,
            "language": detected_lang,
            "parsed": True,
            "reason": None,
            "imports": imports,
            "exports": exports,
            "functions": functions,
            "classes": classes,
            "from_imports": from_imports,
        }
    except Exception as exc:
        return {
            "path": rel_path,
            "language": detected_lang,
            "parsed": False,
            "reason": f"AST parse skipped: {type(exc).__name__}",
            "imports": [],
            "exports": [],
            "functions": [],
            "classes": [],
        }
