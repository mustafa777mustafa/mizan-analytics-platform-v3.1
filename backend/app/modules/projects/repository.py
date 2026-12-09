"""Tenant-scoped repository for projects, datasets, versions, uploads, and outbox."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import selectinload  # noqa: F401 (reserved for eager helpers)

from app.db.session import TenantBoundSession
from app.modules.projects.models import (
    DatasetMetadataModel,
    DatasetUploadSessionModel,
    DatasetVersionModel,
    ProjectModel,
    StorageCleanupOutboxModel,
)
from app.modules.projects.schemas import (
    DatasetMetadataCreate,
    DatasetMetadataRead,
    DatasetVersionCreate,
    DatasetVersionRead,
    ProjectCreate,
    ProjectRead,
)


class ProjectDatasetRepository:
    """Repository requiring an active TenantBoundSession on every operation."""

    def create_project(self, bound: TenantBoundSession, payload: ProjectCreate) -> ProjectRead:
        row = ProjectModel(
            tenant_id=bound.tenant_context.tenant_id,
            workspace_id=payload.workspace_id,
            name=payload.name.strip(),
            description=payload.description,
            status=payload.status,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return ProjectRead.model_validate(row)

    def list_projects(
        self,
        bound: TenantBoundSession,
        workspace_id: UUID | None = None,
    ) -> list[ProjectRead]:
        stmt = select(ProjectModel).where(
            ProjectModel.tenant_id == bound.tenant_context.tenant_id
        )
        if workspace_id is not None:
            stmt = stmt.where(ProjectModel.workspace_id == workspace_id)
        stmt = stmt.order_by(ProjectModel.created_at.asc())
        projects = list(bound.session.scalars(stmt).all())
        if not projects:
            return []

        project_ids = [p.id for p in projects]
        stats_stmt = (
            select(
                DatasetMetadataModel.project_id,
                func.count(DatasetMetadataModel.id),
                func.max(DatasetMetadataModel.updated_at),
            )
            .where(
                DatasetMetadataModel.tenant_id == bound.tenant_context.tenant_id,
                DatasetMetadataModel.project_id.in_(project_ids),
                DatasetMetadataModel.status != "archived",
            )
            .group_by(DatasetMetadataModel.project_id)
        )
        stats_by_project: dict[UUID, tuple[int, datetime | None]] = {
            row[0]: (int(row[1] or 0), row[2])
            for row in bound.session.execute(stats_stmt).all()
        }

        results: list[ProjectRead] = []
        for proj in projects:
            base = ProjectRead.model_validate(proj)
            ds_count, ds_latest = stats_by_project.get(proj.id, (0, None))
            latest = proj.updated_at
            if ds_latest is not None and (latest is None or ds_latest > latest):
                latest = ds_latest
            results.append(
                base.model_copy(
                    update={
                        "dataset_count": ds_count,
                        "latest_activity_at": latest,
                    }
                )
            )
        return results

    def count_project_datasets(
        self,
        bound: TenantBoundSession,
        project_id: UUID,
        *,
        include_archived: bool = False,
    ) -> int:
        stmt = select(func.count(DatasetMetadataModel.id)).where(
            DatasetMetadataModel.tenant_id == bound.tenant_context.tenant_id,
            DatasetMetadataModel.project_id == project_id,
        )
        if not include_archived:
            stmt = stmt.where(DatasetMetadataModel.status != "archived")
        return int(bound.session.scalar(stmt) or 0)

    def count_project_workflows(
        self,
        bound: TenantBoundSession,
        project_id: UUID,
    ) -> int:
        val = bound.session.execute(
            text(
                "SELECT COUNT(*) FROM workflow_runs "
                "WHERE tenant_id = :tid AND project_id = :pid"
            ),
            {"tid": str(bound.tenant_context.tenant_id), "pid": str(project_id)},
        ).scalar()
        return int(val or 0)

    def create_dataset_metadata(
        self,
        bound: TenantBoundSession,
        payload: DatasetMetadataCreate,
    ) -> DatasetMetadataRead:
        row = DatasetMetadataModel(
            tenant_id=bound.tenant_context.tenant_id,
            project_id=payload.project_id,
            name=payload.name.strip(),
            source_type=payload.source_type,
            storage_key=payload.storage_key,
            schema_metadata=payload.schema_metadata,
            status=payload.status,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return DatasetMetadataRead.model_validate(row)

    def list_datasets(
        self,
        bound: TenantBoundSession,
        project_id: UUID | None = None,
    ) -> list[DatasetMetadataRead]:
        stmt = select(DatasetMetadataModel).where(
            DatasetMetadataModel.tenant_id == bound.tenant_context.tenant_id
        )
        if project_id is not None:
            stmt = stmt.where(DatasetMetadataModel.project_id == project_id)
        stmt = stmt.order_by(DatasetMetadataModel.created_at.asc())
        return [
            DatasetMetadataRead.model_validate(r)
            for r in bound.session.scalars(stmt).all()
        ]

    def create_dataset_version(
        self,
        bound: TenantBoundSession,
        payload: DatasetVersionCreate,
    ) -> DatasetVersionRead:
        row = DatasetVersionModel(
            tenant_id=bound.tenant_context.tenant_id,
            dataset_id=payload.dataset_id,
            version_number=payload.version_number,
            storage_key=payload.storage_key,
            content_type=payload.content_type,
            byte_size=payload.byte_size,
            sha256_checksum=payload.sha256_checksum,
            etag=payload.etag,
            created_by=payload.created_by,
            schema_snapshot=payload.schema_snapshot,
            metadata_snapshot=payload.metadata_snapshot,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return DatasetVersionRead.model_validate(row)

    def list_dataset_versions(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
    ) -> list[DatasetVersionRead]:
        stmt = (
            select(DatasetVersionModel)
            .where(
                DatasetVersionModel.tenant_id == bound.tenant_context.tenant_id,
                DatasetVersionModel.dataset_id == dataset_id,
            )
            .order_by(DatasetVersionModel.version_number.asc())
        )
        return [
            DatasetVersionRead.model_validate(r)
            for r in bound.session.scalars(stmt).all()
        ]

    def get_project_model(
        self,
        bound: TenantBoundSession,
        project_id: UUID,
    ) -> ProjectModel | None:
        stmt = select(ProjectModel).where(
            ProjectModel.tenant_id == bound.tenant_context.tenant_id,
            ProjectModel.id == project_id,
        )
        return bound.session.scalar(stmt)

    def get_dataset_model(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
        *,
        for_update: bool = False,
    ) -> DatasetMetadataModel | None:
        stmt = select(DatasetMetadataModel).where(
            DatasetMetadataModel.tenant_id == bound.tenant_context.tenant_id,
            DatasetMetadataModel.id == dataset_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return bound.session.scalar(stmt)

    def list_dataset_models(
        self,
        bound: TenantBoundSession,
        project_id: UUID,
        *,
        include_archived: bool = False,
    ) -> list[DatasetMetadataModel]:
        stmt = select(DatasetMetadataModel).where(
            DatasetMetadataModel.tenant_id == bound.tenant_context.tenant_id,
            DatasetMetadataModel.project_id == project_id,
        )
        if not include_archived:
            stmt = stmt.where(DatasetMetadataModel.status != "archived")
        stmt = stmt.order_by(DatasetMetadataModel.created_at.asc())
        return list(bound.session.scalars(stmt).all())

    def list_version_models(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
    ) -> list[DatasetVersionModel]:
        stmt = (
            select(DatasetVersionModel)
            .where(
                DatasetVersionModel.tenant_id == bound.tenant_context.tenant_id,
                DatasetVersionModel.dataset_id == dataset_id,
            )
            .order_by(DatasetVersionModel.version_number.asc())
        )
        return list(bound.session.scalars(stmt).all())

    def get_version_model(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
        version_number: int,
    ) -> DatasetVersionModel | None:
        stmt = select(DatasetVersionModel).where(
            DatasetVersionModel.tenant_id == bound.tenant_context.tenant_id,
            DatasetVersionModel.dataset_id == dataset_id,
            DatasetVersionModel.version_number == version_number,
        )
        return bound.session.scalar(stmt)

    def get_next_version_number(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
    ) -> int:
        max_ver = bound.session.scalar(
            select(func.max(DatasetVersionModel.version_number)).where(
                DatasetVersionModel.tenant_id == bound.tenant_context.tenant_id,
                DatasetVersionModel.dataset_id == dataset_id,
            )
        )
        max_pending = bound.session.scalar(
            select(func.max(DatasetUploadSessionModel.target_version_number)).where(
                DatasetUploadSessionModel.tenant_id == bound.tenant_context.tenant_id,
                DatasetUploadSessionModel.dataset_id == dataset_id,
            )
        )
        current_max = max(max_ver or 0, max_pending or 0)
        return current_max + 1

    def create_dataset_model_for_upload(
        self,
        bound: TenantBoundSession,
        *,
        project_id: UUID,
        name: str,
        source_type: str,
        original_filename: str,
    ) -> DatasetMetadataModel:
        row = DatasetMetadataModel(
            tenant_id=bound.tenant_context.tenant_id,
            project_id=project_id,
            name=name.strip(),
            source_type=source_type,
            original_filename=original_filename,
            status="registered",
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return row

    def create_upload_session(
        self,
        bound: TenantBoundSession,
        *,
        upload_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dataset_id: UUID,
        target_version_number: int,
        object_key: str,
        source_type: str,
        original_filename: str,
        declared_content_type: str,
        declared_byte_size: int,
        created_by: UUID,
        expires_at: datetime,
    ) -> DatasetUploadSessionModel:
        row = DatasetUploadSessionModel(
            id=upload_id,
            tenant_id=bound.tenant_context.tenant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            dataset_id=dataset_id,
            target_version_number=target_version_number,
            object_key=object_key,
            source_type=source_type,
            original_filename=original_filename,
            declared_content_type=declared_content_type,
            declared_byte_size=declared_byte_size,
            status="pending",
            created_by=created_by,
            expires_at=expires_at,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return row

    def get_upload_session_for_update(
        self,
        bound: TenantBoundSession,
        *,
        dataset_id: UUID,
        upload_id: UUID,
    ) -> DatasetUploadSessionModel | None:
        stmt = (
            select(DatasetUploadSessionModel)
            .where(
                DatasetUploadSessionModel.tenant_id == bound.tenant_context.tenant_id,
                DatasetUploadSessionModel.dataset_id == dataset_id,
                DatasetUploadSessionModel.id == upload_id,
            )
            .with_for_update()
        )
        return bound.session.scalar(stmt)

    def list_pending_upload_sessions(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
    ) -> list[DatasetUploadSessionModel]:
        stmt = (
            select(DatasetUploadSessionModel)
            .where(
                DatasetUploadSessionModel.tenant_id == bound.tenant_context.tenant_id,
                DatasetUploadSessionModel.dataset_id == dataset_id,
                DatasetUploadSessionModel.status == "pending",
            )
            .with_for_update()
        )
        return list(bound.session.scalars(stmt).all())

    def enqueue_cleanup(
        self,
        bound: TenantBoundSession,
        *,
        dataset_id: UUID,
        object_key: str,
        reason: str,
    ) -> StorageCleanupOutboxModel:
        row = StorageCleanupOutboxModel(
            tenant_id=bound.tenant_context.tenant_id,
            dataset_id=dataset_id,
            object_key=object_key,
            reason=reason,
            status="pending",
        )
        bound.session.add(row)
        bound.session.flush()
        return row
