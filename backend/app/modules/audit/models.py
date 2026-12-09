"""SQLAlchemy 2.x ORM model for append-only, immutable audit records."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AuditRecordModel(Base):
    """Append-only audit trail protected by PostgreSQL triggers and role privileges."""

    __tablename__ = "audit_records"
    __table_args__ = (
        CheckConstraint(
            "actor_type IN ('user', 'system', 'agent', 'admin')",
            name="audit_actor_type_valid",
        ),
        CheckConstraint(
            "(actor_type IN ('system', 'agent')) OR (actor_id IS NOT NULL)",
            name="audit_actor_id_required_for_human",
        ),
        CheckConstraint("char_length(btrim(action)) > 0", name="audit_action_non_empty"),
        CheckConstraint(
            "char_length(btrim(resource_type)) > 0",
            name="audit_resource_type_non_empty",
        ),
        CheckConstraint(
            "char_length(btrim(correlation_id)) > 0",
            name="audit_correlation_id_non_empty",
        ),
        Index("ix_audit_records_tenant_created_at", "tenant_id", "created_at"),
        Index("ix_audit_records_correlation_id", "correlation_id"),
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
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="system",
        server_default=text("'system'"),
    )
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
