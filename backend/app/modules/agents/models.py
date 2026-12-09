"""SQLAlchemy 2.x ORM model for approval-gated Phase 04 ExecutionProposals."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ExecutionProposalModel(Base):
    __tablename__ = "execution_proposals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_execution_proposals_project_tenant",
        ),
        ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_execution_proposals_dataset_tenant",
        ),
        ForeignKeyConstraint(
            ["dataset_version_id", "tenant_id"],
            ["dataset_versions.id", "dataset_versions.tenant_id"],
            ondelete="RESTRICT",
            name="fk_execution_proposals_version_tenant",
        ),
        CheckConstraint(
            "agent_role IN ("
            "'orchestrator', 'research', 'data_understanding', 'data_quality', "
            "'data_cleaning', 'feature_engineering', 'eda', 'kpi_metrics', "
            "'visualization', 'insights', 'reporting'"
            ")",
            name="proposal_agent_role_valid",
        ),
        CheckConstraint(
            "operation_kind IN ('read_only_analysis', 'data_mutation', "
            "'schema_mutation', 'artifact_export')",
            name="proposal_operation_kind_valid",
        ),
        CheckConstraint(
            "approval_status IN ('pending_approval', 'approved', "
            "'rejected', 'clarification_required')",
            name="proposal_approval_status_valid",
        ),
        Index("ix_execution_proposals_tenant_dataset", "tenant_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    resulting_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    resulting_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    agent_role: Mapped[str] = mapped_column(String(64), nullable=False)
    operation_kind: Mapped[str] = mapped_column(String(64), nullable=False)
    mutates_data: Mapped[bool] = mapped_column(Boolean, nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="pending_approval",
        server_default=text("'pending_approval'"),
    )
    summary_ar: Mapped[str] = mapped_column(Text, nullable=False)
    summary_en: Mapped[str] = mapped_column(Text, nullable=False)
    python_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_rules: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    expected_changes: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    execution_result: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    decided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
