"""Server-protected administrative API routes."""

import csv
import io
import json
import secrets
import string
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from app.core.logging import get_logger
from app.core.monitoring import (
    error_registry,
    langfuse_bridge,
    metrics_registry,
    persist_platform_audit,
)
from app.modules.admin.repository import AdminDeleteUserError, AdminRepository
from app.modules.admin.schemas import (
    AdminOverviewResponse,
    AdminStorageCleanupResponse,
    AdminUserDeleteResponse,
    AdminUserStatusUpdateRequest,
    AdminUserStatusUpdateResponse,
    AdminUserSummary,
)
from app.modules.auth.dependencies import (
    get_correlation_id,
    require_csrf,
    require_platform_admin,
)
from app.modules.auth.service import AuthenticatedSession

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

AdminSessionDep = Annotated[AuthenticatedSession, Depends(require_platform_admin)]


def _log_platform_admin_event(
    *,
    admin_session: AuthenticatedSession,
    action: str,
    target_type: str,
    target_id: str | None,
    outcome: str,
    correlation_id: str,
    metadata: dict,
) -> None:
    """Emit structured platform-admin audit telemetry without polluting tenant audit_records."""
    logger.info(
        "platform_admin_audit_event",
        actor_id=str(admin_session.user.id),
        actor_type="admin",
        action=action,
        target_type=target_type,
        target_id=target_id,
        outcome=outcome,
        correlation_id=correlation_id,
        metadata=metadata,
    )


@router.get(
    "/overview",
    response_model=AdminOverviewResponse,
    summary="Aggregated platform overview (platform admin only)",
)
async def get_admin_overview(
    request: Request,
    admin_session: AdminSessionDep,
) -> AdminOverviewResponse:
    session_factory = request.app.state.session_factory
    repo = AdminRepository()
    with session_factory() as session, session.begin():
        overview = repo.get_platform_overview(session, admin_user_id=admin_session.user.id)
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.overview_viewed",
        target_type="platform",
        target_id="overview",
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"total_tenants": overview.total_tenants},
    )
    return overview


@router.get(
    "/users",
    response_model=list[AdminUserSummary],
    summary="List user account summaries without credentials (platform admin only)",
)
async def list_admin_users(
    request: Request,
    admin_session: AdminSessionDep,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AdminUserSummary]:
    session_factory = request.app.state.session_factory
    repo = AdminRepository()
    with session_factory() as session, session.begin():
        users = repo.list_users(session, admin_user_id=admin_session.user.id, limit=limit)
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.users_listed",
        target_type="user_directory",
        target_id=None,
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"returned_count": len(users)},
    )
    return users


@router.post(
    "/users/{target_user_id}/status",
    response_model=AdminUserStatusUpdateResponse,
    dependencies=[Depends(require_csrf)],
    summary="Update a user's account status and revoke active sessions when locked/disabled",
)
async def update_user_status(
    target_user_id: UUID,
    payload: AdminUserStatusUpdateRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> AdminUserStatusUpdateResponse:
    if target_user_id == admin_session.user.id and payload.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Platform administrators cannot lock or disable their own active account.",
        )

    session_factory = request.app.state.session_factory
    repo = AdminRepository()
    with session_factory() as session, session.begin():
        found, revoked = repo.update_user_status(
            session,
            target_user_id=target_user_id,
            new_status=payload.status,
        )
        if not found:
            _log_platform_admin_event(
                admin_session=admin_session,
                action="admin.user_status_updated",
                target_type="user",
                target_id=str(target_user_id),
                outcome="not_found",
                correlation_id=get_correlation_id(request),
                metadata={"requested_status": payload.status},
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            )
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.user_status_updated",
        target_type="user",
        target_id=str(target_user_id),
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"new_status": payload.status, "reason": payload.reason},
    )
    return AdminUserStatusUpdateResponse(
        user_id=target_user_id,
        status=payload.status,
        sessions_revoked=revoked,
    )


