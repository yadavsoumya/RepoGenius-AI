"""Code intelligence, dependency graph, and Gemini AI analysis endpoints."""

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import AuthenticatedUser, get_current_user, verify_project_ownership
from app.core.config import get_settings
from app.schemas.analysis import (
    AnalyzeProjectResponse,
    DependencyGraphResponse,
    ExplainFileRequest,
    ExplainFileResponse,
    ProjectUnderstandingResponse,
)
from app.schemas.claims import ClaimReportResponse
from app.services.claim_service import get_or_generate_claim_report
from app.services.dependency_service import (
    analyze_project_dependencies,
    get_project_dependencies,
)
from app.services.gemini_service import (
    explain_workspace_file,
    get_or_generate_project_understanding,
)
from app.services.supabase_service import save_ai_analysis, save_dependency_edges

router = APIRouter(prefix="/projects", tags=["analysis"])


@router.post(
    "/{project_id}/analyze",
    response_model=AnalyzeProjectResponse,
    summary="Run Tree-sitter dependency analysis and optional Gemini project overview",
)
def analyze_project(
    project_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AnalyzeProjectResponse:
    """Compute AST dependencies immediately; generate Gemini overview if configured."""
    verify_project_ownership(project_id, current_user)
    dependencies = analyze_project_dependencies(project_id)
    if not current_user.is_guest:
        save_dependency_edges(project_id, dependencies.get("edges", []))
    settings = get_settings()

    if not settings.is_gemini_configured:
        return AnalyzeProjectResponse(
            project_id=dependencies["project_id"],
            dependencies=DependencyGraphResponse.model_validate(dependencies),
            ai_status="unconfigured",
            ai_message=(
                "Gemini API key is not configured. Add GEMINI_API_KEY in backend/.env "
                "to enable AI architecture understanding."
            ),
            understanding=None,
            model=None,
            cached=False,
        )

    try:
        understanding_result = get_or_generate_project_understanding(
            project_id,
            rate_limit_guest_id=current_user.id if current_user.is_guest else None,
        )
        if not current_user.is_guest:
            save_ai_analysis(
                project_id=project_id,
                analysis_type="project_understanding",
                result=understanding_result["understanding"],
            )
        return AnalyzeProjectResponse(
            project_id=dependencies["project_id"],
            dependencies=DependencyGraphResponse.model_validate(dependencies),
            ai_status="ready",
            ai_message=None,
            understanding=understanding_result["understanding"],
            model=understanding_result["model"],
            cached=understanding_result["cached"],
        )
    except HTTPException as exc:
        return AnalyzeProjectResponse(
            project_id=dependencies["project_id"],
            dependencies=DependencyGraphResponse.model_validate(dependencies),
            ai_status="rate_limited" if exc.status_code == 429 else "error",
            ai_message=str(exc.detail),
            understanding=None,
            model=None,
            cached=False,
        )


@router.get(
    "/{project_id}/dependencies",
    response_model=DependencyGraphResponse,
    summary="Get Tree-sitter AST dependency graph",
)
def read_dependencies(
    project_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> DependencyGraphResponse:
    """Return resolved imports, reverse dependents, cycles, entry points, and orphans."""
    verify_project_ownership(project_id, current_user)
    result = get_project_dependencies(project_id)
    return DependencyGraphResponse.model_validate(result)


@router.get(
    "/{project_id}/understanding",
    response_model=ProjectUnderstandingResponse,
    summary="Get or generate Gemini project architecture understanding",
)
def read_understanding(
    project_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ProjectUnderstandingResponse:
    """Return cached or freshly generated Gemini architecture summary (503 if key missing)."""
    verify_project_ownership(project_id, current_user)
    result = get_or_generate_project_understanding(
        project_id,
        rate_limit_guest_id=current_user.id if current_user.is_guest else None,
    )
    if not current_user.is_guest:
        save_ai_analysis(
            project_id=project_id,
            analysis_type="project_understanding",
            result=result["understanding"],
        )
    return ProjectUnderstandingResponse.model_validate(result)


@router.post(
    "/{project_id}/explain-file",
    response_model=ExplainFileResponse,
    summary="Explain a single source file using Gemini AI and Tree-sitter context",
)
def explain_file_route(
    project_id: str,
    payload: ExplainFileRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ExplainFileResponse:
    """Return cached or fresh Gemini explanation for a safe non-sensitive file."""
    verify_project_ownership(project_id, current_user)
    result = explain_workspace_file(
        project_id,
        payload.path,
        snapshot=payload.snapshot,
        rate_limit_guest_id=current_user.id if current_user.is_guest else None,
    )
    if not current_user.is_guest:
        save_ai_analysis(
            project_id=project_id,
            analysis_type="file_explanation",
            result=result["explanation"],
            file_path=result["path"],
            content_hash=result["sha256"],
        )
    return ExplainFileResponse.model_validate(result)


@router.post(
    "/{project_id}/claims",
    response_model=ClaimReportResponse,
    summary="Check README claims against the code, with line-level evidence",
)
def check_readme_claims(
    project_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimReportResponse:
    """Return a cached or fresh claim report (503 if the Gemini key is missing)."""
    verify_project_ownership(project_id, current_user)
    result = get_or_generate_claim_report(
        project_id,
        rate_limit_guest_id=current_user.id if current_user.is_guest else None,
    )
    return ClaimReportResponse.model_validate(result)
