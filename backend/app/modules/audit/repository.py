"""Append-only repository for immutable audit records."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select

from app.core.sanitization import sanitize_jsonb_value
from app.db.session import TenantBoundSession
from app.modules.audit.models import AuditRecordModel
from app.modules.audit.schemas import AuditRecordCreate, AuditRecordRead


class AuditRepository:
    """Exposes append and tenant-scoped read operations only (no update or delete)."""

    def append(self, bound: TenantBoundSession, payload: AuditRecordCreate) -> AuditRecordRead:
        """Append a new audit record bound to the active TenantContext."""
        row = AuditRecordModel(
            tenant_id=bound.tenant_context.tenant_id,
            actor_id=payload.actor_id,
            actor_type=payload.actor_type,
            action=payload.action.strip(),
            resource_type=payload.resource_type.strip(),
            resource_id=payload.resource_id,
            event_metadata=sanitize_jsonb_value(payload.metadata),
            correlation_id=payload.correlation_id.strip(),
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return AuditRecordRead.model_validate(row)

    def list_records(
        self,
        bound: TenantBoundSession,
        *,
        limit: int = 100,
    ) -> list[AuditRecordRead]:
        """List audit records strictly within the active TenantContext."""
        items, _ = self.query_records(bound, limit=limit, offset=0)
        return items

    def query_records(
        self,
        bound: TenantBoundSession,
        *,
        action: str | None = None,
        actor_id: UUID | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditRecordRead], int]:
        """Filter and paginate immutable audit records within the active TenantContext."""
        conditions = [AuditRecordModel.tenant_id == bound.tenant_context.tenant_id]
        if action and action.strip():
            conditions.append(AuditRecordModel.action.ilike(f"%{action.strip()}%"))
        if actor_id is not None:
            conditions.append(AuditRecordModel.actor_id == actor_id)
        if resource_type and resource_type.strip():
            conditions.append(AuditRecordModel.resource_type == resource_type.strip())
        if resource_id and resource_id.strip():
            conditions.append(AuditRecordModel.resource_id == resource_id.strip())
        if date_from is not None:
            conditions.append(AuditRecordModel.created_at >= date_from)
        if date_to is not None:
            conditions.append(AuditRecordModel.created_at <= date_to)

        total = int(
            bound.session.scalar(select(func.count(AuditRecordModel.id)).where(*conditions)) or 0
        )
        stmt = (
            select(AuditRecordModel)
            .where(*conditions)
            .order_by(AuditRecordModel.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        rows = bound.session.scalars(stmt).all()
        return [AuditRecordRead.model_validate(r) for r in rows], total
