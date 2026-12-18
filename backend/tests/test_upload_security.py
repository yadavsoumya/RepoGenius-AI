"""Security and functional tests for project file upload, explorer tree, and file reading."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import stat
import sys
import zipfile

from fastapi import HTTPException
from fastapi.testclient import TestClient
import jwt
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402

TEST_JWT_SECRET = "phase2-upload-security-test-secret-32-bytes"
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
def isolated_workspace_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Redirect TEMP_WORKSPACE_DIR to an isolated pytest temporary folder."""
    monkeypatch.setenv("TEMP_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_valid_zip_upload_tree_and_file_preview() -> None:
    package_json = json.dumps(
        {
            "name": "sample-react-app",
            "dependencies": {"react": "^19.0.0"},
            "devDependencies": {"vite": "^6.0.0"},
        }
    ).encode("utf-8")
    zip_bytes = _make_zip_bytes(
        {
            "src/App.jsx": b"export default function App() {\n  return <h1>Hello</h1>;\n}\n",
            "package.json": package_json,
            "node_modules/pkg/index.js": b"console.log('ignored');\n",
            "assets/logo.png": b"\x89PNG\r\n\x1a\n",
        }
    )

    headers = _auth_headers()
    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("sample-react-app.zip", zip_bytes, "application/zip")},
        )
        assert upload_resp.status_code == 201
        created = upload_resp.json()
        project_id = created["project_id"]
        assert created["name"] == "sample-react-app"
        assert created["source_type"] == "zip"
        assert created["summary"]["file_count"] == 2
        assert created["summary"]["skipped_noise_count"] == 2
        assert "React" in created["summary"]["detected_frameworks"]
        assert "Vite" in created["summary"]["detected_frameworks"]

        tree_resp = client.get(f"/api/projects/{project_id}/tree", headers=headers)
        assert tree_resp.status_code == 200
        assert tree_resp.json()["summary"]["file_count"] == 2

        file_resp = client.get(
            f"/api/projects/{project_id}/file",
            headers=headers,
            params={"path": "src/App.jsx"},
        )
        assert file_resp.status_code == 200
        file_body = file_resp.json()
        assert file_body["path"] == "src/App.jsx"
        assert file_body["language"] == "jsx"
        assert file_body["line_count"] == 3
        assert file_body["is_binary"] is False
        assert "return <h1>Hello</h1>;" in file_body["content"]

        delete_resp = client.delete(f"/api/projects/{project_id}", headers=headers)
        assert delete_resp.status_code == 200
        assert delete_resp.json()["deleted"] is True

        missing_resp = client.get(f"/api/projects/{project_id}/tree", headers=headers)
        assert missing_resp.status_code == 404


def test_individual_multi_file_upload() -> None:
    headers = _auth_headers()
    with TestClient(app) as client:
        response = client.post(
            "/api/projects/upload",
            headers=headers,
            data={"project_name": "fastapi-mini"},
            files=[
                ("files", ("main.py", b"from fastapi import FastAPI\napp = FastAPI()\n", "text/x-python")),
                ("files", ("requirements.txt", b"fastapi\nuvicorn\n", "text/plain")),
            ],
        )

        assert response.status_code == 201
        body = response.json()
        assert body["name"] == "fastapi-mini"
        assert body["source_type"] == "files"
        assert body["summary"]["file_count"] == 2
        assert "FastAPI" in body["summary"]["detected_frameworks"]

        file_resp = client.get(
            f"/api/projects/{body['project_id']}/file",
            headers=headers,
            params={"path": "main.py"},
        )
        assert file_resp.status_code == 200
        assert file_resp.json()["language"] == "python"


def test_malicious_zip_path_traversal_rejected(isolated_workspace_dir: Path) -> None:
    evil_zip = _make_zip_bytes(
        {
            "src/index.js": b"console.log('ok');\n",
            "../../evil.txt": b"pwned",
        }
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/upload",
            headers=_auth_headers(),
            files={"zip": ("evil.zip", evil_zip, "application/zip")},
        )

    assert response.status_code == 400
    body = response.json()
    assert body["status"] == "error"
    assert body["error"]["code"] == "bad_request"
    assert not (isolated_workspace_dir / "evil.txt").exists()
    assert list(isolated_workspace_dir.iterdir()) == []


def test_malicious_zip_symlink_rejected(isolated_workspace_dir: Path) -> None:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("leak_link")
        info.create_system = 3  # Unix
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/upload",
            headers=_auth_headers(),
            files={"zip": ("symlink.zip", buf.getvalue(), "application/zip")},
        )

    assert response.status_code == 400
    assert list(isolated_workspace_dir.iterdir()) == []


def test_file_endpoint_blocks_path_traversal() -> None:
    zip_bytes = _make_zip_bytes({"README.md": b"# Demo\n"})
    headers = _auth_headers()

    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("demo.zip", zip_bytes, "application/zip")},
        )
        assert upload_resp.status_code == 201
        project_id = upload_resp.json()["project_id"]

        for attempt in ("../../.env", "../meta.json", "/etc/passwd", "C:\\Windows\\win.ini"):
            resp = client.get(
                f"/api/projects/{project_id}/file",
                headers=headers,
                params={"path": attempt},
            )
            assert resp.status_code in (400, 403)
            assert resp.json()["status"] == "error"


