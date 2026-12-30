"""Repository ZIP export endpoint protected by authentication and project ownership."""

from io import BytesIO

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.core.auth import (
    AuthenticatedUser,
    require_registered_user,
    verify_project_ownership,
)
from app.services.export_service import build_export_zip

router = APIRouter(prefix="/projects", tags=["export"])


@router.get(
    "/{project_id}/export",
    summary="Download clean repository ZIP (working/ if present else original/)",
)
def export_project_zip(
    project_id: str,
    include_report: bool = Query(default=True),
    current_user: AuthenticatedUser = Depends(require_registered_user),
) -> StreamingResponse:
    """Export project files cleanly without internal metadata files."""
    verify_project_ownership(project_id, current_user)
    zip_bytes, filename = build_export_zip(
        project_id=project_id,
        include_report=include_report,
        user_id=current_user.id,
    )
    return StreamingResponse(
        BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
