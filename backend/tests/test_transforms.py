"""Tests for Organize/Reconstruct validation, import rewriting, unified diffs, and snapshot reset."""

from datetime import datetime, timedelta, timezone
import hashlib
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

TEST_JWT_SECRET = "phase4-transforms-test-secret-32-bytes"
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
    monkeypatch.setenv("TEMP_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_traversal_collision_and_sensitive_moves_rejected() -> None:
    zip_bytes = _make_zip_bytes(
        {
            "a.py": b"print('a')\n",
            "b.py": b"print('b')\n",
            ".env": b"SECRET=123\n",
        }
    )

    headers = _auth_headers()
    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("guard.zip", zip_bytes, "application/zip")},
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        # 1. Path traversal in destination
        traversal = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers,
            json={"operations": [{"old_path": "a.py", "new_path": "../escape.py"}]},
        )
        assert traversal.status_code == 400

        # 2. Absolute path in destination
        abs_dest = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers,
            json={"operations": [{"old_path": "a.py", "new_path": "/tmp/a.py"}]},
        )
        assert abs_dest.status_code == 400

        # 3. Duplicate target collision across two operations
        dup_dest = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers,
            json={
                "operations": [
                    {"old_path": "a.py", "new_path": "src/shared.py"},
                    {"old_path": "b.py", "new_path": "src/shared.py"},
                ]
            },
        )
        assert dup_dest.status_code == 400

        # 4. Destination colliding with existing unmoved file
        unmoved_collision = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers,
            json={"operations": [{"old_path": "a.py", "new_path": "b.py"}]},
        )
        assert unmoved_collision.status_code == 400

        # 5. Sensitive file cannot be moved
        sensitive_move = client.post(
            f"/api/projects/{project_id}/reconstruct/apply",
            headers=headers,
            json={"operations": [{"old_path": ".env", "new_path": "config/.env"}]},
        )
        assert sensitive_move.status_code == 400


def test_organize_apply_preserves_original_rewrites_imports_diffs_and_resets(
    isolated_env: Path,
) -> None:
    app_js = b"import { formatName } from './format';\nconsole.log(formatName('repo'));\n"
    format_js = b"export function formatName(name) {\n  return name.trim();\n}\n"
    py_main = b"from .helper import greet\n\nprint(greet())\n"
    py_helper = b"def greet():\n    return 'hi'\n"

    zip_bytes = _make_zip_bytes(
        {
            "src/app.js": app_js,
            "src/format.js": format_js,
            "main.py": py_main,
            "helper.py": py_helper,
        }
    )

    headers = _auth_headers()
    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("rewrite-demo.zip", zip_bytes, "application/zip")},
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        original_dir = isolated_env / project_id / "original"
        before_hashes = {
            p.relative_to(original_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in original_dir.rglob("*")
            if p.is_file()
        }

        apply_resp = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers,
            json={
                "operations": [
                    {
                        "id": "move-1",
                        "old_path": "src/format.js",
                        "new_path": "src/utils/format.js",
                        "reason": "Group formatting helpers under src/utils",
                    },
                    {
                        "id": "move-2",
                        "old_path": "helper.py",
                        "new_path": "core/helper.py",
                        "reason": "Move Python helper into core package",
                    },
                ]
            },
        )
        assert apply_resp.status_code == 200
        applied = apply_resp.json()
        assert applied["has_working_snapshot"] is True
        assert applied["applied_moves_count"] == 2
        assert applied["rewritten_files_count"] == 2

        # Verify original/ remained byte-for-byte untouched
        after_hashes = {
            p.relative_to(original_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in original_dir.rglob("*")
            if p.is_file()
        }
        assert before_hashes == after_hashes

        # Verify rewritten relative imports in working/
        app_working = client.get(
            f"/api/projects/{project_id}/file",
            headers=headers,
            params={"path": "src/app.js", "snapshot": "working"},
        )
        assert app_working.status_code == 200
        assert "import { formatName } from './utils/format';" in app_working.json()["content"]

        main_working = client.get(
            f"/api/projects/{project_id}/file",
            headers=headers,
            params={"path": "main.py", "snapshot": "working"},
        )
        assert main_working.status_code == 200
        assert "from .core.helper import greet" in main_working.json()["content"]

        # Verify original/ still serves unrewritten file when requested explicitly
        app_orig = client.get(
            f"/api/projects/{project_id}/file",
            headers=headers,
            params={"path": "src/app.js", "snapshot": "original"},
        )
        assert app_orig.status_code == 200
        assert "import { formatName } from './format';" in app_orig.json()["content"]

        # Verify GET /diff returns real unified diff lines
        diff_resp = client.get(f"/api/projects/{project_id}/diff", headers=headers)
        assert diff_resp.status_code == 200
        diff_body = diff_resp.json()
        assert diff_body["has_working_snapshot"] is True
        assert diff_body["moved_count"] == 2
        assert diff_body["modified_count"] == 2
        assert diff_body["import_rewrites_count"] == 2

        diffs_by_path = {item["new_path"]: item for item in diff_body["files"]}
        assert "--- original/src/app.js" in diffs_by_path["src/app.js"]["unified_diff"]
        assert "+++ working/src/app.js" in diffs_by_path["src/app.js"]["unified_diff"]
        assert "+import { formatName } from './utils/format';" in diffs_by_path["src/app.js"]["unified_diff"]
        assert diffs_by_path["src/utils/format.js"]["change_type"] == "moved"

        # Verify reset-working removes working/ and reverts snapshot to original
        reset_resp = client.post(
            f"/api/projects/{project_id}/reset-working",
            headers=headers,
        )
        assert reset_resp.status_code == 200
        assert reset_resp.json()["has_working_snapshot"] is False
        assert not (isolated_env / project_id / "working").exists()

        tree_after_reset = client.get(
            f"/api/projects/{project_id}/tree",
            headers=headers,
        )
        assert tree_after_reset.status_code == 200
        assert tree_after_reset.json()["active_snapshot"] == "original"
        assert tree_after_reset.json()["has_working_snapshot"] is False


def test_plan_endpoints_return_503_honestly_without_gemini_key() -> None:
    zip_bytes = _make_zip_bytes({"app.py": b"print('ok')\n"})
    headers = _auth_headers()
    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("plan-nokey.zip", zip_bytes, "application/zip")},
        )
        project_id = upload.json()["project_id"]

        org_plan = client.post(
            f"/api/projects/{project_id}/organize/plan",
            headers=headers,
        )
        assert org_plan.status_code == 503
        assert "GEMINI_API_KEY" in org_plan.json()["error"]["message"]

        rec_plan = client.post(
            f"/api/projects/{project_id}/reconstruct/plan",
            headers=headers,
        )
        assert rec_plan.status_code == 503
        assert "GEMINI_API_KEY" in rec_plan.json()["error"]["message"]


