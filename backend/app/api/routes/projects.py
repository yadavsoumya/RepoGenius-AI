"""Project upload, listing, repository tree, file content, and workspace management routes."""

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from app.core.auth import AuthenticatedUser, get_current_user, verify_project_ownership
from app.core.config import get_settings
from app.schemas.project import (
    DeleteProjectResponse,
    ImportGithubRequest,
    ProjectFileResponse,
    ProjectListResponse,
    ProjectTreeResponse,
)
from app.services.github_import import fetch_github_archive
from app.services.supabase_service import list_user_projects
from app.services.workspace_service import (
    _get_workspaces_root,
    create_workspace_from_upload,
    delete_workspace,
    get_workspace_tree,
    list_guest_projects,
    read_workspace_file,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get(
    "",
    response_model=ProjectListResponse,
    summary="List authenticated user's saved projects",
)
def get_user_projects(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ProjectListResponse:
    """Return projects owned strictly by the authenticated user (or isolated temporary guest projects)."""
    if current_user.is_guest:
        return ProjectListResponse.model_validate(list_guest_projects(current_user.id))
    result = list_user_projects(current_user.id, _get_workspaces_root())
    return ProjectListResponse.model_validate(result)


@router.post(
    "/upload",
    response_model=ProjectTreeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a ZIP archive or multiple source files",
)
async def upload_project(
    zip: UploadFile | None = File(default=None),
    files: list[UploadFile] = File(default_factory=list),
    project_name: str | None = Form(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ProjectTreeResponse:
    """Safely extract or save uploaded project files bound to the authenticated owner."""
    result = await create_workspace_from_upload(
        zip_file=zip,
        files=files,
        project_name=project_name,
        user_id=current_user.id,
        is_guest=current_user.is_guest,
    )
    return ProjectTreeResponse.model_validate(result)


@router.post(
    "/import-github",
    response_model=ProjectTreeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import a public GitHub repository by URL",
)
async def import_github_project(
    payload: ImportGithubRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ProjectTreeResponse:
    """Download the default branch and pass it through the same checks as an uploaded ZIP."""
    settings = get_settings()
    max_mb = settings.GUEST_MAX_UPLOAD_MB if current_user.is_guest else settings.MAX_UPLOAD_MB
    repo, archive = await fetch_github_archive(payload.url, max_mb * 1024 * 1024)
    result = await create_workspace_from_upload(
        zip_file=archive,
        files=[],
        project_name=payload.project_name or repo,
        user_id=current_user.id,
        is_guest=current_user.is_guest,
    )
    return ProjectTreeResponse.model_validate(result)


@router.get(
    "/{project_id}/tree",
    response_model=ProjectTreeResponse,
    summary="Get project metadata and folder tree",
)
def get_project_tree(
    project_id: str,
    snapshot: Literal["auto", "original", "working"] = Query(default="auto"),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ProjectTreeResponse:
    """Return stored workspace metadata and nested tree for the project owner."""
    verify_project_ownership(project_id, current_user)
    result = get_workspace_tree(project_id, snapshot=snapshot)
    return ProjectTreeResponse.model_validate(result)


@router.get(
    "/{project_id}/file",
    response_model=ProjectFileResponse,
    summary="Read a single file inside the workspace safely",
)
def get_project_file(
    project_id: str,
    path: str = Query(..., min_length=1, description="Relative path inside the project."),
    snapshot: Literal["auto", "original", "working"] = Query(default="auto"),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ProjectFileResponse:
    """Validate ownership and path containment and return UTF-8 source text."""
    verify_project_ownership(project_id, current_user)
    result = read_workspace_file(project_id, path, snapshot=snapshot)
    return ProjectFileResponse.model_validate(result)


@router.delete(
    "/{project_id}",
    response_model=DeleteProjectResponse,
    summary="Delete a temporary workspace",
)
def remove_project(
    project_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> DeleteProjectResponse:
    """Remove all files for the specified workspace owned by current_user."""
    verify_project_ownership(project_id, current_user)
    result = delete_workspace(project_id, user_id=current_user.id, is_guest=current_user.is_guest)
    return DeleteProjectResponse.model_validate(result)
