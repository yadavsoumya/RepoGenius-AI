"""Tests for Tree-sitter AST parsing, dependency graph cycles/orphans, and Gemini safety guards."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
import sys
import zipfile

from fastapi.testclient import TestClient
import jwt
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services.code_parser import parse_source_file  # noqa: E402
from app.services.gemini_service import build_project_understanding_inputs  # noqa: E402

TEST_JWT_SECRET = "phase3-code-intel-test-secret-32-bytes"
TEST_USER_ID = "11111111-1111-4111-8111-111111111111"


def _auth_headers() -> dict[str, str]:
    token = jwt.encode(
        {
            "sub": TEST_USER_ID,
            "email": "test@example.com",
            "role": "authenticated",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Use isolated temporary workspace dir and clear Gemini key by default."""
    monkeypatch.setenv("TEMP_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_tree_sitter_extracts_python_and_js_symbols(tmp_path: Path) -> None:
    py_file = tmp_path / "service.py"
    py_file.write_text(
        "import os\nfrom .helpers import format_name\n\nclass UserService:\n    pass\n\ndef run_task():\n    return format_name()\n",
        encoding="utf-8",
    )
    js_file = tmp_path / "Widget.jsx"
    js_file.write_text(
        "import React from 'react';\nimport { helper } from './helper';\n\nexport class WidgetBox {}\nexport function Widget() { return <div />; }\n",
        encoding="utf-8",
    )
    md_file = tmp_path / "README.md"
    md_file.write_text("# Notes\n", encoding="utf-8")

    py_ast = parse_source_file("service.py", py_file)
    assert py_ast["parsed"] is True
    assert "os" in py_ast["imports"]
    assert ".helpers" in py_ast["imports"]
    assert "UserService" in py_ast["classes"]
    assert "run_task" in py_ast["functions"]

    js_ast = parse_source_file("Widget.jsx", js_file)
    assert js_ast["parsed"] is True
    assert "react" in js_ast["imports"]
    assert "./helper" in js_ast["imports"]
    assert "WidgetBox" in js_ast["classes"]
    assert "Widget" in js_ast["functions"]
    assert "Widget" in js_ast["exports"]

    md_ast = parse_source_file("README.md", md_file)
    assert md_ast["parsed"] is False
    assert md_ast["reason"]


def test_dependency_service_resolves_imports_cycles_and_orphans() -> None:
    zip_bytes = _make_zip_bytes(
        {
            "main.py": b"from . import a\n\ndef start():\n    return a.ping()\n",
            "a.py": b"from . import b\n\ndef ping():\n    return b.pong()\n",
            "b.py": b"from . import a\n\ndef pong():\n    return 1\n",
            "orphan.py": b"def unused_helper():\n    return 42\n",
            "web/index.js": b"import { render } from './ui';\nrender();\n",
            "web/ui.js": b"export function render() { return true; }\n",
        }
    )

    headers = _auth_headers()
    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("cycle-repo.zip", zip_bytes, "application/zip")},
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        analyze = client.post(f"/api/projects/{project_id}/analyze", headers=headers)
        assert analyze.status_code == 200
        body = analyze.json()
        assert body["ai_status"] == "unconfigured"
        assert body["understanding"] is None

        deps = body["dependencies"]
        assert deps["parsed_file_count"] == 6
        assert "a.py" in deps["files"]["main.py"]["imports"]
        assert "main.py" in deps["files"]["a.py"]["imported_by"]
        assert "web/ui.js" in deps["files"]["web/index.js"]["imports"]
        assert "web/index.js" in deps["files"]["web/ui.js"]["imported_by"]

        # Verify circular dependency a.py -> b.py -> a.py
        assert any(
            set(cycle[:-1]) == {"a.py", "b.py"}
            for cycle in deps["circular_dependencies"]
        )
        # Verify orphan file detection
        assert "orphan.py" in deps["orphan_files"]


def test_sensitive_env_blocked_from_gemini_and_understanding_context() -> None:
    zip_bytes = _make_zip_bytes(
        {
            ".env": b"TOP_SECRET_KEY=super_secret_123\n",
            "secret.key": b"-----BEGIN PRIVATE KEY-----\nABC\n",
            "app.py": b"def run():\n    return 'ok'\n",
        }
    )

    headers = _auth_headers()
    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("secrets.zip", zip_bytes, "application/zip")},
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        # Explain-file must reject .env with 400 BEFORE calling Gemini
        explain_env = client.post(
            f"/api/projects/{project_id}/explain-file",
            headers=headers,
            json={"path": ".env"},
        )
        assert explain_env.status_code == 400
        assert "sensitive" in explain_env.json()["error"]["message"].lower()

        explain_key = client.post(
            f"/api/projects/{project_id}/explain-file",
            headers=headers,
            json={"path": "secret.key"},
        )
        assert explain_key.status_code == 400

    # Project understanding context must never include .env or secret.key
    inputs, _fingerprint = build_project_understanding_inputs(project_id)
    serialized = str(inputs)
    assert "TOP_SECRET_KEY" not in serialized
    assert "super_secret_123" not in serialized
    assert "secret.key" not in serialized
    assert ".env" not in str(inputs["folder_tree"])


def test_missing_gemini_api_key_returns_503_honestly() -> None:
    zip_bytes = _make_zip_bytes({"app.py": b"def hello():\n    return 'world'\n"})

    headers = _auth_headers()
    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("no-key.zip", zip_bytes, "application/zip")},
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        explain_resp = client.post(
            f"/api/projects/{project_id}/explain-file",
            headers=headers,
            json={"path": "app.py"},
        )
        assert explain_resp.status_code == 503
        err_msg = explain_resp.json()["error"]["message"]
        assert "GEMINI_API_KEY" in err_msg

        understand_resp = client.get(
            f"/api/projects/{project_id}/understanding",
            headers=headers,
        )
        assert understand_resp.status_code == 503
        assert "GEMINI_API_KEY" in understand_resp.json()["error"]["message"]
