"""FastAPI security dependencies for session auth, CSRF, RBAC, and F-01 TenantContext."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings
from app.modules.auth.security import verify_csrf_token
from app.modules.auth.service import (
    AuthenticatedSession,
    AuthService,
    SessionInvalidError,
    TenantAccessDeniedError,
)
from app.modules.tenants.schemas import TenantContext


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_auth_service(request: Request) -> AuthService:
    auth_service: AuthService | None = getattr(request.app.state, "auth_service", None)
    if auth_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is unavailable.",
        )
    return auth_service


def get_correlation_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or request.headers.get(
        "X-Request-ID",
        "unknown",
    )


def require_authenticated_session(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthenticatedSession:
    """Validate opaque session cookie against PostgreSQL and return verified session."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    try:
        return auth_service.authenticate_session(raw_token)
    except SessionInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        ) from exc


AuthSessionDep = Annotated[AuthenticatedSession, Depends(require_authenticated_session)]


def require_csrf(
    request: Request,
    auth_session: AuthSessionDep,
) -> None:
    """Enforce synchronizer-token CSRF verification on state-changing authenticated routes."""
    provided_csrf = request.headers.get("X-CSRF-Token")
    if not verify_csrf_token(provided_csrf, auth_session.csrf_token_hash):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )


def require_tenant_context(
    request: Request,
    auth_session: AuthSessionDep,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> TenantContext:
    """Derive a sealed TenantContext strictly from verified server membership (F-01)."""
    raw_tenant_header = request.headers.get("X-Tenant-ID")
    requested_tenant_id: UUID | None = None
    if raw_tenant_header is not None:
        try:
            requested_tenant_id = UUID(raw_tenant_header.strip())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid tenant selector format.",
            ) from exc

    try:
        return auth_service.derive_verified_tenant_context(
            auth_session=auth_session,
            requested_tenant_id=requested_tenant_id,
            correlation_id=get_correlation_id(request),
        )
    except TenantAccessDeniedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to the requested tenant is forbidden.",
        ) from exc


TenantContextDep = Annotated[TenantContext, Depends(require_tenant_context)]


def require_tenant_roles(*allowed_roles: str):
    """Enforce tenant-level RBAC within the verified active tenant.

    Use this ONLY for tenant-wide operations that are not scoped to a single
    ``workspace_id`` (for example, creating a workspace or listing tenant-wide
    audit logs). Workspace-scoped routes must use ``require_workspace_roles``.
    """

    def _checker(
        auth_session: AuthSessionDep,
        tenant_ctx: TenantContextDep,
    ) -> TenantContext:
        matching = [
            m.role
            for m in auth_session.memberships
            if m.tenant_id == tenant_ctx.tenant_id
        ]
        if not any(role in allowed_roles for role in matching):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient tenant permissions.",
            )
        return tenant_ctx

    _checker._mizan_rbac_scope = "tenant"  # type: ignore[attr-defined]
    return _checker


def require_workspace_roles(*allowed_roles: str):
    """Enforce strictly workspace-scoped RBAC for a specific ``workspace_id``.

    Security boundary (SEC-02B-01):
    - Evaluates ONLY the requested ``workspace_id``.
    - Verifies via PostgreSQL that ``workspace_id`` belongs to ``tenant_ctx.tenant_id``
      and that the user holds an allowed role in that exact workspace.
    - Never inherits roles from another workspace in the same tenant.
    - Default-deny (HTTP 403) on missing, cross-tenant, forged, or unauthorized access.
    """

    def _checker(
        workspace_id: UUID,
        auth_session: AuthSessionDep,
        tenant_ctx: TenantContextDep,
        auth_service: Annotated[AuthService, Depends(get_auth_service)],
    ) -> TenantContext:
        role = auth_service.verify_workspace_access(
            user_id=auth_session.user.id,
            tenant_id=tenant_ctx.tenant_id,
            workspace_id=workspace_id,
        )
        if role is None or role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient workspace permissions.",
            )
        return tenant_ctx

    _checker._mizan_rbac_scope = "workspace"  # type: ignore[attr-defined]
    return _checker


def require_platform_admin(auth_session: AuthSessionDep) -> AuthenticatedSession:
    """Enforce platform administrator authorization strictly on the server."""
    if not auth_session.user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return auth_session