@router.get(
    "/monitoring",
    summary="Central Error Registry, Prometheus metrics snapshot, and Langfuse correlation traces (platform admin only)",
)
async def get_admin_monitoring(
    request: Request,
    admin_session: AdminSessionDep,
    category: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    resolved: bool | None = Query(default=None),
) -> dict:
    session_factory = getattr(request.app.state, "session_factory", None)
    persist_platform_audit(
        session_factory,
        actor_id=str(admin_session.user.id),
        action="admin.monitoring_viewed",
        resource_type="monitoring",
        resource_id="overview",
        correlation_id=get_correlation_id(request),
        metadata={},
    )
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.monitoring_viewed",
        target_type="monitoring",
        target_id="overview",
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={},
    )
    summary = error_registry.summary()
    if category or severity or resolved is not None:
        summary["recent"] = error_registry.list_recent(
            limit=50,
            category=category,
            severity=severity,
            resolved=resolved,
        )
    return {
        "error_registry": summary,
        "metrics": metrics_registry.snapshot(),
        "langfuse_traces": langfuse_bridge.summary(),
    }


@router.post(
    "/monitoring/errors/{error_id}/resolve",
    dependencies=[Depends(require_csrf)],
    summary="Mark a monitored error event as resolved (platform admin only)",
)
async def resolve_monitoring_error(
    error_id: str,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict:
    in_mem = error_registry.resolve_error(error_id)
    session_factory = getattr(request.app.state, "session_factory", None)
    db_updated = False
    if session_factory is not None:
        try:
            from sqlalchemy import text

            with session_factory() as session, session.begin():
                res = session.execute(
                    text(
                        "UPDATE platform_error_events SET resolved = true, resolved_by = :uid, resolved_at = now() "
                        "WHERE id::text = :eid"
                    ),
                    {"uid": str(admin_session.user.id), "eid": error_id},
                )
                db_updated = (res.rowcount or 0) > 0
        except Exception:
            db_updated = False
    persist_platform_audit(
        session_factory,
        actor_id=str(admin_session.user.id),
        action="admin.error_resolved",
        resource_type="error_event",
        resource_id=error_id,
        correlation_id=get_correlation_id(request),
        metadata={"in_memory": in_mem, "db_updated": db_updated},
    )
    return {"error_id": error_id, "resolved": in_mem or db_updated}


@router.delete(
    "/users/{target_user_id}",
    response_model=AdminUserDeleteResponse,
    dependencies=[Depends(require_csrf)],
    summary=(
        "Delete another user account (platform admin only): memberships removed, sessions "
        "revoked, identity anonymized; tenant-owned resources are kept"
    ),
)
async def delete_user_account(
    target_user_id: UUID,
    request: Request,
    admin_session: AdminSessionDep,
) -> AdminUserDeleteResponse:
    correlation_id = get_correlation_id(request)
    if target_user_id == admin_session.user.id:
        _log_platform_admin_event(
            admin_session=admin_session,
            action="admin.user_deleted",
            target_type="user",
            target_id=str(target_user_id),
            outcome="denied_self",
            correlation_id=correlation_id,
            metadata={},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot delete their own account.",
        )
    session_factory = request.app.state.session_factory
    repo = AdminRepository()
    try:
        with session_factory() as session, session.begin():
            memberships, sessions = repo.delete_user(
                session,
                admin_user_id=admin_session.user.id,
                target_user_id=target_user_id,
                correlation_id=correlation_id,
            )
    except AdminDeleteUserError as exc:
        _log_platform_admin_event(
            admin_session=admin_session,
            action="admin.user_deleted",
            target_type="user",
            target_id=str(target_user_id),
            outcome=f"rejected_{exc.status_code}",
            correlation_id=correlation_id,
            metadata={"detail": exc.detail},
        )
        persist_platform_audit(
            session_factory,
            actor_id=str(admin_session.user.id),
            action="admin.user_delete_rejected",
            resource_type="user",
            resource_id=str(target_user_id),
            correlation_id=correlation_id,
            metadata={"status_code": exc.status_code, "detail": exc.detail},
        )
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.user_deleted",
        target_type="user",
        target_id=str(target_user_id),
        outcome="success",
        correlation_id=correlation_id,
        metadata={"memberships_removed": memberships, "sessions_revoked": sessions},
    )
    return AdminUserDeleteResponse(
        user_id=target_user_id,
        memberships_removed=memberships,
        sessions_revoked=sessions,
    )


