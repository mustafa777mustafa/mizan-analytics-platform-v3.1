"""Pydantic schemas for Phase 03 ExploratoryContext and EDA API responses."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProfileDatasetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_number: int | None = Field(default=None, ge=1)


class TopValueEntry(BaseModel):
    value: str
    count: int
    percentage: float | None = None


class HistogramBinRead(BaseModel):
    bin_start: float
    bin_end: float
    count: int


class ColumnProfileRead(BaseModel):
    name: str
    dtype: str
    semantic_kind: Literal["identifier", "numeric", "categorical", "datetime", "boolean", "text"]
    non_null_count: int
    null_count: int
    null_ratio: float
    unique_count: int
    is_pii: bool = False
    pii_type: str | None = None
    min_value: str | float | int | None = None
    max_value: str | float | int | None = None
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    q25: float | None = None
    q75: float | None = None
    outliers_iqr_count: int = 0
    datetime_invalid_count: int = 0
    histogram_bins: list[HistogramBinRead] = Field(default_factory=list)
    top_values: list[TopValueEntry] = Field(default_factory=list)


class CorrelationPairRead(BaseModel):
    column_a: str
    column_b: str
    pearson_r: float


class KpiCandidateRead(BaseModel):
    key: str
    label_ar: str
    label_en: str
    column: str | None = None
    metric_type: str
    value: float
    formatted_value: str


class QualityWarningRead(BaseModel):
    code: str
    severity: Literal["info", "warning", "high"]
    column: str | None = None
    message_ar: str
    message_en: str


class PiiColumnFindingRead(BaseModel):
    column: str
    pii_type: str
    masked_count: int
    strategy: str


class TargetAnalysisRead(BaseModel):
    column: str
    task_type: Literal["classification", "regression"]
    unique_count: int
    class_distribution: list[TopValueEntry] = Field(default_factory=list)
    imbalance_ratio: float | None = None
    mean: float | None = None
    median: float | None = None
    std: float | None = None


class ExplorationRecommendationRead(BaseModel):
    code: str
    priority: Literal["high", "medium", "low"]
    column: str | None = None
    title_ar: str
    title_en: str
    rationale_ar: str
    rationale_en: str


class ExploratoryContextRead(BaseModel):
    dataset_id: UUID
    dataset_name: str
    version_number: int
    source_type: str
    selected_worksheet: str | None = None
    row_count: int
    column_count: int
    duplicate_row_count: int
    memory_estimate_bytes: int
    columns: list[ColumnProfileRead]
    numeric_correlations: list[CorrelationPairRead] = Field(default_factory=list)
    kpi_candidates: list[KpiCandidateRead] = Field(default_factory=list)
    quality_warnings: list[QualityWarningRead] = Field(default_factory=list)
    pii_summary: list[PiiColumnFindingRead] = Field(default_factory=list)
    masked_sample_rows: list[dict[str, Any]] = Field(default_factory=list)
    target_analysis: TargetAnalysisRead | None = None
    recommendations: list[ExplorationRecommendationRead] = Field(default_factory=list)
    analysis_config: dict[str, Any] = Field(default_factory=dict)
    sandbox_duration_ms: float
    profiled_at: datetime


class DatasetProfileResponse(BaseModel):
    profile_id: UUID
    tenant_id: UUID
    dataset_id: UUID
    dataset_version_id: UUID
    version_number: int
    context: ExploratoryContextRead
    created_at: datetime


FeatureSuitabilityStatus = Literal[
    "recommended_now",
    "potentially_useful",
    "not_suitable",
    "redundant",
    "low_value",
    "requires_additional_data",
]


class FeatureAdvisorItem(BaseModel):
    feature_key: str
    title_en: str
    title_ar: str
    status: FeatureSuitabilityStatus
    confidence: float = Field(ge=0.0, le=1.0)
    rationale_en: str
    rationale_ar: str
    matched_columns: list[str] = Field(default_factory=list)
    missing_prerequisites: list[str] = Field(default_factory=list)
    suggested_next_step_en: str
    suggested_next_step_ar: str


class FeatureAdvisorResponse(BaseModel):
    dataset_id: UUID
    version_number: int
    row_count: int
    column_count: int
    summary_en: str
    summary_ar: str
    recommendations: list[FeatureAdvisorItem] = Field(default_factory=list)
