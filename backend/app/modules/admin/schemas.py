"""Pydantic contracts for aggregated, non-customer-exposing admin endpoints."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AdminOverviewResponse(BaseModel):
    """Aggregated and anonymized platform counters only (zero raw tenant datasets)."""

    total_tenants: int
    active_tenants: int
    total_users: int
    active_users: int
    active_sessions: int


class AdminUserSummary(BaseModel):
    id: UUID
    email: str
    full_name: str
    status: str
    is_platform_admin: bool
    created_at: datetime


class AdminUserStatusUpdateRequest(BaseModel):
    status: Literal["active", "locked", "disabled"]
    reason: str = Field(min_length=5, max_length=500)


class AdminUserStatusUpdateResponse(BaseModel):
    user_id: UUID
    status: str
    sessions_revoked: bool


class AdminUserDeleteResponse(BaseModel):
    """Account deletion result: the account is tombstoned and anonymized (not hard-deleted).

    Immutable audit trails and dataset version authorship keep referencing the tombstone, while
    workspace data stays owned by its tenant. Memberships are removed and sessions revoked.
    """

    user_id: UUID
    status: Literal["deleted"] = "deleted"
    memberships_removed: int
    sessions_revoked: int


class AdminStorageCleanupResponse(BaseModel):
    claimed: int
    succeeded: int
    failed: int
    dead_lettered: int
