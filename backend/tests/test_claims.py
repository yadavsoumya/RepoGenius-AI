"""Tests for GitHub import and README claim checking (Gemini and GitHub are faked)."""

from io import BytesIO
import zipfile

from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import get_settings
from app.main import app
from app.schemas.claims import ExtractedClaim, ExtractedClaims, ModelFindings
from app.services import claim_service, github_import
from app.services.claim_service import (
    build_chunks,
    check_claims,
    locate_quote,
    resolve_path,
    retrieve,
    tokenize,
)
from app.services.github_import import fetch_github_archive, parse_github_url
from test_code_intelligence import _auth_headers, _make_zip_bytes, isolated_env  # noqa: F401

AUTH = "public class AuthFilter {\n\n    boolean check(String token) {\n        return jwt.verify(token);\n    }\n}\n"


@pytest.mark.parametrize(
    "url",
    ["https://github.com/a-b/my.repo", "github.com/a-b/my.repo.git", "http://www.github.com/a-b/my.repo/"],
)
def test_github_url_accepts_repositories(url):
    assert parse_github_url(url) == ("a-b", "my.repo")


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.com/a/b",
        "https://github.com.evil.com/a/b",
        "https://github.com@evil.com/a/b",
        "https://github.com/a",
        "https://github.com/a/..",
        "https://github.com/a/b/../../c",
        "https://github.com/a/b?x=1",
        "file:///etc/passwd",
    ],
)
def test_github_url_rejects_everything_else(url):
    with pytest.raises(HTTPException) as err:
        parse_github_url(url)
    assert err.value.status_code == 400


@pytest.mark.parametrize(
    ("response", "status"),
    [
        (httpx.Response(404), 404),
        (httpx.Response(302, headers={"location": "http://169.254.169.254/"}), 502),
        (httpx.Response(200, content=b"x" * 50), 400),
    ],
)
def test_github_download_failures(monkeypatch, response, status):
    import asyncio

    real = httpx.AsyncClient
    monkeypatch.setattr(
        github_import.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(lambda _request: response), **kw),
    )
    with pytest.raises(HTTPException) as err:
        asyncio.run(fetch_github_archive("github.com/a/b", max_bytes=10))
    assert err.value.status_code == status


def test_tokenize_splits_identifiers():
    assert {"jwtauthfilter", "jwt", "auth", "filter"} <= set(tokenize("JWTAuthFilter"))
    assert {"rate", "limit"} <= set(tokenize("rate_limit"))


def test_retrieve_ranks_related_code_first():
    chunks = build_chunks({"Cart.java": "class Cart { int total; }", "AuthFilter.java": AUTH})
    assert retrieve(chunks, "JWT authentication token")[0].path == "AuthFilter.java"
    assert retrieve(chunks, "kubernetes") == []


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("return jwt.verify(token);", (4, 4)),
        ("boolean check(String token) {\n  return jwt.verify(token);", (3, 4)),
        ("public class AuthFilter {\nboolean check(String token) {", (1, 3)),  # blank line skipped
        ("return jwt.verify(other);", None),
        ("}", None),
        ("", None),
    ],
)
def test_locate_quote(quote, expected):
    assert locate_quote(AUTH, quote) == expected


def test_resolve_path_restores_archive_folder_only_when_unambiguous():
    files = {"repo-HEAD/src/a.py": "", "repo-HEAD/x/b.py": "", "repo-HEAD/y/b.py": ""}
    assert resolve_path(files, "repo-HEAD/src/a.py") == "repo-HEAD/src/a.py"
    assert resolve_path(files, "src/a.py") == "repo-HEAD/src/a.py"
    assert resolve_path(files, "b.py") is None
    assert resolve_path(files, "") is None


def _finding(claim_id, verdict, path="AuthFilter.java", quote="return jwt.verify(token);", **extra):
    return {
        "claim_id": claim_id,
        "verdict": verdict,
        "explanation": "x",
        "evidence": [{"path": path, "quote": quote}] if quote else [],
        **extra,
    }


