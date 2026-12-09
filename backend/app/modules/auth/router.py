"""FastAPI routes for authentication, sessions, and verified tenant switching."""

import ipaddress
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.core.config import Settings
from app.modules.auth.dependencies import (
    AuthSessionDep,
    get_app_settings,
    get_auth_service,
    get_correlation_id,
    require_csrf,
)
from app.modules.auth.schemas import (
    AuthenticatedUserRead,
    AuthSessionResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutResponse,
    PersistentSessionRead,
    RegisterRequest,
    SwitchTenantRequest,
)
from app.modules.auth.security import verify_csrf_token
from app.modules.auth.service import (
    AuthService,
    InvalidCredentialsError,
    RateLimitExceededError,
    RegistrationRejectedError,
    SessionInvalidError,
    TenantAccessDeniedError,
    highest_workspace_role,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _client_ip(request: Request, settings: Settings) -> str:
    peer_host = request.client.host if request.client else "unknown"
    trusted_networks = settings.trusted_proxy_networks()
    try:
        peer_ip = ipaddress.ip_address(peer_host)
    except ValueError:
        return peer_host

    if not (trusted_networks and any(peer_ip in net for net in trusted_networks)):
        return str(peer_ip)

    forwarded_values = request.headers.getlist("X-Forwarded-For")
    if not forwarded_values:
        return str(peer_ip)
    forwarded_for = ", ".join(forwarded_values)

    # Traverse right-to-left skipping trusted proxy hops to pick the right-most untrusted client.
    for raw_hop in reversed(forwarded_for.split(",")):
        hop = raw_hop.strip()
        if not hop:
            return str(peer_ip)
        try:
            hop_ip = ipaddress.ip_address(hop)
        except ValueError:
            return str(peer_ip)
        if not any(hop_ip in net for net in trusted_networks):
            return str(hop_ip)

    return str(peer_ip)


def _set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    raw_session_token: str,
    raw_csrf_token: str,
    raw_refresh_token: str | None = None,
) -> None:
    access_max_age = settings.access_token_ttl_minutes * 60
    refresh_max_age = settings.session_ttl_minutes * 60
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=access_max_age,
    )
    if raw_refresh_token is not None:
        response.set_cookie(
            key=settings.refresh_cookie_name,
            value=raw_refresh_token,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            path="/api/v1/auth",
            max_age=refresh_max_age,
        )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=raw_csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=refresh_max_age,
    )