@router.post(
    "/storage-cleanup/run",
    response_model=AdminStorageCleanupResponse,
    dependencies=[Depends(require_csrf)],
    summary="Retry due storage cleanup outbox items now (platform admin only)",
)
async def run_storage_cleanup(
    request: Request,
    admin_session: AdminSessionDep,
) -> AdminStorageCleanupResponse:
    cleanup = getattr(request.app.state, "cleanup_service", None)
    if cleanup is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Storage cleanup service is unavailable.",
        )
    correlation_id = get_correlation_id(request)
    result = cleanup.flush_pending_outbox(batch_size=100, correlation_id=correlation_id)
    persist_platform_audit(
        getattr(request.app.state, "session_factory", None),
        actor_id=str(admin_session.user.id),
        action="admin.storage_cleanup_run",
        resource_type="storage_cleanup_outbox",
        resource_id=None,
        correlation_id=correlation_id,
        metadata={
            "claimed": result.claimed,
            "succeeded": result.succeeded,
            "failed": result.failed,
            "dead_lettered": result.dead_lettered,
        },
    )
    return AdminStorageCleanupResponse(
        claimed=result.claimed,
        succeeded=result.succeeded,
        failed=result.failed,
        dead_lettered=result.dead_lettered,
    )


class AdminCreateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=5, max_length=320)
    full_name: str = Field(min_length=1, max_length=200)
    is_platform_admin: bool = False


class AdminCredentialIssueResponse(BaseModel):
    user_id: UUID
    email: str
    is_platform_admin: bool
    must_change_password: bool = True
    temporary_password: str


def _generate_temp_password(length: int = 20) -> str:
    upper = string.ascii_uppercase
    lower = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%^&*-_=+"
    all_chars = upper + lower + digits + symbols
    chars = [
        secrets.choice(upper),
        secrets.choice(lower),
        secrets.choice(digits),
        secrets.choice(symbols),
        *[secrets.choice(all_chars) for _ in range(max(12, length) - 4)],
    ]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


@router.post(
    "/users",
    response_model=AdminCredentialIssueResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Create a platform user or additional administrator with a one-time temporary password",
)
async def create_admin_managed_user(
    payload: AdminCreateUserRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> AdminCredentialIssueResponse:
    from app.modules.auth.models import UserModel
    from app.modules.auth.security import PasswordHasher

    normalized_email = payload.email.strip().lower()
    if "@" not in normalized_email:
        raise HTTPException(status_code=422, detail="Invalid email address.")
    temp_pw = _generate_temp_password(20)
    pw_hash = PasswordHasher().hash_password(temp_pw)

    session_factory = request.app.state.session_factory
    with session_factory() as session, session.begin():
        existing = session.execute(
            select(UserModel).where(UserModel.email == normalized_email)
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        user = UserModel(
            email=normalized_email,
            full_name=payload.full_name.strip(),
            password_hash=pw_hash,
            status="active",
            is_platform_admin=payload.is_platform_admin,
            must_change_password=True,
        )
        session.add(user)
        session.flush()
        created_id = user.id

    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.user_created",
        target_type="user",
        target_id=str(created_id),
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"is_platform_admin": payload.is_platform_admin},
    )
    return AdminCredentialIssueResponse(
        user_id=created_id,
        email=normalized_email,
        is_platform_admin=payload.is_platform_admin,
        must_change_password=True,
        temporary_password=temp_pw,
    )


