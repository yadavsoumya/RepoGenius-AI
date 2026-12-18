"""Shared security, filtering, and language detection constants for workspace ingestion."""

from pathlib import PurePosixPath

IGNORED_DIRS: frozenset[str] = frozenset(
    {
        "node_modules",
        ".git",
        "dist",
        "build",
        "__pycache__",
        ".venv",
        "venv",
        ".next",
        "target",
        ".idea",
        ".vscode",
    }
)

SENSITIVE_EXACT_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        "id_rsa",
        "id_ed25519",
        "id_dsa",
        ".npmrc",
        ".pypirc",
    }
)

SENSITIVE_SUFFIXES: tuple[str, ...] = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".keystore",
)

SENSITIVE_ENV_ALLOWLIST: frozenset[str] = frozenset(
    {
        ".env.example",
        ".env.sample",
        ".env.template",
    }
)

BINARY_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tiff",
        ".avif",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".dat",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".mp3",
        ".mp4",
        ".wav",
        ".mov",
        ".avi",
        ".webm",
        ".ogg",
        ".pyc",
        ".pyo",
        ".class",
        ".o",
        ".obj",
        ".a",
        ".lib",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".jar",
        ".war",
    }
)

# Zip bomb & upload resource guardrails
DEFAULT_MAX_UNCOMPRESSED_BYTES: int = 100 * 1024 * 1024  # 100 MB
DEFAULT_MAX_SINGLE_FILE_BYTES: int = 5 * 1024 * 1024  # 5 MB
DEFAULT_MAX_COMPRESSION_RATIO: float = 100.0
DEFAULT_MAX_ZIP_ENTRIES: int = 2000

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".mts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".rs": "rust",
    ".php": "php",
    ".rb": "ruby",
    ".swift": "swift",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".dart": "dart",
    ".html": "markup",
    ".htm": "markup",
    ".xml": "markup",
    ".svg": "markup",
    ".css": "css",
    ".scss": "scss",
    ".less": "less",
    ".json": "json",
    ".md": "markdown",
    ".mdx": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".ini": "ini",
    ".sql": "sql",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".ps1": "powershell",
    ".dockerfile": "docker",
    ".txt": "plaintext",
    ".env": "dotenv",
}

SPECIAL_FILENAME_LANGUAGE_MAP: dict[str, str] = {
    "dockerfile": "docker",
    "makefile": "makefile",
    ".gitignore": "plaintext",
    ".dockerignore": "plaintext",
    "requirements.txt": "plaintext",
}


def is_sensitive_filename(filename: str) -> bool:
    """Return True if a filename matches sensitive credential/environment patterns."""
    lower = PurePosixPath(filename).name.lower()
    if lower in SENSITIVE_ENV_ALLOWLIST:
        return False
    if lower in SENSITIVE_EXACT_NAMES:
        return True
    if lower.startswith(".env."):
        return True
    return lower.endswith(SENSITIVE_SUFFIXES)


def detect_language(rel_path: str) -> str:
    """Infer a Prism-friendly language identifier from a normalized relative path."""
    path_obj = PurePosixPath(rel_path)
    lower_name = path_obj.name.lower()
    if lower_name in SPECIAL_FILENAME_LANGUAGE_MAP:
        return SPECIAL_FILENAME_LANGUAGE_MAP[lower_name]
    if lower_name.startswith(".env"):
        return "dotenv"
    suffix = path_obj.suffix.lower()
    return EXTENSION_LANGUAGE_MAP.get(suffix, "plaintext")