def _clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path="/api/v1/auth",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=False,
        samesite="lax",
    )


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account with an initial provisioned tenant",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    try:
        auth_resp, raw_session, raw_refresh, raw_csrf = auth_service.register(
            payload,
            ip_address=_client_ip(request, settings),
            user_agent=request.headers.get("User-Agent"),
            correlation_id=get_correlation_id(request),
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except RegistrationRejectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    _set_auth_cookies(
        response,
        settings=settings,
        raw_session_token=raw_session,
        raw_refresh_token=raw_refresh,
        raw_csrf_token=raw_csrf,
    )
    return auth_resp


@router.post(
    "/admin-login",
    response_model=AuthSessionResponse,
    summary="Authenticate strictly as a verified Platform Administrator",
)
async def admin_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    from app.core.monitoring import persist_platform_audit

    corr_id = get_correlation_id(request)
    session_factory = getattr(request.app.state, "session_factory", None)
    try:
        auth_resp, raw_session, raw_refresh, raw_csrf = auth_service.login(
            payload,
            ip_address=_client_ip(request, settings),
            user_agent=request.headers.get("User-Agent"),
            correlation_id=corr_id,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except InvalidCredentialsError as exc:
        persist_platform_audit(
            session_factory,
            actor_id=None,
            action="admin.login_failed",
            resource_type="admin_auth",
            resource_id=None,
            correlation_id=corr_id,
            metadata={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    if not auth_resp.user.is_platform_admin:
        # Ordinary users are strictly rejected for Admin Center access; clear cookies and revoke session.
        try:
            sess = auth_service.authenticate_session(raw_session)
            auth_service.logout(
                raw_session_token=raw_session,
                actor_user_id=sess.user.id,
                correlation_id=corr_id,
            )
        except Exception:
            pass
        _clear_auth_cookies(response, settings=settings)
        persist_platform_audit(
            session_factory,
            actor_id=str(auth_resp.user.id),
            action="admin.login_denied_non_admin",
            resource_type="admin_auth",
            resource_id=str(auth_resp.user.id),
            correlation_id=corr_id,
            metadata={"reason": "not_platform_admin"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator privileges are required.",
        )

    _set_auth_cookies(
        response,
        settings=settings,
        raw_session_token=raw_session,
        raw_refresh_token=raw_refresh,
        raw_csrf_token=raw_csrf,
    )
    persist_platform_audit(
        session_factory,
        actor_id=str(auth_resp.user.id),
        action="admin.login_succeeded",
        resource_type="admin_auth",
        resource_id=str(auth_resp.user.id),
        correlation_id=corr_id,
        metadata={"must_change_password": bool(auth_resp.user.must_change_password)},
    )
    return auth_resp


@router.post("/login", response_model=AuthSessionResponse, summary="Authenticate with credentials")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    try:
        auth_resp, raw_session, raw_refresh, raw_csrf = auth_service.login(
            payload,
            ip_address=_client_ip(request, settings),
            user_agent=request.headers.get("User-Agent"),
            correlation_id=get_correlation_id(request),
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    _set_auth_cookies(
        response,
        settings=settings,
        raw_session_token=raw_session,
        raw_refresh_token=raw_refresh,
        raw_csrf_token=raw_csrf,
    )
    return auth_resp


@router.post(
    "/admin-login",
    response_model=AuthSessionResponse,
    summary="Authenticate strictly as a verified Platform Administrator",
)
async def admin_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    from app.core.monitoring import persist_platform_audit

    corr_id = get_correlation_id(request)
    session_factory = getattr(request.app.state, "session_factory", None)
    try:
        auth_resp, raw_session, raw_refresh, raw_csrf = auth_service.login(
            payload,
            ip_address=_client_ip(request, settings),
            user_agent=request.headers.get("User-Agent"),
            correlation_id=corr_id,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except InvalidCredentialsError as exc:
        persist_platform_audit(
            session_factory,
            actor_id=None,
            action="admin.login_failed",
            resource_type="admin_auth",
            resource_id=None,
            correlation_id=corr_id,
            metadata={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    if not auth_resp.user.is_platform_admin:
        # Ordinary users are strictly rejected for Admin Center access; clear cookies and revoke session.
        try:
            sess = auth_service.authenticate_session(raw_session)
            auth_service.logout(
                raw_session_token=raw_session,
                actor_user_id=sess.user.id,
                correlation_id=corr_id,
            )
        except Exception:
            pass
        _clear_auth_cookies(response, settings=settings)
        persist_platform_audit(
            session_factory,
            actor_id=str(auth_resp.user.id),
            action="admin.login_denied_non_admin",
            resource_type="admin_auth",
            resource_id=str(auth_resp.user.id),
            correlation_id=corr_id,
            metadata={"reason": "not_platform_admin"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator privileges are required.",
        )

    _set_auth_cookies(
        response,
        settings=settings,
        raw_session_token=raw_session,
        raw_refresh_token=raw_refresh,
        raw_csrf_token=raw_csrf,
    )
    persist_platform_audit(
        session_factory,
        actor_id=str(auth_resp.user.id),
        action="admin.login_succeeded",
        resource_type="admin_auth",
        resource_id=str(auth_resp.user.id),
        correlation_id=corr_id,
        metadata={"must_change_password": bool(auth_resp.user.must_change_password)},
    )
    return auth_resp


@router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(require_csrf)],
    summary="Invalidate current session",
)
async def logout(
    request: Request,
    response: Response,
    auth_session: AuthSessionDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> LogoutResponse:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        auth_service.logout(raw_token, correlation_id=get_correlation_id(request))
    _clear_auth_cookies(response, settings=settings)
    return LogoutResponse(logged_out=True)


@router.get("/me", response_model=AuthSessionResponse, summary="Return current session state")
async def get_me(
    request: Request,
    auth_session: AuthSessionDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthSessionResponse:
    cookie_csrf = request.cookies.get(settings.csrf_cookie_name)
    resolved_csrf = (
        cookie_csrf
        if cookie_csrf and verify_csrf_token(cookie_csrf, auth_session.csrf_token_hash)
        else ""
    )
    active_roles = [
        m.role
        for m in auth_session.memberships
        if m.tenant_id == auth_session.active_tenant_id
    ]
    return AuthSessionResponse(
        user=auth_session.user,
        active_tenant_id=auth_session.active_tenant_id,
        active_role=highest_workspace_role(active_roles),
        memberships=auth_session.memberships,
        csrf_token=resolved_csrf,
        expires_at=auth_session.expires_at,
    )


@router.post(
    "/switch-tenant",
    response_model=AuthSessionResponse,
    dependencies=[Depends(require_csrf)],
    summary="Switch active tenant after verifying database membership",
)
async def switch_tenant(
    payload: SwitchTenantRequest,
    request: Request,
    response: Response,
    auth_session: AuthSessionDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        result, new_session_token, new_csrf_token = auth_service.switch_tenant(
            raw_session_token=raw_token,
            auth_session=auth_session,
            target_tenant_id=payload.tenant_id,
            correlation_id=get_correlation_id(request),
        )
    except TenantAccessDeniedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to the requested tenant is forbidden.",
        ) from exc
    except SessionInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    _set_auth_cookies(
        response,
        settings=settings,
        raw_session_token=new_session_token,
        raw_csrf_token=new_csrf_token,
    )
    return result


@router.post(
    "/refresh",
    response_model=AuthSessionResponse,
    summary="Silently renew short-lived access token using rotating HttpOnly refresh token",
)
async def refresh_session(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthSessionResponse:
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    try:
        auth_resp, new_access, new_refresh, new_csrf = auth_service.refresh_session(
            raw_refresh,
            ip_address=_client_ip(request, settings),
            user_agent=request.headers.get("User-Agent"),
            correlation_id=get_correlation_id(request),
        )
    except SessionInvalidError as exc:
        _clear_auth_cookies(response, settings=settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    _set_auth_cookies(
        response,
        settings=settings,
        raw_session_token=new_access,
        raw_refresh_token=new_refresh,
        raw_csrf_token=new_csrf,
    )
    return auth_resp


@router.get(
    "/sessions",
    response_model=list[PersistentSessionRead],
    summary="List persistent PostgreSQL sessions for the current user",
)
async def list_sessions(
    auth_session: AuthSessionDep,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> list[PersistentSessionRead]:
    return auth_service.list_sessions(auth_session)


@router.post(
    "/sessions/{session_id}/revoke",
    response_model=LogoutResponse,
    dependencies=[Depends(require_csrf)],
    summary="Revoke a specific persistent user session",
)
async def revoke_session(
    session_id: UUID,
    response: Response,
    auth_session: AuthSessionDep,
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> LogoutResponse:
    revoked = auth_service.revoke_user_session(auth_session, target_session_id=session_id)
    if not revoked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if session_id == auth_session.session_id:
        _clear_auth_cookies(response, settings=settings)
    return LogoutResponse(logged_out=True)


@router.post(
    "/change-password",
    response_model=AuthenticatedUserRead,
    dependencies=[Depends(require_csrf)],
    summary="Change current or temporary password and clear must_change_password",
)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    auth_session: AuthSessionDep,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> AuthenticatedUserRead:
    try:
        return auth_service.change_password(
            auth_session,
            current_password=payload.current_password,
            new_password=payload.new_password,
            correlation_id=get_correlation_id(request),
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except RegistrationRejectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