@router.post(
    "/users/{user_id}/reset-password",
    response_model=AdminCredentialIssueResponse,
    dependencies=[Depends(require_csrf)],
    summary="Issue a new one-time temporary password for a user (forces change on next login)",
)
async def reset_user_password(
    user_id: UUID,
    request: Request,
    admin_session: AdminSessionDep,
) -> AdminCredentialIssueResponse:
    from app.modules.auth.models import UserModel
    from app.modules.auth.security import PasswordHasher

    temp_pw = _generate_temp_password(20)
    pw_hash = PasswordHasher().hash_password(temp_pw)
    session_factory = request.app.state.session_factory
    with session_factory() as session, session.begin():
        user = session.get(UserModel, user_id)
        if user is None or user.status == "deleted":
            raise HTTPException(status_code=404, detail="User not found.")
        user.password_hash = pw_hash
        user.must_change_password = True
        email = user.email
        is_admin = bool(user.is_platform_admin)

    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.user_password_reset",
        target_type="user",
        target_id=str(user_id),
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"is_platform_admin": is_admin},
    )
    return AdminCredentialIssueResponse(
        user_id=user_id,
        email=email,
        is_platform_admin=is_admin,
        must_change_password=True,
        temporary_password=temp_pw,
    )


def _collect_platform_metrics(
    request: Request,
    admin_session: AdminSessionDep,
    *,
    reporting_currency: str = "USD",
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    from app.modules.admin.ai_router import _get_router

    session_factory = request.app.state.session_factory
    repo = AdminRepository()
    with session_factory() as session, session.begin():
        overview = repo.get_platform_overview(session, admin_user_id=admin_session.user.id)
        res_row = session.execute(
            text(
                "SELECT total_projects, total_datasets, total_storage_bytes, total_analyses, "
                "total_reports, total_dashboards, total_workflows, failed_workflows "
                "FROM mizan_admin_resource_counts(:uid)"
            ),
            {"uid": admin_session.user.id},
        ).one()

    ai_router = _get_router(request)
    ai_usage = ai_router.observability.summary(
        reporting_currency=reporting_currency,
        date_from=date_from,
        date_to=date_to,
    )
    snap = metrics_registry.snapshot()
    err_snap = error_registry.summary()
    return {
        "overview": {
            "total_tenants": overview.total_tenants,
            "active_tenants": overview.active_tenants,
            "total_users": overview.total_users,
            "active_users": overview.active_users,
            "active_sessions": overview.active_sessions,
            "total_projects": int(res_row[0] or 0),
            "total_datasets": int(res_row[1] or 0),
            "total_storage_bytes": int(res_row[2] or 0),
            "total_analyses": int(res_row[3] or 0),
            "total_reports": int(res_row[4] or 0),
            "total_dashboards": int(res_row[5] or 0),
            "total_workflows": int(res_row[6] or 0),
            "failed_workflows": int(res_row[7] or 0),
            "system_health": "degraded" if int(res_row[7] or 0) > 5 else "healthy",
        },
        "ai_telemetry": ai_usage,
        "system_activity": {
            "api_requests": snap.get("total_requests", 0),
            "api_errors_5xx": snap.get("server_errors", 0),
            "recent_error_count": int(err_snap.get("total_recorded", 0)),
            "database_health": "healthy",
            "ai_provider_health": "available" if ai_router.is_available() else "degraded",
        },
    }


@router.get(
    "/platform-metrics",
    summary="Full platform overview, AI token/model/routing/financial telemetry & system health",
)
async def get_platform_metrics(
    request: Request,
    admin_session: AdminSessionDep,
    reporting_currency: Annotated[str, Query(max_length=8)] = "USD",
    date_from: Annotated[str | None, Query(max_length=32)] = None,
    date_to: Annotated[str | None, Query(max_length=32)] = None,
) -> dict[str, Any]:
    return _collect_platform_metrics(
        request,
        admin_session,
        reporting_currency=reporting_currency,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/platform-metrics/export",
    summary="Export platform telemetry and financial report as CSV or JSON",
)
async def export_platform_metrics(
    request: Request,
    admin_session: AdminSessionDep,
    format: Annotated[Literal["csv", "json"], Query()] = "csv",
    reporting_currency: Annotated[str, Query(max_length=8)] = "USD",
    date_from: Annotated[str | None, Query(max_length=32)] = None,
    date_to: Annotated[str | None, Query(max_length=32)] = None,
) -> Response:
    data = _collect_platform_metrics(
        request,
        admin_session,
        reporting_currency=reporting_currency,
        date_from=date_from,
        date_to=date_to,
    )
    if format == "json":
        return Response(
            content=json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="mizan_platform_metrics.json"'},
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["section", "metric", "value", "currency"])
    for k, v in data["overview"].items():
        writer.writerow(["overview", k, v, ""])
    fin = data["ai_telemetry"].get("financial", {})
    for k, v in fin.items():
        writer.writerow(["financial", k, v, fin.get("reporting_currency", "USD")])
    for m in data["ai_telemetry"].get("models", []):
        writer.writerow(["model", m.get("model", ""), m.get("total_tokens", 0), "tokens"])
    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="mizan_platform_metrics.csv"'},
    )


