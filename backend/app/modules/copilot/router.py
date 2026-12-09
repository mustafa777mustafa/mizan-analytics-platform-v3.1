"""FastAPI routes for the Mizan Natural Language Data Copilot."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_authenticated_session,
    require_csrf,
)
from app.modules.copilot.schemas import (
    CopilotExecuteRequest,
    CopilotExecutionResponse,
    CopilotInstructionRequest,
    CopilotPlanResponse,
)
from app.modules.copilot.service import CopilotService
from app.modules.projects.service import DatasetServiceError

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])


def _get_copilot_service(request: Request) -> CopilotService:
    svc = getattr(request.app.state, "copilot_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Copilot service is unavailable.",
        )
    return svc


@router.post(
    "/plan",
    response_model=CopilotPlanResponse,
    summary="Understand natural-language instruction, validate plan, and build customer preview",
)
def plan_copilot_instruction(
    payload: CopilotInstructionRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[CopilotService, Depends(_get_copilot_service)],
) -> CopilotPlanResponse:
    try:
        return svc.plan_instruction(
            tenant_ctx=tenant_ctx,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/execute",
    response_model=CopilotExecutionResponse,
    summary="Execute an approved Copilot operation inside the isolated sandbox/service layer",
)
def execute_copilot_plan(
    payload: CopilotExecuteRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[CopilotService, Depends(_get_copilot_service)],
) -> CopilotExecutionResponse:
    try:
        return svc.execute_plan(
            tenant_ctx=tenant_ctx,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
