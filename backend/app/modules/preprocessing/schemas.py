"""Pydantic request and response schemas for preprocessing engine, recommendations, and policies."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.workflows.decision_policy import PolicyOverrideConfig

RecommendationAction = Literal["approve_execute", "modify", "reject", "skip", "defer"]


class PreprocessingPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_key: str = Field(min_length=1, max_length=80)
    columns: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    version_number: int | None = Field(default=None, ge=1)


class PreprocessingExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_key: str = Field(min_length=1, max_length=80)
    columns: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    version_number: int | None = Field(default=None, ge=1)
    workflow_run_id: UUID | None = None
    explicit_approval: bool = True


class PreprocessingPreviewResponse(BaseModel):
    dataset_id: UUID
    source_version_number: int
    operation_key: str
    category: str
    is_destructive: bool
    risk_level: str
    affected_rows: int
    affected_columns: list[str]
    rows_before: int
    rows_after: int
    cols_before: int
    cols_after: int
    before_preview: list[dict[str, Any]]
    after_preview: list[dict[str, Any]]
    validation_passed: bool
    validation_report: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    # Tab payloads for the Data Preparation Center (bounded, JSON-safe)
    affected_data: dict[str, Any] = Field(default_factory=dict)
    processing_results: dict[str, Any] = Field(default_factory=dict)
    output_sample: dict[str, Any] = Field(default_factory=dict)
    column_detection: dict[str, Any] = Field(default_factory=dict)


class PreprocessingOperationLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    project_id: UUID
    workflow_run_id: UUID | None = None
    recommendation_id: UUID | None = None
    source_version_number: int
    target_version_number: int
    operation_key: str
    category: str
    decision_mode: str
    parameters: dict[str, Any]
    affected_columns: list[str]
    affected_rows: int
    before_preview: list[dict[str, Any]]
    after_preview: list[dict[str, Any]]
    validation_report: dict[str, Any]
    rollback_metadata: dict[str, Any]
    correlation_id: str | None = None
    executed_by: UUID | None = None
    created_at: datetime
    # Present on the execute response only (not persisted): UI tab payloads
    affected_data: dict[str, Any] = Field(default_factory=dict)
    processing_results: dict[str, Any] = Field(default_factory=dict)
    output_sample: dict[str, Any] = Field(default_factory=dict)
    column_detection: dict[str, Any] = Field(default_factory=dict)


class RecommendationGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_run_id: UUID | None = None
    version_number: int | None = Field(default=None, ge=1)


class RecommendationDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: RecommendationAction
    modified_operation: str | None = Field(default=None, max_length=80)
    modified_columns: list[str] | None = None
    modified_parameters: dict[str, Any] | None = None
    require_reapproval: bool = False
    rationale: str | None = Field(default=None, max_length=1000)


class PreprocessingRecommendationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    dataset_id: UUID
    workflow_run_id: UUID | None = None
    detected_issue: str
    affected_columns: list[str]
    evidence: dict[str, Any]
    recommended_operation: str
    recommended_parameters: dict[str, Any]
    alternative_operations: list[str]
    explanation: str
    expected_impact: str
    risk_level: str
    confidence_score: float
    decision_mode: str
    approval_status: str
    modified_operation: str | None = None
    modified_parameters: dict[str, Any] | None = None
    decision_history: list[dict[str, Any]]
    result_version_id: UUID | None = None
    correlation_id: str | None = None
    created_at: datetime
    updated_at: datetime


class PolicyUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy: PolicyOverrideConfig


class PolicyUpdateResponse(BaseModel):
    scope: Literal["project", "session"]
    target_id: UUID
    policy: dict[str, Any]


class OperationDetectionRead(BaseModel):
    """Per-operation affected-column detection result for a dataset."""

    operation_key: str
    category: str
    recommended: bool
    reason_ar: str
    reason_en: str
    detected_columns: list[str]
    detection_reliable: bool
    affected_row_count: int
    affected_cells_count: int
    per_column_counts: dict[str, int] = Field(default_factory=dict)
    sample: dict[str, Any] = Field(default_factory=dict)


class PreprocessingAnalysisResponse(BaseModel):
    """Stage-1 profile plus affected-column detection for every registered operation."""

    dataset_id: UUID
    version_number: int
    source: dict[str, Any]
    profile: dict[str, Any]
    operations: list[OperationDetectionRead]
    analyzed_rows: int
    sampled: bool = False


class PreprocessingHistoryDeleteResponse(BaseModel):
    id: UUID
    deleted: bool = True