def test_sensitive_env_file_is_flagged_while_env_example_is_allowed() -> None:
    zip_bytes = _make_zip_bytes(
        {
            ".env": b"SECRET_KEY=do_not_commit\n",
            ".env.example": b"SECRET_KEY=\n",
            "app.py": b"print('hello')\n",
        }
    )
    headers = _auth_headers()

    with TestClient(app) as client:
        response = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("env-check.zip", zip_bytes, "application/zip")},
        )
        assert response.status_code == 201
        body = response.json()
        warnings = body["summary"]["sensitive_warnings"]
        assert len(warnings) == 1
        assert warnings[0]["path"] == ".env"

        nodes_by_path = {node["path"]: node for node in body["tree"]}
        assert nodes_by_path[".env"]["is_sensitive"] is True
        assert nodes_by_path[".env.example"]["is_sensitive"] is False

        env_file_resp = client.get(
            f"/api/projects/{body['project_id']}/file",
            headers=headers,
            params={"path": ".env"},
        )
        assert env_file_resp.status_code == 200
        assert env_file_resp.json()["is_sensitive"] is True


def test_delete_workspace_and_reset_working_with_readonly_files_and_dirs(
    isolated_workspace_dir: Path,
) -> None:
    """Deleting a workspace or resetting working/ succeeds when files and nested dirs are ReadOnly."""
    from app.services.transform_service import apply_plan, reset_working

    zip_bytes = _make_zip_bytes(
        {
            "FocusLock/index.html": b"<!doctype html><html></html>\n",
            "FocusLock/nested/script.js": b"console.log('focus');\n",
            "FocusLock/style.css": b"body { color: #111; }\n",
        }
    )
    headers = _auth_headers()
    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("FocusLock.zip", zip_bytes, "application/zip")},
        )
        assert upload_resp.status_code == 201
        project_id = upload_resp.json()["project_id"]

        # Create working/ snapshot too and mark files + directories ReadOnly in both snapshots
        apply_plan(
            project_id,
            approved_operations=[
                {"old_path": "FocusLock/style.css", "new_path": "FocusLock/styles/style.css"}
            ],
            mode="organize",
        )
        ws_dir = isolated_workspace_dir / project_id
        for root, dirs, files in os.walk(ws_dir, topdown=False):
            for fname in files:
                os.chmod(Path(root) / fname, stat.S_IREAD)
            for dname in dirs:
                os.chmod(Path(root) / dname, stat.S_IREAD)

        # Reset working/ removes ReadOnly working files & directories while preserving original/
        reset_result = reset_working(project_id)
        assert reset_result["has_working_snapshot"] is False
        assert not (ws_dir / "working").exists()
        assert (ws_dir / "original" / "FocusLock" / "index.html").is_file()

        # Re-lock original/ dirs & root workspace_dir as ReadOnly, then delete via API
        os.chmod(ws_dir / "original" / "FocusLock", stat.S_IREAD)
        os.chmod(ws_dir / "original", stat.S_IREAD)
        os.chmod(ws_dir, stat.S_IREAD)

        delete_resp = client.delete(f"/api/projects/{project_id}", headers=headers)
        assert delete_resp.status_code == 200
        assert delete_resp.json()["deleted"] is True
        assert not ws_dir.exists()


