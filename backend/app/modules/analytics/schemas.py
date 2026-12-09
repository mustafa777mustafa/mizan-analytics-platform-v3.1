"""Pydantic contracts for Phase 05 grid editing, Plotly charts, Memory, & reports."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class GridPreviewResponse(BaseModel):
    dataset_id: UUID
    version_number: int
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int
    pii_masked: bool = True


class GridCellEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row_index: int = Field(ge=0)
    column: str = Field(min_length=1, max_length=255)
    new_value: str | int | float | bool | None = None


class GridCommitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edits: list[GridCellEdit] = Field(min_length=1, max_length=500)
    summary: str = Field(default="Interactive grid cell edits", min_length=1, max_length=500)


class GridCommitResponse(BaseModel):
    dataset_id: UUID
    new_version_number: int
    applied_edits: int
    row_count: int


class ChartBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chart_type: Literal["bar", "line", "scatter", "histogram", "pie", "area", "box"] = "bar"
    x_column: str = Field(min_length=1, max_length=255)
    y_column: str | None = Field(default=None, max_length=255)
    series_column: str | None = Field(default=None, max_length=255)
    aggregation: Literal["none", "sum", "avg", "count", "min", "max"] = "none"
    grouping: str | None = Field(default=None, max_length=255)
    filters: list[dict[str, Any]] = Field(default_factory=list)
    sorting: Literal["none", "x_asc", "x_desc", "y_asc", "y_desc"] = "none"
    title: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    colors: list[str] = Field(default_factory=list)
    labels: dict[str, str] = Field(default_factory=dict)
    legend_visible: bool = True
    number_format: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, max_length=32)
    size: Literal["sm", "md", "lg", "full"] = "md"
    position: int | None = Field(default=None, ge=0)
    version_number: int | None = Field(default=None, ge=1)


class ChartBuildResponse(BaseModel):
    dataset_id: UUID
    version_number: int
    chart_type: str
    title: str
    plotly_figure: dict[str, Any]


DashboardCategory = Literal[
    "general",
    "data_quality",
    "financial",
    "performance_kpi",
    "operational",
    "project_specific",
]


class DashboardCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    widgets: list[dict[str, Any]] = Field(default_factory=list)
    category: DashboardCategory = "general"
    filter_config: dict[str, Any] = Field(default_factory=dict)
    layout_config: dict[str, Any] = Field(default_factory=dict)


class DashboardUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    widgets: list[dict[str, Any]] | None = None
    state: Literal["ai_suggested", "user_customized", "published"] | None = None
    category: DashboardCategory | None = None
    filter_config: dict[str, Any] | None = None
    layout_config: dict[str, Any] | None = None


class DashboardRestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_number: int = Field(ge=1)


class DashboardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    dataset_id: UUID
    title: str
    description: str | None = None
    widgets: list[dict[str, Any]]
    state: str = "ai_suggested"
    category: str = "general"
    filter_config: dict[str, Any] = Field(default_factory=dict)
    layout_config: dict[str, Any] = Field(default_factory=dict)
    version_number: int = 1
    ai_proposal_snapshot: list[dict[str, Any]] = Field(default_factory=list)
    version_history: list[dict[str, Any]] = Field(default_factory=list)
    created_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


class PublishChartToDashboardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chart_id: str | None = Field(default=None, max_length=128)
    title: str = Field(min_length=1, max_length=200)
    spec: dict[str, Any]
    source: Literal["ai_generated", "user_created", "workflow", "preprocessing"] = "user_created"
    dashboard_id: UUID | None = None
    create_dashboard_title: str | None = Field(default=None, min_length=1, max_length=200)
    category: DashboardCategory = "general"
    size: Literal["sm", "md", "lg", "full"] = "md"
    col_span: int = Field(default=1, ge=1, le=2)
    update_if_exists: bool = True


class PublishChartToDashboardResponse(BaseModel):
    dashboard: DashboardRead
    widget_id: str
    action: Literal["created_dashboard_and_published", "published", "updated_existing"]


class MultiDashboardSuggestionItem(BaseModel):
    category: DashboardCategory
    title: str
    title_ar: str
    description: str
    description_ar: str
    reason: str
    reason_ar: str
    widget_count: int
    sample_titles: list[str] = Field(default_factory=list)
    widgets: list[dict[str, Any]] = Field(default_factory=list)


class MultiDashboardSuggestionsResponse(BaseModel):
    dataset_id: UUID
    suggestions: list[MultiDashboardSuggestionItem] = Field(default_factory=list)


class AutoOrganizeDashboardsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    categories: list[DashboardCategory] | None = None


class AutoOrganizeDashboardsResponse(BaseModel):
    dataset_id: UUID
    created_or_updated: list[DashboardRead] = Field(default_factory=list)


class NumericFilterRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min: float | None = None
    max: float | None = None


class DashboardFilterApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date_column: str | None = Field(default=None, max_length=128)
    date_from: str | None = Field(default=None, max_length=64)
    date_to: str | None = Field(default=None, max_length=64)
    categorical: dict[str, list[str]] = Field(default_factory=dict)
    numeric_ranges: dict[str, NumericFilterRange] = Field(default_factory=dict)
    department: str | None = Field(default=None, max_length=128)
    widget_filters: dict[str, dict[str, Any]] = Field(default_factory=dict)
    persist_to_dashboard: bool = False


class FilteredWidgetResult(BaseModel):
    widget_id: str
    matched_rows: int
    data: dict[str, Any] | None = None
    skipped_filters: list[str] = Field(default_factory=list)
    empty: bool = False


class DashboardFilterApplyResponse(BaseModel):
    dashboard_id: UUID
    dataset_id: UUID
    total_rows: int
    matched_rows: int
    active_filter_count: int
    invalid_fields: list[str] = Field(default_factory=list)
    available_columns: list[dict[str, Any]] = Field(default_factory=list)
    widgets: dict[str, FilteredWidgetResult] = Field(default_factory=dict)


class BusinessMemoryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=4000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class BusinessMemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    workspace_id: UUID
    project_id: UUID
    title: str
    content: str
    tags: list[str]
    created_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


class ChartRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chart_id: str
    chart_type: Literal["bar", "line", "scatter", "histogram", "pie"]
    title: str
    description: str
    x_column: str
    y_column: str | None = None
    series_column: str | None = None
    source_columns: list[str] = Field(default_factory=list)
    aggregation: Literal["sum", "avg", "count", "none"] = "sum"
    filters: list[dict[str, Any]] = Field(default_factory=list)
    grouping: str | None = None
    sorting: Literal["asc", "desc", "none"] = "desc"
    dataset_id: UUID
    version_number: int = Field(ge=1)
    analytical_purpose: str
    reason: str
    warnings: list[str] = Field(default_factory=list)
    status: Literal["recommended", "accepted", "rejected"] = "recommended"


class ReportSectionSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=64)
    title_en: str = Field(min_length=1, max_length=200)
    title_ar: str = Field(min_length=1, max_length=200)
    content: str
    authored_by: Literal["ai", "user", "deterministic"] = "deterministic"
    evidence_refs: list[str] = Field(default_factory=list)
    user_notes: str | None = None
    order: int = Field(default=0, ge=0)


class FinalReportAssembleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    workflow_run_id: UUID | None = None


class FinalReportUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    state: Literal["draft", "published"] | None = None
    sections: list[ReportSectionSchema] | None = None


class FinalReportRestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_number: int = Field(ge=1)


class FinalReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    dataset_id: UUID
    workflow_run_id: UUID | None = None
    title: str
    state: str
    version_number: int
    sections: list[dict[str, Any]]
    version_history: list[dict[str, Any]] = Field(default_factory=list)
    created_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Unified native chart engine contracts (shared by AI-generated & manual charts)
# ---------------------------------------------------------------------------

CHART_TYPES: tuple[str, ...] = (
    "bar",
    "horizontal_bar",
    "line",
    "area",
    "pie",
    "donut",
    "scatter",
    "histogram",
    "stacked_bar",
    "grouped_bar",
)

NativeChartType = Literal[
    "bar",
    "horizontal_bar",
    "line",
    "area",
    "pie",
    "donut",
    "scatter",
    "histogram",
    "stacked_bar",
    "grouped_bar",
]


class ChartFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str = Field(min_length=1, max_length=255)
    op: Literal["eq", "neq", "contains", "gt", "gte", "lt", "lte"] = "eq"
    value: str | int | float | bool | None = None


class NativeChartSpec(BaseModel):
    """Single native chart specification. Field roles depend on ``chart_type``.

    - bar / horizontal_bar / line / area: x_field (category or time), y_field (numeric
      unless aggregation=count), optional series_field.
    - stacked_bar / grouped_bar: x_field, y_field, series_field (required).
    - pie / donut: x_field (category), y_field (numeric unless count); no series.
    - scatter: x_field and y_field both numeric; optional categorical series_field.
    - histogram: x_field numeric + bins.
    """

    model_config = ConfigDict(extra="forbid")

    chart_type: NativeChartType = "bar"
    title: str | None = Field(default=None, max_length=255)
    title_ar: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    x_field: str | None = Field(default=None, max_length=255)
    y_field: str | None = Field(default=None, max_length=255)
    series_field: str | None = Field(default=None, max_length=255)
    aggregation: Literal["sum", "avg", "count", "min", "max"] = "sum"
    bins: int = Field(default=10, ge=2, le=100)
    sort: Literal["none", "x_asc", "x_desc", "y_asc", "y_desc"] = "none"
    limit: int = Field(default=30, ge=1, le=200)
    x_label: str | None = Field(default=None, max_length=255)
    y_label: str | None = Field(default=None, max_length=255)
    unit: str | None = Field(default=None, max_length=32)
    show_legend: bool = True
    show_values: bool = False
    filters: list[ChartFilter] = Field(default_factory=list, max_length=20)
    version_number: int | None = Field(default=None, ge=1)


class ChartSeries(BaseModel):
    name: str
    values: list[float | None] = Field(default_factory=list)


class ChartPoint(BaseModel):
    x: float
    y: float
    series: str | None = None


class ChartBin(BaseModel):
    start: float
    end: float
    count: int


class NativeChartData(BaseModel):
    chart_type: NativeChartType
    title: str
    title_ar: str | None = None
    x_label: str
    y_label: str
    unit: str | None = None
    aggregation: str = "sum"
    categories: list[str] = Field(default_factory=list)
    series: list[ChartSeries] = Field(default_factory=list)
    points: list[ChartPoint] = Field(default_factory=list)
    bins: list[ChartBin] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    warnings: list[str] = Field(default_factory=list)


class NativeChartResponse(BaseModel):
    mizan_chart: Literal[1] = 1
    source: str = "user_created"
    dataset_id: UUID
    version_number: int
    spec: NativeChartSpec
    data: NativeChartData


class ChartNormalizeRequest(BaseModel):
    """Loose AI/agent chart spec (any known alias keys) to be normalized server-side."""

    model_config = ConfigDict(extra="allow")


class SavedChartUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spec: NativeChartSpec
    source: Literal["ai_generated", "user_created"] = "user_created"
    size: Literal["sm", "md", "lg", "full"] = "md"


class SavedChartRead(BaseModel):
    id: str
    dataset_id: UUID
    spec: NativeChartSpec
    source: str = "user_created"
    size: str = "md"
    created_by: UUID | None = None
    created_at: str | None = None
    updated_at: str | None = None
