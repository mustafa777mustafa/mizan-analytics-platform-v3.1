"""Pydantic contracts defining multi-tenant isolation, workspaces, and memberships."""

from contextvars import ContextVar
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

_ALLOW_TENANT_CONTEXT_ISSUE: ContextVar[bool] = ContextVar(
    "allow_tenant_context_issue",
    default=False,
)


class TenantContext(BaseModel):
    """Sealed tenant and actor scope required by all tenant-scoped repositories.

    Direct instantiation outside server-side membership or system issuers is rejected
    to satisfy the F-01 tenant authorization security gate.
    """

    model_config = ConfigDict(frozen=True)

    tenant_id: UUID
    user_id: UUID | None = None
    role: Literal["member", "workspace_admin", "platform_admin", "system"]

    @model_validator(mode="after")
    def _validate_seal_and_actor_binding(self) -> "TenantContext":
        if not _ALLOW_TENANT_CONTEXT_ISSUE.get():
            raise ValueError(
                "TenantContext cannot be constructed directly; derive via verified server "
                "membership or system issuer"
            )
        if self.role != "system" and self.user_id is None:
            raise ValueError("user_id is required when TenantContext role is not 'system'")
        return self


def issue_verified_tenant_context(
    *,
    tenant_id: UUID,
    user_id: UUID,
    role: Literal["member", "workspace_admin", "platform_admin"],
) -> TenantContext:
    """Issue a TenantContext exclusively after server-side membership verification."""
    token = _ALLOW_TENANT_CONTEXT_ISSUE.set(True)
    try:
        return TenantContext(tenant_id=tenant_id, user_id=user_id, role=role)
    finally:
        _ALLOW_TENANT_CONTEXT_ISSUE.reset(token)


def issue_system_tenant_context(*, tenant_id: UUID) -> TenantContext:
    """Issue a system-scoped TenantContext for internal non-HTTP operations/tests."""
    token = _ALLOW_TENANT_CONTEXT_ISSUE.set(True)
    try:
        return TenantContext(tenant_id=tenant_id, user_id=None, role="system")
    finally:
        _ALLOW_TENANT_CONTEXT_ISSUE.reset(token)


class AdminDataAccessGrant(BaseModel):
    """Explicit, time-bounded, audited grant for exceptional admin diagnostics.

    Administrators only receive aggregated/anonymized metrics by default.
    """

    grant_id: str
    admin_user_id: str
    target_tenant_id: UUID
    reason: str = Field(min_length=10)
    expires_at: datetime
    approved_by: str
    raw_dataset_access: bool = False


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    status: Literal["active", "suspended", "archived"] = "active"


class TenantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    status: str
    created_at: datetime
    updated_at: datetime


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["active", "archived"] | None = None


class WorkspaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    name: str
    status: str = "active"
    created_at: datetime
    updated_at: datetime


class MembershipCreate(BaseModel):
    workspace_id: UUID
    user_id: UUID
    role: Literal["owner", "admin", "analyst", "viewer"]


class MembershipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    workspace_id: UUID
    user_id: UUID
    role: str
    created_at: datetime
