"""Runs the API and the built website together, for the public demo container."""

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.main import app

WEB = Path(__file__).parent / "web"

app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def website(path: str) -> FileResponse:
    """React handles every page address, so all of them get the same file."""
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")
    # Without this, browsers keep an old page that points to files the next release removes.
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
