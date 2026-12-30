"""Security (authentication + cross-user ownership) and clean ZIP export tests."""

from __future__ import annotations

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

TEST_JWT_SECRET = "phase5-test-jwt-secret-key-at-least-32-bytes"
USER_A_ID = "11111111-1111-4111-8111-111111111111"
USER_B_ID = "22222222-2222-4222-8222-222222222222"


def _auth_headers(user_id: str, email: str = "dev@example.com") -> dict[str, str]:
    payload = {
        "sub": user_id,
        "email": email,
        "role": "authenticated",
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
    }
    token = jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")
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
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def test_unauthenticated_requests_return_401() -> None:
    zip_bytes = _make_zip_bytes({"app.py": b"print('hi')\n"})
    headers_a = _auth_headers(USER_A_ID, "a@example.com")

    with TestClient(app) as client:
        created = client.post(
            "/api/projects/upload",
            headers=headers_a,
            files={"zip": ("auth-check.zip", zip_bytes, "application/zip")},
        )
        assert created.status_code == 201
        project_id = created.json()["project_id"]

        protected_calls = [
            ("GET", "/api/projects"),
            ("POST", "/api/projects/upload"),
            ("GET", f"/api/projects/{project_id}/tree"),
            ("GET", f"/api/projects/{project_id}/file?path=app.py"),
            ("DELETE", f"/api/projects/{project_id}"),
            ("POST", f"/api/projects/{project_id}/analyze"),
            ("GET", f"/api/projects/{project_id}/dependencies"),
            ("GET", f"/api/projects/{project_id}/understanding"),
            ("POST", f"/api/projects/{project_id}/explain-file"),
            ("POST", f"/api/projects/{project_id}/organize/plan"),
            ("POST", f"/api/projects/{project_id}/organize/apply"),
            ("POST", f"/api/projects/{project_id}/reconstruct/plan"),
            ("POST", f"/api/projects/{project_id}/reconstruct/apply"),
            ("GET", f"/api/projects/{project_id}/diff"),
            ("POST", f"/api/projects/{project_id}/reset-working"),
            ("GET", f"/api/projects/{project_id}/export"),
        ]

        for method, path in protected_calls:
            resp = client.request(method, path)
            assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}"
            assert resp.json()["error"]["code"] == "unauthorized"

        invalid_token_resp = client.get(
            "/api/projects",
            headers={"Authorization": "Bearer not-a-valid-jwt"},
        )
        assert invalid_token_resp.status_code == 401


def test_cross_user_access_blocked_with_403_and_project_list_isolated() -> None:
    zip_a = _make_zip_bytes({"main.py": b"def owner():\n    return 'A'\n"})
    zip_b = _make_zip_bytes({"index.js": b"export const owner = 'B';\n"})
    headers_a = _auth_headers(USER_A_ID, "a@example.com")
    headers_b = _auth_headers(USER_B_ID, "b@example.com")

    with TestClient(app) as client:
        upload_a = client.post(
            "/api/projects/upload",
            headers=headers_a,
            files={"zip": ("repo-a.zip", zip_a, "application/zip")},
        )
        assert upload_a.status_code == 201
        project_a_id = upload_a.json()["project_id"]

        upload_b = client.post(
            "/api/projects/upload",
            headers=headers_b,
            files={"zip": ("repo-b.zip", zip_b, "application/zip")},
        )
        assert upload_b.status_code == 201
        project_b_id = upload_b.json()["project_id"]

        # List isolation: User A sees only Repo A; User B sees only Repo B
        list_a = client.get("/api/projects", headers=headers_a).json()["projects"]
        list_b = client.get("/api/projects", headers=headers_b).json()["projects"]
        assert [item["project_id"] for item in list_a] == [project_a_id]
        assert [item["project_id"] for item in list_b] == [project_b_id]

        # Cross-user access: User B cannot touch User A's project
        cross_calls = [
            ("GET", f"/api/projects/{project_a_id}/tree", None),
            ("GET", f"/api/projects/{project_a_id}/file?path=main.py", None),
            ("POST", f"/api/projects/{project_a_id}/analyze", None),
            ("GET", f"/api/projects/{project_a_id}/dependencies", None),
            ("GET", f"/api/projects/{project_a_id}/understanding", None),
            ("POST", f"/api/projects/{project_a_id}/explain-file", {"path": "main.py"}),
            ("POST", f"/api/projects/{project_a_id}/organize/plan", None),
            (
                "POST",
                f"/api/projects/{project_a_id}/organize/apply",
                {"operations": [{"old_path": "main.py", "new_path": "src/main.py"}]},
            ),
            ("POST", f"/api/projects/{project_a_id}/reconstruct/plan", None),
            (
                "POST",
                f"/api/projects/{project_a_id}/reconstruct/apply",
                {"operations": [{"old_path": "main.py", "new_path": "src/main.py"}]},
            ),
            ("GET", f"/api/projects/{project_a_id}/diff", None),
            ("POST", f"/api/projects/{project_a_id}/reset-working", None),
            ("GET", f"/api/projects/{project_a_id}/export", None),
            ("DELETE", f"/api/projects/{project_a_id}", None),
        ]

        for method, url, payload in cross_calls:
            resp = client.request(method, url, headers=headers_b, json=payload)
            assert resp.status_code == 403, f"Cross-user {method} {url} gave {resp.status_code}"
            assert resp.json()["error"]["code"] == "forbidden"


