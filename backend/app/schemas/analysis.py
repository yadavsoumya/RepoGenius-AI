"""Pydantic schemas for AST code intelligence, dependency graphs, and Gemini AI insights."""

from typing import Literal

from pydantic import BaseModel, Field


class ParsedFileInfo(BaseModel):
    """Tree-sitter AST summary for a single repository file."""

    path: str
    language: str
    parsed: bool
    reason: str | None = None
    imports: list[str] = Field(default_factory=list)
    exports: list[str] = Field(default_factory=list)
    functions: list[str] = Field(default_factory=list)
    classes: list[str] = Field(default_factory=list)


class DependencyEdge(BaseModel):
    """Directed internal dependency edge from source file to target file."""

    source: str
    target: str
    raw_import: str


class HubFileItem(BaseModel):
    """File ranked by total internal import/importer connections."""

    path: str
    imports_count: int
    imported_by_count: int
    total_degree: int


class FileDependencySummary(BaseModel):
    """Resolved internal imports and reverse importers for a file."""

    path: str
    language: str
    parsed: bool
    imports: list[str] = Field(default_factory=list)
    imported_by: list[str] = Field(default_factory=list)
    external_imports: list[str] = Field(default_factory=list)


class DependencyGraphResponse(BaseModel):
    """Full repository dependency analysis payload."""

    project_id: str
    parsed_file_count: int
    unparsed_file_count: int
    edges: list[DependencyEdge] = Field(default_factory=list)
    files: dict[str, FileDependencySummary] = Field(default_factory=dict)
    entry_points: list[str] = Field(default_factory=list)
    orphan_files: list[str] = Field(default_factory=list)
    hub_files: list[HubFileItem] = Field(default_factory=list)
    circular_dependencies: list[list[str]] = Field(default_factory=list)
    parsed_details: dict[str, ParsedFileInfo] = Field(default_factory=dict)


class ProjectUnderstandingData(BaseModel):
    """Structured Gemini architecture understanding response."""

    architecture_summary: str = Field(description="Concise overview of how the codebase is structured.")
    detected_stack: list[str] = Field(default_factory=list, description="Confirmed languages, frameworks, and tools.")
    key_flows: list[str] = Field(default_factory=list, description="Primary execution or data flows across modules.")
    entry_points: list[str] = Field(default_factory=list, description="Likely starting files or entry points.")
    structural_weak_spots: list[str] = Field(
        default_factory=list,
        description="Observed structural risks such as cycles, orphans, missing docs/config, or tight coupling.",
    )


class ProjectUnderstandingResponse(BaseModel):
    """API response wrapper for project understanding."""

    project_id: str
    model: str
    cached: bool = False
    understanding: ProjectUnderstandingData


class ExplainFileRequest(BaseModel):
    """Request body for explaining a single workspace file."""

    path: str = Field(..., min_length=1)
    snapshot: Literal["auto", "original", "working"] = "auto"


class FileExplanationData(BaseModel):
    """Structured Gemini explanation for a single source file."""

    role: str = Field(description="Short title summarizing the file's role in the project.")
    summary: str = Field(description="Plain-language explanation of what this file does.")
    responsibilities: list[str] = Field(
        default_factory=list,
        description="Key responsibilities handled by this file.",
    )
    connections: list[str] = Field(
        default_factory=list,
        description="How this file connects with imports, callers, or surrounding modules.",
    )
    improvement_hints: list[str] = Field(
        default_factory=list,
        description="Actionable maintainability, clarity, or safety suggestions.",
    )


class ExplainFileResponse(BaseModel):
    """API response wrapper for single-file Gemini explanation."""

    project_id: str
    path: str
    model: str
    cached: bool = False
    sha256: str
    explanation: FileExplanationData


class AnalyzeProjectResponse(BaseModel):
    """Combined Phase 3 analysis trigger response."""

    project_id: str
    dependencies: DependencyGraphResponse
    ai_status: Literal["ready", "unconfigured", "rate_limited", "error"]
    ai_message: str | None = None
    understanding: ProjectUnderstandingData | None = None
    model: str | None = None
    cached: bool = False
