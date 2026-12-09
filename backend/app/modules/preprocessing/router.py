"""FastAPI routes for safe preprocessing catalog, preview, execution, recommendations, and policies."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_authenticated_session,
    require_csrf,
)
from app.modules.preprocessing.registry import (
    PreprocessingCategory,
    PreprocessingOperationSpec,
    list_operation_specs,
)
from app.modules.preprocessing.schemas import (
    PolicyUpdateRequest,
    PolicyUpdateResponse,
    PreprocessingAnalysisResponse,
    PreprocessingHistoryDeleteResponse,
    PreprocessingExecuteRequest,
    PreprocessingOperationLogRead,
    PreprocessingPreviewRequest,
    PreprocessingPreviewResponse,
    PreprocessingRecommendationRead,
    RecommendationDecisionRequest,
    RecommendationGenerateRequest,
)
from app.modules.preprocessing.service import PreprocessingService
from app.modules.projects.service import DatasetServiceError

router = APIRouter(prefix="/api/v1", tags=["preprocessing-center"])


def _get_preprocessing_service(request: Request) -> PreprocessingService:
    svc = getattr(request.app.state, "preprocessing_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Preprocessing service is unavailable.",
        )
    return svc


@router.get(
    "/preprocessing/catalog",
    response_model=list[PreprocessingOperationSpec],
    summary="List all registered deterministic preprocessing operations",
)
def list_preprocessing_catalog(
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    category: PreprocessingCategory | None = Query(default=None),
) -> list[PreprocessingOperationSpec]:
    _ = tenant_ctx
    return list_operation_specs(category=category)


@router.post(
    "/datasets/{dataset_id}/preprocessing/preview",
    response_model=PreprocessingPreviewResponse,
    summary="Preview deterministic preprocessing impact before creating a new dataset version",
)
def preview_preprocessing(
    dataset_id: UUID,
    payload: PreprocessingPreviewRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> PreprocessingPreviewResponse:
    try:
        return svc.preview_operation(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/datasets/{dataset_id}/preprocessing/execute",
    status_code=status.HTTP_201_CREATED,
    response_model=PreprocessingOperationLogRead,
    summary="Execute validated preprocessing operation and persist immutable new dataset version",
)
def execute_preprocessing(
    dataset_id: UUID,
    payload: PreprocessingExecuteRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> PreprocessingOperationLogRead:
    try:
        return svc.execute_operation(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get(
    "/datasets/{dataset_id}/preprocessing/history",
    response_model=list[PreprocessingOperationLogRead],
    summary="List auditable preprocessing execution history and rollback metadata",
)
def list_preprocessing_history(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> list[PreprocessingOperationLogRead]:
    try:
        return svc.list_history(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/datasets/{dataset_id}/preprocessing/analysis",
    response_model=PreprocessingAnalysisResponse,
    summary="Profile the dataset and detect affected columns/rows for every preprocessing operation",
)
def analyze_preprocessing(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
    version_number: int | None = Query(default=None, ge=1),
) -> PreprocessingAnalysisResponse:
    try:
        return svc.analyze_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.delete(
    "/preprocessing/history/{log_id}",
    response_model=PreprocessingHistoryDeleteResponse,
    summary="Delete a saved preprocessing result (history entry); dataset versions remain immutable",
)
def delete_preprocessing_history_entry(
    log_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> PreprocessingHistoryDeleteResponse:
    try:
        return svc.delete_history_entry(tenant_ctx=tenant_ctx, log_id=log_id, correlation_id=corr_id)
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/preprocessing/recommendations",
    status_code=status.HTTP_201_CREATED,
    response_model=list[PreprocessingRecommendationRead],
    summary="Generate profile-backed AI preprocessing recommendations",
)
def generate_preprocessing_recommendations(
    dataset_id: UUID,
    payload: RecommendationGenerateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> list[PreprocessingRecommendationRead]:
    try:
        return svc.generate_recommendations(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            workflow_run_id=payload.workflow_run_id,
            version_number=payload.version_number,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get(
    "/datasets/{dataset_id}/preprocessing/recommendations",
    response_model=list[PreprocessingRecommendationRead],
    summary="List AI preprocessing recommendations and decision history",
)
def list_preprocessing_recommendations(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> list[PreprocessingRecommendationRead]:
    try:
        return svc.list_recommendations(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/preprocessing/recommendations/{recommendation_id}/decide",
    response_model=PreprocessingRecommendationRead,
    summary="Approve & execute, modify, reject, skip, or defer a preprocessing recommendation",
)
def decide_preprocessing_recommendation(
    recommendation_id: UUID,
    payload: RecommendationDecisionRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> PreprocessingRecommendationRead:
    try:
        return svc.decide_recommendation(
            tenant_ctx=tenant_ctx,
            recommendation_id=recommendation_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.patch(
    "/projects/{project_id}/policy",
    response_model=PolicyUpdateResponse,
    summary="Configure project-level default decision mode and policy overrides",
)
def update_project_policy(
    project_id: UUID,
    payload: PolicyUpdateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> PolicyUpdateResponse:
    try:
        return svc.update_project_policy(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            policy=payload.policy,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch(
    "/workflows/{run_id}/policy",
    response_model=PolicyUpdateResponse,
    summary="Configure session, stage, and operation decision policy overrides",
)
def update_workflow_policy(
    run_id: UUID,
    payload: PolicyUpdateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[PreprocessingService, Depends(_get_preprocessing_service)],
) -> PolicyUpdateResponse:
    try:
        return svc.update_workflow_policy(
            tenant_ctx=tenant_ctx,
            run_id=run_id,
            policy=payload.policy,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
