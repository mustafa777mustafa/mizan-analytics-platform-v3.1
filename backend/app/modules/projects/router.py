"""FastAPI routers for workspace-scoped Projects and Datasets lifecycle (DEC-02C)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status

from app.core.config import Settings
from app.modules.auth.dependencies import (
    TenantContextDep,
    get_app_settings,
    get_correlation_id,
    require_csrf,
    require_workspace_roles,
)
from app.modules.projects.schemas import (
    DatasetArchiveResponse,
    DatasetDeleteResponse,
    DatasetVersionDeleteResponse,
    DatasetDetailRead,
    DatasetDownloadUrlRequest,
    DatasetDownloadUrlResponse,
    DatasetMetadataUpdate,
    DatasetSummaryRead,
    DatasetUploadCompleteRequest,
    DatasetUploadInitRequest,
    DatasetUploadInitResponse,
    DatasetVersionSwitchRequest,
    ProjectCreateInWorkspace,
    ProjectDeleteResponse,
    ProjectRead,
    ProjectUpdateInWorkspace,
)
from app.modules.projects.service import DatasetServiceError, ProjectDatasetService
from app.modules.tenants.schemas import TenantContext

router = APIRouter(prefix="/api/v1", tags=["projects-datasets"])


def _get_projects_service(request: Request) -> ProjectDatasetService:
    svc: ProjectDatasetService | None = getattr(request.app.state, "project_dataset_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Projects and datasets service is unavailable.",
        )
    return svc


def _public_base_url(request: Request, settings: Settings) -> str:
    if settings.local_storage_public_base_url.strip():
        return settings.local_storage_public_base_url.strip().rstrip("/")
    return str(request.base_url).rstrip("/")


@router.get(
    "/workspaces/{workspace_id}/projects",
    response_model=list[ProjectRead],
    summary="List projects in a workspace (workspace member)",
)
async def list_workspace_projects(
    workspace_id: UUID,
    tenant_ctx: Annotated[
        TenantContext,
        Depends(require_workspace_roles("owner", "admin", "analyst", "viewer")),
    ],
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> list[ProjectRead]:
    try:
        return svc.list_workspace_projects(tenant_ctx=tenant_ctx, workspace_id=workspace_id)
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/workspaces/{workspace_id}/projects",
    response_model=ProjectRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Create project inside workspace (owner, admin, analyst)",
)
async def create_workspace_project(
    workspace_id: UUID,
    payload: ProjectCreateInWorkspace,
    request: Request,
    tenant_ctx: Annotated[
        TenantContext,
        Depends(require_workspace_roles("owner", "admin", "analyst")),
    ],
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> ProjectRead:
    try:
        return svc.create_project_in_workspace(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/projects/{project_id}",
    response_model=ProjectRead,
    summary="Read single project details",
)
async def get_project(
    project_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> ProjectRead:
    try:
        return svc.get_project(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch(
    "/projects/{project_id}",
    response_model=ProjectRead,
    dependencies=[Depends(require_csrf)],
    summary="Update project name, description, or status (owner, admin, analyst)",
)
async def update_project(
    project_id: UUID,
    payload: ProjectUpdateInWorkspace,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> ProjectRead:
    try:
        return svc.update_project(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete(
    "/projects/{project_id}",
    response_model=ProjectDeleteResponse,
    dependencies=[Depends(require_csrf)],
    summary=(
        "Delete a project (owner, admin). Default: delete if empty, otherwise archive. "
        "permanent=true: delete the project and all of its datasets, versions, results and "
        "stored files irreversibly."
    ),
)
async def delete_project(
    project_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
    permanent: bool = Query(default=False),
) -> ProjectDeleteResponse:
    try:
        if permanent:
            return svc.delete_project_permanently(
                tenant_ctx=tenant_ctx,
                project_id=project_id,
                correlation_id=get_correlation_id(request),
            )
        return svc.delete_project(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/projects/{project_id}/datasets",
    response_model=list[DatasetSummaryRead],
    summary="List datasets inside a project",
)
async def list_project_datasets(
    project_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
    include_archived: bool = Query(default=False),
) -> list[DatasetSummaryRead]:
    try:
        return svc.list_project_datasets(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            include_archived=include_archived,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/datasets/{dataset_id}",
    response_model=DatasetDetailRead,
    summary="Get dataset metadata and immutable version history",
)
async def get_dataset_detail(
    dataset_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> DatasetDetailRead:
    try:
        return svc.get_dataset_detail(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch(
    "/datasets/{dataset_id}/metadata",
    response_model=DatasetDetailRead,
    dependencies=[Depends(require_csrf)],
    summary="Update dataset description, instructions, target column, or worksheet",
)
async def update_dataset_metadata(
    dataset_id: UUID,
    payload: DatasetMetadataUpdate,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> DatasetDetailRead:
    try:
        return svc.update_dataset_metadata(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/activate-version",
    response_model=DatasetDetailRead,
    dependencies=[Depends(require_csrf)],
    summary="Switch active dataset version safely without altering existing analyses",
)
async def activate_dataset_version(
    dataset_id: UUID,
    payload: DatasetVersionSwitchRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> DatasetDetailRead:
    try:
        return svc.activate_dataset_version(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=payload.version_number,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/projects/{project_id}/datasets/uploads/init",
    response_model=DatasetUploadInitResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Initiate signed upload for a new dataset or version (owner, admin, analyst)",
)
async def initiate_dataset_upload(
    project_id: UUID,
    payload: DatasetUploadInitRequest,
    request: Request,
    response: Response,
    tenant_ctx: TenantContextDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> DatasetUploadInitResponse:
    try:
        result = svc.initiate_upload(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=get_correlation_id(request),
            public_base_url=_public_base_url(request, settings),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    response.headers["Cache-Control"] = "no-store"
    return result


@router.post(
    "/datasets/{dataset_id}/uploads/{upload_id}/complete",
    response_model=DatasetDetailRead,
    dependencies=[Depends(require_csrf)],
    summary="Verify uploaded dataset object and create immutable DatasetVersion",
)
async def complete_dataset_upload(
    dataset_id: UUID,
    upload_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
    payload: Annotated[DatasetUploadCompleteRequest | None, Body()] = None,
) -> DatasetDetailRead:
    try:
        return svc.complete_upload(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            upload_id=upload_id,
            payload=payload or DatasetUploadCompleteRequest(),
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/download-url",
    response_model=DatasetDownloadUrlResponse,
    dependencies=[Depends(require_csrf)],
    summary="Issue short-lived download capability URL (owner, admin, analyst, viewer)",
)
async def issue_dataset_download_url(
    dataset_id: UUID,
    request: Request,
    response: Response,
    tenant_ctx: TenantContextDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
    payload: Annotated[DatasetDownloadUrlRequest | None, Body()] = None,
) -> DatasetDownloadUrlResponse:
    try:
        result = svc.issue_download_url(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload or DatasetDownloadUrlRequest(),
            correlation_id=get_correlation_id(request),
            public_base_url=_public_base_url(request, settings),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    response.headers["Cache-Control"] = "no-store"
    return result


@router.delete(
    "/datasets/{dataset_id}",
    response_model=DatasetArchiveResponse | DatasetDeleteResponse,
    dependencies=[Depends(require_csrf)],
    summary=(
        "Soft-archive dataset and enqueue outbox object cleanup (owner, admin). "
        "permanent=true: irreversibly delete the dataset, all versions, profiles, proposals, "
        "KPIs, dashboards, reports and stored files (owner, admin, analyst who uploaded it)."
    ),
)
async def archive_dataset(
    dataset_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
    permanent: bool = Query(default=False),
) -> DatasetArchiveResponse | DatasetDeleteResponse:
    try:
        if permanent:
            return svc.delete_dataset_permanently(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                correlation_id=get_correlation_id(request),
            )
        return svc.archive_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete(
    "/datasets/{dataset_id}/versions/{version_number}",
    response_model=DatasetVersionDeleteResponse,
    dependencies=[Depends(require_csrf)],
    summary=(
        "Irreversibly delete one non-active dataset version and its stored file "
        "(owner, admin, analyst who uploaded the dataset)"
    ),
)
async def delete_dataset_version(
    dataset_id: UUID,
    version_number: int,
    request: Request,
    tenant_ctx: TenantContextDep,
    svc: Annotated[ProjectDatasetService, Depends(_get_projects_service)],
) -> DatasetVersionDeleteResponse:
    try:
        return svc.delete_dataset_version(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=get_correlation_id(request),
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
