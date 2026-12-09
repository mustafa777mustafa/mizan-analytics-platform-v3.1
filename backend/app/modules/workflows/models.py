"""SQLAlchemy 2.x ORM models for workflow_runs, workflow_stages, and kpi_definitions."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WorkflowRunModel(Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["workspaces.id", "workspaces.tenant_id"],
            ondelete="RESTRICT",
            name="fk_workflow_runs_workspace_tenant",
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_workflow_runs_project_tenant",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_workflow_runs_id_tenant"),
        CheckConstraint(
            "execution_mode IN ('autonomous', 'guided', 'human_approval', 'advisor', 'manual')",
            name="workflow_execution_mode_valid",
        ),
        CheckConstraint(
            "status IN ('idle', 'running', 'paused', 'awaiting_approval', 'completed', 'failed')",
            name="workflow_run_status_valid",
        ),
        CheckConstraint(
            "current_stage_number >= 1 AND current_stage_number <= 12",
            name="workflow_current_stage_range",
        ),
        Index("ix_workflow_runs_tenant_project", "tenant_id", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    execution_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="guided", server_default=text("'guided'")
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="idle", server_default=text("'idle'")
    )
    business_context: Mapped[str] = mapped_column(
        String(64), nullable=False, default="general", server_default=text("'general'")
    )
    custom_context_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    detected_classification: Mapped[str | None] = mapped_column(String(100), nullable=True)
    classification_override: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="csv", server_default=text("'csv'")
    )
    current_stage_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    policy_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    recovery_checkpoint: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    last_checkpoint_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class WorkflowStageModel(Base):
    __tablename__ = "workflow_stages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workflow_run_id", "tenant_id"],
            ["workflow_runs.id", "workflow_runs.tenant_id"],
            ondelete="CASCADE",
            name="fk_workflow_stages_run_tenant",
        ),
        UniqueConstraint("workflow_run_id", "stage_number", name="uq_workflow_stage_run_num"),
        CheckConstraint(
            "stage_number >= 1 AND stage_number <= 12",
            name="workflow_stage_number_range",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'awaiting_approval', 'completed', 'skipped', 'failed')",
            name="workflow_stage_status_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    workflow_run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    stage_number: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default=text("'pending'")
    )
    input_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    output_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    recommendations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    custom_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_results: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    warnings: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    errors: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    execution_history: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class KpiDefinitionModel(Base):
    __tablename__ = "kpi_definitions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_kpi_definitions_project_tenant",
        ),
        ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_kpi_definitions_dataset_tenant",
        ),
        Index("ix_kpi_definitions_tenant_dataset", "tenant_id", "dataset_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    label_ar: Mapped[str | None] = mapped_column(String(200), nullable=True)
    label_en: Mapped[str | None] = mapped_column(String(200), nullable=True)
    formula: Mapped[str] = mapped_column(String(500), nullable=False)
    aggregation: Mapped[str] = mapped_column(
        String(32), nullable=False, default="sum", server_default=text("'sum'")
    )
    value_column: Mapped[str] = mapped_column(String(255), nullable=False)
    secondary_column: Mapped[str | None] = mapped_column(String(255), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    number_format: Mapped[str] = mapped_column(
        String(64), nullable=False, default=",.2f", server_default=text("',.2f'")
    )
    business_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    required_columns: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    computed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_valid: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    validation_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_ai_generated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
