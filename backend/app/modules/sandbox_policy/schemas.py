"""Pydantic contracts for AST validation and isolated Python execution limits."""

from typing import Literal

from pydantic import BaseModel, Field


class SandboxLimits(BaseModel):
    """Resource limits enforced per isolated sandbox execution task."""

    timeout_seconds: int = Field(default=15, ge=1, le=120)
    max_memory_mb: int = Field(default=512, ge=64, le=4096)
    max_cpu_seconds: int = Field(default=10, ge=1, le=60)
    network_disabled: bool = True


class AstValidationResult(BaseModel):
    """Structured result from static AST inspection before any execution."""

    allowed: bool
    violations: list[str] = Field(default_factory=list)


class ExecutionProposalContract(BaseModel):
    """Approval-gated proposal contract required prior to data-changing execution."""

    proposal_id: str
    tenant_id: str
    project_id: str
    dataset_version_id: str
    mutates_data: bool
    approval_status: Literal[
        "pending_approval",
        "approved",
        "rejected",
        "clarification_required",
    ]
    python_code: str | None = None
    validation_rules: list[str] = Field(default_factory=list)
    expected_changes: list[str] = Field(default_factory=list)
