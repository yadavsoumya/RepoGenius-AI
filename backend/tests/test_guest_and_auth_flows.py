"""Security, isolation, resource limit, and rate-limit tests for Guest Mode."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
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
from app.schemas.analysis import FileExplanationData, ProjectUnderstandingData  # noqa: E402
from app.services.guest_rate_limit import reset_guest_rate_limits  # noqa: E402

TEST_JWT_SECRET = "guest-isolation-test-jwt-secret-32-bytes"
USER_A_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def _registered_headers(user_id: str = USER_A_ID) -> dict[str, str]:
    token = jwt.encode(
        {
            "sub": user_id,
            "email": "user@example.com",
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
def isolated_guest_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolate temp storage, JWT secrets, and in-memory rate limits per test."""
    monkeypatch.setenv("TEMP_WORKSPACE_DIR", str(tmp_path))
    monkeypatch.setenv("SUPABASE_JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setenv("GUEST_SESSION_SECRET", "guest-dedicated-secret-test-32-bytes")
    monkeypatch.setenv("GUEST_MAX_UPLOAD_MB", "1")
    monkeypatch.setenv("GUEST_MAX_FILE_COUNT", "4")
    monkeypatch.setenv("GUEST_MAX_PROJECTS_PER_SESSION", "2")
    monkeypatch.setenv("GUEST_AI_MAX_REQUESTS", "3")
    monkeypatch.setenv("GUEST_AI_WINDOW_SECONDS", "3600")
    monkeypatch.setenv("GUEST_SESSION_TTL_MINUTES", "60")
    get_settings.cache_clear()
    reset_guest_rate_limits()
    yield tmp_path
    reset_guest_rate_limits()
    get_settings.cache_clear()


def test_guest_session_upload_explore_isolation_and_gating(
    isolated_guest_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guests get isolated temp uploads & exploration while isolation and signup gates hold strictly."""
    supabase_calls: list[str] = []
    monkeypatch.setattr(
        "app.services.supabase_service.save_project_record",
        lambda **_kw: supabase_calls.append("save_project_record"),
    )
    monkeypatch.setattr(
        "app.services.supabase_service.get_project_record",
        lambda _pid: supabase_calls.append("get_project_record") or None,
    )

    sample_zip = _make_zip_bytes(
        {
            "app.py": b"from helper import greet\n\ndef main():\n    return greet()\n",
            "helper.py": b"def greet():\n    return 'hi'\n",
        }
    )

    with TestClient(app) as client:
        # 1. Start two separate guest sessions and one registered session
        g1_resp = client.post("/api/auth/guest")
        g2_resp = client.post("/api/auth/guest")
        assert g1_resp.status_code == 200
        assert g2_resp.status_code == 200
        g1_data = g1_resp.json()
        assert g1_data["limits"]["max_upload_mb"] == 1
        assert g1_data["limits"]["max_file_count"] == 4
        assert g1_data["limits"]["ai_max_requests"] == 3

        g1_headers = {"Authorization": f"Bearer {g1_data['guest_token']}"}
        g2_headers = {"Authorization": f"Bearer {g2_resp.json()['guest_token']}"}
        reg_headers = _registered_headers()

        # 2. Guest 1 uploads valid project -> stored under _guests/, NEVER persisted to Supabase
        up1 = client.post(
            "/api/projects/upload",
            headers=g1_headers,
            files={"zip": ("guest-demo.zip", sample_zip, "application/zip")},
        )
        assert up1.status_code == 201
        g1_proj = up1.json()
        g1_pid = g1_proj["project_id"]
        assert g1_proj["is_guest"] is True
        assert g1_proj["expires_at"]
        assert (isolated_guest_env / "_guests" / g1_pid / "meta.json").is_file()
        assert not (isolated_guest_env / g1_pid).exists()
        assert supabase_calls == []

        # 3. Guest can browse tree, read file, and run Tree-sitter dependency analysis
        assert client.get(f"/api/projects/{g1_pid}/tree", headers=g1_headers).status_code == 200
        file_resp = client.get(
            f"/api/projects/{g1_pid}/file",
            headers=g1_headers,
            params={"path": "app.py"},
        )
        assert file_resp.status_code == 200
        assert "greet()" in file_resp.json()["content"]

        deps_resp = client.get(f"/api/projects/{g1_pid}/dependencies", headers=g1_headers)
        assert deps_resp.status_code == 200
        assert any(
            edge["source"] == "app.py" and edge["target"] == "helper.py"
            for edge in deps_resp.json()["edges"]
        )

        # 4. Guest list is isolated strictly to Guest 1
        list_g1 = client.get("/api/projects", headers=g1_headers)
        assert list_g1.status_code == 200
        assert list_g1.json()["persistence"] == "guest"
        assert [p["project_id"] for p in list_g1.json()["projects"]] == [g1_pid]

        list_g2 = client.get("/api/projects", headers=g2_headers)
        assert list_g2.status_code == 200
        assert list_g2.json()["projects"] == []

        # 5. Cross-guest isolation: Guest 2 cannot inspect, explain, or delete Guest 1's workspace
        assert client.get(f"/api/projects/{g1_pid}/tree", headers=g2_headers).status_code == 403
        assert (
            client.get(
                f"/api/projects/{g1_pid}/file",
                headers=g2_headers,
                params={"path": "app.py"},
            ).status_code
            == 403
        )
        assert client.delete(f"/api/projects/{g1_pid}", headers=g2_headers).status_code == 403

        # 6. Registered user uploads normal project -> completely isolated from guests
        reg_up = client.post(
            "/api/projects/upload",
            headers=reg_headers,
            files={"zip": ("reg-demo.zip", sample_zip, "application/zip")},
        )
        assert reg_up.status_code == 201
        reg_pid = reg_up.json()["project_id"]
        assert (isolated_guest_env / reg_pid / "meta.json").is_file()

        # Registered user list never sees guest workspace; Guest never queries Supabase or sees registered project
        reg_list = client.get("/api/projects", headers=reg_headers)
        assert [p["project_id"] for p in reg_list.json()["projects"]] == [reg_pid]

        supabase_calls.clear()
        assert client.get(f"/api/projects/{reg_pid}/tree", headers=g1_headers).status_code == 404
        assert supabase_calls == []

        assert client.get(f"/api/projects/{g1_pid}/tree", headers=reg_headers).status_code == 404

        # 7. Advanced features strictly require signup (HTTP 403)
        for method, endpoint, body in (
            ("post", f"/api/projects/{g1_pid}/organize/plan", None),
            (
                "post",
                f"/api/projects/{g1_pid}/organize/apply",
                {"operations": [{"old_path": "helper.py", "new_path": "src/helper.py"}]},
            ),
            ("post", f"/api/projects/{g1_pid}/reconstruct/plan", None),
            (
                "post",
                f"/api/projects/{g1_pid}/reconstruct/apply",
                {"operations": [{"old_path": "helper.py", "new_path": "src/helper.py"}]},
            ),
            ("get", f"/api/projects/{g1_pid}/diff", None),
            ("post", f"/api/projects/{g1_pid}/reset-working", None),
            ("get", f"/api/projects/{g1_pid}/export", None),
        ):
            resp = getattr(client, method)(endpoint, headers=g1_headers, json=body) if body else getattr(client, method)(endpoint, headers=g1_headers)
            assert resp.status_code == 403, f"Expected 403 for {method} {endpoint}, got {resp.status_code}"

        # 8. Guest can delete their own temporary workspace cleanly
        assert client.delete(f"/api/projects/{g1_pid}", headers=g1_headers).status_code == 200
        assert not (isolated_guest_env / "_guests" / g1_pid).exists()


def test_guest_upload_limits_and_expiry_cleanup(isolated_guest_env: Path) -> None:
    """Enforce file count limit, upload size limit, max projects/session, and TTL expiration."""
    with TestClient(app) as client:
        guest_data = client.post("/api/auth/guest").json()
        headers = {"Authorization": f"Bearer {guest_data['guest_token']}"}

        # 1. File count limit (max 4 in test fixture)
        too_many_zip = _make_zip_bytes({f"f{i}.py": b"x = 1\n" for i in range(5)})
        over_count = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("many.zip", too_many_zip, "application/zip")},
        )
        assert over_count.status_code == 400
        assert "4" in over_count.json()["error"]["message"]

        # 2. Byte size limit (max 1 MB in test fixture -> send >1 MB single file)
        oversized_file = b"a" * (1024 * 1024 + 512)
        over_size = client.post(
            "/api/projects/upload",
            headers=headers,
            data={"project_name": "too-big"},
            files=[("files", ("big.py", oversized_file, "text/plain"))],
        )
        assert over_size.status_code == 400

        # 3. Max active projects per session (max 2 in test fixture)
        small_zip = _make_zip_bytes({"a.py": b"x = 1\n"})
        p1 = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("one.zip", small_zip, "application/zip")},
        )
        p2 = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("two.zip", small_zip, "application/zip")},
        )
        p3 = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("three.zip", small_zip, "application/zip")},
        )
        assert p1.status_code == 201
        assert p2.status_code == 201
        assert p3.status_code == 429

        # 4. Expired workspace metadata triggers automatic purge on access
        pid1 = p1.json()["project_id"]
        meta_path = isolated_guest_env / "_guests" / pid1 / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        meta_path.write_text(json.dumps(meta), encoding="utf-8")

        expired_tree = client.get(f"/api/projects/{pid1}/tree", headers=headers)
        assert expired_tree.status_code == 404
        assert not (isolated_guest_env / "_guests" / pid1).exists()


def test_guest_ai_rate_limit_and_token_tampering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enforce server-side guest AI rate limits while caching repeats and blocking forged tokens."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-configured-key-for-rate-limit-test")
    get_settings.cache_clear()

    ai_calls = {"file": 0, "overview": 0}

    def fake_explain_file(**_kwargs) -> FileExplanationData:
        ai_calls["file"] += 1
        return FileExplanationData(
            role="Module",
            summary="Explains code cleanly.",
            responsibilities=["Runs logic"],
            connections=[],
            improvement_hints=[],
        )

    def fake_understand_project(**_kwargs) -> ProjectUnderstandingData:
        ai_calls["overview"] += 1
        return ProjectUnderstandingData(
            architecture_summary="Simple modular Python repo.",
            detected_stack=["Python"],
            key_flows=["Entry runs helper"],
            entry_points=["a.py"],
            structural_weak_spots=[],
        )

    monkeypatch.setattr("app.services.gemini_service.explain_file", fake_explain_file)
    monkeypatch.setattr("app.services.gemini_service.understand_project", fake_understand_project)

    sample_zip = _make_zip_bytes(
        {
            "a.py": b"print('a')\n",
            "b.py": b"print('b')\n",
            "c.py": b"print('c')\n",
            "d.py": b"print('d')\n",
        }
    )

    with TestClient(app) as client:
        # Forged guest token using SUPABASE_JWT_SECRET or wrong secret must fail with 401
        forged_guest = jwt.encode(
            {
                "sub": "guest:forged",
                "role": "guest",
                "iss": "repogenius-guest",
                "exp": datetime.now(timezone.utc) + timedelta(hours=1),
            },
            TEST_JWT_SECRET,
            algorithm="HS256",
        )
        assert (
            client.get("/api/projects", headers={"Authorization": f"Bearer {forged_guest}"}).status_code
            == 401
        )

        # Valid guest token + quota = 3 uncached AI requests
        guest_token = client.post("/api/auth/guest").json()["guest_token"]
        headers = {"Authorization": f"Bearer {guest_token}"}

        up = client.post(
            "/api/projects/upload",
            headers=headers,
            files={"zip": ("ai-limit.zip", sample_zip, "application/zip")},
        )
        assert up.status_code == 201
        pid = up.json()["project_id"]

        # Call #1: analyze -> overview consumes 1st AI quota
        an1 = client.post(f"/api/projects/{pid}/analyze", headers=headers)
        assert an1.status_code == 200
        assert an1.json()["ai_status"] == "ready"

        # Call #2 & #3: explain a.py and b.py consume quota 2 and 3
        ex_a = client.post(f"/api/projects/{pid}/explain-file", headers=headers, json={"path": "a.py"})
        ex_b = client.post(f"/api/projects/{pid}/explain-file", headers=headers, json={"path": "b.py"})
        assert ex_a.status_code == 200
        assert ex_b.status_code == 200

        # Cached repeat of a.py STILL succeeds without burning extra AI call
        ex_a_cached = client.post(
            f"/api/projects/{pid}/explain-file",
            headers=headers,
            json={"path": "a.py"},
        )
        assert ex_a_cached.status_code == 200
        assert ex_a_cached.json()["cached"] is True

        # Status reflects 3/3 used, 0 remaining
        status_resp = client.get("/api/auth/guest/status", headers=headers)
        assert status_resp.status_code == 200
        assert status_resp.json()["ai_used"] == 3
        assert status_resp.json()["ai_remaining"] == 0

        # Call #4 (uncached c.py) hits server-side HTTP 429 rate limit
        ex_c = client.post(f"/api/projects/{pid}/explain-file", headers=headers, json={"path": "c.py"})
        assert ex_c.status_code == 429
        assert "rate limit" in ex_c.json()["error"]["message"].lower()
        assert ai_calls == {"file": 2, "overview": 1}
