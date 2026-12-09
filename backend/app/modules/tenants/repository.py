"""Tenant-scoped repository for tenants, workspaces, and memberships."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.session import TenantBoundSession
from app.modules.tenants.models import (
    TenantModel,
    WorkspaceMembershipModel,
    WorkspaceModel,
)
from app.modules.tenants.schemas import (
    MembershipCreate,
    MembershipRead,
    TenantRead,
    WorkspaceCreate,
    WorkspaceRead,
    WorkspaceUpdate,
)


@dataclass(frozen=True, slots=True)
class ProvisionedTenantResult:
    """IDs returned by the controlled SECURITY DEFINER tenant provisioning function."""

    tenant_id: UUID
    workspace_id: UUID
    membership_id: UUID


class TenantWorkspaceRepository:
    """Repository enforcing F-01 tenant provisioning and tenant-scoped access."""

    def provision_tenant(
        self,
        session: Session,
        *,
        tenant_name: str,
        workspace_name: str,
        owner_user_id: UUID,
        correlation_id: str,
    ) -> ProvisionedTenantResult:
        """Provision a tenant atomically via the controlled SECURITY DEFINER DB function."""
        row = session.execute(
            text(
                "SELECT tenant_id, workspace_id, membership_id "
                "FROM mizan_provision_tenant(:t_name, :w_name, :owner_id, :corr_id)"
            ),
            {
                "t_name": tenant_name.strip(),
                "w_name": workspace_name.strip(),
                "owner_id": owner_user_id,
                "corr_id": correlation_id,
            },
        ).one()
        return ProvisionedTenantResult(
            tenant_id=row[0],
            workspace_id=row[1],
            membership_id=row[2],
        )

    def get_current_tenant(self, bound: TenantBoundSession) -> TenantRead | None:
        """Fetch only the tenant bound to the active TenantContext."""
        stmt = select(TenantModel).where(TenantModel.id == bound.tenant_context.tenant_id)
        row = bound.session.scalar(stmt)
        return TenantRead.model_validate(row) if row is not None else None

    def create_workspace(
        self,
        bound: TenantBoundSession,
        payload: WorkspaceCreate,
    ) -> WorkspaceRead:
        """Create a workspace owned by the active TenantContext."""
        row = WorkspaceModel(
            tenant_id=bound.tenant_context.tenant_id,
            name=payload.name.strip(),
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return WorkspaceRead.model_validate(row)

    def list_workspaces(self, bound: TenantBoundSession) -> list[WorkspaceRead]:
        """List workspaces belonging strictly to the active TenantContext."""
        stmt = (
            select(WorkspaceModel)
            .where(WorkspaceModel.tenant_id == bound.tenant_context.tenant_id)
            .order_by(WorkspaceModel.created_at.asc())
        )
        rows = bound.session.scalars(stmt).all()
        return [WorkspaceRead.model_validate(r) for r in rows]

    def list_user_workspaces(
        self,
        bound: TenantBoundSession,
        user_id: UUID,
    ) -> list[WorkspaceRead]:
        """List workspaces within the active tenant where the user holds membership."""
        stmt = (
            select(WorkspaceModel)
            .join(
                WorkspaceMembershipModel,
                (WorkspaceMembershipModel.workspace_id == WorkspaceModel.id)
                & (WorkspaceMembershipModel.tenant_id == WorkspaceModel.tenant_id),
            )
            .where(
                WorkspaceModel.tenant_id == bound.tenant_context.tenant_id,
                WorkspaceMembershipModel.user_id == user_id,
            )
            .order_by(WorkspaceModel.created_at.asc())
        )
        rows = bound.session.scalars(stmt).all()
        return [WorkspaceRead.model_validate(r) for r in rows]

    def get_workspace(
        self,
        bound: TenantBoundSession,
        workspace_id: UUID,
    ) -> WorkspaceRead | None:
        """Fetch a single workspace within the active TenantContext."""
        stmt = select(WorkspaceModel).where(
            WorkspaceModel.tenant_id == bound.tenant_context.tenant_id,
            WorkspaceModel.id == workspace_id,
        )
        row = bound.session.scalar(stmt)
        return WorkspaceRead.model_validate(row) if row is not None else None

    def update_workspace(
        self,
        bound: TenantBoundSession,
        workspace_id: UUID,
        payload: WorkspaceUpdate,
    ) -> WorkspaceRead | None:
        """Rename or archive/restore a workspace within the active TenantContext."""
        stmt = select(WorkspaceModel).where(
            WorkspaceModel.tenant_id == bound.tenant_context.tenant_id,
            WorkspaceModel.id == workspace_id,
        )
        row = bound.session.scalar(stmt)
        if row is None:
            return None
        if payload.name is not None:
            cleaned = payload.name.strip()
            if not cleaned:
                raise ValueError("Workspace name cannot be empty.")
            row.name = cleaned
        if payload.status is not None:
            row.status = payload.status
        bound.session.flush()
        bound.session.refresh(row)
        return WorkspaceRead.model_validate(row)

    def count_workspace_projects(
        self,
        bound: TenantBoundSession,
        workspace_id: UUID,
    ) -> int:
        """Count non-deleted projects inside the given workspace."""
        from app.modules.projects.models import ProjectModel

        stmt = select(func.count(ProjectModel.id)).where(
            ProjectModel.tenant_id == bound.tenant_context.tenant_id,
            ProjectModel.workspace_id == workspace_id,
        )
        return int(bound.session.scalar(stmt) or 0)

    def count_active_workspaces(self, bound: TenantBoundSession) -> int:
        """Count active workspaces inside the active TenantContext."""
        stmt = select(func.count(WorkspaceModel.id)).where(
            WorkspaceModel.tenant_id == bound.tenant_context.tenant_id,
            WorkspaceModel.status == "active",
        )
        return int(bound.session.scalar(stmt) or 0)

    def delete_workspace(
        self,
        bound: TenantBoundSession,
        workspace_id: UUID,
    ) -> WorkspaceRead | None:
        """Delete an empty workspace (after removing its memberships) in active TenantContext."""
        stmt = select(WorkspaceModel).where(
            WorkspaceModel.tenant_id == bound.tenant_context.tenant_id,
            WorkspaceModel.id == workspace_id,
        )
        row = bound.session.scalar(stmt)
        if row is None:
            return None
        snapshot = WorkspaceRead.model_validate(row)
        memberships = bound.session.scalars(
            select(WorkspaceMembershipModel).where(
                WorkspaceMembershipModel.tenant_id == bound.tenant_context.tenant_id,
                WorkspaceMembershipModel.workspace_id == workspace_id,
            )
        ).all()
        for m in memberships:
            bound.session.delete(m)
        bound.session.flush()
        bound.session.delete(row)
        bound.session.flush()
        return snapshot

    def add_membership(
        self,
        bound: TenantBoundSession,
        payload: MembershipCreate,
    ) -> MembershipRead:
        """Assign a user role inside a workspace scoped to the active TenantContext."""
        row = WorkspaceMembershipModel(
            tenant_id=bound.tenant_context.tenant_id,
            workspace_id=payload.workspace_id,
            user_id=payload.user_id,
            role=payload.role,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return MembershipRead.model_validate(row)

    def list_memberships(
        self,
        bound: TenantBoundSession,
        workspace_id: UUID,
    ) -> list[MembershipRead]:
        """List memberships for a workspace within the active TenantContext."""
        stmt = (
            select(WorkspaceMembershipModel)
            .where(
                WorkspaceMembershipModel.tenant_id == bound.tenant_context.tenant_id,
                WorkspaceMembershipModel.workspace_id == workspace_id,
            )
            .order_by(WorkspaceMembershipModel.created_at.asc())
        )
        rows = bound.session.scalars(stmt).all()
        return [MembershipRead.model_validate(r) for r in rows]
