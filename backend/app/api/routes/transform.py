"""API routes for Organize Mode, Reconstruct Mode, working diffs, and snapshot resets."""

from fastapi import APIRouter, Depends

from app.core.auth import (
    AuthenticatedUser,
    require_registered_user,
    verify_project_ownership,
)
from app.schemas.transform import (
    ApplyPlanRequest,
    ApplyPlanResponse,
    OrganizePlanResponse,
    ProjectDiffResponse,
    ReconstructPlanResponse,
    ResetWorkingResponse,
)
from app.services.dependency_service import get_project_dependencies
from app.services.supabase_service import (
    delete_project_files_snapshot,
    is_supabase_persistence_configured,
    save_dependency_edges,
    save_project_files,
    save_transform_plan,
    update_project_working_storage,
)
from app.services.transform_service import (
    apply_plan,
    generate_organize_plan,
    generate_reconstruct_plan,
    get_diff,
    reset_working,
)
from app.services.workspace_service import (
    _get_workspace_dirs,
    build_snapshot_file_rows,
    package_snapshot_zip_bytes,
)

router = APIRouter(prefix="/projects", tags=["transforms"])


def _sync_applied_transform_to_supabase(
    project_id: str,
    user_id: str,
    mode: str,
    approved: list[dict],
    diff: dict,
) -> None:
    workspace_dir, _orig_dir, _meta = _get_workspace_dirs(project_id)
    state_file = workspace_dir / "transform_state.json"
    state_data = {}
    if state_file.is_file():
        try:
            import json

            state_data = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state_data = {}

    save_transform_plan(
        project_id,
        mode=mode,
        status="applied",
        plan={"operations": approved, "state": state_data},
        diff_summary=diff,
    )
    if not is_supabase_persistence_configured():
        return

    working_dir = workspace_dir / "working"
    working_zip_bytes = (
        package_snapshot_zip_bytes(working_dir) if working_dir.is_dir() else None
    )
    update_project_working_storage(
        project_id,
        user_id,
        working_zip_bytes=working_zip_bytes,
        status="transformed",
    )
    if working_dir.is_dir():
        save_project_files(
            project_id,
            files=build_snapshot_file_rows(working_dir),
            snapshot_type="working",
        )
    deps = get_project_dependencies(project_id)
    save_dependency_edges(project_id, deps.get("edges", []))


@router.post(
    "/{project_id}/organize/plan",
    response_model=OrganizePlanResponse,
    summary="Generate an Organize Mode move plan using Gemini AI",
)
def create_organize_plan(
    project_id: str,
    current_user: AuthenticatedUser = Depends(require_registered_user),
) -> OrganizePlanResponse:
    """Propose safe directory organization moves without touching disk files."""
    verify_project_ownership(project_id, current_user)
    result = generate_organize_plan(project_id)
    save_transform_plan(project_id, mode="organize", status="planned", plan=result)
    return OrganizePlanResponse.model_validate(result)


@router.post(
    "/{project_id}/organize/apply",
    response_model=ApplyPlanResponse,
    summary="Approve and apply selected Organize Mode moves into working/",
)
def apply_organize_plan(
    project_id: str,
    payload: ApplyPlanRequest,
    current_user: AuthenticatedUser = Depends(require_registered_user),
) -> ApplyPlanResponse:
    """Copy original/ -> working/ (if needed), execute approved moves, and rewrite imports."""
    verify_project_ownership(project_id, current_user)
    approved = [op.model_dump() for op in payload.operations]
    result = apply_plan(project_id, approved_operations=approved, mode="organize")
    _sync_applied_transform_to_supabase(
        project_id=project_id,
        user_id=current_user.id,
        mode="organize",
        approved=approved,
        diff=result.get("diff", {}),
    )
    return ApplyPlanResponse.model_validate(result)


@router.post(
    "/{project_id}/reconstruct/plan",
    response_model=ReconstructPlanResponse,
    summary="Generate a Reconstruct Mode plan addressing structure, cycles, and orphans",
)
def create_reconstruct_plan(
    project_id: str,
    current_user: AuthenticatedUser = Depends(require_registered_user),
) -> ReconstructPlanResponse:
    """Propose structural reorganization moves and split/cleanup guidance without modifying disk."""
    verify_project_ownership(project_id, current_user)
    result = generate_reconstruct_plan(project_id)
    save_transform_plan(project_id, mode="reconstruct", status="planned", plan=result)
    return ReconstructPlanResponse.model_validate(result)


@router.post(
    "/{project_id}/reconstruct/apply",
    response_model=ApplyPlanResponse,
    summary="Approve and apply selected Reconstruct Mode moves into working/",
)
def apply_reconstruct_plan(
    project_id: str,
    payload: ApplyPlanRequest,
    current_user: AuthenticatedUser = Depends(require_registered_user),
) -> ApplyPlanResponse:
    """Copy original/ -> working/ (if needed), execute approved reconstruction moves, and rewrite imports."""
    verify_project_ownership(project_id, current_user)
    approved = [op.model_dump() for op in payload.operations]
    result = apply_plan(project_id, approved_operations=approved, mode="reconstruct")
    _sync_applied_transform_to_supabase(
        project_id=project_id,
        user_id=current_user.id,
        mode="reconstruct",
        approved=approved,
        diff=result.get("diff", {}),
    )
    return ApplyPlanResponse.model_validate(result)


@router.get(
    "/{project_id}/diff",
    response_model=ProjectDiffResponse,
    summary="Compare original/ against working/ snapshot",
)
def read_project_diff(
    project_id: str,
    current_user: AuthenticatedUser = Depends(require_registered_user),
) -> ProjectDiffResponse:
    """Return real moved/modified files, rewritten imports, and unified diffs."""
    verify_project_ownership(project_id, current_user)
    result = get_diff(project_id)
    return ProjectDiffResponse.model_validate(result)


@router.post(
    "/{project_id}/reset-working",
    response_model=ResetWorkingResponse,
    summary="Delete working/ snapshot and revert workspace to original/",
)
def reset_working_snapshot(
    project_id: str,
    current_user: AuthenticatedUser = Depends(require_registered_user),
) -> ResetWorkingResponse:
    """Safely remove working/ directory while leaving original/ intact."""
    verify_project_ownership(project_id, current_user)
    previous_mode = get_diff(project_id).get("mode") or "organize"
    result = reset_working(project_id)
    save_transform_plan(project_id, mode=previous_mode, status="reset", plan={})
    if is_supabase_persistence_configured():
        delete_project_files_snapshot(project_id, "working")
        update_project_working_storage(
            project_id,
            current_user.id,
            working_zip_bytes=None,
            status="ready",
        )
        deps = get_project_dependencies(project_id)
        save_dependency_edges(project_id, deps.get("edges", []))
    return ResetWorkingResponse.model_validate(result)
