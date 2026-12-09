"""Pydantic contracts for authentication, sessions, and memberships."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


def normalize_email(email: str) -> str:
    """Normalize email addresses consistently for uniqueness and lookups."""
    return email.strip().lower()


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128, repr=False)
    full_name: str = Field(min_length=1, max_length=200)
    organization_name: str | None = Field(default=None, max_length=200)

    @field_validator("password")
    @classmethod
    def _validate_password_not_blank(cls, value: str) -> str:
        if not value.strip() or len(value.strip()) < 12:
            raise ValueError("Password must contain at least 12 non-whitespace characters")
        return value

    @field_validator("full_name")
    @classmethod
    def _validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name cannot be blank")
        return cleaned


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128, repr=False)


class SwitchTenantRequest(BaseModel):
    tenant_id: UUID


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class AuthenticatedUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    status: str
    is_platform_admin: bool
    must_change_password: bool = False
    created_at: datetime


class MembershipSummaryRead(BaseModel):
    tenant_id: UUID
    tenant_name: str
    workspace_id: UUID
    workspace_name: str
    role: str


class AuthSessionResponse(BaseModel):
    user: AuthenticatedUserRead
    active_tenant_id: UUID | None
    active_role: str | None
    memberships: list[MembershipSummaryRead] = Field(default_factory=list)
    csrf_token: str
    expires_at: datetime
    access_expires_at: datetime | None = None
    rotation_count: int = 0


class PersistentSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    active_tenant_id: UUID | None = None
    ip_address: str | None = None
    device_info: str | None = None
    created_at: datetime
    last_seen_at: datetime
    access_expires_at: datetime | None = None
    expires_at: datetime
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    rotation_count: int = 0
    is_current: bool = False


class LogoutResponse(BaseModel):
    logged_out: bool = True