def test_export_zip_uses_working_excludes_metadata_and_toggles_report() -> None:
    zip_bytes = _make_zip_bytes(
        {
            "src/app.js": b"import { formatName } from './format';\nconsole.log(formatName('ok'));\n",
            "src/format.js": b"export function formatName(v) {\n  return v.trim();\n}\n",
            ".env": b"TOP_SECRET_VALUE=should_not_leak_into_report\n",
        }
    )
    headers_a = _auth_headers(USER_A_ID, "a@example.com")

    with TestClient(app) as client:
        upload = client.post(
            "/api/projects/upload",
            headers=headers_a,
            files={"zip": ("export-demo.zip", zip_bytes, "application/zip")},
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        # Trigger dependency analysis + Organize apply so internal metadata & working/ exist
        assert client.post(f"/api/projects/{project_id}/analyze", headers=headers_a).status_code == 200
        apply_resp = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers_a,
            json={
                "operations": [
                    {
                        "id": "move-1",
                        "old_path": "src/format.js",
                        "new_path": "src/utils/format.js",
                        "reason": "Group utilities",
                    }
                ]
            },
        )
        assert apply_resp.status_code == 200

        # 1. Export without REPOGENIUS_REPORT.md
        export_no_report = client.get(
            f"/api/projects/{project_id}/export",
            headers=headers_a,
            params={"include_report": "false"},
        )
        assert export_no_report.status_code == 200
        assert export_no_report.headers["content-type"] == "application/zip"

        with zipfile.ZipFile(BytesIO(export_no_report.content), "r") as zf:
            names = set(zf.namelist())
            assert "src/app.js" in names
            assert "src/utils/format.js" in names
            assert "src/format.js" not in names
            assert "REPOGENIUS_REPORT.md" not in names
            for internal in (
                "meta.json",
                "analysis_cache.json",
                "transform_state.json",
                "dependencies.json",
            ):
                assert internal not in names

            rewritten_app = zf.read("src/app.js").decode("utf-8")
            assert "./utils/format" in rewritten_app

        # 2. Export with REPOGENIUS_REPORT.md
        export_with_report = client.get(
            f"/api/projects/{project_id}/export",
            headers=headers_a,
            params={"include_report": "true"},
        )
        assert export_with_report.status_code == 200
        with zipfile.ZipFile(BytesIO(export_with_report.content), "r") as zf:
            names = set(zf.namelist())
            assert "REPOGENIUS_REPORT.md" in names
            report_text = zf.read("REPOGENIUS_REPORT.md").decode("utf-8")
            assert "export-demo" in report_text
            assert "src/format.js` -> `src/utils/format.js" in report_text
            assert "should_not_leak_into_report" not in report_text


