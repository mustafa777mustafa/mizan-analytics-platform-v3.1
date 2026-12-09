"""FastAPI routes for Phase 05 Grid, Plotly Charts, Dashboards, BusinessMemory, and Reports."""

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.modules.analytics.schemas import (
    AutoOrganizeDashboardsRequest,
    AutoOrganizeDashboardsResponse,
    BusinessMemoryCreateRequest,
    BusinessMemoryRead,
    ChartBuildRequest,
    ChartBuildResponse,
    ChartRecommendation,
    DashboardCreateRequest,
    DashboardFilterApplyRequest,
    DashboardFilterApplyResponse,
    DashboardRead,
    DashboardRestoreRequest,
    DashboardUpdateRequest,
    FinalReportAssembleRequest,
    FinalReportRead,
    FinalReportRestoreRequest,
    FinalReportUpdateRequest,
    GridCommitRequest,
    GridCommitResponse,
    GridPreviewResponse,
    MultiDashboardSuggestionsResponse,
    NativeChartResponse,
    NativeChartSpec,
    PublishChartToDashboardRequest,
    PublishChartToDashboardResponse,
    SavedChartRead,
    SavedChartUpsertRequest,
)
from app.modules.analytics.service import AnalyticsWorkbenchService
from app.modules.analytics.viz import CHART_TYPES, ChartSpecError
from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_authenticated_session,
    require_csrf,
)
from app.modules.projects.service import DatasetServiceError

router = APIRouter(prefix="/api/v1", tags=["analytics-workbench"])


def _get_workbench_service(request: Request) -> AnalyticsWorkbenchService:
    svc = getattr(request.app.state, "workbench_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analytics workbench service is unavailable.",
        )
    return svc