@router.get("/projects", summary="List platform projects inventory (platform admin only)")
async def list_admin_projects(
    request: Request,
    admin_session: AdminSessionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, Any]]:
    session_factory = request.app.state.session_factory
    with session_factory() as session, session.begin():
        rows = session.execute(
            text(
                "SELECT project_id, project_name, status, tenant_id, dataset_count, "
                "storage_bytes, dashboard_count, report_count, created_at, updated_at "
                "FROM mizan_admin_list_projects(:uid, :lim)"
            ),
            {"uid": admin_session.user.id, "lim": limit},
        ).all()
    return [
        {
            "project_id": str(r[0]),
            "project_name": r[1],
            "status": r[2],
            "tenant_id": str(r[3]),
            "dataset_count": int(r[4] or 0),
            "storage_bytes": int(r[5] or 0),
            "dashboard_count": int(r[6] or 0),
            "report_count": int(r[7] or 0),
            "created_at": r[8].isoformat() if r[8] else None,
            "updated_at": r[9].isoformat() if r[9] else None,
        }
        for r in rows
    ]


@router.get("/files", summary="List platform files and storage inventory (platform admin only)")
async def list_admin_files(
    request: Request,
    admin_session: AdminSessionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, Any]]:
    session_factory = request.app.state.session_factory
    with session_factory() as session, session.begin():
        rows = session.execute(
            text(
                "SELECT dataset_id, dataset_name, original_filename, source_type, status, "
                "project_id, project_name, current_version_number, byte_size, created_at "
                "FROM mizan_admin_list_files(:uid, :lim)"
            ),
            {"uid": admin_session.user.id, "lim": limit},
        ).all()
    return [
        {
            "dataset_id": str(r[0]),
            "dataset_name": r[1],
            "original_filename": r[2],
            "source_type": r[3],
            "status": r[4],
            "project_id": str(r[5]),
            "project_name": r[6],
            "current_version_number": r[7],
            "byte_size": int(r[8] or 0),
            "created_at": r[9].isoformat() if r[9] else None,
        }
        for r in rows
    ]