def test_invented_evidence_is_removed_and_verdict_downgraded(monkeypatch):
    answers = ModelFindings.model_validate(
        {
            "findings": [
                _finding(0, "verified"),
                _finding(1, "verified", quote="rateLimiter.acquire();"),
                _finding(2, "contradicted", path="Missing.java"),
                _finding(3, "not_found", quote="", fix="Add tests", impact="low", effort="low"),
                _finding(4, "partly_true", fix="Check expiry", impact="high", effort="high"),
                _finding(99, "verified"),
            ]
        }
    )
    monkeypatch.setattr(claim_service, "_generate_structured", lambda _p, _s: answers)
    report = check_claims({"AuthFilter.java": AUTH}, [ExtractedClaim(claim=f"c{i}") for i in range(6)])

    assert [f.verdict for f in report.findings] == [
        "verified",
        "not_enough_evidence",
        "not_enough_evidence",
        "not_found",
        "partly_true",
        "not_enough_evidence",
    ]
    assert report.findings[0].evidence[0].start_line == 4
    assert report.rejected_citations == 2
    assert report.top_fixes == [4, 3]


@pytest.mark.parametrize("second", ["quote", "error", "other verdict"])
def test_answers_without_proof_get_one_more_try(monkeypatch, second):
    asked = []

    def fake_judge(claims, _chunks, _file_list):
        asked.append([claim_id for claim_id, _claim in claims])
        if len(asked) == 1:
            return ModelFindings.model_validate(
                {"findings": [_finding(0, "verified"), _finding(1, "verified", quote="")]}
            )
        if second == "error":
            raise HTTPException(status_code=502, detail="x")
        return ModelFindings.model_validate({"findings": [_finding(1, "verified" if second == "quote" else "contradicted")]})

    monkeypatch.setattr(claim_service, "_judge", fake_judge)
    report = check_claims({"AuthFilter.java": AUTH}, [ExtractedClaim(claim="a"), ExtractedClaim(claim="b")])
    assert asked == [[0, 1], [1]]
    assert [f.verdict for f in report.findings] == [
        "verified",
        "verified" if second == "quote" else "not_enough_evidence",
    ]


def test_import_check_and_cache_through_the_api(monkeypatch):
    archive = _make_zip_bytes(
        {
            "shop-HEAD/README.md": b"# Shop\nLogin uses JWT.\n",
            "shop-HEAD/AuthFilter.java": AUTH.encode(),
            "shop-HEAD/.env": b"SECRET_TOKEN=do-not-send\n",
        }
    )

    async def fake_fetch(_url, _max):
        return "shop", UploadFile(file=BytesIO(archive), filename="shop.zip")

    prompts = []

    def fake_gemini(prompt, schema):
        prompts.append(prompt)
        if schema is ExtractedClaims:
            return ExtractedClaims(claims=[ExtractedClaim(claim="Login uses JWT", search_terms=["jwt"])])
        return ModelFindings.model_validate(
            {"findings": [_finding(0, "verified", path="shop-HEAD/AuthFilter.java")]}
        )

    monkeypatch.setattr("app.api.routes.projects.fetch_github_archive", fake_fetch)
    monkeypatch.setattr(claim_service, "_generate_structured", fake_gemini)
    with TestClient(app) as client:
        headers = _auth_headers()
        created = client.post(
            "/api/projects/import-github", headers=headers, json={"url": "github.com/a/shop"}
        )
        assert created.status_code == 201, created.text
        assert created.json()["name"] == "shop"
        url = f"/api/projects/{created.json()['project_id']}/claims"

        assert client.post(url, headers=headers).status_code == 503  # no key configured
        monkeypatch.setenv("GEMINI_API_KEY", "test")
        get_settings.cache_clear()

        first = client.post(url, headers=headers).json()
        assert first["cached"] is False
        assert first["report"]["findings"][0]["evidence"][0]["start_line"] == 4
        assert client.post(url, headers=headers).json()["cached"] is True
        assert client.post(url).status_code == 401
    assert len(prompts) == 2
    assert not any("do-not-send" in p for p in prompts)
