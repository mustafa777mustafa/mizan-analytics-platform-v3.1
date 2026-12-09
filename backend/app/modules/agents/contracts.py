"""Versioned Phase 3 Standard Agent Input and Output Contracts (v3.0.0)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

DataScopeCategory = Literal["category_a", "category_b", "category_c"]
AgentTaskStatus = Literal["completed", "failed", "blocked", "partial"]


class ToolCallTrace(BaseModel):
    """Auditable summary of a single backend-validated tool invocation."""

    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(min_length=1, max_length=128)
    status: Literal["success", "denied", "failed", "timeout"]
    duration_ms: float = Field(default=0.0, ge=0.0)
    row_count: int | None = Field(default=None, ge=0)
    truncated: bool = False
    error: str | None = None


class TokenUsageMetrics(BaseModel):
    """Sanitized token consumption metrics."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class ModelRequirements(BaseModel):
    """Capability-based model routing requirements declared per task."""

    model_config = ConfigDict(extra="forbid")

    required_capability: str = Field(default="structured_output")
    task_category: str = Field(default="business_interpretation")
    require_structured_output: bool = True
    require_tool_calling: bool = False
    min_context_window: int = Field(default=8192, ge=1024)
    preferred_model_id: str | None = None


class StandardAgentInputContract(BaseModel):
    """Standardized, minimized, tenant-scoped input contract for all Phase 3 agents."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(default_factory=lambda: str(uuid4()))
    workflow_id: str = Field(min_length=1)
    stage_id: int = Field(ge=1, le=12)
    agent_id: str = Field(min_length=1, max_length=64)
    task_id: str = Field(default_factory=lambda: str(uuid4()))
    tenant_id: str = Field(min_length=1)
    workspace_id: str | None = None
    project_id: str = Field(min_length=1)
    dataset_id: str | None = None
    dataset_version: int | None = Field(default=None, ge=1)
    task_description: str = Field(min_length=1, max_length=2000)
    business_objective: str = Field(default="general", max_length=500)
    metadata_reference: str | None = None
    data_understanding_reference: str | None = None
    domain_context_reference: str | None = None
    exploration_result_references: list[str] = Field(default_factory=list)
    previous_stage_output_references: list[str] = Field(default_factory=list)
    tool_permissions: list[str] = Field(default_factory=list)
    allowed_data_scope: DataScopeCategory = "category_c"
    model_requirements: ModelRequirements = Field(default_factory=ModelRequirements)
    output_schema_version: str = Field(default="3.0.0", min_length=1, max_length=32)
    execution_deadline: datetime | None = None
    correlation_id: str = Field(default_factory=lambda: str(uuid4()))


class StandardAgentOutputContract(BaseModel):
    """Standardized, schema-validated output contract returned by every Phase 3 agent."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(min_length=1)
    task_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1, max_length=64)
    stage_id: int = Field(ge=1, le=12)
    status: AgentTaskStatus
    summary: str = Field(min_length=1, max_length=4000)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    output_references: list[str] = Field(default_factory=list)
    recommendations: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    model_used: str = Field(default="deterministic-engine")
    tool_usage: list[ToolCallTrace] = Field(default_factory=list)
    token_usage: TokenUsageMetrics | None = None
    duration_ms: float = Field(default=0.0, ge=0.0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    schema_version: str = Field(default="3.0.0", min_length=1, max_length=32)


class ContractValidationError(ValueError):
    """Raised when an agent output fails schema validation."""


def validate_agent_output_contract(payload: dict[str, Any] | StandardAgentOutputContract) -> StandardAgentOutputContract:
    """Strictly validate an agent output against StandardAgentOutputContract."""
    if isinstance(payload, StandardAgentOutputContract):
        return payload
    if not isinstance(payload, dict):
        raise ContractValidationError("Agent output must be a structured JSON object, not free-form text.")
    try:
        return StandardAgentOutputContract.model_validate(payload)
    except ValidationError as exc:
        raise ContractValidationError(f"Invalid agent output contract: {exc}") from exc