@router.get("/audit-logs", summary="List sanitized platform audit logs (platform admin only)")
async def list_admin_audit_logs(
    request: Request,
    admin_session: AdminSessionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[dict[str, Any]]:
    session_factory = request.app.state.session_factory
    with session_factory() as session, session.begin():
        rows = session.execute(
            text(
                "SELECT id, actor_id, action, resource_type, resource_id, correlation_id, created_at "
                "FROM mizan_admin_list_audit_logs(:uid, :lim)"
            ),
            {"uid": admin_session.user.id, "lim": limit},
        ).all()
    return [
        {
            "id": str(r[0]),
            "actor_id": str(r[1]) if r[1] else None,
            "action": r[2],
            "resource_type": r[3],
            "resource_id": r[4],
            "correlation_id": r[5],
            "created_at": r[6].isoformat() if r[6] else None,
        }
        for r in rows
    ]


@router.post(
    "/users/{user_id}/revoke-sessions",
    dependencies=[Depends(require_csrf)],
    summary="Revoke all active sessions for a user account (platform admin only)",
)
async def revoke_all_user_sessions(
    user_id: UUID,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    from datetime import UTC, datetime

    from app.modules.auth.repository import AuthRepository

    session_factory = request.app.state.session_factory
    with session_factory() as session, session.begin():
        AuthRepository().revoke_all_user_sessions(session, user_id, datetime.now(UTC))
    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.user_sessions_revoked",
        target_type="user",
        target_id=str(user_id),
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={},
    )
    return {"user_id": str(user_id), "revoked": True}


class AdminUserEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    is_platform_admin: bool | None = None


@router.patch(
    "/users/{user_id}",
    dependencies=[Depends(require_csrf)],
    summary="Update user profile or platform admin role (platform admin only)",
)
async def update_user_details(
    user_id: UUID,
    payload: AdminUserEditRequest,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    from app.modules.auth.repository import AuthRepository

    if user_id == admin_session.user.id and payload.is_platform_admin is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Platform admin cannot revoke their own platform admin privileges.",
        )

    session_factory = request.app.state.session_factory
    with session_factory() as session, session.begin():
        user_row = AuthRepository().get_user_by_id(session, user_id)
        if user_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        if payload.full_name is not None:
            user_row.full_name = payload.full_name.strip()
        if payload.is_platform_admin is not None:
            user_row.is_platform_admin = payload.is_platform_admin
        session.flush()
        updated = {
            "id": str(user_row.id),
            "email": user_row.email,
            "full_name": user_row.full_name,
            "status": user_row.status,
            "is_platform_admin": user_row.is_platform_admin,
        }

    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.user_updated",
        target_type="user",
        target_id=str(user_id),
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"is_platform_admin": updated["is_platform_admin"]},
    )
    return updated


@router.get(
    "/access-control",
    summary="List server-enforced roles, permissions, and security policies (platform admin only)",
)
async def get_access_control(
    request: Request,
    _admin_session: AdminSessionDep,
) -> dict[str, Any]:
    settings = request.app.state.settings
    return {
        "roles": [
            {
                "role": "platform_admin",
                "scope": "platform",
                "description": "Independent /platform-admin governance, user lifecycle, AI routing & audit oversight",
                "permissions": [
                    "admin.overview.read",
                    "admin.users.manage",
                    "admin.projects.read",
                    "admin.files.read",
                    "admin.ai_keys.manage",
                    "admin.routing.manage",
                    "admin.audit.read",
                    "admin.settings.manage",
                ],
            },
            {
                "role": "owner",
                "scope": "workspace",
                "description": "Full workspace ownership, membership assignment, project & dataset deletion",
                "permissions": ["workspace.manage", "project.write", "project.delete", "dataset.write", "dataset.delete", "report.export"],
            },
            {
                "role": "admin",
                "scope": "workspace",
                "description": "Workspace administration and analytical workflow governance",
                "permissions": ["workspace.manage", "project.write", "dataset.write", "workflow.approve", "report.export"],
            },
            {
                "role": "analyst",
                "scope": "workspace",
                "description": "Dataset upload, EDA, preprocessing proposals, dashboards, and AI copilot",
                "permissions": ["project.read", "dataset.write", "workflow.run", "dashboard.write", "report.write"],
            },
            {
                "role": "viewer",
                "scope": "workspace",
                "description": "Read-only access to approved dashboards and exported reports",
                "permissions": ["project.read", "dashboard.read", "report.read"],
            },
        ],
        "policies": {
            "postgresql_force_rls": True,
            "argon2id_password_hashing": True,
            "httponly_session_cookies": True,
            "csrf_double_submit_required": True,
            "admin_route_server_enforced": True,
            "auth_rate_limit_max_attempts": settings.auth_rate_limit_max_attempts,
            "auth_rate_limit_window_seconds": settings.auth_rate_limit_window_seconds,
            "sandbox_network_disabled": settings.sandbox_network_disabled,
        },
    }


class AdminPlatformSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] | None = None
    session_idle_timeout_minutes: int | None = Field(default=None, ge=5, le=43200)
    auth_rate_limit_max_attempts: int | None = Field(default=None, ge=3, le=100)
    mizan_budget_max_tokens_per_tenant: int | None = Field(default=None, ge=1000, le=50_000_000)
    numeric_grounding_tolerance: float | None = Field(default=None, ge=0.0, le=0.25)
    ai_request_timeout: int | None = Field(default=None, ge=5, le=300)


@router.get(
    "/settings",
    summary="Read sanitized non-secret platform settings (platform admin only)",
)
async def get_platform_settings(
    request: Request,
    _admin_session: AdminSessionDep,
) -> dict[str, Any]:
    s = request.app.state.settings
    return {
        "general": {
            "app_name": s.app_name,
            "app_version": s.app_version,
            "app_env": s.app_env,
            "log_level": s.log_level,
        },
        "authentication": {
            "access_token_ttl_minutes": s.access_token_ttl_minutes,
            "session_ttl_minutes": s.session_ttl_minutes,
            "session_idle_timeout_minutes": s.session_idle_timeout_minutes,
            "auth_rate_limit_max_attempts": s.auth_rate_limit_max_attempts,
            "auth_rate_limit_window_seconds": s.auth_rate_limit_window_seconds,
            "cookie_secure": s.cookie_secure,
        },
        "ai": {
            "ai_enabled": s.ai_enabled,
            "active_provider": s.effective_ai_provider(),
            "groq_default_model": s.groq_default_model,
            "mizan_routing_mode": s.mizan_routing_mode,
            "mizan_routing_policy": s.mizan_routing_policy,
            "ai_request_timeout": s.ai_request_timeout,
            "mizan_budget_max_tokens_per_tenant": s.mizan_budget_max_tokens_per_tenant,
            "numeric_grounding_tolerance": s.numeric_grounding_tolerance,
        },
        "storage": {
            "storage_backend": s.storage_backend,
            "dataset_max_upload_bytes": s.dataset_max_upload_bytes,
            "sandbox_network_disabled": s.sandbox_network_disabled,
        },
    }


@router.patch(
    "/settings",
    dependencies=[Depends(require_csrf)],
    summary="Update supported runtime platform settings (platform admin only)",
)
async def update_platform_settings(
    payload: AdminPlatformSettingsUpdate,
    request: Request,
    admin_session: AdminSessionDep,
) -> dict[str, Any]:
    s = request.app.state.settings
    changed_fields: list[str] = []
    for field_name in (
        "log_level",
        "session_idle_timeout_minutes",
        "auth_rate_limit_max_attempts",
        "mizan_budget_max_tokens_per_tenant",
        "numeric_grounding_tolerance",
        "ai_request_timeout",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(s, field_name, val)
            changed_fields.append(field_name)

    _log_platform_admin_event(
        admin_session=admin_session,
        action="admin.settings_updated",
        target_type="platform_settings",
        target_id="runtime",
        outcome="success",
        correlation_id=get_correlation_id(request),
        metadata={"changed_fields": changed_fields},
    )
    return await get_platform_settings(request, admin_session)
