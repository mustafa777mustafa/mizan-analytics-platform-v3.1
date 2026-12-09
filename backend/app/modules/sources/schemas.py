"""Pydantic schemas for Unified Data & Sources, Connectors, Relationships, and Lineage."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DataFolderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    parent_id: UUID | None = None


class DataFolderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    parent_id: UUID | None = None
    name: str
    created_at: datetime
    updated_at: datetime


SourceCategory = Literal["file", "api", "database", "cloud"]
ConnectorType = Literal[
    "xlsx", "xls", "csv", "json", "parquet", "rest_api", "postgresql", "mysql", "sqlite", "s3"
]
SourceStatus = Literal["not_configured", "connected", "error", "disabled"]


class DataSourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    category: SourceCategory
    connector_type: ConnectorType
    purpose: str | None = Field(default=None, max_length=500)
    folder_id: UUID | None = None
    dataset_id: UUID | None = None
    config_json: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str] | None = None


class DataSourceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    purpose: str | None = Field(default=None, max_length=500)
    folder_id: UUID | None = None
    dataset_id: UUID | None = None
    status: SourceStatus | None = None
    config_json: dict[str, Any] | None = None
    secrets: dict[str, str] | None = None


class DataSourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    project_id: UUID
    folder_id: UUID | None = None
    dataset_id: UUID | None = None
    name: str
    category: str
    connector_type: str
    purpose: str | None = None
    status: str
    config_json: dict[str, Any]
    has_secrets: bool = False
    last_tested_at: datetime | None = None
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime


class SourceTestResponse(BaseModel):
    source_id: UUID
    ok: bool
    status: str
    message: str
    discovered_items: list[str] = Field(default_factory=list)
    tested_at: datetime


class SourcePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_name: str | None = None
    schema_name: str | None = None
    sql_query: str | None = None
    limit: int = Field(default=25, ge=1, le=200)


class SourcePreviewResponse(BaseModel):
    source_id: UUID
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int


class SourceImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_name: str = Field(min_length=1, max_length=255)
    table_name: str | None = None
    schema_name: str | None = None
    sql_query: str | None = None
    selected_fields: list[str] | None = None
    folder_id: UUID | None = None


class LineageEdgeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    source_node_type: str
    source_node_id: str
    source_label: str
    target_node_type: str
    target_node_id: str
    target_label: str
    relationship: str
    workflow_run_id: UUID | None = None
    stage_number: int | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class LineageGraphResponse(BaseModel):
    project_id: UUID
    edges: list[LineageEdgeRead]


class RelationshipCandidateRead(BaseModel):
    left_dataset_id: UUID
    left_dataset_name: str
    left_column: str
    right_dataset_id: UUID
    right_dataset_name: str
    right_column: str
    cardinality_estimate: Literal["one_to_one", "one_to_many", "many_to_many"]
    left_duplicate_keys: int
    right_duplicate_keys: int
    left_missing_keys: int
    right_missing_keys: int
    type_compatible: bool
    warnings: list[str] = Field(default_factory=list)


class DatasetIntegrateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    left_dataset_id: UUID
    right_dataset_id: UUID
    left_key: str = Field(min_length=1, max_length=255)
    right_key: str = Field(min_length=1, max_length=255)
    join_type: Literal["inner", "left", "right", "outer"] = "left"
    output_dataset_name: str = Field(min_length=1, max_length=255)


class DatasetIntegratePreviewResponse(BaseModel):
    left_rows: int
    right_rows: int
    output_rows: int
    row_multiplication_ratio: float
    columns: list[str]
    sample_rows: list[dict[str, Any]]
    warnings: list[str] = Field(default_factory=list)
