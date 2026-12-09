"""Domain application service for Projects, Datasets, Uploads, Downloads, and Archival."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.interfaces import ObjectStorageAdapter
from app.core.logging import get_logger
from app.db.session import tenant_scoped_transaction
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.auth.service import AuthService
from app.modules.projects.models import DatasetMetadataModel
from app.modules.projects.repository import ProjectDatasetRepository
from app.modules.projects.schemas import (
    DatasetArchiveResponse,
    DatasetDetailRead,
    DatasetDownloadUrlRequest,
    DatasetDownloadUrlResponse,
    DatasetMetadataUpdate,
    DatasetSummaryRead,
    DatasetUploadCompleteRequest,
    DatasetUploadInitRequest,
    DatasetUploadInitResponse,
    DatasetVersionCreate,
    DatasetVersionRead,
    DatasetVersionSwitchRequest,
    ProjectCreate,
    ProjectCreateInWorkspace,
    ProjectDeleteResponse,
    ProjectRead,
    ProjectUpdateInWorkspace,
)
from app.modules.storage.cleanup import StorageCleanupService
from app.modules.storage.validation import (
    StorageValidationError,
    assert_scoped_object_key,
    build_dataset_object_key,
    inspect_uploaded_prefix,
    validate_upload_declaration,
    validate_xlsx_bytes,
)
from app.modules.tenants.schemas import TenantContext

logger = get_logger(__name__)


class DatasetServiceError(Exception):
    """Typed HTTP-mappable domain error without leaking internal details."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _qualify_storage_url(raw_url: str, public_base_url: str | None) -> str:
    if raw_url.startswith("/") and public_base_url:
        return f"{public_base_url.rstrip('/')}{raw_url}"
    return raw_url


def _resolve_upload_ttl(settings: Settings) -> int:
    return min(max(settings.s3_presign_upload_ttl_seconds, 60), 900)


def _resolve_download_ttl(settings: Settings) -> int:
    return min(max(settings.s3_presign_download_ttl_seconds, 30), 300)


