"""Download a public GitHub repository archive so it can go through the normal ZIP ingestion checks."""

from io import BytesIO
import re

from fastapi import HTTPException, UploadFile
import httpx

_ARCHIVE_URL = "https://codeload.github.com/{owner}/{repo}/zip/HEAD"
_REPO_URL = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/"
    r"(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)


def parse_github_url(url: str) -> tuple[str, str]:
    """Return (owner, repo). Only github.com repository URLs are accepted."""
    match = _REPO_URL.match(url.strip())
    if not match or match["repo"] in {".", ".."}:
        raise HTTPException(
            status_code=400,
            detail="Enter a repository URL like https://github.com/owner/repo.",
        )
    return match["owner"], match["repo"]


async def fetch_github_archive(url: str, max_bytes: int) -> tuple[str, UploadFile]:
    """Download the default branch as a ZIP, stopping as soon as it passes max_bytes."""
    owner, repo = parse_github_url(url)
    data = bytearray()
    try:
        # Redirects stay off so the server can only ever contact codeload.github.com.
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            async with client.stream("GET", _ARCHIVE_URL.format(owner=owner, repo=repo)) as response:
                if response.status_code == 404:
                    raise HTTPException(
                        status_code=404,
                        detail="Repository not found. Check the URL and make sure it is public.",
                    )
                if response.status_code != 200:
                    raise HTTPException(
                        status_code=502,
                        detail=f"GitHub could not provide this repository (status {response.status_code}).",
                    )
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > max_bytes:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Repository is larger than the {max_bytes // (1024 * 1024)} MB limit.",
                        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Could not reach GitHub. Please try again.") from exc
    return repo, UploadFile(file=BytesIO(bytes(data)), filename=f"{repo}.zip")