@router.get(
    "/datasets/{dataset_id}/grid",
    response_model=GridPreviewResponse,
    summary="Fetch bounded PII-masked rows for the interactive dataset grid",
)
def get_dataset_grid(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> GridPreviewResponse:
    try:
        return svc.get_grid_preview(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            limit=limit,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/grid-edits",
    response_model=GridCommitResponse,
    summary="Commit interactive grid cell edits as a new immutable DatasetVersion",
)
def commit_dataset_grid_edits(
    dataset_id: UUID,
    payload: GridCommitRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> GridCommitResponse:
    try:
        return svc.commit_grid_edits(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/charts",
    response_model=ChartBuildResponse,
    summary="Generate an interactive Plotly chart specification from PII-masked dataset rows",
)
def build_dataset_chart(
    dataset_id: UUID,
    payload: ChartBuildRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> ChartBuildResponse:
    try:
        return svc.build_chart(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/charts/recommend",
    response_model=list[ChartRecommendation],
    dependencies=[Depends(require_csrf)],
    summary="Recommend validated Plotly charts grounded in dataset semantic types",
)
def recommend_dataset_charts(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> list[ChartRecommendation]:
    try:
        return svc.recommend_dataset_charts(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/projects/{project_id}/dashboards",
    response_model=list[DashboardRead],
    summary="List saved Plotly dashboards for a project",
)
def list_project_dashboards(
    project_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> list[DashboardRead]:
    try:
        return svc.list_dashboards(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/dashboards",
    status_code=status.HTTP_201_CREATED,
    response_model=DashboardRead,
    summary="Save a Plotly widget dashboard for a project dataset",
)
def create_dataset_dashboard(
    dataset_id: UUID,
    payload: DashboardCreateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> DashboardRead:
    try:
        return svc.create_dashboard(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/projects/{project_id}/business-memory",
    response_model=list[BusinessMemoryRead],
    summary="List tenant-isolated BusinessMemory entries for a project",
)
def list_project_business_memory(
    project_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> list[BusinessMemoryRead]:
    try:
        return svc.list_business_memory(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/projects/{project_id}/business-memory",
    status_code=status.HTTP_201_CREATED,
    response_model=BusinessMemoryRead,
    summary="Create a tenant-isolated BusinessMemory definition or rule",
)
def create_project_business_memory(
    project_id: UUID,
    payload: BusinessMemoryCreateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> BusinessMemoryRead:
    try:
        return svc.create_business_memory(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch(
    "/dashboards/{dashboard_id}",
    response_model=DashboardRead,
    summary="Customize an existing dashboard (title, layout, KPI cards, and charts)",
)
def update_dashboard(
    dashboard_id: UUID,
    payload: DashboardUpdateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> DashboardRead:
    try:
        return svc.update_dashboard(
            tenant_ctx=tenant_ctx,
            dashboard_id=dashboard_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/dashboards/auto-generate",
    status_code=status.HTTP_201_CREATED,
    response_model=DashboardRead,
    summary="Auto-generate a multi-widget KPI + Plotly dashboard from dataset analytics",
)
def auto_generate_dashboard(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> DashboardRead:
    try:
        return svc.auto_generate_dashboard(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/dashboards/publish-chart",
    response_model=PublishChartToDashboardResponse,
    summary="Approve and publish an AI or manual chart to an existing, new, or category dashboard",
)
def publish_chart_to_dashboard(
    dataset_id: UUID,
    payload: PublishChartToDashboardRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> PublishChartToDashboardResponse:
    try:
        return svc.publish_chart_to_dashboard(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/dashboards/organize-suggestions",
    response_model=MultiDashboardSuggestionsResponse,
    summary="Suggest organized multi-dashboard groupings by analytical subject",
)
def suggest_multi_dashboards(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> MultiDashboardSuggestionsResponse:
    try:
        return svc.suggest_multi_dashboards(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/dashboards/auto-organize",
    response_model=AutoOrganizeDashboardsResponse,
    summary="Create or update specialized multi-dashboards from analytical suggestions",
)
def auto_organize_dashboards(
    dataset_id: UUID,
    payload: AutoOrganizeDashboardsRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> AutoOrganizeDashboardsResponse:
    try:
        return svc.auto_organize_dashboards(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            categories=payload.categories,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/dashboards/{dashboard_id}/apply-filters",
    response_model=DashboardFilterApplyResponse,
    summary="Apply shared and widget-level filters across compatible dashboard widgets",
)
def apply_dashboard_filters(
    dashboard_id: UUID,
    payload: DashboardFilterApplyRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> DashboardFilterApplyResponse:
    try:
        return svc.apply_dashboard_filters(
            tenant_ctx=tenant_ctx,
            dashboard_id=dashboard_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/datasets/{dataset_id}/report",
    summary="Download a grounded bilingual executive report (PDF, Excel, CSV, HTML, Markdown, or JSON)",
)
def download_dataset_report(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
    format: Annotated[Literal["html", "md", "json", "pdf", "xlsx", "csv"], Query()] = "html",
) -> Response:
    try:
        raw_bytes, filename, media_type = svc.export_dataset_report(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            fmt=format,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return Response(
        content=raw_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/dashboards/{dashboard_id}/restore",
    response_model=DashboardRead,
    dependencies=[Depends(require_csrf)],
    summary="Restore a previous dashboard version",
)
def restore_dashboard_version(
    dashboard_id: UUID,
    payload: DashboardRestoreRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> DashboardRead:
    try:
        return svc.restore_dashboard_version(
            tenant_ctx=tenant_ctx,
            dashboard_id=dashboard_id,
            version_number=payload.version_number,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/dashboards/{dashboard_id}/reset-to-ai",
    response_model=DashboardRead,
    dependencies=[Depends(require_csrf)],
    summary="Reset dashboard layout to original AI-suggested proposal",
)
def reset_dashboard_to_ai(
    dashboard_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> DashboardRead:
    try:
        return svc.reset_dashboard_to_ai(
            tenant_ctx=tenant_ctx,
            dashboard_id=dashboard_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/datasets/{dataset_id}/reports/assemble",
    status_code=status.HTTP_201_CREATED,
    response_model=FinalReportRead,
    dependencies=[Depends(require_csrf)],
    summary="Assemble a structured 12-section Final Report from verified workflow outputs",
)
def assemble_final_report(
    dataset_id: UUID,
    payload: FinalReportAssembleRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> FinalReportRead:
    try:
        return svc.assemble_final_report(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/projects/{project_id}/reports",
    response_model=list[FinalReportRead],
    summary="List persisted versioned reports for a project",
)
def list_project_reports(
    project_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> list[FinalReportRead]:
    try:
        return svc.list_final_reports(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch(
    "/reports/{report_id}",
    response_model=FinalReportRead,
    dependencies=[Depends(require_csrf)],
    summary="Edit report sections, title, or publish state (creates a new version)",
)
def update_final_report(
    report_id: UUID,
    payload: FinalReportUpdateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> FinalReportRead:
    try:
        return svc.update_final_report(
            tenant_ctx=tenant_ctx,
            report_id=report_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/reports/{report_id}/sections/{section_key}/regenerate",
    response_model=FinalReportRead,
    dependencies=[Depends(require_csrf)],
    summary="Regenerate a single report section without overwriting other user-edited sections",
)
def regenerate_report_section(
    report_id: UUID,
    section_key: str,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> FinalReportRead:
    try:
        return svc.regenerate_report_section(
            tenant_ctx=tenant_ctx,
            report_id=report_id,
            section_key=section_key,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/reports/{report_id}/restore",
    response_model=FinalReportRead,
    dependencies=[Depends(require_csrf)],
    summary="Restore a previous report version",
)
def restore_final_report(
    report_id: UUID,
    payload: FinalReportRestoreRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> FinalReportRead:
    try:
        return svc.restore_final_report(
            tenant_ctx=tenant_ctx,
            report_id=report_id,
            version_number=payload.version_number,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


# ---------------------------------------------------------------------------
# Unified native chart engine, saved charts, and deletion endpoints
# ---------------------------------------------------------------------------


def _raise_http(exc: Exception) -> None:
    if isinstance(exc, ChartSpecError):
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc
    if isinstance(exc, DatasetServiceError):
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    raise exc


@router.get(
    "/charts/types",
    summary="List the native chart types supported by the unified chart engine",
)
def list_native_chart_types(
    _: Annotated[object, Depends(require_authenticated_session)],
) -> dict[str, list[str]]:
    return {"chart_types": list(CHART_TYPES)}


@router.post(
    "/datasets/{dataset_id}/charts/data",
    response_model=NativeChartResponse,
    dependencies=[Depends(require_csrf)],
    summary="Build deterministic Pandas-aggregated data for a native chart spec (10 chart types)",
)
def build_native_chart_data(
    dataset_id: UUID,
    payload: NativeChartSpec,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> NativeChartResponse:
    try:
        return svc.build_native_chart(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            spec=payload,
            correlation_id=corr_id,
        )
    except (ChartSpecError, DatasetServiceError) as exc:
        _raise_http(exc)
        raise


@router.post(
    "/datasets/{dataset_id}/charts/from-ai-spec",
    response_model=NativeChartResponse,
    dependencies=[Depends(require_csrf)],
    summary="Normalize a loose AI/agent chart spec to the native spec and compute its data",
)
def build_chart_from_ai_spec(
    dataset_id: UUID,
    payload: dict[str, Any],
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> NativeChartResponse:
    try:
        return svc.build_chart_from_ai_spec(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            raw_spec=payload,
            correlation_id=corr_id,
        )
    except (ChartSpecError, DatasetServiceError) as exc:
        _raise_http(exc)
        raise


@router.get(
    "/datasets/{dataset_id}/saved-charts",
    response_model=list[SavedChartRead],
    summary="List saved native charts for a dataset",
)
def list_saved_charts(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> list[SavedChartRead]:
    try:
        return svc.list_saved_charts(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        _raise_http(exc)
        raise


@router.post(
    "/datasets/{dataset_id}/saved-charts",
    status_code=status.HTTP_201_CREATED,
    response_model=SavedChartRead,
    dependencies=[Depends(require_csrf)],
    summary="Save (or duplicate) a native chart for a dataset",
)
def create_saved_chart(
    dataset_id: UUID,
    payload: SavedChartUpsertRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> SavedChartRead:
    try:
        return svc.upsert_saved_chart(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, payload=payload, correlation_id=corr_id
        )
    except (ChartSpecError, DatasetServiceError) as exc:
        _raise_http(exc)
        raise


@router.put(
    "/datasets/{dataset_id}/saved-charts/{chart_id}",
    response_model=SavedChartRead,
    dependencies=[Depends(require_csrf)],
    summary="Edit a saved native chart (type, field mappings, labels)",
)
def update_saved_chart(
    dataset_id: UUID,
    chart_id: str,
    payload: SavedChartUpsertRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> SavedChartRead:
    try:
        return svc.upsert_saved_chart(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
            chart_id=chart_id,
        )
    except (ChartSpecError, DatasetServiceError) as exc:
        _raise_http(exc)
        raise


@router.delete(
    "/datasets/{dataset_id}/saved-charts/{chart_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf)],
    summary="Delete a saved chart (creator, owner, or admin)",
)
def delete_saved_chart(
    dataset_id: UUID,
    chart_id: str,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> Response:
    try:
        svc.delete_saved_chart(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, chart_id=chart_id, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        _raise_http(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/dashboards/{dashboard_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf)],
    summary="Delete an entire dashboard and all of its widgets",
)
def delete_dashboard(
    dashboard_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> Response:
    try:
        svc.delete_dashboard(
            tenant_ctx=tenant_ctx, dashboard_id=dashboard_id, correlation_id=corr_id
        )
    except DatasetServiceError as exc:
        _raise_http(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/dashboards/{dashboard_id}/widgets/{widget_id}",
    response_model=DashboardRead,
    dependencies=[Depends(require_csrf)],
    summary="Remove one chart/KPI widget from a dashboard (creates a new dashboard version)",
)
def delete_dashboard_widget(
    dashboard_id: UUID,
    widget_id: str,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> DashboardRead:
    try:
        return svc.delete_dashboard_widget(
            tenant_ctx=tenant_ctx,
            dashboard_id=dashboard_id,
            widget_id=widget_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        _raise_http(exc)
        raise


@router.delete(
    "/reports/{report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf)],
    summary="Delete a generated/saved report and its version history",
)
def delete_final_report(
    report_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AnalyticsWorkbenchService, Depends(_get_workbench_service)],
) -> Response:
    try:
        svc.delete_final_report(tenant_ctx=tenant_ctx, report_id=report_id, correlation_id=corr_id)
    except DatasetServiceError as exc:
        _raise_http(exc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
