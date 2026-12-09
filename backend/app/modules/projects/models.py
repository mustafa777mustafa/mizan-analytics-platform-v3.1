"""SQLAlchemy 2.x ORM models for projects, datasets, versions, uploads, and cleanup outbox."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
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

DATASET_STORAGE_KEY_REGEX = (
    r"^tenants/[0-9a-f-]+/workspaces/[0-9a-f-]+/projects/[0-9a-f-]+/"
    r"datasets/[0-9a-f-]+/versions/[0-9a-f-]+/[0-9a-f-]+\.(csv|xlsx|parquet|json)$"
)
SHA256_HEX_REGEX = r"^[0-9a-f]{64}$"


class ProjectModel(Base):
    __tablename__ = "projects"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["workspaces.id", "workspaces.tenant_id"],
            ondelete="RESTRICT",
            name="fk_projects_workspace_tenant",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_projects_id_tenant"),
        UniqueConstraint("workspace_id", "name", name="uq_projects_workspace_name"),
        CheckConstraint("char_length(btrim(name)) > 0", name="project_name_non_empty"),
        CheckConstraint("status IN ('active', 'archived')", name="project_status_valid"),
        Index("ix_projects_tenant_workspace", "tenant_id", "workspace_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="active",
        server_default=text("'active'"),
    )
    policy_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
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


class DatasetMetadataModel(Base):
    __tablename__ = "dataset_metadata"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_dataset_metadata_project_tenant",
        ),
        UniqueConstraint("id", "tenant_id", name="uq_dataset_metadata_id_tenant"),
        UniqueConstraint("project_id", "name", name="uq_dataset_metadata_project_name"),
        CheckConstraint("char_length(btrim(name)) > 0", name="dataset_name_non_empty"),
        CheckConstraint(
            "source_type IN ('csv', 'xlsx', 'parquet', 'json', 'manual')",
            name="dataset_source_type_valid",
        ),
        CheckConstraint(
            "status IN ('registered', 'profiling', 'ready', 'failed', 'archived')",
            name="dataset_status_valid",
        ),
        CheckConstraint(
            "byte_size IS NULL OR byte_size > 0",
            name="dataset_byte_size_positive",
        ),
        CheckConstraint(
            "current_version_number IS NULL OR current_version_number >= 1",
            name="dataset_current_version_positive",
        ),
        CheckConstraint(
            f"sha256_checksum IS NULL OR sha256_checksum ~ '{SHA256_HEX_REGEX}'",
            name="dataset_sha256_hex",
        ),
        CheckConstraint(
            f"storage_key IS NULL OR storage_key ~ '{DATASET_STORAGE_KEY_REGEX}'",
            name="dataset_storage_key_format",
        ),
        Index("ix_dataset_metadata_tenant_project", "tenant_id", "project_id"),
        Index(
            "ix_dataset_metadata_schema_gin",
            "schema_metadata",
            postgresql_using="gin",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_folders.id", ondelete="SET NULL", name="fk_dataset_metadata_folder"),
        nullable=True,
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="SET NULL", name="fk_dataset_metadata_source"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    byte_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sha256_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_version_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schema_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="registered",
        server_default=text("'registered'"),
    )
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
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


class DatasetVersionModel(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_dataset_versions_dataset_tenant",
        ),
        UniqueConstraint(
            "id",
            "tenant_id",
            name="uq_dataset_versions_id_tenant",
        ),
        UniqueConstraint(
            "dataset_id",
            "version_number",
            name="uq_dataset_versions_dataset_version",
        ),
        CheckConstraint("version_number >= 1", name="dataset_version_number_positive"),
        CheckConstraint(
            "byte_size IS NULL OR byte_size > 0",
            name="dataset_version_byte_size_positive",
        ),
        CheckConstraint(
            f"sha256_checksum IS NULL OR sha256_checksum ~ '{SHA256_HEX_REGEX}'",
            name="dataset_version_sha256_hex",
        ),
        CheckConstraint(
            f"storage_key IS NULL OR storage_key ~ '{DATASET_STORAGE_KEY_REGEX}'",
            name="dataset_version_storage_key_format",
        ),
        Index("ix_dataset_versions_tenant_dataset", "tenant_id", "dataset_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    byte_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sha256_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    etag: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    schema_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    metadata_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class DatasetUploadSessionModel(Base):
    __tablename__ = "dataset_upload_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_upload_sessions_dataset_tenant",
        ),
        ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_upload_sessions_project_tenant",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["workspaces.id", "workspaces.tenant_id"],
            ondelete="RESTRICT",
            name="fk_upload_sessions_workspace_tenant",
        ),
        UniqueConstraint("object_key", name="uq_dataset_upload_sessions_object_key"),
        CheckConstraint("target_version_number >= 1", name="upload_version_positive"),
        CheckConstraint(
            "source_type IN ('csv', 'xlsx', 'parquet', 'json')",
            name="upload_source_type_valid",
        ),
        CheckConstraint("declared_byte_size > 0", name="upload_byte_size_positive"),
        CheckConstraint(
            "status IN ('pending', 'completed', 'failed', 'expired', 'aborted')",
            name="upload_status_valid",
        ),
        CheckConstraint(
            f"object_key ~ '{DATASET_STORAGE_KEY_REGEX}'",
            name="upload_object_key_format",
        ),
        Index("ix_dataset_upload_sessions_tenant_dataset", "tenant_id", "dataset_id"),
        Index("ix_dataset_upload_sessions_status_expires", "status", "expires_at"),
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
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    target_version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    declared_content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    declared_byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class StorageCleanupOutboxModel(Base):
    __tablename__ = "storage_cleanup_outbox"
    # No FK to dataset_metadata (migration 20261208_0015): cleanup items must outlive a
    # permanently deleted dataset so object removal can be retried.
    __table_args__ = (
        CheckConstraint(
            "reason IN ('dataset_archived', 'upload_failed', 'upload_expired', 'upload_aborted', "
            "'dataset_deleted', 'version_deleted', 'project_deleted')",
            name="cleanup_reason_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'succeeded', 'dead_letter')",
            name="cleanup_status_valid",
        ),
        CheckConstraint("attempt_count >= 0", name="cleanup_attempts_non_negative"),
        CheckConstraint("max_attempts >= 1", name="cleanup_max_attempts_positive"),
        Index("ix_storage_cleanup_outbox_pending", "status", "next_attempt_at"),
        Index("ix_storage_cleanup_outbox_tenant_dataset", "tenant_id", "dataset_id"),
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
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10,
        server_default=text("10"),
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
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