def test_conflict_warnings_populated_and_explain_respects_snapshot(
    isolated_env: Path,
) -> None:
    from app.services.transform_service import _enrich_plan_operations

    zip_bytes = _make_zip_bytes(
        {
            "main.py": b"from .helper import greet\n\ngreet()\n",
            "helper.py": b"def greet():\n    return 'hi'\n",
            "util.py": b"def noop():\n    return None\n",
        }
    )
    headers = _auth_headers()
    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("conflict-test.zip", zip_bytes, "application/zip")},
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        orig_dir = isolated_env / project_id / "original"
        enriched, _rewrites = _enrich_plan_operations(
            orig_dir,
            ["helper.py", "main.py", "util.py"],
            [
                {"id": "1", "old_path": "main.py", "new_path": "app/main.py", "reason": "r", "risk_level": "low"},
                {"id": "2", "old_path": "helper.py", "new_path": "core/helper.py", "reason": "r", "risk_level": "low"},
                {"id": "3", "old_path": "util.py", "new_path": "core/util.py", "reason": "r", "risk_level": "low"},
            ],
            deps={
                "entry_points": ["main.py"],
                "circular_dependencies": [["helper.py", "main.py", "helper.py"]],
            },
        )
        by_old = {item["old_path"]: item for item in enriched}
        assert "Entry point file" in (by_old["main.py"]["conflict_warning"] or "")
        assert "circular dependency" in (by_old["helper.py"]["conflict_warning"] or "").lower()
        assert by_old["util.py"]["conflict_warning"] is None

        # Apply move of helper.py -> core/helper.py
        apply_resp = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers,
            json={"operations": [{"old_path": "helper.py", "new_path": "core/helper.py"}]},
        )
        assert apply_resp.status_code == 200

        # Old path still exists inside snapshot='original' and gets past file lookup (hitting honest 503 no-key)
        explain_orig = client.post(
            f"/api/projects/{project_id}/explain-file",
            headers=headers,
            json={"path": "helper.py", "snapshot": "original"},
        )
        assert explain_orig.status_code == 503

        # Auto/working snapshot sees helper.py was moved away (404), while core/helper.py exists (503)
        explain_missing = client.post(
            f"/api/projects/{project_id}/explain-file",
            headers=headers,
            json={"path": "helper.py", "snapshot": "working"},
        )
        assert explain_missing.status_code == 404
