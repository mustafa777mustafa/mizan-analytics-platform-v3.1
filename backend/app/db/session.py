"""Transaction-scoped tenant session boundaries enforcing PostgreSQL RLS context."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.modules.tenants.schemas import TenantContext


@dataclass(frozen=True, slots=True)
class TenantBoundSession:
    """Explicit handle pairing an active DB transaction with its verified TenantContext."""

    session: Session
    tenant_context: TenantContext


@contextmanager
def tenant_scoped_transaction(
    session_factory: sessionmaker[Session],
    tenant_context: TenantContext,
) -> Iterator[TenantBoundSession]:
    """Open a transaction and bind `app.current_tenant_id` locally for PostgreSQL RLS.

    Using `set_config(..., is_local=true)` binds the tenant ID strictly to the current
    transaction so commit or rollback automatically clears it before pool return.
    """
    if not isinstance(tenant_context, TenantContext):
        raise TypeError("tenant_context must be a validated TenantContext instance")

    tenant_uuid = str(UUID(str(tenant_context.tenant_id)))

    with session_factory() as session, session.begin():
        session.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
            {"tenant_id": tenant_uuid},
        )
        yield TenantBoundSession(session=session, tenant_context=tenant_context)
