"""Pydantic schemas for Organize and Reconstruct planning, apply, diff, and snapshot reset."""

from typing import Literal

from pydantic import BaseModel, Field


class ProposedMoveOperation(BaseModel):
    """Single proposed file move/reorganization operation."""

    id: str
    old_path: str
    new_path: str
    reason: str
    risk_level: Literal["low", "medium", "high"] = "low"


class OrganizePlanPayload(BaseModel):
    """Structured Gemini output for Organize Mode."""

    summary: str
    operations: list[ProposedMoveOperation] = Field(default_factory=list)


class FileSplitRecommendation(BaseModel):
    """Advisory code-split, cycle-breaking, or cleanup suggestion (never auto-applied)."""

    target_path: str
    title: str
    rationale: str
    priority: Literal["low", "medium", "high"] = "medium"


class ReconstructPlanPayload(BaseModel):
    """Structured Gemini output for Reconstruct Mode."""

    rationale: str
    operations: list[ProposedMoveOperation] = Field(default_factory=list)
    recommendations: list[FileSplitRecommendation] = Field(default_factory=list)


class ImportRewritePreview(BaseModel):
    """Preview of an import statement rewrite caused by approved/proposed moves."""

    file_path: str
    old_import: str
    new_import: str
    target_old_path: str
    target_new_path: str


class EnrichedMoveOperation(ProposedMoveOperation):
    """Proposed move enriched with computed import rewrite previews and conflict warnings."""

    affected_importers: list[str] = Field(default_factory=list)
    conflict_warning: str | None = None


class OrganizePlanResponse(BaseModel):
    """API response for POST /organize/plan."""

    project_id: str
    model: str
    summary: str
    operations: list[EnrichedMoveOperation] = Field(default_factory=list)
    import_rewrites_preview: list[ImportRewritePreview] = Field(default_factory=list)
    rejected_suggestions: list[str] = Field(default_factory=list)


class ReconstructPlanResponse(BaseModel):
    """API response for POST /reconstruct/plan."""

    project_id: str
    model: str
    rationale: str
    operations: list[EnrichedMoveOperation] = Field(default_factory=list)
    recommendations: list[FileSplitRecommendation] = Field(default_factory=list)
    import_rewrites_preview: list[ImportRewritePreview] = Field(default_factory=list)
    rejected_suggestions: list[str] = Field(default_factory=list)


class ApprovedMoveInput(BaseModel):
    """User-approved move operation sent to /apply."""

    id: str | None = None
    old_path: str = Field(..., min_length=1)
    new_path: str = Field(..., min_length=1)
    reason: str = ""


class ApplyPlanRequest(BaseModel):
    """Explicit user approval payload for /organize/apply or /reconstruct/apply."""

    operations: list[ApprovedMoveInput] = Field(..., min_length=1)


class FileDiffEntry(BaseModel):
    """Single moved or modified file diff comparing original/ against working/."""

    old_path: str
    new_path: str
    change_type: Literal["moved", "modified", "moved_and_modified"]
    rewritten_imports: list[ImportRewritePreview] = Field(default_factory=list)
    unified_diff: str = ""


class ProjectDiffResponse(BaseModel):
    """Full diff view comparing original/ vs working/ snapshots."""

    project_id: str
    has_working_snapshot: bool
    mode: Literal["organize", "reconstruct"] | None = None
    applied_at: str | None = None
    moved_count: int = 0
    modified_count: int = 0
    import_rewrites_count: int = 0
    files: list[FileDiffEntry] = Field(default_factory=list)


class ApplyPlanResponse(BaseModel):
    """Response returned after applying approved moves to working/."""

    project_id: str
    mode: Literal["organize", "reconstruct"]
    has_working_snapshot: bool = True
    applied_moves_count: int
    rewritten_files_count: int
    diff: ProjectDiffResponse


class ResetWorkingResponse(BaseModel):
    """Confirmation after deleting working/ snapshot."""

    status: Literal["ok"] = "ok"
    project_id: str
    has_working_snapshot: bool = False
