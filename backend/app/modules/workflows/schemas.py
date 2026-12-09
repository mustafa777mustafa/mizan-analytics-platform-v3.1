"""Pydantic schemas for 12-stage workflow, execution modes, data sources, and KPIs."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ExecutionMode = Literal[
    "auto", "interactive", "autonomous", "guided", "human_approval", "advisor", "manual"
]
WorkflowStatus = Literal["idle", "running", "paused", "awaiting_approval", "completed", "failed"]
StageStatus = Literal[
    "pending", "in_progress", "awaiting_approval", "completed", "skipped", "failed"
]
BusinessContext = Literal[
    "sales",
    "finance",
    "customers",
    "inventory",
    "hr",
    "operations",
    "marketing",
    "general",
    "custom",
]
SourceType = Literal["csv", "xlsx", "json", "sql", "rest_api"]
StageActionType = Literal[
    "execute_ai",
    "show_recommendations",
    "accept",
    "reject",
    "edit",
    "custom_instructions",
    "execute_manual",
    "skip",
    "retry",
    "return_to_previous",
]
KpiAggregation = Literal["sum", "avg", "min", "max", "count", "ratio"]

WORKFLOW_STAGE_DEFINITIONS: list[tuple[int, str, str, str]] = [
    (1, "data_source_selection", "اختيار مصدر البيانات", "Data Source Selection"),
    (2, "data_upload_ingestion", "رفع واستيعاب البيانات", "Data Upload and Ingestion"),
    (3, "data_profiling_understanding", "توصيف وفهم البيانات", "Data Profiling and Understanding"),
    (4, "data_quality_assessment", "تقييم جودة البيانات", "Data Quality Assessment"),
    (5, "data_cleaning_preparation", "تنظيف وتجهيز البيانات", "Data Cleaning and Preparation"),
    (6, "data_transformation_modeling", "التحويل والنمذجة", "Data Transformation and Modeling"),
    (7, "exploratory_data_analysis", "التحليل الاستكشافي", "Exploratory Data Analysis"),
    (
        8,
        "business_insights_statistics",
        "الرؤى التجارية والتحليل الإحصائي",
        "Business Insights and Statistical Analysis",
    ),
    (9, "kpi_discovery_generation", "اكتشاف وتوليد المؤشرات", "KPI Discovery and Generation"),
    (
        10,
        "chart_visualization_generation",
        "توليد الرسوم والتصورات",
        "Chart and Visualization Generation",
    ),
    (11, "dashboard_construction", "بناء لوحة المؤشرات", "Dashboard Construction"),
    (12, "report_generation_export", "توليد وتصدير التقارير", "Report Generation and Export"),
]


class WorkflowRunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: UUID | None = None
    execution_mode: ExecutionMode = "guided"
    business_context: BusinessContext = "general"
    custom_context_label: str | None = Field(default=None, max_length=200)
    source_type: SourceType = "csv"


class WorkflowModeSwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_mode: ExecutionMode
    action: Literal["switch", "pause", "resume"] = "switch"


class WorkflowClassificationOverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_context: BusinessContext
    custom_context_label: str | None = Field(default=None, max_length=200)
    classification_override: str | None = Field(default=None, max_length=100)


class StageActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: StageActionType
    custom_instructions: str | None = Field(default=None, max_length=2000)
    edited_parameters: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=128)


class WorkflowStageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workflow_run_id: UUID
    stage_number: int
    stage_key: str
    status: str
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    recommendations: list[dict[str, Any]]
    custom_instructions: str | None = None
    validation_results: dict[str, Any]
    warnings: list[str]
    errors: list[str]
    execution_history: list[dict[str, Any]]
    updated_at: datetime


class WorkflowRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    workspace_id: UUID
    project_id: UUID
    dataset_id: UUID | None = None
    execution_mode: str
    status: str
    business_context: str
    custom_context_label: str | None = None
    detected_classification: str | None = None
    classification_override: str | None = None
    source_type: str
    current_stage_number: int
    progress_percent: int = 0
    policy_config: dict[str, Any] = Field(default_factory=dict)
    recovery_checkpoint: dict[str, Any] = Field(default_factory=dict)
    last_checkpoint_at: datetime | None = None
    stages: list[WorkflowStageRead] = Field(default_factory=list)
    created_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


class WorkflowCheckpointSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selected_stage_number: int | None = Field(default=None, ge=1, le=12)
    dataset_version_number: int | None = Field(default=None, ge=1)
    preprocessing_config: dict[str, Any] = Field(default_factory=dict)
    client_state: dict[str, Any] = Field(default_factory=dict)


class WorkflowRecoveryResponse(BaseModel):
    has_active_recovery: bool
    workspace_id: UUID | None = None
    project_id: UUID | None = None
    dataset_id: UUID | None = None
    dataset_version_number: int | None = None
    workflow_run: WorkflowRunRead | None = None
    pending_approvals_count: int = 0
    pending_recommendation_ids: list[UUID] = Field(default_factory=list)
    preprocessing_history_count: int = 0
    last_checkpoint_at: datetime | None = None


class DataSourceIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    source_type: Literal["json", "sql", "rest_api"]
    json_payload: str | None = Field(default=None, max_length=5_000_000)
    sql_query: str | None = Field(default=None, max_length=4000)
    sqlite_sample_data: list[dict[str, Any]] | None = None
    rest_api_url: str | None = Field(default=None, max_length=2000)
    business_context: BusinessContext = "general"


class DataSourcePreviewResponse(BaseModel):
    dataset_id: UUID
    source_type: str
    detected_classification: str
    classification_confidence: float
    columns: list[str]
    preview_rows: list[dict[str, Any]]
    row_count: int


class KpiCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    label_ar: str | None = Field(default=None, max_length=200)
    label_en: str | None = Field(default=None, max_length=200)
    formula: str = Field(min_length=1, max_length=500)
    aggregation: KpiAggregation = "sum"
    value_column: str = Field(min_length=1, max_length=255)
    secondary_column: str | None = Field(default=None, max_length=255)
    unit: str | None = Field(default=None, max_length=64)
    number_format: str = Field(default=",.2f", max_length=64)
    business_value: str | None = Field(default=None, max_length=2000)


class KpiUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    label_ar: str | None = Field(default=None, max_length=200)
    label_en: str | None = Field(default=None, max_length=200)
    formula: str | None = Field(default=None, min_length=1, max_length=500)
    aggregation: KpiAggregation | None = None
    value_column: str | None = Field(default=None, min_length=1, max_length=255)
    secondary_column: str | None = Field(default=None, max_length=255)
    unit: str | None = Field(default=None, max_length=64)
    number_format: str | None = Field(default=None, max_length=64)
    business_value: str | None = Field(default=None, max_length=2000)


class KpiDefinitionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    dataset_id: UUID
    name: str
    label_ar: str | None = None
    label_en: str | None = None
    formula: str
    aggregation: str
    value_column: str
    secondary_column: str | None = None
    unit: str | None = None
    number_format: str
    business_value: str | None = None
    required_columns: list[str]
    computed_value: float | None = None
    is_valid: bool
    validation_message: str | None = None
    is_ai_generated: bool
    created_at: datetime
    updated_at: datetime
