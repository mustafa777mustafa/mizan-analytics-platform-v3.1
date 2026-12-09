"""Pydantic contracts for Phase 04 CrewAI orchestration, grounding, and ExecutionProposals."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AgentAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=2, max_length=2000)
    version_number: int | None = Field(default=None, ge=1)


class GroundingCheckRead(BaseModel):
    passed: bool
    tolerance: float
    total_numbers_checked: int
    violations: list[str] = Field(default_factory=list)


class AgentStageRead(BaseModel):
    """One stage of the five-agent CrewAI pipeline and its grounded JSON output."""

    stage: str
    agent_role: str
    output: dict[str, Any] = Field(default_factory=dict)
    guardrail_retries: int = 0


class AgentAnalyzeResponse(BaseModel):
    dataset_id: UUID
    version_number: int
    mode: str
    provider: str = "offline"
    model: str = "rule_narrator"
    summary_ar: str
    summary_en: str
    insights: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    usage: dict[str, int] | None = None
    routing_metadata: dict[str, Any] | None = None
    highlights: list[dict[str, str]] = Field(default_factory=list)
    recommended_charts: list[dict[str, Any]] = Field(default_factory=list)
    grounding: GroundingCheckRead
    agents_consulted: list[str] = Field(default_factory=list)
    agent_stages: list[AgentStageRead] = Field(default_factory=list)


class ExecutionProposalCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: str = Field(min_length=2, max_length=2000)
    custom_python_code: str | None = Field(default=None, max_length=16000)
    version_number: int | None = Field(default=None, ge=1)


class ExecutionProposalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=1000)


class ExecutionProposalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    dataset_id: UUID
    dataset_version_id: UUID
    resulting_version_id: UUID | None = None
    resulting_version_number: int | None = None
    agent_role: str
    operation_kind: str
    mutates_data: bool
    approval_status: str
    summary_ar: str
    summary_en: str
    python_code: str | None = None
    validation_rules: list[str]
    expected_changes: list[str]
    execution_result: dict[str, Any] = Field(default_factory=dict)
    created_by: UUID | None = None
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
