"""FastAPI routes for 12-stage workflows, execution modes, data sources, and KPIs."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_authenticated_session,
    require_csrf,
)
from app.modules.projects.service import DatasetServiceError
from app.modules.workflows.schemas import (
    DataSourceIngestRequest,
    DataSourcePreviewResponse,
    KpiCreateRequest,
    KpiDefinitionRead,
    KpiUpdateRequest,
    StageActionRequest,
    WorkflowCheckpointSaveRequest,
    WorkflowClassificationOverrideRequest,
    WorkflowModeSwitchRequest,
    WorkflowRecoveryResponse,
    WorkflowRunCreateRequest,
    WorkflowRunRead,
)
from app.modules.workflows.service import WorkflowService

router = APIRouter(prefix="/api/v1", tags=["workflows-kpis-sources"])


def _get_workflow_service(request: Request) -> WorkflowService:
    svc = getattr(request.app.state, "workflow_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Workflow service is unavailable.",
        )
    return svc


@router.post(
    "/projects/{project_id}/workflows",
    status_code=status.HTTP_201_CREATED,
    response_model=WorkflowRunRead,
    summary="Create a persistent 12-stage workflow run with execution mode and business context",
)
def create_workflow_run(
    project_id: UUID,
    payload: WorkflowRunCreateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRunRead:
    try:
        return svc.create_workflow_run(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/projects/{project_id}/workflows",
    response_model=list[WorkflowRunRead],
    summary="List persistent workflow runs for a project",
)
def list_project_workflows(
    project_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> list[WorkflowRunRead]:
    try:
        return svc.list_project_workflows(
            tenant_ctx=tenant_ctx, project_id=project_id, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/workflows/{run_id}",
    response_model=WorkflowRunRead,
    summary="Fetch a persistent workflow run and all 12 stages",
)
def get_workflow_run(
    run_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRunRead:
    try:
        return svc.get_workflow_run(tenant_ctx=tenant_ctx, run_id=run_id, correlation_id=corr_id)
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/workflows/{run_id}/mode",
    response_model=WorkflowRunRead,
    summary="Switch execution mode (autonomous/guided/manual) or pause/resume without losing progress",
)
def switch_workflow_mode(
    run_id: UUID,
    payload: WorkflowModeSwitchRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRunRead:
    try:
        return svc.switch_mode(
            tenant_ctx=tenant_ctx, run_id=run_id, payload=payload, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/workflows/{run_id}/classification",
    response_model=WorkflowRunRead,
    summary="Override detected dataset classification and business context",
)
def override_workflow_classification(
    run_id: UUID,
    payload: WorkflowClassificationOverrideRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRunRead:
    try:
        return svc.override_classification(
            tenant_ctx=tenant_ctx, run_id=run_id, payload=payload, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/workflows/{run_id}/run-autonomous",
    response_model=WorkflowRunRead,
    summary="Execute all eligible workflow stages autonomously in order",
)
def run_autonomous_workflow(
    run_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRunRead:
    try:
        return svc.run_autonomous_pipeline(
            tenant_ctx=tenant_ctx, run_id=run_id, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/workflows/{run_id}/stages/{stage_number}/action",
    response_model=WorkflowRunRead,
    summary="Execute customer/AI control action on a specific workflow stage (1-12)",
)
def act_on_workflow_stage(
    run_id: UUID,
    stage_number: int,
    payload: StageActionRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRunRead:
    try:
        return svc.act_on_stage(
            tenant_ctx=tenant_ctx,
            run_id=run_id,
            stage_number=stage_number,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/projects/{project_id}/sources/ingest",
    status_code=status.HTTP_201_CREATED,
    response_model=DataSourcePreviewResponse,
    summary="Ingest data from JSON, read-only SQL, or REST API with auto-classification and preview",
)
def ingest_data_source(
    project_id: UUID,
    payload: DataSourceIngestRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> DataSourcePreviewResponse:
    try:
        return svc.ingest_data_source(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/datasets/{dataset_id}/kpis",
    response_model=list[KpiDefinitionRead],
    summary="List persisted deterministic KPIs for a dataset",
)
def list_dataset_kpis(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> list[KpiDefinitionRead]:
    try:
        return svc.list_kpis_for_dataset(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/kpis/discover",
    response_model=list[KpiDefinitionRead],
    summary="Discover and compute domain-relevant KPIs deterministically",
)
def discover_dataset_kpis(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
    business_context: str = "general",
) -> list[KpiDefinitionRead]:
    try:
        return svc.discover_kpis_for_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            business_context=business_context,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/kpis",
    status_code=status.HTTP_201_CREATED,
    response_model=KpiDefinitionRead,
    summary="Create and deterministically compute a custom KPI",
)
def create_dataset_kpi(
    dataset_id: UUID,
    payload: KpiCreateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> KpiDefinitionRead:
    try:
        return svc.create_kpi(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch(
    "/kpis/{kpi_id}",
    response_model=KpiDefinitionRead,
    summary="Customize an existing KPI formula, aggregation, column, unit, or formatting",
)
def update_dataset_kpi(
    kpi_id: UUID,
    payload: KpiUpdateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> KpiDefinitionRead:
    try:
        return svc.update_kpi(
            tenant_ctx=tenant_ctx, kpi_id=kpi_id, payload=payload, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete(
    "/kpis/{kpi_id}",
    summary="Delete a KPI definition",
)
def delete_dataset_kpi(
    kpi_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> dict[str, bool]:
    try:
        return svc.delete_kpi(tenant_ctx=tenant_ctx, kpi_id=kpi_id, correlation_id=corr_id)
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/workflows/recovery/latest",
    response_model=WorkflowRecoveryResponse,
    summary="Restore the latest persistent workflow checkpoint and pending approvals for the active tenant",
)
def get_latest_workflow_recovery(
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRecoveryResponse:
    try:
        return svc.get_latest_recovery(tenant_ctx=tenant_ctx, correlation_id=corr_id)
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/workflows/{run_id}/checkpoint",
    response_model=WorkflowRunRead,
    summary="Autosave workflow checkpoint, selected stage, and preprocessing/client recovery state",
)
def save_workflow_checkpoint(
    run_id: UUID,
    payload: WorkflowCheckpointSaveRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[WorkflowService, Depends(_get_workflow_service)],
) -> WorkflowRunRead:
    try:
        return svc.save_checkpoint(
            tenant_ctx=tenant_ctx,
            run_id=run_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete(
    "/workflows/{run_id}",
    summary=(
        "Permanently delete a workflow run with its stage outputs and lineage "
        "(owner, admin, analyst who started it)"
    ),
)
def delete_workflow_run(
    run_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
) -> dict:
    project_svc = getattr(request.app.state, "project_dataset_service", None)
    if project_svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Projects and datasets service is unavailable.",
        )
    try:
        return project_svc.delete_workflow_run(
            tenant_ctx=tenant_ctx,
            run_id=run_id,
            correlation_id=corr_id,
        ).model_dump(mode="json")
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
