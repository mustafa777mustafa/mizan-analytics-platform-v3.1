"""Pydantic contracts for projects, datasets, uploads, downloads, and versions."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectCreate(BaseModel):
    workspace_id: UUID
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: Literal["active", "archived"] = "active"


class ProjectCreateInWorkspace(BaseModel):
    """HTTP payload for creating a project inside an authorized workspace path."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _validate_non_blank_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank")
        return cleaned


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    workspace_id: UUID
    name: str
    description: str | None
    status: str
    dataset_count: int = 0
    latest_activity_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ProjectUpdateInWorkspace(BaseModel):
    """HTTP payload for updating a project's name, description, or status."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    status: Literal["active", "archived"] | None = None

    @field_validator("name")
    @classmethod
    def _validate_non_blank_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project name cannot be blank")
        return cleaned


class ProjectDeleteResponse(BaseModel):
    project_id: UUID
    status: str
    deleted: bool
    cleanup_enqueued_count: int = 0
    removed: dict[str, int] = Field(default_factory=dict)


class DatasetDeleteResponse(BaseModel):
    """Permanent dataset deletion result (rows removed now, objects via cleanup outbox)."""

    dataset_id: UUID
    status: str = "deleted"
    deleted: bool = True
    cleanup_enqueued_count: int
    cleanup_pending_count: int = 0
    removed: dict[str, int] = Field(default_factory=dict)


class DatasetVersionDeleteResponse(BaseModel):
    dataset_id: UUID
    version_number: int
    deleted: bool = True
    cleanup_enqueued_count: int
    cleanup_pending_count: int = 0
    removed: dict[str, int] = Field(default_factory=dict)


class ResourceDeleteResponse(BaseModel):
    """Generic deletion acknowledgement for proposals and workflow runs."""

    id: UUID
    resource_type: str
    deleted: bool = True
    removed: dict[str, int] = Field(default_factory=dict)


class DatasetMetadataCreate(BaseModel):
    project_id: UUID
    name: str = Field(min_length=1, max_length=255)
    source_type: Literal["csv", "xlsx", "parquet", "json", "manual"]
    storage_key: str | None = Field(default=None, max_length=512)
    schema_metadata: dict[str, Any] = Field(default_factory=dict)
    status: Literal["registered", "profiling", "ready", "failed", "archived"] = "registered"


class DatasetMetadataRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    name: str
    source_type: str
    storage_key: str | None
    original_filename: str | None = None
    content_type: str | None = None
    byte_size: int | None = None
    sha256_checksum: str | None = None
    current_version_number: int | None = None
    schema_metadata: dict[str, Any]
    status: str
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DatasetVersionCreate(BaseModel):
    dataset_id: UUID
    version_number: int = Field(ge=1)
    schema_snapshot: dict[str, Any] = Field(default_factory=dict)
    metadata_snapshot: dict[str, Any] = Field(default_factory=dict)
    storage_key: str | None = Field(default=None, max_length=512)
    content_type: str | None = Field(default=None, max_length=128)
    byte_size: int | None = Field(default=None, ge=1)
    sha256_checksum: str | None = Field(default=None, min_length=64, max_length=64)
    etag: str | None = Field(default=None, max_length=128)
    created_by: UUID | None = None


class DatasetVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    dataset_id: UUID
    version_number: int
    content_type: str | None = None
    byte_size: int | None = None
    sha256_checksum: str | None = None
    etag: str | None = None
    created_by: UUID | None = None
    schema_snapshot: dict[str, Any]
    metadata_snapshot: dict[str, Any]
    created_at: datetime


class DatasetSummaryRead(BaseModel):
    """Public dataset summary omitting internal raw storage keys."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    name: str
    source_type: str
    original_filename: str | None = None
    content_type: str | None = None
    byte_size: int | None = None
    sha256_checksum: str | None = None
    current_version_number: int | None = None
    schema_metadata: dict[str, Any]
    status: str
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DatasetDetailRead(DatasetSummaryRead):
    """Dataset detail with immutable version lineage (internal keys omitted)."""

    versions: list[DatasetVersionRead] = Field(default_factory=list)


class DatasetUploadInitRequest(BaseModel):
    """Initiation payload for uploading a new dataset or version (rejects client keys)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    source_type: str = Field(min_length=1, max_length=64)
    original_filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=128)
    byte_size: int
    dataset_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Dataset name cannot be blank")
        return cleaned


class DatasetUploadInitResponse(BaseModel):
    upload_id: UUID
    dataset_id: UUID
    version_number: int
    upload_url: str
    required_headers: dict[str, str]
    expires_at: datetime


class DatasetUploadCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class DatasetDownloadUrlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_number: int | None = Field(default=None, ge=1)


class DatasetDownloadUrlResponse(BaseModel):
    download_url: str
    expires_at: datetime
    filename: str
    content_type: str
    byte_size: int
    version_number: int


class DatasetArchiveResponse(BaseModel):
    dataset_id: UUID
    status: str = "archived"
    cleanup_enqueued_count: int


class DatasetMetadataUpdate(BaseModel):
    """Owner/analyst metadata for dataset description, instructions, target, and worksheet."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(default=None, max_length=2000)
    analysis_instructions: str | None = Field(default=None, max_length=4000)
    target_column: str | None = Field(default=None, max_length=255)
    selected_worksheet: str | None = Field(default=None, max_length=255)


class DatasetVersionSwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_number: int = Field(ge=1)
