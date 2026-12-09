"""Pydantic contracts for immutable audit records with secret/raw-data guardrails."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "password",
        "secret",
        "secret_key",
        "access_key",
        "token",
        "api_key",
        "authorization",
        "private_key",
        "raw_rows",
        "dataset_rows",
        "raw_dataset",
        "dataframe_csv",
    }
)


def _find_forbidden_key(payload: Any, prefix: str = "") -> str | None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            normalized = str(key).strip().lower()
            full_key = f"{prefix}.{key}" if prefix else str(key)
            if normalized in FORBIDDEN_METADATA_KEYS:
                return full_key
            nested = _find_forbidden_key(value, full_key)
            if nested is not None:
                return nested
    elif isinstance(payload, list):
        for idx, item in enumerate(payload):
            nested = _find_forbidden_key(item, f"{prefix}[{idx}]")
            if nested is not None:
                return nested
    return None


class AuditRecordCreate(BaseModel):
    """Input contract for appending an immutable audit record."""

    actor_id: UUID | None = None
    actor_type: Literal["user", "system", "agent", "admin"] = "system"
    action: str = Field(min_length=1, max_length=120)
    resource_type: str = Field(min_length=1, max_length=80)
    resource_id: str | None = Field(default=None, max_length=120)
    metadata: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def _validate_actor_and_metadata(self) -> "AuditRecordCreate":
        if self.actor_type in ("user", "admin") and self.actor_id is None:
            raise ValueError(f"actor_id is required when actor_type is '{self.actor_type}'")

        forbidden = _find_forbidden_key(self.metadata)
        if forbidden is not None:
            raise ValueError(
                f"Audit metadata cannot contain sensitive or raw dataset key '{forbidden}'"
            )
        return self


class AuditRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    tenant_id: UUID
    actor_id: UUID | None
    actor_type: str
    action: str
    resource_type: str
    resource_id: str | None
    metadata: dict[str, Any] = Field(validation_alias="event_metadata")
    correlation_id: str
    created_at: datetime


class AuditQueryResponse(BaseModel):
    """Paginated immutable audit query result."""

    items: list[AuditRecordRead]
    total: int
    limit: int
    offset: int
