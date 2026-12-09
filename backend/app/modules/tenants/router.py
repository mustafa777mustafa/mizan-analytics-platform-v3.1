"""Protected tenant-scoped workspace routes proving F-01 + RBAC + RLS."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError

from app.db.session import tenant_scoped_transaction
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_csrf,
    require_tenant_roles,
    require_workspace_roles,
)
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import (
    MembershipCreate,
    MembershipRead,
    TenantContext,
    WorkspaceCreate,
    WorkspaceRead,
    WorkspaceUpdate,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceRead], summary="List workspaces for active user")
async def list_workspaces(
    request: Request,
    tenant_ctx: TenantContextDep,
) -> list[WorkspaceRead]:
    if tenant_ctx.user_id is None:
        return []
    session_factory = request.app.state.session_factory
    repo = TenantWorkspaceRepository()
    with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
        return repo.list_user_workspaces(bound, tenant_ctx.user_id)


@router.post(
    "",
    response_model=WorkspaceRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Create workspace inside active tenant (tenant owner/admin only)",
)
async def create_workspace(
    payload: WorkspaceCreate,
    request: Request,
    tenant_ctx: Annotated[TenantContext, Depends(require_tenant_roles("owner", "admin"))],
) -> WorkspaceRead:
    session_factory = request.app.state.session_factory
    repo = TenantWorkspaceRepository()
    audit_repo = AuditRepository()
    try:
        with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
            workspace = repo.create_workspace(bound, payload)
            if tenant_ctx.user_id is not None:
                repo.add_membership(
                    bound,
                    MembershipCreate(
                        workspace_id=workspace.id,
                        user_id=tenant_ctx.user_id,
                        role="owner",
                    ),
                )
            audit_repo.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="workspace.created",
                    resource_type="workspace",
                    resource_id=str(workspace.id),
                    metadata={"workspace_name": workspace.name},
                    correlation_id=get_correlation_id(request),
                ),
            )
            return workspace
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace name already exists in this tenant.",
        ) from exc


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceRead,
    summary="Read a single workspace (requires membership in exact workspace)",
)
async def get_workspace(
    workspace_id: UUID,
    request: Request,
    tenant_ctx: Annotated[
        TenantContext,
        Depends(require_workspace_roles("owner", "admin", "analyst", "viewer")),
    ],
) -> WorkspaceRead:
    session_factory = request.app.state.session_factory
    repo = TenantWorkspaceRepository()
    with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
        workspace = repo.get_workspace(bound, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found.")
    return workspace


@router.get(
    "/{workspace_id}/memberships",
    response_model=list[MembershipRead],
    summary="List memberships for a specific workspace (workspace owner/admin only)",
)
async def list_workspace_memberships(
    workspace_id: UUID,
    request: Request,
    tenant_ctx: Annotated[
        TenantContext,
        Depends(require_workspace_roles("owner", "admin")),
    ],
) -> list[MembershipRead]:
    session_factory = request.app.state.session_factory
    repo = TenantWorkspaceRepository()
    with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
        return repo.list_memberships(bound, workspace_id)


@router.patch(
    "/{workspace_id}",
    response_model=WorkspaceRead,
    dependencies=[Depends(require_csrf)],
    summary="Rename or archive/restore workspace (workspace owner/admin only)",
)
async def update_workspace(
    workspace_id: UUID,
    payload: WorkspaceUpdate,
    request: Request,
    tenant_ctx: Annotated[
        TenantContext,
        Depends(require_workspace_roles("owner", "admin")),
    ],
) -> WorkspaceRead:
    session_factory = request.app.state.session_factory
    repo = TenantWorkspaceRepository()
    audit_repo = AuditRepository()
    try:
        with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
            before = repo.get_workspace(bound, workspace_id)
            if before is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found."
                )
            if payload.status == "archived" and before.status == "active":
                if repo.count_active_workspaces(bound) <= 1:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Cannot archive the last active workspace in this tenant.",
                    )
            updated = repo.update_workspace(bound, workspace_id, payload)
            assert updated is not None
            action = "workspace.updated"
            if payload.status == "archived" and before.status != "archived":
                action = "workspace.archived"
            elif payload.status == "active" and before.status != "active":
                action = "workspace.restored"
            audit_repo.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action=action,
                    resource_type="workspace",
                    resource_id=str(updated.id),
                    metadata={
                        "previous_name": before.name,
                        "new_name": updated.name,
                        "previous_status": before.status,
                        "new_status": updated.status,
                    },
                    correlation_id=get_correlation_id(request),
                ),
            )
            return updated
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace name already exists in this tenant.",
        ) from exc


@router.delete(
    "/{workspace_id}",
    response_model=WorkspaceRead,
    dependencies=[Depends(require_csrf)],
    summary="Delete an empty workspace (workspace owner/admin only)",
)
async def delete_workspace(
    workspace_id: UUID,
    request: Request,
    tenant_ctx: Annotated[
        TenantContext,
        Depends(require_workspace_roles("owner", "admin")),
    ],
) -> WorkspaceRead:
    session_factory = request.app.state.session_factory
    repo = TenantWorkspaceRepository()
    audit_repo = AuditRepository()
    with tenant_scoped_transaction(session_factory, tenant_ctx) as bound:
        existing = repo.get_workspace(bound, workspace_id)
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found."
            )
        if repo.count_active_workspaces(bound) <= 1 and existing.status == "active":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot delete the last active workspace in this tenant.",
            )
        project_count = repo.count_workspace_projects(bound, workspace_id)
        if project_count > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Workspace contains {project_count} project(s). "
                    "Delete or move projects first, or archive the workspace instead."
                ),
            )
        deleted = repo.delete_workspace(bound, workspace_id)
        assert deleted is not None
        audit_repo.append(
            bound,
            AuditRecordCreate(
                actor_id=tenant_ctx.user_id,
                actor_type="user",
                action="workspace.deleted",
                resource_type="workspace",
                resource_id=str(deleted.id),
                metadata={"workspace_name": deleted.name},
                correlation_id=get_correlation_id(request),
            ),
        )
        return deleted
