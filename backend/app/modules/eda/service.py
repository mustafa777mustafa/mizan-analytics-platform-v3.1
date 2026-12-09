"""Domain application service orchestrating sandboxed EDA and PG16 profile caching."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.interfaces import ObjectStorageAdapter
from app.db.session import tenant_scoped_transaction
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.eda.profiling import run_sandbox_dataset_profile
from app.modules.eda.repository import DatasetProfileRepository
from app.modules.eda.schemas import DatasetProfileResponse, ExploratoryContextRead
from app.modules.projects.service import DatasetServiceError, ProjectDatasetService
from app.modules.sandbox.runner import SandboxRunner
from app.modules.tenants.schemas import TenantContext


@dataclass(frozen=True, slots=True)
class LoadedDatasetBytes:
    dataset_id: UUID
    dataset_name: str
    dataset_version_id: UUID
    version_number: int
    source_type: str
    storage_key: str
    raw_bytes: bytes
    selected_worksheet: str | None = None
    target_column: str | None = None


class EdaService:
    """Runs AST+RLIMIT isolated pandas/numpy profiling with strict tenant/RBAC gates."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        storage_adapter: ObjectStorageAdapter,
        project_service: ProjectDatasetService,
        sandbox_runner: SandboxRunner,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._storage = storage_adapter
        self._project_service = project_service
        self._sandbox = sandbox_runner
        self._repo = DatasetProfileRepository()
        self._audit = AuditRepository()

    def load_verified_dataset_bytes(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int | None,
        correlation_id: str,
    ) -> LoadedDatasetBytes:
        _, dataset_row = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        if dataset_row.status == "archived":
            raise DatasetServiceError(410, "Archived datasets cannot be profiled.")

        target_ver_num = version_number or dataset_row.current_version_number
        if target_ver_num is None:
            raise DatasetServiceError(409, "Dataset has no finalized version to profile.")

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ver_row = self._project_service._repo.get_version_model(
                bound,
                dataset_id=dataset_id,
                version_number=target_ver_num,
            )
            if ver_row is None or not ver_row.storage_key:
                raise DatasetServiceError(404, "Requested dataset version object does not exist.")
            dataset_name = dataset_row.name
            meta_source = (
                (ver_row.metadata_snapshot or {}).get("source_type")
                if isinstance(ver_row.metadata_snapshot, dict)
                else None
            )
            key_ext = ver_row.storage_key.rsplit(".", 1)[-1].lower() if "." in ver_row.storage_key else ""
            if isinstance(meta_source, str) and meta_source in ("csv", "xlsx", "parquet", "json"):
                source_type = meta_source
            elif key_ext in ("csv", "xlsx", "parquet", "json"):
                source_type = key_ext
            else:
                source_type = dataset_row.source_type
            ver_id = ver_row.id
            ver_num = ver_row.version_number
            storage_key = ver_row.storage_key

        try:
            raw_bytes = self._storage.read_object_bytes(
                storage_key,
                max_bytes=self._settings.dataset_max_upload_bytes,
            )
        except FileNotFoundError as exc:
            raise DatasetServiceError(404, "Dataset object bytes missing from storage.") from exc

        return LoadedDatasetBytes(
            dataset_id=dataset_id,
            dataset_name=dataset_name,
            dataset_version_id=ver_id,
            version_number=ver_num,
            source_type=source_type,
            storage_key=storage_key,
            raw_bytes=raw_bytes,
            selected_worksheet=(
                dataset_row.schema_metadata.get("selected_worksheet")
                if isinstance(dataset_row.schema_metadata, dict)
                else None
            ),
            target_column=(
                dataset_row.schema_metadata.get("target_column")
                if isinstance(dataset_row.schema_metadata, dict)
                else None
            ),
        )

    def profile_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int | None,
        correlation_id: str,
    ) -> DatasetProfileResponse:
        loaded = self.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=correlation_id,
        )
        try:
            context = run_sandbox_dataset_profile(
                sandbox_runner=self._sandbox,
                dataset_id=loaded.dataset_id,
                dataset_name=loaded.dataset_name,
                version_number=loaded.version_number,
                source_type=loaded.source_type,
                dataset_bytes=loaded.raw_bytes,
                worksheet_name=loaded.selected_worksheet,
                target_column=loaded.target_column,
            )
        except RuntimeError as exc:
            raise DatasetServiceError(422, str(exc)) from exc

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.upsert_profile(
                bound,
                dataset_id=loaded.dataset_id,
                dataset_version_id=loaded.dataset_version_id,
                version_number=loaded.version_number,
                context=context,
                created_by=tenant_ctx.user_id,
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.profiled",
                    resource_type="dataset_profile",
                    resource_id=str(row.id),
                    metadata={
                        "dataset_id": str(loaded.dataset_id),
                        "version_number": loaded.version_number,
                        "row_count": context.row_count,
                        "column_count": context.column_count,
                        "pii_columns": [p.column for p in context.pii_summary],
                    },
                    correlation_id=correlation_id,
                ),
            )
            return DatasetProfileResponse(
                profile_id=row.id,
                tenant_id=row.tenant_id,
                dataset_id=row.dataset_id,
                dataset_version_id=row.dataset_version_id,
                version_number=row.version_number,
                context=context,
                created_at=row.created_at,
            )

    def get_profile(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int | None,
        correlation_id: str,
    ) -> DatasetProfileResponse:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_by_dataset_version(
                bound,
                dataset_id=dataset_id,
                version_number=version_number,
            )
            if row is None:
                raise DatasetServiceError(404, "Dataset has not been profiled yet.")
            return DatasetProfileResponse(
                profile_id=row.id,
                tenant_id=row.tenant_id,
                dataset_id=row.dataset_id,
                dataset_version_id=row.dataset_version_id,
                version_number=row.version_number,
                context=ExploratoryContextRead.model_validate(row.profile_payload),
                created_at=row.created_at,
            )
