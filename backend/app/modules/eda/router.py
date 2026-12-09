"""HTTP API routes for Phase 03 sandboxed Exploratory Data Analysis (EDA)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_authenticated_session,
    require_csrf,
)
from app.modules.eda.advisor import evaluate_feature_suitability
from app.modules.eda.schemas import (
    DatasetProfileResponse,
    FeatureAdvisorResponse,
    ProfileDatasetRequest,
)
from app.modules.eda.service import EdaService
from app.modules.projects.service import DatasetServiceError

router = APIRouter(prefix="/api/v1/datasets", tags=["eda"])


def _get_eda_service(request: Request) -> EdaService:
    svc = getattr(request.app.state, "eda_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="EDA service not initialized.",
        )
    return svc


@router.post(
    "/{dataset_id}/profile",
    response_model=DatasetProfileResponse,
    summary="Run bounded sandbox pandas/numpy EDA profiling and PII masking on a dataset",
)
def run_dataset_profile(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[EdaService, Depends(_get_eda_service)],
    payload: ProfileDatasetRequest | None = None,
) -> DatasetProfileResponse:
    try:
        return svc.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=payload.version_number if payload else None,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/{dataset_id}/feature-advisor",
    response_model=FeatureAdvisorResponse,
    summary="Evaluate analytical feature suitability strictly from EDA profile evidence",
)
def run_feature_advisor(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[EdaService, Depends(_get_eda_service)],
    payload: ProfileDatasetRequest | None = None,
) -> FeatureAdvisorResponse:
    try:
        profile = svc.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=payload.version_number if payload else None,
            correlation_id=corr_id,
        )
        return evaluate_feature_suitability(profile.context)
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/{dataset_id}/profile",
    response_model=DatasetProfileResponse,
    summary="Fetch persisted PII-masked ExploratoryContext for a dataset version",
)
def get_dataset_profile(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[EdaService, Depends(_get_eda_service)],
    version_number: Annotated[int | None, Query(ge=1)] = None,
) -> DatasetProfileResponse:
    try:
        return svc.get_profile(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/{dataset_id}/feature-advisor",
    response_model=FeatureAdvisorResponse,
    summary="Evaluate analytical feature suitability strictly from EDA profile evidence",
)
def run_feature_advisor(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[EdaService, Depends(_get_eda_service)],
    payload: ProfileDatasetRequest | None = None,
) -> FeatureAdvisorResponse:
    try:
        profile = svc.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=payload.version_number if payload else None,
            correlation_id=corr_id,
        )
        return evaluate_feature_suitability(profile.context)
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