class ProjectDatasetService:
    """Enforces workspace RBAC, tenant RLS, validation, and atomic outbox archival."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        auth_service: AuthService,
        storage_adapter: ObjectStorageAdapter,
        cleanup_service: StorageCleanupService,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._auth_service = auth_service
        self._storage = storage_adapter
        self._cleanup = cleanup_service
        self._repo = ProjectDatasetRepository()
        self._audit = AuditRepository()

    def _verify_workspace_role(
        self,
        *,
        tenant_ctx: TenantContext,
        workspace_id: UUID,
        allowed_roles: tuple[str, ...],
        correlation_id: str,
        resource_type: str,
        resource_id: UUID,
    ) -> None:
        if tenant_ctx.user_id is None:
            raise DatasetServiceError(403, "Insufficient workspace permissions.")
        role = self._auth_service.verify_workspace_access(
            user_id=tenant_ctx.user_id,
            tenant_id=tenant_ctx.tenant_id,
            workspace_id=workspace_id,
        )
        if role is None or role not in allowed_roles:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="authorization.dataset_access_denied",
                        resource_type=resource_type,
                        resource_id=str(resource_id),
                        metadata={"reason": "insufficient_workspace_permissions"},
                        correlation_id=correlation_id,
                    ),
                )
            raise DatasetServiceError(403, "Insufficient workspace permissions.")

    def _require_project_access(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        allowed_roles: tuple[str, ...],
        correlation_id: str,
    ) -> tuple[UUID, ProjectRead]:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            project_row = self._repo.get_project_model(bound, project_id)
            if project_row is None:
                # Non-leaky anti-IDOR: absent or cross-tenant IDs consistently return 403
                raise DatasetServiceError(403, "Insufficient workspace permissions.")
            project = ProjectRead.model_validate(project_row)

        self._verify_workspace_role(
            tenant_ctx=tenant_ctx,
            workspace_id=project.workspace_id,
            allowed_roles=allowed_roles,
            correlation_id=correlation_id,
            resource_type="project",
            resource_id=project_id,
        )
        return project.workspace_id, project

    def _require_dataset_access(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        allowed_roles: tuple[str, ...],
        correlation_id: str,
    ) -> tuple[UUID, DatasetMetadataModel]:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id)
            if dataset_row is None:
                raise DatasetServiceError(403, "Insufficient workspace permissions.")
            project_row = self._repo.get_project_model(bound, dataset_row.project_id)
            if project_row is None:
                raise DatasetServiceError(403, "Insufficient workspace permissions.")
            workspace_id = project_row.workspace_id

        self._verify_workspace_role(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            allowed_roles=allowed_roles,
            correlation_id=correlation_id,
            resource_type="dataset",
            resource_id=dataset_id,
        )
        return workspace_id, dataset_row

    def list_workspace_projects(
        self,
        *,
        tenant_ctx: TenantContext,
        workspace_id: UUID,
    ) -> list[ProjectRead]:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            return self._repo.list_projects(bound, workspace_id=workspace_id)

    def create_project_in_workspace(
        self,
        *,
        tenant_ctx: TenantContext,
        workspace_id: UUID,
        payload: ProjectCreateInWorkspace,
        correlation_id: str,
    ) -> ProjectRead:
        try:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                created = self._repo.create_project(
                    bound,
                    ProjectCreate(
                        workspace_id=workspace_id,
                        name=payload.name,
                        description=payload.description,
                        status="active",
                    ),
                )
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="project.created",
                        resource_type="project",
                        resource_id=str(created.id),
                        metadata={"workspace_id": str(workspace_id)},
                        correlation_id=correlation_id,
                    ),
                )
                return created
        except IntegrityError as exc:
            raise DatasetServiceError(
                409,
                "Project name already exists in this workspace.",
            ) from exc

    def get_project(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> ProjectRead:
        _, project = self._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        return project

    def update_project(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: ProjectUpdateInWorkspace,
        correlation_id: str,
    ) -> ProjectRead:
        self._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        try:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                row = self._repo.get_project_model(bound, project_id)
                if row is None:
                    raise DatasetServiceError(404, "Project not found.")
                changed_fields: list[str] = []
                if payload.name is not None and payload.name != row.name:
                    row.name = payload.name
                    changed_fields.append("name")
                if "description" in payload.model_fields_set and payload.description != row.description:
                    row.description = payload.description
                    changed_fields.append("description")
                if payload.status is not None and payload.status != row.status:
                    row.status = payload.status
                    changed_fields.append("status")
                bound.session.flush()
                bound.session.refresh(row)
                if changed_fields:
                    self._audit.append(
                        bound,
                        AuditRecordCreate(
                            actor_id=tenant_ctx.user_id,
                            actor_type="user",
                            action="project.updated",
                            resource_type="project",
                            resource_id=str(project_id),
                            metadata={"changed_fields": changed_fields},
                            correlation_id=correlation_id,
                        ),
                    )
                ds_count = self._repo.count_project_datasets(bound, project_id, include_archived=False)
                return ProjectRead.model_validate(row).model_copy(
                    update={"dataset_count": ds_count, "latest_activity_at": row.updated_at}
                )
        except IntegrityError as exc:
            raise DatasetServiceError(
                409,
                "Project name already exists in this workspace.",
            ) from exc

    def delete_project(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> ProjectDeleteResponse:
        self._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_project_model(bound, project_id)
            if row is None:
                raise DatasetServiceError(404, "Project not found.")

            active_datasets = self._repo.count_project_datasets(
                bound,
                project_id,
                include_archived=False,
            )
            if active_datasets > 0:
                raise DatasetServiceError(
                    409,
                    f"Cannot delete project with {active_datasets} active dataset(s). Archive or delete its datasets first.",
                )

            total_datasets = self._repo.count_project_datasets(
                bound,
                project_id,
                include_archived=True,
            )
            workflow_count = self._repo.count_project_workflows(bound, project_id)
            if total_datasets > 0 or workflow_count > 0:
                row.status = "archived"
                bound.session.flush()
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="project.archived",
                        resource_type="project",
                        resource_id=str(project_id),
                        metadata={
                            "archived_datasets": total_datasets,
                            "workflow_runs": workflow_count,
                        },
                        correlation_id=correlation_id,
                    ),
                )
                return ProjectDeleteResponse(
                    project_id=project_id,
                    status="archived",
                    deleted=False,
                )

            project_name = row.name
            bound.session.delete(row)
            bound.session.flush()
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="project.deleted",
                    resource_type="project",
                    resource_id=str(project_id),
                    metadata={"project_name": project_name},
                    correlation_id=correlation_id,
                ),
            )
            return ProjectDeleteResponse(
                project_id=project_id,
                status="deleted",
                deleted=True,
            )

    def list_project_datasets(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        include_archived: bool,
        correlation_id: str,
    ) -> list[DatasetSummaryRead]:
        self._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            rows = self._repo.list_dataset_models(
                bound,
                project_id,
                include_archived=include_archived,
            )
            return [DatasetSummaryRead.model_validate(r) for r in rows]

    def get_dataset_detail(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> DatasetDetailRead:
        self._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset = self._repo.get_dataset_model(bound, dataset_id)
            if dataset is None:
                raise DatasetServiceError(404, "Dataset not found.")
            versions = self._repo.list_version_models(bound, dataset_id)
            summary = DatasetSummaryRead.model_validate(dataset)
            return DatasetDetailRead(
                **summary.model_dump(),
                versions=[DatasetVersionRead.model_validate(v) for v in versions],
            )

    def update_dataset_metadata(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: DatasetMetadataUpdate,
        correlation_id: str,
    ) -> DatasetDetailRead:
        self._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id, for_update=True)
            if dataset_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            if dataset_row.status == "archived" or dataset_row.archived_at is not None:
                raise DatasetServiceError(410, "Dataset has been archived.")

            meta = dict(dataset_row.schema_metadata or {})
            if "selected_worksheet" in payload.model_fields_set and payload.selected_worksheet:
                if dataset_row.source_type != "xlsx":
                    raise DatasetServiceError(
                        422,
                        "Worksheet selection is only valid for XLSX datasets.",
                    )
                if dataset_row.current_version_number is not None:
                    ver = self._repo.get_version_model(
                        bound,
                        dataset_id,
                        dataset_row.current_version_number,
                    )
                    worksheets = (
                        (ver.metadata_snapshot or {}).get("worksheets", [])
                        if ver is not None
                        else []
                    )
                    valid_names = {
                        str(w.get("name"))
                        for w in worksheets
                        if isinstance(w, dict) and w.get("name")
                    }
                    if valid_names and payload.selected_worksheet not in valid_names:
                        raise DatasetServiceError(
                            422,
                            f"Worksheet '{payload.selected_worksheet}' does not exist in this workbook.",
                        )
                meta["selected_worksheet"] = payload.selected_worksheet

            if "description" in payload.model_fields_set:
                meta["description"] = payload.description.strip() if payload.description else None
            if "analysis_instructions" in payload.model_fields_set:
                meta["analysis_instructions"] = (
                    payload.analysis_instructions.strip()
                    if payload.analysis_instructions
                    else None
                )
            if "target_column" in payload.model_fields_set:
                meta["target_column"] = (
                    payload.target_column.strip() if payload.target_column else None
                )

            dataset_row.schema_metadata = meta
            bound.session.flush()
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.metadata_updated",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "updated_keys": sorted(payload.model_fields_set),
                    },
                    correlation_id=correlation_id,
                ),
            )
        return self.get_dataset_detail(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=correlation_id,
        )

    def activate_dataset_version(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int,
        correlation_id: str,
    ) -> DatasetDetailRead:
        self._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id, for_update=True)
            if dataset_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            if dataset_row.status == "archived" or dataset_row.archived_at is not None:
                raise DatasetServiceError(410, "Dataset has been archived.")

            ver_row = self._repo.get_version_model(bound, dataset_id, version_number)
            if ver_row is None or not ver_row.storage_key:
                raise DatasetServiceError(404, f"Dataset version v{version_number} not found.")

            previous_version = dataset_row.current_version_number
            dataset_row.current_version_number = ver_row.version_number
            dataset_row.storage_key = ver_row.storage_key
            dataset_row.content_type = ver_row.content_type
            dataset_row.byte_size = ver_row.byte_size
            dataset_row.sha256_checksum = ver_row.sha256_checksum
            ver_filename = (ver_row.metadata_snapshot or {}).get("original_filename")
            if isinstance(ver_filename, str) and ver_filename:
                dataset_row.original_filename = ver_filename
            bound.session.flush()
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.version_switched",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "previous_version": previous_version,
                        "active_version": ver_row.version_number,
                    },
                    correlation_id=correlation_id,
                ),
            )
        return self.get_dataset_detail(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=correlation_id,
        )

    def initiate_upload(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: DatasetUploadInitRequest,
        correlation_id: str,
        public_base_url: str | None = None,
    ) -> DatasetUploadInitResponse:
        workspace_id, _ = self._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        if tenant_ctx.user_id is None:
            raise DatasetServiceError(403, "User context required to initiate upload.")

        try:
            typed_source, clean_filename, normalized_mime = validate_upload_declaration(
                source_type=payload.source_type,
                original_filename=payload.original_filename,
                content_type=payload.content_type,
                byte_size=payload.byte_size,
                max_upload_bytes=self._settings.dataset_max_upload_bytes,
            )
        except StorageValidationError as exc:
            raise DatasetServiceError(exc.status_code, exc.detail) from exc

        upload_id = uuid4()
        version_id = uuid4()
        ttl_seconds = _resolve_upload_ttl(self._settings)

        try:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                if payload.dataset_id is not None:
                    dataset_row = self._repo.get_dataset_model(
                        bound,
                        payload.dataset_id,
                        for_update=True,
                    )
                    if dataset_row is None or dataset_row.project_id != project_id:
                        raise DatasetServiceError(403, "Insufficient workspace permissions.")
                    if dataset_row.status == "archived" or dataset_row.archived_at is not None:
                        raise DatasetServiceError(410, "Dataset has been archived.")
                    if dataset_row.source_type != typed_source:
                        raise DatasetServiceError(
                            422,
                            f"Dataset requires matching source_type '{dataset_row.source_type}'.",
                        )
                    target_dataset_id = dataset_row.id
                    target_version_number = self._repo.get_next_version_number(
                        bound,
                        target_dataset_id,
                    )
                else:
                    dataset_row = self._repo.create_dataset_model_for_upload(
                        bound,
                        project_id=project_id,
                        name=payload.name,
                        source_type=typed_source,
                        original_filename=clean_filename,
                    )
                    target_dataset_id = dataset_row.id
                    target_version_number = 1

                object_key = build_dataset_object_key(
                    tenant_id=tenant_ctx.tenant_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    dataset_id=target_dataset_id,
                    version_id=version_id,
                    source_type=typed_source,
                )

                presigned = self._storage.create_presigned_upload_url(
                    key=object_key,
                    content_type=normalized_mime,
                    content_length=payload.byte_size,
                    expires_in_seconds=ttl_seconds,
                    upload_id=str(upload_id),
                )

                self._repo.create_upload_session(
                    bound,
                    upload_id=upload_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    dataset_id=target_dataset_id,
                    target_version_number=target_version_number,
                    object_key=object_key,
                    source_type=typed_source,
                    original_filename=clean_filename,
                    declared_content_type=normalized_mime,
                    declared_byte_size=payload.byte_size,
                    created_by=tenant_ctx.user_id,
                    expires_at=presigned.expires_at,
                )

                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="dataset.upload_initiated",
                        resource_type="dataset",
                        resource_id=str(target_dataset_id),
                        metadata={
                            "project_id": str(project_id),
                            "upload_id": str(upload_id),
                            "version_number": target_version_number,
                            "source_type": typed_source,
                            "byte_size": payload.byte_size,
                        },
                        correlation_id=correlation_id,
                    ),
                )
        except IntegrityError as exc:
            raise DatasetServiceError(
                409,
                "Dataset name already exists in this project.",
            ) from exc

        logger.info(
            "dataset_upload_initiated",
            tenant_id=str(tenant_ctx.tenant_id),
            workspace_id=str(workspace_id),
            project_id=str(project_id),
            dataset_id=str(target_dataset_id),
            version_number=target_version_number,
            byte_size=payload.byte_size,
        )

        return DatasetUploadInitResponse(
            upload_id=upload_id,
            dataset_id=target_dataset_id,
            version_number=target_version_number,
            upload_url=_qualify_storage_url(presigned.url, public_base_url),
            required_headers=presigned.required_headers,
            expires_at=presigned.expires_at,
        )

    def complete_upload(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        upload_id: UUID,
        payload: DatasetUploadCompleteRequest,
        correlation_id: str,
    ) -> DatasetDetailRead:
        workspace_id, _ = self._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        now = datetime.now(UTC)
        failure_status: int | None = None
        failure_detail: str | None = None

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id, for_update=True)
            session_row = self._repo.get_upload_session_for_update(
                bound,
                dataset_id=dataset_id,
                upload_id=upload_id,
            )
            if dataset_row is None or session_row is None:
                raise DatasetServiceError(404, "Upload session not found.")

            if dataset_row.status == "archived" or dataset_row.archived_at is not None:
                raise DatasetServiceError(410, "Dataset has been archived.")

            if session_row.status != "pending":
                raise DatasetServiceError(
                    409,
                    f"Upload session cannot be completed (status: {session_row.status}).",
                )

            expires_at = (
                session_row.expires_at
                if session_row.expires_at.tzinfo is not None
                else session_row.expires_at.replace(tzinfo=UTC)
            )
            if expires_at <= now:
                session_row.status = "expired"
                self._repo.enqueue_cleanup(
                    bound,
                    dataset_id=dataset_id,
                    object_key=session_row.object_key,
                    reason="upload_expired",
                )
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="dataset.upload_expired",
                        resource_type="dataset",
                        resource_id=str(dataset_id),
                        metadata={"upload_id": str(upload_id)},
                        correlation_id=correlation_id,
                    ),
                )
                failure_status = 410
                failure_detail = "Upload session has expired."
            else:
                try:
                    assert_scoped_object_key(
                        session_row.object_key,
                        tenant_id=tenant_ctx.tenant_id,
                        workspace_id=workspace_id,
                        project_id=dataset_row.project_id,
                        dataset_id=dataset_id,
                    )
                    head = self._storage.head_object(session_row.object_key)
                    if head is None:
                        raise DatasetServiceError(400, "Uploaded object is missing from storage.")
                    if head.byte_size != session_row.declared_byte_size:
                        raise DatasetServiceError(
                            422,
                            "Uploaded byte size does not match declared upload size.",
                        )
                    if (
                        head.byte_size <= 0
                        or head.byte_size > self._settings.dataset_max_upload_bytes
                    ):
                        raise DatasetServiceError(
                            413,
                            "Uploaded object exceeds configured dataset limit.",
                        )

                    prefix = self._storage.read_object_prefix(
                        session_row.object_key,
                        max_bytes=8192,
                    )
                    inspect_uploaded_prefix(
                        source_type=session_row.source_type,
                        prefix_bytes=prefix,
                        max_window_bytes=8192,
                    )
                    worksheets_meta: list[dict[str, object]] = []
                    if session_row.source_type == "xlsx":
                        full_xlsx_bytes = self._storage.read_object_bytes(
                            session_row.object_key,
                            max_bytes=self._settings.dataset_max_upload_bytes,
                        )
                        worksheets_meta = validate_xlsx_bytes(full_xlsx_bytes)

                    computed_sha256 = self._storage.compute_object_sha256(
                        session_row.object_key,
                        max_bytes=self._settings.dataset_max_upload_bytes,
                    )
                    if (
                        payload.expected_sha256 is not None
                        and computed_sha256 != payload.expected_sha256
                    ):
                        raise DatasetServiceError(
                            422,
                            "Uploaded file SHA-256 checksum does not match expected checksum.",
                        )

                    metadata_snapshot: dict[str, object] = {
                        "original_filename": session_row.original_filename,
                        "source_type": session_row.source_type,
                    }
                    if worksheets_meta:
                        metadata_snapshot["worksheets"] = worksheets_meta

                    self._repo.create_dataset_version(
                        bound,
                        DatasetVersionCreate(
                            dataset_id=dataset_id,
                            version_number=session_row.target_version_number,
                            storage_key=session_row.object_key,
                            content_type=session_row.declared_content_type,
                            byte_size=head.byte_size,
                            sha256_checksum=computed_sha256,
                            etag=head.etag,
                            created_by=tenant_ctx.user_id,
                            schema_snapshot={},
                            metadata_snapshot=metadata_snapshot,
                        ),
                    )
                    dataset_row.storage_key = session_row.object_key
                    dataset_row.original_filename = session_row.original_filename
                    dataset_row.content_type = session_row.declared_content_type
                    dataset_row.byte_size = head.byte_size
                    dataset_row.sha256_checksum = computed_sha256
                    dataset_row.current_version_number = session_row.target_version_number
                    dataset_row.status = "ready"

                    session_row.status = "completed"
                    session_row.completed_at = now

                    self._audit.append(
                        bound,
                        AuditRecordCreate(
                            actor_id=tenant_ctx.user_id,
                            actor_type="user",
                            action="dataset.upload_completed",
                            resource_type="dataset",
                            resource_id=str(dataset_id),
                            metadata={
                                "upload_id": str(upload_id),
                                "version_number": session_row.target_version_number,
                                "byte_size": head.byte_size,
                            },
                            correlation_id=correlation_id,
                        ),
                    )
                except (DatasetServiceError, StorageValidationError) as exc:
                    failure_status = exc.status_code
                    failure_detail = exc.detail
                    session_row.status = "failed"
                    if dataset_row.current_version_number is None:
                        dataset_row.status = "failed"
                    self._repo.enqueue_cleanup(
                        bound,
                        dataset_id=dataset_id,
                        object_key=session_row.object_key,
                        reason="upload_failed",
                    )
                    self._audit.append(
                        bound,
                        AuditRecordCreate(
                            actor_id=tenant_ctx.user_id,
                            actor_type="user",
                            action="dataset.upload_failed",
                            resource_type="dataset",
                            resource_id=str(dataset_id),
                            metadata={
                                "upload_id": str(upload_id),
                                "status_code": exc.status_code,
                            },
                            correlation_id=correlation_id,
                        ),
                    )

        if failure_status is not None:
            self._cleanup.flush_pending_outbox(batch_size=10, correlation_id=correlation_id)
            raise DatasetServiceError(
                failure_status,
                failure_detail or "Upload verification failed.",
            )

        return self.get_dataset_detail(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=correlation_id,
        )

    def issue_download_url(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: DatasetDownloadUrlRequest,
        correlation_id: str,
        public_base_url: str | None = None,
    ) -> DatasetDownloadUrlResponse:
        workspace_id, _ = self._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        ttl_seconds = _resolve_download_ttl(self._settings)

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id)
            if dataset_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            if dataset_row.status == "archived" or dataset_row.archived_at is not None:
                raise DatasetServiceError(410, "Dataset has been archived.")
            if dataset_row.status != "ready" or dataset_row.current_version_number is None:
                raise DatasetServiceError(409, "Dataset does not yet have a verified file version.")

            target_version = payload.version_number or dataset_row.current_version_number
            version_row = self._repo.get_version_model(bound, dataset_id, target_version)
            if version_row is None or not version_row.storage_key:
                raise DatasetServiceError(404, "Requested dataset version not found.")

            try:
                assert_scoped_object_key(
                    version_row.storage_key,
                    tenant_id=tenant_ctx.tenant_id,
                    workspace_id=workspace_id,
                    project_id=dataset_row.project_id,
                    dataset_id=dataset_id,
                )
            except StorageValidationError as exc:
                raise DatasetServiceError(exc.status_code, exc.detail) from exc

            filename = (
                version_row.metadata_snapshot.get("original_filename")
                or dataset_row.original_filename
                or f"dataset.{dataset_row.source_type}"
            )
            content_type = (
                version_row.content_type
                or dataset_row.content_type
                or "application/octet-stream"
            )
            byte_size = version_row.byte_size or dataset_row.byte_size or 0

            presigned = self._storage.create_presigned_download_url(
                key=version_row.storage_key,
                download_filename=str(filename),
                content_type=content_type,
                expires_in_seconds=ttl_seconds,
            )

            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.download_url_issued",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "version_number": target_version,
                        "byte_size": byte_size,
                        "expires_in_seconds": ttl_seconds,
                    },
                    correlation_id=correlation_id,
                ),
            )

        return DatasetDownloadUrlResponse(
            download_url=_qualify_storage_url(presigned.url, public_base_url),
            expires_at=presigned.expires_at,
            filename=str(filename),
            content_type=content_type,
            byte_size=byte_size,
            version_number=target_version,
        )

    def archive_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> DatasetArchiveResponse:
        workspace_id, _ = self._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin"),
            correlation_id=correlation_id,
        )
        now = datetime.now(UTC)

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id, for_update=True)
            if dataset_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            if dataset_row.status == "archived" or dataset_row.archived_at is not None:
                raise DatasetServiceError(409, "Dataset is already archived.")

            keys_with_reasons: dict[str, str] = {}
            pending_uploads = self._repo.list_pending_upload_sessions(bound, dataset_id)
            for pending in pending_uploads:
                pending.status = "aborted"
                keys_with_reasons[pending.object_key] = "upload_aborted"

            if dataset_row.storage_key:
                keys_with_reasons[dataset_row.storage_key] = "dataset_archived"

            versions = self._repo.list_version_models(bound, dataset_id)
            for ver in versions:
                if ver.storage_key:
                    keys_with_reasons[ver.storage_key] = "dataset_archived"

            for obj_key, reason in keys_with_reasons.items():
                try:
                    assert_scoped_object_key(
                        obj_key,
                        tenant_id=tenant_ctx.tenant_id,
                        workspace_id=workspace_id,
                        project_id=dataset_row.project_id,
                        dataset_id=dataset_id,
                    )
                except StorageValidationError as exc:
                    raise DatasetServiceError(exc.status_code, exc.detail) from exc
                self._repo.enqueue_cleanup(
                    bound,
                    dataset_id=dataset_id,
                    object_key=obj_key,
                    reason=reason,
                )

            dataset_row.status = "archived"
            dataset_row.archived_at = now
            dataset_row.storage_key = None

            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.archived",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "cleanup_enqueued_count": len(keys_with_reasons),
                        "version_history_preserved": True,
                    },
                    correlation_id=correlation_id,
                ),
            )

        self._cleanup.flush_pending_outbox(batch_size=20, correlation_id=correlation_id)
        return DatasetArchiveResponse(
            dataset_id=dataset_id,
            status="archived",
            cleanup_enqueued_count=len(keys_with_reasons),
        )

    # ------------------------------------------------------------------
    # Permanent deletion (projects, datasets, versions, proposals, workflow runs)
    # ------------------------------------------------------------------
    # Authorization matrix:
    #   project            -> owner, admin
    #   dataset / version  -> owner, admin; analyst only for datasets they uploaded
    #   proposal / run     -> owner, admin; analyst only for items they created
    #   viewer             -> never (403)
    # Rows invisible in the caller's tenant (absent or cross-tenant) -> 404 (no IDOR oracle).

    _DELETE_FULL_ROLES: tuple[str, ...] = ("owner", "admin")

    def _authorize_delete(
        self,
        *,
        tenant_ctx: TenantContext,
        workspace_id: UUID,
        creator_id: UUID | None,
        analyst_may_delete_own: bool,
        resource_type: str,
        resource_id: UUID,
        correlation_id: str,
    ) -> str:
        role: str | None = None
        if tenant_ctx.user_id is not None:
            role = self._auth_service.verify_workspace_access(
                user_id=tenant_ctx.user_id,
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=workspace_id,
            )
        allowed = role in self._DELETE_FULL_ROLES or (
            analyst_may_delete_own
            and role == "analyst"
            and creator_id is not None
            and creator_id == tenant_ctx.user_id
        )
        if not allowed:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="authorization.delete_denied",
                        resource_type=resource_type,
                        resource_id=str(resource_id),
                        metadata={"role": role or "none"},
                        correlation_id=correlation_id,
                    ),
                )
            raise DatasetServiceError(403, "Insufficient workspace permissions.")
        return role or ""

    @staticmethod
    def _dataset_creator(bound, dataset_id: UUID) -> UUID | None:
        from sqlalchemy import text as _text

        row = bound.session.execute(
            _text(
                "SELECT created_by FROM ("
                " SELECT created_by, created_at FROM dataset_upload_sessions"
                "  WHERE tenant_id = :tid AND dataset_id = :did"
                " UNION ALL"
                " SELECT created_by, created_at FROM dataset_versions"
                "  WHERE tenant_id = :tid AND dataset_id = :did AND version_number = 1"
                ") s WHERE created_by IS NOT NULL ORDER BY created_at ASC LIMIT 1"
            ),
            {"tid": bound.tenant_context.tenant_id, "did": dataset_id},
        ).first()
        return row[0] if row else None

    def _enqueue_keys(
        self,
        bound,
        *,
        keys: set[str],
        reason: str,
        tenant_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dataset_id: UUID,
        delayed_keys: set[str] | None = None,
    ) -> int:
        from datetime import timedelta

        for key in sorted(keys):
            try:
                assert_scoped_object_key(
                    key,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    dataset_id=dataset_id,
                )
            except StorageValidationError as exc:
                raise DatasetServiceError(exc.status_code, exc.detail) from exc
            self._repo.enqueue_cleanup(bound, dataset_id=dataset_id, object_key=key, reason=reason)
        # A signed upload URL may still be used after deletion; re-sweep those keys once the
        # upload capability has expired so a late PUT can never leave an orphaned object.
        for key in sorted(delayed_keys or set()):
            row = self._repo.enqueue_cleanup(
                bound, dataset_id=dataset_id, object_key=key, reason=reason
            )
            row.next_attempt_at = datetime.now(UTC) + timedelta(
                seconds=_resolve_upload_ttl(self._settings) + 300
            )
        bound.session.flush()
        return len(keys)

    def flush_cleanup_outbox(self, *, correlation_id: str, max_batches: int = 10) -> int:
        """Drain due outbox items after commit; failures stay pending with backoff (retry)."""
        failed = 0
        for _ in range(max_batches):
            try:
                result = self._cleanup.flush_pending_outbox(
                    batch_size=50, correlation_id=correlation_id
                )
            except Exception as exc:  # storage/DB outage must not fail a committed delete
                logger.warning(
                    "storage_cleanup_flush_failed",
                    error_type=type(exc).__name__,
                    correlation_id=correlation_id,
                )
                return failed + 1
            failed += result.failed
            if result.claimed < 50:
                break
        return failed

    def _pending_upload_keys(self, bound, dataset_ids: list[UUID]) -> dict[UUID, set[str]]:
        from sqlalchemy import text as _text

        out: dict[UUID, set[str]] = {}
        if not dataset_ids:
            return out
        rows = bound.session.execute(
            _text(
                "SELECT dataset_id, object_key FROM dataset_upload_sessions "
                "WHERE tenant_id = :tid AND dataset_id = ANY(:ids) AND status = 'pending'"
            ),
            {"tid": bound.tenant_context.tenant_id, "ids": dataset_ids},
        ).all()
        for did, key in rows:
            out.setdefault(did, set()).add(key)
        return out

    def delete_project_permanently(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> ProjectDeleteResponse:
        from app.modules.projects.deletion import CascadeCounts, purge_dataset_rows
        from sqlalchemy import text as _text

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_project_model(bound, project_id)
            if row is None:
                raise DatasetServiceError(404, "Project not found.")
            workspace_id = row.workspace_id

        self._authorize_delete(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            creator_id=None,
            analyst_may_delete_own=False,
            resource_type="project",
            resource_id=project_id,
            correlation_id=correlation_id,
        )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            locked = bound.session.execute(
                _text("SELECT name FROM projects WHERE tenant_id = :tid AND id = :pid FOR UPDATE"),
                {"tid": tenant_ctx.tenant_id, "pid": project_id},
            ).first()
            if locked is None:
                raise DatasetServiceError(404, "Project not found.")
            project_name = locked[0]
            dataset_ids = [
                r[0]
                for r in bound.session.execute(
                    _text(
                        "SELECT id FROM dataset_metadata WHERE tenant_id = :tid "
                        "AND project_id = :pid ORDER BY id FOR UPDATE"
                    ),
                    {"tid": tenant_ctx.tenant_id, "pid": project_id},
                ).all()
            ]
            pending = self._pending_upload_keys(bound, dataset_ids)
            total = CascadeCounts()
            enqueued = 0
            for dataset_id in dataset_ids:
                counts = purge_dataset_rows(bound, dataset_id)
                enqueued += self._enqueue_keys(
                    bound,
                    keys=counts.object_keys,
                    reason="project_deleted",
                    tenant_id=tenant_ctx.tenant_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    dataset_id=dataset_id,
                    delayed_keys=pending.get(dataset_id),
                )
                total.merge(counts)
            from app.modules.projects.deletion import purge_project_rows

            total.merge(purge_project_rows(bound, project_id))
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="project.deleted",
                    resource_type="project",
                    resource_id=str(project_id),
                    metadata={
                        "project_name": project_name,
                        "mode": "permanent",
                        "removed": total.as_metadata(),
                        "cleanup_enqueued_count": enqueued,
                    },
                    correlation_id=correlation_id,
                ),
            )

        self.flush_cleanup_outbox(correlation_id=correlation_id)
        return ProjectDeleteResponse(
            project_id=project_id,
            status="deleted",
            deleted=True,
            cleanup_enqueued_count=enqueued,
            removed=total.as_metadata(),
        )

    def _load_dataset_for_delete(
        self, *, tenant_ctx: TenantContext, dataset_id: UUID
    ) -> tuple[UUID, UUID, UUID | None]:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id)
            if dataset_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            project_row = self._repo.get_project_model(bound, dataset_row.project_id)
            if project_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            creator = self._dataset_creator(bound, dataset_id)
            return project_row.workspace_id, dataset_row.project_id, creator

    def delete_dataset_permanently(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ):
        from app.modules.projects.deletion import purge_dataset_rows
        from app.modules.projects.schemas import DatasetDeleteResponse

        workspace_id, project_id, creator = self._load_dataset_for_delete(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id
        )
        self._authorize_delete(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            creator_id=creator,
            analyst_may_delete_own=True,
            resource_type="dataset",
            resource_id=dataset_id,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id, for_update=True)
            if dataset_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            dataset_name = dataset_row.name
            pending = self._pending_upload_keys(bound, [dataset_id])
            bound.session.expunge(dataset_row)
            counts = purge_dataset_rows(bound, dataset_id)
            enqueued = self._enqueue_keys(
                bound,
                keys=counts.object_keys,
                reason="dataset_deleted",
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=workspace_id,
                project_id=project_id,
                dataset_id=dataset_id,
                delayed_keys=pending.get(dataset_id),
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.deleted",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "dataset_name": dataset_name,
                        "project_id": str(project_id),
                        "mode": "permanent",
                        "removed": counts.as_metadata(),
                        "cleanup_enqueued_count": enqueued,
                    },
                    correlation_id=correlation_id,
                ),
            )

        failed = self.flush_cleanup_outbox(correlation_id=correlation_id)
        return DatasetDeleteResponse(
            dataset_id=dataset_id,
            cleanup_enqueued_count=enqueued,
            cleanup_pending_count=failed,
            removed=counts.as_metadata(),
        )

    def delete_dataset_version(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int,
        correlation_id: str,
    ):
        from app.modules.projects.deletion import purge_dataset_version_rows
        from app.modules.projects.schemas import DatasetVersionDeleteResponse

        workspace_id, project_id, creator = self._load_dataset_for_delete(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id
        )
        self._authorize_delete(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            creator_id=creator,
            analyst_may_delete_own=True,
            resource_type="dataset_version",
            resource_id=dataset_id,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._repo.get_dataset_model(bound, dataset_id, for_update=True)
            if dataset_row is None:
                raise DatasetServiceError(404, "Dataset not found.")
            version = self._repo.get_version_model(bound, dataset_id, version_number)
            if version is None:
                raise DatasetServiceError(404, f"Dataset version v{version_number} not found.")
            if dataset_row.current_version_number == version_number:
                raise DatasetServiceError(
                    409,
                    "Cannot delete the active version. Activate another version first.",
                )
            keys = {version.storage_key} if version.storage_key else set()
            if dataset_row.storage_key and dataset_row.storage_key in keys:
                raise DatasetServiceError(409, "Cannot delete the active version.")
            version_id = version.id
            bound.session.expunge(version)
            counts = purge_dataset_version_rows(
                bound, dataset_id=dataset_id, version_id=version_id
            )
            enqueued = self._enqueue_keys(
                bound,
                keys=keys,
                reason="version_deleted",
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=workspace_id,
                project_id=project_id,
                dataset_id=dataset_id,
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.version_deleted",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "version_number": version_number,
                        "removed": counts.as_metadata(),
                        "cleanup_enqueued_count": enqueued,
                    },
                    correlation_id=correlation_id,
                ),
            )

        failed = self.flush_cleanup_outbox(correlation_id=correlation_id)
        return DatasetVersionDeleteResponse(
            dataset_id=dataset_id,
            version_number=version_number,
            cleanup_enqueued_count=enqueued,
            cleanup_pending_count=failed,
            removed=counts.as_metadata(),
        )

    def delete_execution_proposal(
        self,
        *,
        tenant_ctx: TenantContext,
        proposal_id: UUID,
        correlation_id: str,
    ):
        from sqlalchemy import text as _text

        from app.modules.projects.schemas import ResourceDeleteResponse

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.execute(
                _text(
                    "SELECT e.dataset_id, e.created_by, e.approval_status, p.workspace_id "
                    "FROM execution_proposals e JOIN projects p "
                    "ON p.id = e.project_id AND p.tenant_id = e.tenant_id "
                    "WHERE e.tenant_id = :tid AND e.id = :eid"
                ),
                {"tid": tenant_ctx.tenant_id, "eid": proposal_id},
            ).first()
            if row is None:
                raise DatasetServiceError(404, "Proposal not found.")
            dataset_id, creator, approval_status, workspace_id = row
        self._authorize_delete(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            creator_id=creator,
            analyst_may_delete_own=True,
            resource_type="execution_proposal",
            resource_id=proposal_id,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            deleted = bound.session.execute(
                _text("DELETE FROM execution_proposals WHERE tenant_id = :tid AND id = :eid"),
                {"tid": tenant_ctx.tenant_id, "eid": proposal_id},
            ).rowcount
            if not deleted:
                raise DatasetServiceError(404, "Proposal not found.")
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="proposal.deleted",
                    resource_type="execution_proposal",
                    resource_id=str(proposal_id),
                    metadata={
                        "dataset_id": str(dataset_id),
                        "approval_status": approval_status,
                    },
                    correlation_id=correlation_id,
                ),
            )
        return ResourceDeleteResponse(
            id=proposal_id, resource_type="execution_proposal", removed={"proposals": 1}
        )

    def delete_workflow_run(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        correlation_id: str,
    ):
        from sqlalchemy import text as _text

        from app.modules.projects.deletion import delete_workflow_run_rows
        from app.modules.projects.schemas import ResourceDeleteResponse

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.execute(
                _text(
                    "SELECT workspace_id, created_by, project_id, status FROM workflow_runs "
                    "WHERE tenant_id = :tid AND id = :rid"
                ),
                {"tid": tenant_ctx.tenant_id, "rid": run_id},
            ).first()
            if row is None:
                raise DatasetServiceError(404, "Workflow run not found.")
            workspace_id, creator, project_id, run_status = row
        self._authorize_delete(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            creator_id=creator,
            analyst_may_delete_own=True,
            resource_type="workflow_run",
            resource_id=run_id,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            locked = bound.session.execute(
                _text(
                    "SELECT id FROM workflow_runs WHERE tenant_id = :tid AND id = :rid FOR UPDATE"
                ),
                {"tid": tenant_ctx.tenant_id, "rid": run_id},
            ).first()
            if locked is None:
                raise DatasetServiceError(404, "Workflow run not found.")
            counts = delete_workflow_run_rows(bound, [run_id])
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="workflow.run_deleted",
                    resource_type="workflow_run",
                    resource_id=str(run_id),
                    metadata={
                        "project_id": str(project_id),
                        "status": run_status,
                        "removed": counts.as_metadata(),
                    },
                    correlation_id=correlation_id,
                ),
            )
        return ResourceDeleteResponse(
            id=run_id, resource_type="workflow_run", removed=counts.as_metadata()
        )