def test_safe_remove_tree_handles_onedrive_reparse_point_and_transient_winerror5(
    isolated_workspace_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OneDrive cloud ReparsePoints are traversed cleanly and transient WinError 5 locks recover."""
    from app.services import workspace_service as ws_svc

    zip_bytes = _make_zip_bytes(
        {
            "FocusLock/index.html": b"<h1>Hi</h1>\n",
            "FocusLock/script.js": b"console.log(1);\n",
        }
    )
    headers = _auth_headers()
    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("FocusLock.zip", zip_bytes, "application/zip")},
        )
        assert upload_resp.status_code == 201
        project_id = upload_resp.json()["project_id"]

    ws_dir = isolated_workspace_dir / project_id
    focus_dir = ws_dir / "original" / "FocusLock"
    for item in (focus_dir / "index.html", focus_dir / "script.js", focus_dir):
        os.chmod(item, stat.S_IREAD)

    real_lstat = os.lstat

    class FakeCloudStat:
        def __init__(self, wrapped: os.stat_result) -> None:
            self._wrapped = wrapped
            self.st_mode = wrapped.st_mode
            self.st_file_attributes = (
                getattr(wrapped, "st_file_attributes", 0)
                | getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
                | getattr(stat, "FILE_ATTRIBUTE_READONLY", 0x0001)
            )
            # Microsoft IO_REPARSE_TAG_CLOUD_1 (bit 29 == 0 -> not a name surrogate)
            self.st_reparse_tag = 0x9000101A

    def cloud_lstat(path, *args, **kwargs):
        res = real_lstat(path, *args, **kwargs)
        if Path(path) == focus_dir:
            return FakeCloudStat(res)  # type: ignore[return-value]
        return res

    rmdir_attempts: dict[str, int] = {}
    real_rmdir = os.rmdir

    def transient_winerror5_rmdir(path) -> None:
        key = str(path)
        rmdir_attempts[key] = rmdir_attempts.get(key, 0) + 1
        if Path(path) == focus_dir and rmdir_attempts[key] == 1:
            err = PermissionError(13, "Access is denied", key)
            err.winerror = 5
            raise err
        real_rmdir(path)

    monkeypatch.setattr(ws_svc.os, "lstat", cloud_lstat)
    monkeypatch.setattr(ws_svc.os, "rmdir", transient_winerror5_rmdir)
    monkeypatch.setattr(ws_svc.time, "sleep", lambda _s: None)

    result = ws_svc.delete_workspace(project_id)
    assert result["deleted"] is True
    assert not ws_dir.exists()
    assert rmdir_attempts[str(focus_dir)] == 2


def test_safe_remove_tree_blocks_traversal_and_never_follows_junction_reparse_points(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Path traversal is blocked and name-surrogate reparse points never recurse or chmod targets."""
    from app.services import workspace_service as ws_svc

    allowed_root = tmp_path / "workspaces"
    allowed_root.mkdir()
    outside_dir = tmp_path / "outside_important"
    outside_dir.mkdir()
    outside_file = outside_dir / "keep.txt"
    outside_file.write_text("must remain intact", encoding="utf-8")

    # 1. Path traversal / equal root rejection even with ignore_errors=True
    with pytest.raises(HTTPException) as exc_escape:
        ws_svc.safe_remove_tree(outside_dir, allowed_root=allowed_root, ignore_errors=True)
    assert exc_escape.value.status_code == 400
    assert outside_file.is_file()

    with pytest.raises(HTTPException) as exc_root:
        ws_svc.safe_remove_tree(allowed_root, allowed_root=allowed_root, ignore_errors=True)
    assert exc_root.value.status_code == 400

    # 2. Root symlink / junction reparse point rejection
    ws_dir = allowed_root / "11111111-1111-4111-8111-111111111111"
    ws_dir.mkdir()
    real_lstat = os.lstat

    class FakeJunctionStat:
        def __init__(self, wrapped: os.stat_result) -> None:
            self.st_mode = (wrapped.st_mode & ~0o170000) | stat.S_IFDIR
            self.st_file_attributes = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
            self.st_reparse_tag = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)

    monkeypatch.setattr(
        ws_svc.os,
        "lstat",
        lambda p, *a, **kw: FakeJunctionStat(real_lstat(p)) if Path(p) == ws_dir else real_lstat(p),
    )
    with pytest.raises(HTTPException) as exc_junction_root:
        ws_svc.safe_remove_tree(ws_dir, allowed_root=allowed_root, ignore_errors=True)
    assert exc_junction_root.value.status_code == 400
    assert outside_file.is_file()

    # 3. Inner name-surrogate junction entry unlinks/rmdirs only itself without chmod or descending
    junction_child = ws_dir / "escape_junction"
    junction_child.mkdir()
    (junction_child / "nested_ignored.txt").write_text("target placeholder", encoding="utf-8")
    (ws_dir / "normal.txt").write_text("ok", encoding="utf-8")

    chmod_calls: list[Path] = []
    unlinked_or_rmdired_junction: list[Path] = []
    real_chmod = os.chmod
    real_unlink = os.unlink
    real_rmdir = os.rmdir

    def tracked_chmod(path, mode) -> None:
        chmod_calls.append(Path(path))
        real_chmod(path, mode)

    def junction_lstat(path, *args, **kwargs):
        res = real_lstat(path, *args, **kwargs)
        if Path(path) == junction_child:
            return FakeJunctionStat(res)  # type: ignore[return-value]
        return res

    def junction_unlink(path) -> None:
        if Path(path) == junction_child:
            raise PermissionError("simulated Windows directory junction requires rmdir")
        real_unlink(path)

    def junction_rmdir(path) -> None:
        p = Path(path)
        if p == junction_child:
            # Verify fallback removes only the junction without scanning nested children
            unlinked_or_rmdired_junction.append(p)
            real_chmod(p / "nested_ignored.txt", stat.S_IWRITE | stat.S_IREAD)
            real_unlink(p / "nested_ignored.txt")
        real_rmdir(path)

    monkeypatch.setattr(ws_svc.os, "lstat", junction_lstat)
    monkeypatch.setattr(ws_svc.os, "chmod", tracked_chmod)
    monkeypatch.setattr(ws_svc.os, "unlink", junction_unlink)
    monkeypatch.setattr(ws_svc.os, "rmdir", junction_rmdir)

    assert ws_svc.safe_remove_tree(ws_dir, allowed_root=allowed_root) is True
    assert junction_child in unlinked_or_rmdired_junction
    assert junction_child not in chmod_calls
    assert outside_dir not in chmod_calls
    assert outside_file.is_file()