def test_supabase_sync_storage_hydration_reset_and_cleanup(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Supabase sync wiring, working.zip packaging, Storage hydration, and Storage cleanup."""
    import shutil

    class FakeStorageBucket:
        def __init__(self, store: dict[str, bytes]) -> None:
            self.store = store

        def upload(self, path: str, file: bytes, file_options: dict | None = None) -> None:
            self.store[path] = file

        def download(self, path: str) -> bytes:
            return self.store[path]

        def list(self, prefix: str) -> list[dict]:
            norm = prefix.rstrip("/") + "/"
            names = sorted({k[len(norm) :].split("/", 1)[0] for k in self.store if k.startswith(norm)})
            return [{"name": n} for n in names]

        def remove(self, paths: list[str]) -> None:
            for p in paths:
                self.store.pop(p, None)

    class FakeStorageAPI:
        def __init__(self, buckets: dict[str, dict[str, bytes]]) -> None:
            self.buckets = buckets

        def from_(self, bucket: str) -> FakeStorageBucket:
            return FakeStorageBucket(self.buckets.setdefault(bucket, {}))

    class FakeResult:
        def __init__(self, data: list[dict]) -> None:
            self.data = data

    class FakeQuery:
        def __init__(self, rows: list[dict]) -> None:
            self.rows = rows
            self.filters: list[tuple[str, object]] = []
            self.op = "select"
            self.payload: object = None
            self.order_col: str | None = None
            self.order_desc = False
            self.limit_n: int | None = None

        def select(self, *_cols: str):
            self.op = "select"
            return self

        def upsert(self, row: dict):
            self.op = "upsert"
            self.payload = row
            return self

        def insert(self, rows: list[dict] | dict):
            self.op = "insert"
            self.payload = rows
            return self

        def update(self, fields: dict):
            self.op = "update"
            self.payload = fields
            return self

        def delete(self):
            self.op = "delete"
            return self

        def eq(self, col: str, val: object):
            self.filters.append((col, val))
            return self

        def order(self, col: str, desc: bool = False):
            self.order_col = col
            self.order_desc = desc
            return self

        def limit(self, n: int):
            self.limit_n = n
            return self

        def _matches(self, row: dict) -> bool:
            return all(row.get(k) == v for k, v in self.filters)

        def execute(self) -> FakeResult:
            if self.op == "upsert":
                row = dict(self.payload)  # type: ignore[arg-type]
                self.rows[:] = [r for r in self.rows if r.get("id") != row.get("id")]
                self.rows.append(row)
                return FakeResult([row])
            if self.op == "insert":
                items = self.payload if isinstance(self.payload, list) else [self.payload]
                inserted = [dict(item) for item in items]  # type: ignore[union-attr]
                self.rows.extend(inserted)
                return FakeResult(inserted)
            if self.op == "update":
                updated = []
                for row in self.rows:
                    if self._matches(row):
                        row.update(self.payload)  # type: ignore[arg-type]
                        updated.append(row)
                return FakeResult(updated)
            if self.op == "delete":
                kept = [r for r in self.rows if not self._matches(r)]
                self.rows[:] = kept
                return FakeResult([])
            matched = [r for r in self.rows if self._matches(r)]
            if self.order_col:
                matched.sort(key=lambda r: str(r.get(self.order_col) or ""), reverse=self.order_desc)
            if self.limit_n is not None:
                matched = matched[: self.limit_n]
            return FakeResult(matched)

    class FakeAdminClient:
        def __init__(self) -> None:
            self.tables: dict[str, list[dict]] = {}
            self.buckets: dict[str, dict[str, bytes]] = {}
            self.storage = FakeStorageAPI(self.buckets)

        def table(self, name: str) -> FakeQuery:
            return FakeQuery(self.tables.setdefault(name, []))

    fake_client = FakeAdminClient()
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    get_settings.cache_clear()
    monkeypatch.setattr("app.services.supabase_service._get_admin_client", lambda: fake_client)

    headers_a = _auth_headers(USER_A_ID, "a@example.com")
    with TestClient(app) as client:
        # 1. Multi-file upload packages original.zip into repo-uploads & records SHA-256 content_hash
        upload = client.post(
            "/api/projects/upload",
            headers=headers_a,
            data={"project_name": "multi-sync"},
            files=[
                ("files", ("main.py", b"from . import helper\n", "text/x-python")),
                ("files", ("helper.py", b"def run():\n    return 1\n", "text/x-python")),
            ],
        )
        assert upload.status_code == 201
        project_id = upload.json()["project_id"]

        orig_key = f"{USER_A_ID}/{project_id}/original.zip"
        assert orig_key in fake_client.buckets["repo-uploads"]
        orig_rows = [
            r for r in fake_client.tables["project_files"] if r["snapshot_type"] == "original"
        ]
        assert len(orig_rows) == 2
        assert all(isinstance(r["content_hash"], str) and len(r["content_hash"]) == 64 for r in orig_rows)

        # 2. Applying Reconstruct syncs working.zip, working project_files, status, & dependency_edges
        apply_resp = client.post(
            f"/api/projects/{project_id}/reconstruct/apply",
            headers=headers_a,
            json={"operations": [{"old_path": "helper.py", "new_path": "core/helper.py"}]},
        )
        assert apply_resp.status_code == 200

        work_key = f"{USER_A_ID}/{project_id}/working.zip"
        assert work_key in fake_client.buckets["repo-exports"]
        assert fake_client.tables["projects"][0]["status"] == "transformed"
        assert fake_client.tables["projects"][0]["working_storage_path"] == f"repo-exports/{work_key}"
        work_rows = [
            r for r in fake_client.tables["project_files"] if r["snapshot_type"] == "working"
        ]
        assert {r["path"] for r in work_rows} == {"main.py", "core/helper.py"}
        assert any(e["target_path"] == "core/helper.py" for e in fake_client.tables["dependency_edges"])

        # 3. Deleting local temp workspace hydrates seamlessly from Supabase Storage on next request
        shutil.rmtree(isolated_env / project_id)
        assert not (isolated_env / project_id).exists()
        hydrated_tree = client.get(f"/api/projects/{project_id}/tree", headers=headers_a)
        assert hydrated_tree.status_code == 200
        assert hydrated_tree.json()["has_working_snapshot"] is True
        assert hydrated_tree.json()["transform_mode"] == "reconstruct"

        # 4. Resetting working deletes working files/zip, logs 'reconstruct' reset, and restores original edges
        reset_resp = client.post(f"/api/projects/{project_id}/reset-working", headers=headers_a)
        assert reset_resp.status_code == 200
        assert work_key not in fake_client.buckets["repo-exports"]
        assert fake_client.tables["projects"][0]["status"] == "ready"
        assert fake_client.tables["projects"][0]["working_storage_path"] is None
        assert not [r for r in fake_client.tables["project_files"] if r["snapshot_type"] == "working"]
        assert fake_client.tables["transform_plans"][-1]["status"] == "reset"
        assert fake_client.tables["transform_plans"][-1]["mode"] == "reconstruct"
        assert any(e["target_path"] == "helper.py" for e in fake_client.tables["dependency_edges"])

        # 5. Deleting workspace works even if local folder is absent and clears DB + Storage buckets
        shutil.rmtree(isolated_env / project_id)
        del_resp = client.delete(f"/api/projects/{project_id}", headers=headers_a)
        assert del_resp.status_code == 200
        assert fake_client.tables["projects"] == []
        assert orig_key not in fake_client.buckets["repo-uploads"]


def test_supabase_upload_order_rollback_and_42501_diagnostics(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify parent project row precedes files/storage, 42501 surfaces safely, and failures roll back."""
    from postgrest.exceptions import APIError

    events: list[str] = []

    class OrderedFakeStorageBucket:
        def __init__(self, store: dict[str, bytes], fail_upload: bool) -> None:
            self.store = store
            self.fail_upload = fail_upload

        def upload(self, path: str, file: bytes, file_options: dict | None = None) -> None:
            events.append("storage:upload")
            if self.fail_upload:
                raise RuntimeError("Storage upload simulated failure with sb_secret_SHOULD_REDACT")
            self.store[path] = file

        def list(self, prefix: str) -> list[dict]:
            norm = prefix.rstrip("/") + "/"
            names = sorted({k[len(norm) :].split("/", 1)[0] for k in self.store if k.startswith(norm)})
            return [{"name": n} for n in names]

        def remove(self, paths: list[str]) -> None:
            events.append("storage:remove")
            for p in paths:
                self.store.pop(p, None)

    class OrderedFakeQuery:
        def __init__(self, table_name: str, client_ref) -> None:
            self.table_name = table_name
            self.client_ref = client_ref
            self.rows = client_ref.tables.setdefault(table_name, [])
            self.filters: list[tuple[str, object]] = []
            self.op = "select"
            self.payload: object = None

        def select(self, *_cols: str):
            self.op = "select"
            return self

        def upsert(self, row: dict):
            self.op = "upsert"
            self.payload = row
            return self

        def insert(self, rows: list[dict] | dict):
            self.op = "insert"
            self.payload = rows
            return self

        def update(self, fields: dict):
            self.op = "update"
            self.payload = fields
            return self

        def delete(self):
            self.op = "delete"
            return self

        def eq(self, col: str, val: object):
            self.filters.append((col, val))
            return self

        def execute(self):
            events.append(f"{self.table_name}:{self.op}")
            if self.table_name == "project_files" and self.op == "insert" and self.client_ref.fail_files_42501:
                raise APIError(
                    {
                        "message": "permission denied for table project_files",
                        "code": "42501",
                        "hint": "GRANT INSERT ON public.project_files TO service_role",
                        "details": None,
                    }
                )
            if self.op == "upsert":
                row = dict(self.payload)
                self.rows[:] = [r for r in self.rows if r.get("id") != row.get("id")]
                self.rows.append(row)
                return type("Res", (), {"data": [row]})()
            if self.op == "insert":
                items = self.payload if isinstance(self.payload, list) else [self.payload]
                self.rows.extend(dict(item) for item in items)
                return type("Res", (), {"data": list(items)})()
            if self.op == "update":
                updated = []
                for row in self.rows:
                    if all(row.get(k) == v for k, v in self.filters):
                        row.update(self.payload)
                        updated.append(row)
                return type("Res", (), {"data": updated})()
            if self.op == "delete":
                if self.table_name == "projects":
                    deleted_ids = {
                        r["id"] for r in self.rows if all(r.get(k) == v for k, v in self.filters)
                    }
                    if deleted_ids:
                        self.client_ref.tables["project_files"] = [
                            pf
                            for pf in self.client_ref.tables.get("project_files", [])
                            if pf.get("project_id") not in deleted_ids
                        ]
                self.rows[:] = [r for r in self.rows if not all(r.get(k) == v for k, v in self.filters)]
                return type("Res", (), {"data": []})()
            return type("Res", (), {"data": list(self.rows)})()

    class OrderedFakeClient:
        def __init__(self, fail_files_42501: bool = False, fail_storage: bool = False) -> None:
            self.tables: dict[str, list[dict]] = {}
            self.buckets: dict[str, dict[str, bytes]] = {}
            self.fail_files_42501 = fail_files_42501
            self.fail_storage = fail_storage
            client_self = self

            class _Storage:
                def from_(self, bucket: str):
                    return OrderedFakeStorageBucket(
                        client_self.buckets.setdefault(bucket, {}),
                        fail_upload=client_self.fail_storage and bucket == "repo-uploads",
                    )

            self.storage = _Storage()

        def table(self, name: str):
            return OrderedFakeQuery(name, self)

    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb_secret_test_value_1234567890")
    get_settings.cache_clear()
    headers_a = _auth_headers(USER_A_ID, "a@example.com")
    zip_bytes = _make_zip_bytes({"app.py": b"print('ok')\n"})

    # 1. Verify happy path ordering: projects:upsert -> project_files -> storage:upload -> projects:update
    ok_client = OrderedFakeClient()
    monkeypatch.setattr("app.services.supabase_service._get_admin_client", lambda: ok_client)
    with TestClient(app) as client:
        resp = client.post(
            "/api/projects/upload",
            headers=headers_a,
            files={"zip": ("order-test.zip", zip_bytes, "application/zip")},
        )
        assert resp.status_code == 201

    assert events.index("projects:upsert") < events.index("project_files:insert")
    assert events.index("project_files:insert") < events.index("storage:upload")
    assert events.index("storage:upload") < events.index("projects:update")
    assert ok_client.tables["projects"][0]["status"] == "ready"
    assert ok_client.tables["projects"][0]["original_storage_path"].startswith("repo-uploads/")

    # 2. Verify 42501 on project_files rolls back partial projects row + local workspace and surfaces 42501 safely
    events.clear()
    err_client = OrderedFakeClient(fail_files_42501=True)
    monkeypatch.setattr("app.services.supabase_service._get_admin_client", lambda: err_client)
    with TestClient(app) as client:
        fail_resp = client.post(
            "/api/projects/upload",
            headers=headers_a,
            files={"zip": ("perm-fail.zip", zip_bytes, "application/zip")},
        )
        assert fail_resp.status_code == 502
        msg = fail_resp.json()["error"]["message"]
        assert "42501" in msg
        assert "sb_secret_" not in msg
        assert err_client.tables["projects"] == []
        assert err_client.buckets.get("repo-uploads", {}) == {}
        # Verify the just-created local temp workspace was rolled back (only the previous upload remains)
        assert len(list(isolated_env.iterdir())) == 1

    # 3. Verify storage upload failure rolls back BOTH projects & project_files and local temp folder
    storage_err_client = OrderedFakeClient(fail_storage=True)
    monkeypatch.setattr("app.services.supabase_service._get_admin_client", lambda: storage_err_client)
    with TestClient(app) as client:
        fail_storage_resp = client.post(
            "/api/projects/upload",
            headers=headers_a,
            files={"zip": ("storage-fail.zip", zip_bytes, "application/zip")},
        )
        assert fail_storage_resp.status_code == 502
        assert "sb_secret_" not in fail_storage_resp.text
        assert storage_err_client.tables["projects"] == []
        assert storage_err_client.tables["project_files"] == []
        assert len(list(isolated_env.iterdir())) == 1


def test_delete_consistency_with_readonly_local_and_supabase_errors(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explicit DELETE preserves local+Supabase consistency on ReadOnly files and remote errors."""
    import os
    import stat

    class CleanupFakeBucket:
        def __init__(self, store: dict[str, bytes], state: dict[str, bool], bucket_name: str) -> None:
            self.store = store
            self.state = state
            self.bucket_name = bucket_name

        def upload(self, path: str, file: bytes, file_options: dict | None = None) -> None:
            self.store[path] = file

        def download(self, path: str) -> bytes:
            return self.store[path]

        def list(self, prefix: str) -> list[dict]:
            norm = prefix.rstrip("/") + "/"
            names = sorted({k[len(norm) :].split("/", 1)[0] for k in self.store if k.startswith(norm)})
            return [{"name": n} for n in names]

        def remove(self, paths: list[str]) -> None:
            if self.state["fail_storage"] and self.bucket_name == "repo-uploads":
                raise RuntimeError("Simulated storage delete error")
            for p in paths:
                self.store.pop(p, None)

    class CleanupFakeQuery:
        def __init__(self, table_name: str, client_ref) -> None:
            self.table_name = table_name
            self.client_ref = client_ref
            self.rows = client_ref.tables.setdefault(table_name, [])
            self.filters: list[tuple[str, object]] = []
            self.op = "select"
            self.payload: object = None

        def select(self, *_cols: str):
            self.op = "select"
            return self

        def upsert(self, row: dict):
            self.op = "upsert"
            self.payload = row
            return self

        def insert(self, rows: list[dict] | dict):
            self.op = "insert"
            self.payload = rows
            return self

        def update(self, fields: dict):
            self.op = "update"
            self.payload = fields
            return self

        def delete(self):
            self.op = "delete"
            return self

        def eq(self, col: str, val: object):
            self.filters.append((col, val))
            return self

        def order(self, *_args, **_kwargs):
            return self

        def limit(self, _n: int):
            return self

        def execute(self):
            if self.op == "upsert":
                row = dict(self.payload)  # type: ignore[arg-type]
                self.rows[:] = [r for r in self.rows if r.get("id") != row.get("id")]
                self.rows.append(row)
                return type("Res", (), {"data": [row]})()
            if self.op == "insert":
                items = self.payload if isinstance(self.payload, list) else [self.payload]
                self.rows.extend(dict(item) for item in items)
                return type("Res", (), {"data": list(items)})()
            if self.op == "update":
                updated = []
                for row in self.rows:
                    if all(row.get(k) == v for k, v in self.filters):
                        row.update(self.payload)  # type: ignore[arg-type]
                        updated.append(row)
                return type("Res", (), {"data": updated})()
            if self.op == "delete":
                if self.table_name == "projects":
                    deleted_ids = {
                        r["id"] for r in self.rows if all(r.get(k) == v for k, v in self.filters)
                    }
                    if deleted_ids:
                        self.client_ref.tables["project_files"] = [
                            pf
                            for pf in self.client_ref.tables.get("project_files", [])
                            if pf.get("project_id") not in deleted_ids
                        ]
                self.rows[:] = [r for r in self.rows if not all(r.get(k) == v for k, v in self.filters)]
                return type("Res", (), {"data": []})()
            matched = [r for r in self.rows if all(r.get(k) == v for k, v in self.filters)]
            return type("Res", (), {"data": matched})()

    class CleanupFakeClient:
        def __init__(self) -> None:
            self.tables: dict[str, list[dict]] = {}
            self.buckets: dict[str, dict[str, bytes]] = {}
            self.state = {"fail_storage": False}
            client_self = self

            class _Storage:
                def from_(self, bucket: str):
                    return CleanupFakeBucket(
                        client_self.buckets.setdefault(bucket, {}),
                        client_self.state,
                        bucket,
                    )

            self.storage = _Storage()

        def table(self, name: str):
            return CleanupFakeQuery(name, self)

    fake_client = CleanupFakeClient()
    monkeypatch.setenv("SUPABASE_URL", "https://example-project.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-role-key")
    get_settings.cache_clear()
    monkeypatch.setattr("app.services.supabase_service._get_admin_client", lambda: fake_client)

    headers_a = _auth_headers(USER_A_ID, "a@example.com")
    zip_bytes = _make_zip_bytes(
        {
            "FocusLock/index.html": b"<!doctype html>\n",
            "FocusLock/script.js": b"console.log('ok');\n",
        }
    )

    with TestClient(app) as client:
        upload_resp = client.post(
            "/api/projects/upload",
            headers=headers_a,
            files={"zip": ("FocusLock.zip", zip_bytes, "application/zip")},
        )
        assert upload_resp.status_code == 201
        project_id = upload_resp.json()["project_id"]

        apply_resp = client.post(
            f"/api/projects/{project_id}/organize/apply",
            headers=headers_a,
            json={"operations": [{"old_path": "FocusLock/script.js", "new_path": "FocusLock/js/script.js"}]},
        )
        assert apply_resp.status_code == 200

        ws_dir = isolated_env / project_id
        for root, dirs, files in os.walk(ws_dir, topdown=False):
            for fname in files:
                os.chmod(Path(root) / fname, stat.S_IREAD)
            for dname in dirs:
                os.chmod(Path(root) / dname, stat.S_IREAD)

        # 1. If local deletion raises PermissionError, Supabase rows and Storage remain untouched
        from app.services import workspace_service as ws_svc

        real_safe_remove = ws_svc.safe_remove_tree

        def failing_local_remove(*_args, **_kwargs):
            raise PermissionError("simulated hard external lock")

        monkeypatch.setattr(ws_svc, "safe_remove_tree", failing_local_remove)
        fail_local = client.delete(f"/api/projects/{project_id}", headers=headers_a)
        assert fail_local.status_code == 500
        assert len(fake_client.tables["projects"]) == 1
        assert f"{USER_A_ID}/{project_id}/original.zip" in fake_client.buckets["repo-uploads"]
        assert f"{USER_A_ID}/{project_id}/working.zip" in fake_client.buckets["repo-exports"]

        # 2. Restore local safe_remove_tree (clears ReadOnly) but fail Supabase Storage delete -> surfaces 502 and keeps DB row for retry
        monkeypatch.setattr(ws_svc, "safe_remove_tree", real_safe_remove)
        fake_client.state["fail_storage"] = True
        fail_remote = client.delete(f"/api/projects/{project_id}", headers=headers_a)
        assert fail_remote.status_code == 502
        assert not ws_dir.exists()
        assert len(fake_client.tables["projects"]) == 1

        # 3. Retry after remote recovery deletes remaining DB row and Storage cleanly
        fake_client.state["fail_storage"] = False
        retry_ok = client.delete(f"/api/projects/{project_id}", headers=headers_a)
        assert retry_ok.status_code == 200
        assert retry_ok.json()["deleted"] is True
        assert fake_client.tables["projects"] == []
        assert fake_client.tables["project_files"] == []
        assert fake_client.buckets.get("repo-uploads", {}) == {}
        assert fake_client.buckets.get("repo-exports", {}) == {}
