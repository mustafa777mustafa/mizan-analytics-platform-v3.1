"""HTTP API routes for Unified Data & Sources, Folders, Connectors, Integration, and Lineage."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_csrf,
    require_workspace_roles,
)
from app.modules.projects.schemas import DatasetDetailRead
from app.modules.projects.service import DatasetServiceError
from app.modules.sources.schemas import (
    DataFolderCreate,
    DataFolderRead,
    DataSourceCreate,
    DataSourceRead,
    DataSourceUpdate,
    DatasetIntegratePreviewResponse,
    DatasetIntegrateRequest,
    LineageGraphResponse,
    RelationshipCandidateRead,
    SourceImportRequest,
    SourcePreviewRequest,
    SourcePreviewResponse,
    SourceTestResponse,
)
from app.modules.sources.service import SourcesService

router = APIRouter(prefix="/api/v1", tags=["sources"])


def _get_sources_service(request: Request) -> SourcesService:
    svc = getattr(request.app.state, "sources_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sources service not initialized.",
        )
    return svc


@router.get("/projects/{project_id}/folders", response_model=list[DataFolderRead])
async def list_folders(
    project_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> list[DataFolderRead]:
    try:
        return svc.list_folders(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/projects/{project_id}/folders",
    response_model=DataFolderRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
async def create_folder(
    project_id: UUID,
    payload: DataFolderCreate,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> DataFolderRead:
    try:
        return svc.create_folder(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/folders/{folder_id}", dependencies=[Depends(require_csrf)])
async def delete_folder(
    folder_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> dict[str, Any]:
    try:
        return svc.delete_folder(
            tenant_ctx=tenant_ctx,
            folder_id=folder_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/projects/{project_id}/sources", response_model=list[DataSourceRead])
async def list_sources(
    project_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> list[DataSourceRead]:
    try:
        return svc.list_sources(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/projects/{project_id}/sources",
    response_model=DataSourceRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
async def create_source(
    project_id: UUID,
    payload: DataSourceCreate,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> DataSourceRead:
    try:
        return svc.create_source(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch("/sources/{source_id}", response_model=DataSourceRead, dependencies=[Depends(require_csrf)])
async def update_source(
    source_id: UUID,
    payload: DataSourceUpdate,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> DataSourceRead:
    try:
        return svc.update_source(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/sources/{source_id}", dependencies=[Depends(require_csrf)])
async def delete_source(
    source_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> dict[str, Any]:
    try:
        return svc.delete_source(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/sources/{source_id}/test", response_model=SourceTestResponse, dependencies=[Depends(require_csrf)])
async def test_source(
    source_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> SourceTestResponse:
    try:
        return svc.test_source(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/sources/{source_id}/preview", response_model=SourcePreviewResponse, dependencies=[Depends(require_csrf)])
async def preview_source(
    source_id: UUID,
    payload: SourcePreviewRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> SourcePreviewResponse:
    try:
        return svc.preview_source(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/sources/{source_id}/import", response_model=DatasetDetailRead, dependencies=[Depends(require_csrf)])
async def import_source(
    source_id: UUID,
    payload: SourceImportRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> DatasetDetailRead:
    try:
        return svc.import_source_to_dataset(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/workspaces/{workspace_id}/projects/bootstrap-sales-analytics",
    dependencies=[
        Depends(require_csrf),
        Depends(require_workspace_roles("owner", "admin", "analyst")),
    ],
)
async def bootstrap_sales_analytics(
    workspace_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> dict[str, Any]:
    try:
        return svc.bootstrap_sales_analytics(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/projects/{project_id}/lineage", response_model=LineageGraphResponse)
async def get_project_lineage(
    project_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> LineageGraphResponse:
    try:
        return svc.get_project_lineage(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/projects/{project_id}/datasets/discover-relationships", response_model=list[RelationshipCandidateRead], dependencies=[Depends(require_csrf)])
async def discover_relationships(
    project_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> list[RelationshipCandidateRead]:
    try:
        return svc.discover_relationships(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/projects/{project_id}/datasets/integrate-preview", response_model=DatasetIntegratePreviewResponse, dependencies=[Depends(require_csrf)])
async def preview_integration(
    project_id: UUID,
    payload: DatasetIntegrateRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> DatasetIntegratePreviewResponse:
    try:
        return svc.preview_integration(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/projects/{project_id}/datasets/integrate", response_model=DatasetDetailRead, dependencies=[Depends(require_csrf)])
async def execute_integration(
    project_id: UUID,
    payload: DatasetIntegrateRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[SourcesService, Depends(_get_sources_service)],
) -> DatasetDetailRead:
    try:
        return svc.execute_integration(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
