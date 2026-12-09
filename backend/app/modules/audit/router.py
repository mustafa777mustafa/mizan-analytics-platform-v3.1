"""Protected tenant-scoped audit log routes."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.db.session import tenant_scoped_transaction
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditQueryResponse, AuditRecordRead
from app.modules.auth.dependencies import require_tenant_roles
from app.modules.tenants.schemas import TenantContext

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get(
    "",
    response_model=list[AuditRecordRead],
    summary="List immutable audit records for active tenant (owner/admin only)",
)
async def list_audit_records(
    request: Request,
    tenant_ctx: Annotated[TenantContext, Depends(require_tenant_roles("owner", "admin"))],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
    actor_id: UUID | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    resource_id: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
) -> list[AuditRecordRead]:
    session_factory = request.app.state.session_factory
    repo = AuditRepository()
    with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
        items, _ = repo.query_records(
            bound,
            action=action,
            actor_id=actor_id,
            resource_type=resource_type,
            resource_id=resource_id,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return items


@router.get(
    "/query",
    response_model=AuditQueryResponse,
    summary="Filter and paginate immutable audit records for active tenant (owner/admin only)",
)
async def query_audit_records(
    request: Request,
    tenant_ctx: Annotated[TenantContext, Depends(require_tenant_roles("owner", "admin"))],
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None),
    actor_id: UUID | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    resource_id: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
) -> AuditQueryResponse:
    session_factory = request.app.state.session_factory
    repo = AuditRepository()
    with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
        items, total = repo.query_records(
            bound,
            action=action,
            actor_id=actor_id,
            resource_type=resource_type,
            resource_id=resource_id,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
        return AuditQueryResponse(items=items, total=total, limit=limit, offset=offset)
