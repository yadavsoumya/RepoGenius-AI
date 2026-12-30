"""Pydantic response schemas for workspace upload, tree, and file preview endpoints."""

from typing import Literal

from pydantic import BaseModel, Field


class LanguageStat(BaseModel):
    """Count of kept files per detected language."""

    language: str
    file_count: int


class SensitiveFileWarning(BaseModel):
    """Security notice for sensitive credential/env files present in an upload."""

    path: str
    reason: str


class ProjectSummary(BaseModel):
    """Aggregate project scan statistics."""

    file_count: int
    total_bytes: int
    skipped_noise_count: int
    detected_languages: list[LanguageStat] = Field(default_factory=list)
    detected_frameworks: list[str] = Field(default_factory=list)
    sensitive_warnings: list[SensitiveFileWarning] = Field(default_factory=list)


class TreeNode(BaseModel):
    """Recursive directory/file tree node."""

    name: str
    path: str
    type: Literal["folder", "file"]
    size_bytes: int | None = None
    language: str | None = None
    is_sensitive: bool = False
    file_count: int | None = None
    children: list["TreeNode"] | None = None


TreeNode.model_rebuild()


class ProjectTreeResponse(BaseModel):
    """Workspace metadata and nested repository tree."""

    project_id: str
    name: str
    source_type: Literal["zip", "files"]
    created_at: str
    active_snapshot: Literal["original", "working"] = "original"
    has_working_snapshot: bool = False
    transform_mode: Literal["organize", "reconstruct"] | None = None
    is_guest: bool = False
    expires_at: str | None = None
    summary: ProjectSummary
    tree: list[TreeNode]


class ProjectFileResponse(BaseModel):
    """Safe read-only file content response."""

    project_id: str
    path: str
    name: str
    language: str
    size_bytes: int
    line_count: int
    is_binary: bool
    is_sensitive: bool
    encoding: str
    content: str


class DeleteProjectResponse(BaseModel):
    """Confirmation payload after workspace deletion."""

    status: Literal["ok"] = "ok"
    project_id: str
    deleted: bool = True


class SavedProjectItem(BaseModel):
    """Summary entry for an authenticated user's saved projects list."""

    project_id: str
    name: str
    status: str = "ready"
    file_count: int = 0
    detected_stack: dict = Field(default_factory=dict)
    created_at: str | None = None
    updated_at: str | None = None


class ProjectListResponse(BaseModel):
    """Authenticated user's saved projects list response."""

    persistence: Literal["supabase", "local", "guest"]
    projects: list[SavedProjectItem] = Field(default_factory=list)


class ImportGithubRequest(BaseModel):
    """Request body for importing a public GitHub repository."""

    url: str = Field(..., min_length=1, max_length=300)
    project_name: str | None = Field(default=None, max_length=80)
