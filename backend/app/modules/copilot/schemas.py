"""Versioned schemas and contracts for the Mizan Natural Language Data Copilot."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

CopilotLifecycleState = Literal[
    "RECEIVE_REQUEST",
    "UNDERSTAND_INTENT",
    "RESOLVE_CONTEXT",
    "INSPECT_METADATA",
    "PLAN_OPERATION",
    "GENERATE_OPERATION_SPECIFICATION",
    "VALIDATE_PLAN",
    "ESTIMATE_IMPACT",
    "PRESENT_CUSTOMER_PREVIEW",
    "OBTAIN_REQUIRED_APPROVAL",
    "COMPILE_EXECUTABLE_CODE",
    "EXECUTE_IN_SANDBOX",
    "VALIDATE_RESULT",
    "PRESENT_RESULT",
    "PERSIST_OUTPUT_AND_PROVENANCE",
    "NEEDS_CLARIFICATION",
    "REJECTED",
    "CANCELLED",
    "FAILED",
]

CopilotOperationType = Literal[
    "data_transformation",
    "data_cleaning",
    "data_filtering",
    "data_exploration",
    "statistical_analysis",
    "kpi_creation",
    "chart_creation",
    "comparison",
    "feature_engineering",
    "report_generation",
    "recommendation_generation",
    "workflow_instructions",
]

CopilotSection = Literal[
    "data_preparation",
    "workflow",
    "kpi_builder",
    "chart_builder",
    "exploration",
    "reports",
]


class CopilotContextRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str | None = None
    project_id: str | None = None
    dataset_id: str | None = None
    dataset_version: int | None = Field(default=None, ge=1)
    workflow_run_id: str | None = None
    stage_number: int | None = Field(default=None, ge=1, le=12)
    section: CopilotSection = "exploration"


class CopilotInstructionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: str = Field(min_length=2, max_length=2000)
    language: Literal["ar", "en"] = "en"
    context: CopilotContextRef = Field(default_factory=CopilotContextRef)
    conversation_id: str | None = None
    clarification_response: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class CopilotIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_type: CopilotOperationType
    customer_objective: str
    relevant_columns: list[str] = Field(default_factory=list)
    missing_or_invalid_columns: list[str] = Field(default_factory=list)
    filters: list[dict[str, Any]] = Field(default_factory=list)
    time_period: str | None = None
    aggregation_method: str | None = None
    grouping_dimensions: list[str] = Field(default_factory=list)
    expected_output: str
    constraints: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    is_data_changing: bool = False
    needs_clarification: bool = False
    clarification_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class CopilotOperationSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: str = Field(default_factory=lambda: str(uuid4()))
    operation_type: CopilotOperationType
    customer_request: str
    interpreted_objective: str
    workspace_id: str | None = None
    project_id: str | None = None
    dataset_id: str | None = None
    dataset_version: int | None = None
    input_columns: list[str] = Field(default_factory=list)
    input_references: list[str] = Field(default_factory=list)
    filters: list[dict[str, Any]] = Field(default_factory=list)
    aggregations: list[dict[str, Any]] = Field(default_factory=list)
    grouping_dimensions: list[str] = Field(default_factory=list)
    transformation_steps: list[dict[str, Any]] = Field(default_factory=list)
    expected_output: str
    execution_method: Literal["kpi_engine", "chart_spec", "preprocessing_service", "sandbox_python", "sql_read_only", "workflow_stage"]
    required_tools: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    estimated_impact: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    validation_rules: list[str] = Field(default_factory=list)
    approval_requirements: dict[str, Any] = Field(default_factory=dict)
    specification_version: str = "1.0.0"
    kpi_spec: dict[str, Any] | None = None
    chart_spec: dict[str, Any] | None = None
    prep_spec: dict[str, Any] | None = None


class CopilotCustomerPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    what_i_understood: str
    what_i_will_do: list[str] = Field(default_factory=list)
    data_i_will_use: dict[str, Any] = Field(default_factory=dict)
    expected_result: str
    expected_impact: dict[str, Any] = Field(default_factory=dict)
    approval_requirements: dict[str, Any] = Field(default_factory=dict)


class CopilotPlanResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(default_factory=lambda: str(uuid4()))
    conversation_id: str
    lifecycle_state: CopilotLifecycleState
    intent: CopilotIntent
    operation_spec: CopilotOperationSpec
    preview: CopilotCustomerPreview
    compiled_code_preview: str | None = None
    compiled_language: Literal["python", "sql", "declarative_spec"] = "declarative_spec"
    validation_errors: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    model_used: str = "deterministic-copilot-planner"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CopilotExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(min_length=1)
    approved: bool = True
    privileged_approved: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)


class CopilotExecutionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    execution_id: str = Field(default_factory=lambda: str(uuid4()))
    lifecycle_state: CopilotLifecycleState
    what_was_executed: str
    data_used: dict[str, Any] = Field(default_factory=dict)
    what_changed: list[str] = Field(default_factory=list)
    actual_result: dict[str, Any] = Field(default_factory=dict)
    generated_artifact_id: str | None = None
    dataset_version_before: int | None = None
    dataset_version_after: int | None = None
    output_references: list[str] = Field(default_factory=list)
    validation_outcome: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    provenance: dict[str, Any] = Field(default_factory=dict)
    executed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
