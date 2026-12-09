"""Domain service for Unified Data & Sources, Folders, Connectors, Integration, and Lineage."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.interfaces import ObjectStorageAdapter
from app.core.sanitization import sanitize_jsonb_value
from app.db.session import tenant_scoped_transaction
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.eda.service import EdaService
from app.modules.preprocessing.engine import parse_dataset_bytes
from app.modules.projects.models import DatasetMetadataModel
from app.modules.projects.schemas import DatasetDetailRead, DatasetVersionCreate, ProjectCreate, ProjectRead
from app.modules.projects.service import DatasetServiceError, ProjectDatasetService
from app.modules.sources.connectors import (
    ConnectorError,
    discover_database_tables,
    fetch_database_rows,
    fetch_rest_api_rows,
)
from app.modules.sources.models import DataFolderModel, DataLineageEdgeModel, DataSourceModel
from app.modules.sources.schemas import (
    DataFolderCreate,
    DataFolderRead,
    DataSourceCreate,
    DataSourceRead,
    DataSourceUpdate,
    DatasetIntegratePreviewResponse,
    DatasetIntegrateRequest,
    LineageEdgeRead,
    LineageGraphResponse,
    RelationshipCandidateRead,
    SourceImportRequest,
    SourcePreviewRequest,
    SourcePreviewResponse,
    SourceTestResponse,
)
from app.modules.sources.secrets import decrypt_source_secrets, encrypt_source_secrets
from app.modules.storage.validation import build_dataset_object_key
from app.modules.tenants.schemas import TenantContext

APPROVED_SALES_ANALYTICS_SOURCES: tuple[dict[str, str], ...] = (
    {
        "name": "sales_2026.xlsx",
        "category": "file",
        "connector_type": "xlsx",
        "purpose": "Sales data",
    },
    {
        "name": "ERP API",
        "category": "api",
        "connector_type": "rest_api",
        "purpose": "ERP business data",
    },
    {
        "name": "customers.csv",
        "category": "file",
        "connector_type": "csv",
        "purpose": "Customer data",
    },
    {
        "name": "Production DB",
        "category": "database",
        "connector_type": "postgresql",
        "purpose": "Production data",
    },
)


def _to_source_read(row: DataSourceModel) -> DataSourceRead:
    return DataSourceRead(
        id=row.id,
        tenant_id=row.tenant_id,
        project_id=row.project_id,
        folder_id=row.folder_id,
        dataset_id=row.dataset_id,
        name=row.name,
        category=row.category,
        connector_type=row.connector_type,
        purpose=row.purpose,
        status=row.status,
        config_json=dict(row.config_json or {}),
        has_secrets=bool(row.encrypted_secrets),
        last_tested_at=row.last_tested_at,
        last_error=row.last_error,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class SourcesService:
    """Manages unified sources, folders, external connectors, multi-source joins, and lineage."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        storage_adapter: ObjectStorageAdapter,
        project_service: ProjectDatasetService,
        eda_service: EdaService,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._storage = storage_adapter
        self._project_service = project_service
        self._eda_service = eda_service
        self._audit = AuditRepository()

    # ── Folders ──────────────────────────────────────────────────────────────

    def list_folders(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> list[DataFolderRead]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            stmt = (
                select(DataFolderModel)
                .where(
                    DataFolderModel.tenant_id == tenant_ctx.tenant_id,
                    DataFolderModel.project_id == project_id,
                )
                .order_by(DataFolderModel.name.asc())
            )
            return [DataFolderRead.model_validate(r) for r in bound.session.scalars(stmt).all()]

    def create_folder(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: DataFolderCreate,
        correlation_id: str,
    ) -> DataFolderRead:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = DataFolderModel(
                tenant_id=tenant_ctx.tenant_id,
                project_id=project_id,
                parent_id=payload.parent_id,
                name=payload.name.strip(),
                created_by=tenant_ctx.user_id,
            )
            bound.session.add(row)
            bound.session.flush()
            bound.session.refresh(row)
            return DataFolderRead.model_validate(row)

    def delete_folder(
        self,
        *,
        tenant_ctx: TenantContext,
        folder_id: UUID,
        correlation_id: str,
    ) -> dict[str, Any]:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.scalar(
                select(DataFolderModel).where(
                    DataFolderModel.tenant_id == tenant_ctx.tenant_id,
                    DataFolderModel.id == folder_id,
                )
            )
            if row is None:
                raise DatasetServiceError(404, "Folder not found.")
            project_id = row.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.scalar(
                select(DataFolderModel).where(
                    DataFolderModel.tenant_id == tenant_ctx.tenant_id,
                    DataFolderModel.id == folder_id,
                )
            )
            if row is not None:
                bound.session.delete(row)
                bound.session.flush()
        return {"folder_id": str(folder_id), "deleted": True}

    # ── Sources Registry ─────────────────────────────────────────────────────

    def list_sources(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> list[DataSourceRead]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            stmt = (
                select(DataSourceModel)
                .where(
                    DataSourceModel.tenant_id == tenant_ctx.tenant_id,
                    DataSourceModel.project_id == project_id,
                )
                .order_by(DataSourceModel.created_at.asc())
            )
            sources = list(bound.session.scalars(stmt).all())
            linked_dataset_ids = {s.dataset_id for s in sources if s.dataset_id is not None}

            ds_stmt = (
                select(DatasetMetadataModel)
                .where(
                    DatasetMetadataModel.tenant_id == tenant_ctx.tenant_id,
                    DatasetMetadataModel.project_id == project_id,
                    DatasetMetadataModel.status != "archived",
                )
                .order_by(DatasetMetadataModel.created_at.asc())
            )
            for ds in bound.session.scalars(ds_stmt).all():
                if ds.id in linked_dataset_ids:
                    continue
                ctype = (
                    ds.source_type
                    if ds.source_type in ("xlsx", "xls", "csv", "json", "parquet")
                    else "csv"
                )
                matching_unlinked = next(
                    (
                        s
                        for s in sources
                        if s.dataset_id is None
                        and s.category == "file"
                        and (
                            s.name.strip().lower() == ds.name.strip().lower()
                            or (
                                ds.original_filename
                                and s.name.strip().lower() == ds.original_filename.strip().lower()
                            )
                        )
                    ),
                    None,
                )
                if matching_unlinked is not None:
                    matching_unlinked.dataset_id = ds.id
                    matching_unlinked.status = "connected" if ds.status == "ready" else "not_configured"
                    matching_unlinked.config_json = sanitize_jsonb_value(
                        {
                            "original_filename": ds.original_filename,
                            "current_version_number": ds.current_version_number,
                        }
                    )
                    ds.source_id = matching_unlinked.id
                    linked_dataset_ids.add(ds.id)
                    continue

                new_src = DataSourceModel(
                    tenant_id=tenant_ctx.tenant_id,
                    project_id=project_id,
                    folder_id=ds.folder_id,
                    dataset_id=ds.id,
                    name=ds.original_filename or ds.name,
                    category="file",
                    connector_type=ctype,
                    purpose="Uploaded dataset file",
                    status="connected" if ds.status == "ready" else "not_configured",
                    config_json=sanitize_jsonb_value(
                        {
                            "original_filename": ds.original_filename,
                            "current_version_number": ds.current_version_number,
                        }
                    ),
                    created_by=tenant_ctx.user_id,
                )
                bound.session.add(new_src)
                bound.session.flush()
                ds.source_id = new_src.id
                sources.append(new_src)
                linked_dataset_ids.add(ds.id)

            return [_to_source_read(r) for r in sources]

    def create_source(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: DataSourceCreate,
        correlation_id: str,
    ) -> DataSourceRead:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        enc_secrets = (
            encrypt_source_secrets(payload.secrets, self._settings)
            if payload.secrets
            else None
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = DataSourceModel(
                tenant_id=tenant_ctx.tenant_id,
                project_id=project_id,
                folder_id=payload.folder_id,
                dataset_id=payload.dataset_id,
                name=payload.name.strip(),
                category=payload.category,
                connector_type=payload.connector_type,
                purpose=payload.purpose,
                status="not_configured",
                config_json=sanitize_jsonb_value(payload.config_json),
                encrypted_secrets=enc_secrets,
                created_by=tenant_ctx.user_id,
            )
            bound.session.add(row)
            bound.session.flush()
            bound.session.refresh(row)
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="source.created",
                    resource_type="data_source",
                    resource_id=str(row.id),
                    metadata={"name": row.name, "category": row.category, "connector_type": row.connector_type},
                    correlation_id=correlation_id,
                ),
            )
            return _to_source_read(row)

    def _get_source_for_role(
        self,
        *,
        tenant_ctx: TenantContext,
        source_id: UUID,
        allowed_roles: tuple[str, ...],
        correlation_id: str,
    ) -> DataSourceModel:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.scalar(
                select(DataSourceModel).where(
                    DataSourceModel.tenant_id == tenant_ctx.tenant_id,
                    DataSourceModel.id == source_id,
                )
            )
            if row is None:
                raise DatasetServiceError(404, "Data source not found.")
            project_id = row.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=allowed_roles,
            correlation_id=correlation_id,
        )
        return row

    def update_source(
        self,
        *,
        tenant_ctx: TenantContext,
        source_id: UUID,
        payload: DataSourceUpdate,
        correlation_id: str,
    ) -> DataSourceRead:
        existing = self._get_source_for_role(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.scalar(
                select(DataSourceModel).where(
                    DataSourceModel.tenant_id == tenant_ctx.tenant_id,
                    DataSourceModel.id == existing.id,
                )
            )
            assert row is not None
            if payload.name is not None:
                row.name = payload.name.strip()
            if "purpose" in payload.model_fields_set:
                row.purpose = payload.purpose
            if "folder_id" in payload.model_fields_set:
                row.folder_id = payload.folder_id
            if "dataset_id" in payload.model_fields_set:
                row.dataset_id = payload.dataset_id
            if payload.status is not None:
                row.status = payload.status
            if payload.config_json is not None:
                row.config_json = sanitize_jsonb_value(payload.config_json)
            if payload.secrets is not None:
                row.encrypted_secrets = encrypt_source_secrets(payload.secrets, self._settings)
            bound.session.flush()
            bound.session.refresh(row)
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="source.updated",
                    resource_type="data_source",
                    resource_id=str(row.id),
                    metadata={"updated_keys": sorted(payload.model_fields_set)},
                    correlation_id=correlation_id,
                ),
            )
            return _to_source_read(row)

    def delete_source(
        self,
        *,
        tenant_ctx: TenantContext,
        source_id: UUID,
        correlation_id: str,
    ) -> dict[str, Any]:
        existing = self._get_source_for_role(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            allowed_roles=("owner", "admin"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.scalar(
                select(DataSourceModel).where(
                    DataSourceModel.tenant_id == tenant_ctx.tenant_id,
                    DataSourceModel.id == existing.id,
                )
            )
            if row is not None:
                bound.session.delete(row)
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="source.deleted",
                        resource_type="data_source",
                        resource_id=str(source_id),
                        metadata={"name": existing.name},
                        correlation_id=correlation_id,
                    ),
                )
        return {"source_id": str(source_id), "deleted": True}

    def test_source(
        self,
        *,
        tenant_ctx: TenantContext,
        source_id: UUID,
        correlation_id: str,
    ) -> SourceTestResponse:
        existing = self._get_source_for_role(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        secrets = decrypt_source_secrets(existing.encrypted_secrets, self._settings)
        config = dict(existing.config_json or {})
        now = datetime.now(UTC)
        discovered: list[str] = []
        ok = False
        new_status = "error"
        message = ""

        try:
            if existing.category == "file":
                if existing.dataset_id is None:
                    new_status = "not_configured"
                    message = "File has not been uploaded or linked to a dataset yet."
                else:
                    ok = True
                    new_status = "connected"
                    message = "Linked dataset file is ready."
            elif existing.connector_type == "rest_api":
                if not config.get("url"):
                    new_status = "not_configured"
                    message = "REST API endpoint URL is not configured."
                else:
                    cols, rows = fetch_rest_api_rows(config, secrets, max_rows=20)
                    ok = True
                    new_status = "connected"
                    discovered = cols
                    message = f"Connected to REST API ({len(rows)} sample record(s), {len(cols)} field(s))."
            elif existing.category == "database":
                if not config.get("database") and not config.get("path"):
                    new_status = "not_configured"
                    message = "Database connection details are not configured."
                else:
                    tables = discover_database_tables(existing.connector_type, config, secrets)
                    ok = True
                    new_status = "connected"
                    discovered = tables
                    message = f"Connected read-only ({len(tables)} table(s)/view(s) discovered)."
            else:
                new_status = "not_configured"
                message = "Cloud connector is not configured."
        except ConnectorError as exc:
            ok = False
            new_status = "error"
            message = str(exc)
        except Exception as exc:
            ok = False
            new_status = "error"
            message = f"Connection test failed: {exc}"

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.scalar(
                select(DataSourceModel).where(
                    DataSourceModel.tenant_id == tenant_ctx.tenant_id,
                    DataSourceModel.id == source_id,
                )
            )
            if row is not None:
                row.status = new_status
                row.last_tested_at = now
                row.last_error = None if ok else message
                bound.session.flush()

        return SourceTestResponse(
            source_id=source_id,
            ok=ok,
            status=new_status,
            message=message,
            discovered_items=discovered,
            tested_at=now,
        )

    def preview_source(
        self,
        *,
        tenant_ctx: TenantContext,
        source_id: UUID,
        payload: SourcePreviewRequest,
        correlation_id: str,
    ) -> SourcePreviewResponse:
        existing = self._get_source_for_role(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        secrets = decrypt_source_secrets(existing.encrypted_secrets, self._settings)
        config = dict(existing.config_json or {})
        try:
            if existing.connector_type == "rest_api":
                cols, rows = fetch_rest_api_rows(config, secrets, max_rows=payload.limit)
            elif existing.category == "database":
                cols, rows = fetch_database_rows(
                    existing.connector_type,
                    config,
                    secrets,
                    table_name=payload.table_name,
                    schema_name=payload.schema_name,
                    sql_query=payload.sql_query,
                    limit=payload.limit,
                )
            else:
                raise ConnectorError("Live preview is supported for REST API and Database sources.")
        except ConnectorError as exc:
            raise DatasetServiceError(422, str(exc)) from exc
        except Exception as exc:
            raise DatasetServiceError(422, f"Preview failed: {exc}") from exc

        safe_rows = sanitize_jsonb_value(rows[: payload.limit])
        return SourcePreviewResponse(
            source_id=source_id,
            columns=[str(c) for c in cols],
            rows=safe_rows,
            row_count=len(safe_rows),
        )

    def import_source_to_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        source_id: UUID,
        payload: SourceImportRequest,
        correlation_id: str,
    ) -> DatasetDetailRead:
        existing = self._get_source_for_role(
            tenant_ctx=tenant_ctx,
            source_id=source_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        secrets = decrypt_source_secrets(existing.encrypted_secrets, self._settings)
        config = dict(existing.config_json or {})
        try:
            if existing.connector_type == "rest_api":
                cols, rows = fetch_rest_api_rows(config, secrets, max_rows=10_000)
            elif existing.category == "database":
                cols, rows = fetch_database_rows(
                    existing.connector_type,
                    config,
                    secrets,
                    table_name=payload.table_name,
                    schema_name=payload.schema_name,
                    sql_query=payload.sql_query,
                    limit=10_000,
                )
            else:
                raise ConnectorError("Direct import is supported for configured API and Database sources.")
        except ConnectorError as exc:
            raise DatasetServiceError(422, str(exc)) from exc
        except Exception as exc:
            raise DatasetServiceError(422, f"Source import failed: {exc}") from exc

        df = pd.DataFrame(rows)
        if payload.selected_fields:
            valid_fields = [f for f in payload.selected_fields if f in df.columns]
            if valid_fields:
                df = df[valid_fields]
        csv_bytes = df.to_csv(index=False).encode("utf-8")
        checksum = hashlib.sha256(csv_bytes).hexdigest()

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            proj = self._project_service._repo.get_project_model(bound, existing.project_id)
            if proj is None:
                raise DatasetServiceError(404, "Project not found.")

            ds_row = DatasetMetadataModel(
                tenant_id=tenant_ctx.tenant_id,
                project_id=existing.project_id,
                folder_id=payload.folder_id or existing.folder_id,
                source_id=existing.id,
                name=payload.dataset_name.strip(),
                source_type="csv",
                original_filename=f"{payload.dataset_name.strip()}.csv",
                content_type="text/csv",
                byte_size=len(csv_bytes),
                sha256_checksum=checksum,
                current_version_number=1,
                schema_metadata=sanitize_jsonb_value(
                    {
                        "columns": [str(c) for c in df.columns],
                        "row_count": len(df),
                        "origin_connector": existing.connector_type,
                    }
                ),
                status="ready",
            )
            bound.session.add(ds_row)
            bound.session.flush()

            version_id = uuid4()
            storage_key = build_dataset_object_key(
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=proj.workspace_id,
                project_id=existing.project_id,
                dataset_id=ds_row.id,
                version_id=version_id,
                source_type="csv",
            )
            self._storage.store_stream(  # type: ignore[attr-defined]
                key=storage_key,
                chunks=[csv_bytes],
                expected_byte_size=len(csv_bytes),
                content_type="text/csv",
            )
            self._project_service._repo.create_dataset_version(
                bound,
                DatasetVersionCreate(
                    dataset_id=ds_row.id,
                    version_number=1,
                    storage_key=storage_key,
                    content_type="text/csv",
                    byte_size=len(csv_bytes),
                    sha256_checksum=checksum,
                    created_by=tenant_ctx.user_id,
                    schema_snapshot=sanitize_jsonb_value({"columns": [str(c) for c in df.columns]}),
                    metadata_snapshot=sanitize_jsonb_value(
                        {
                            "source_type": "csv",
                            "origin_source_id": str(existing.id),
                            "origin_connector": existing.connector_type,
                            "row_count": len(df),
                        }
                    ),
                ),
            )
            ds_row.storage_key = storage_key

            src_row = bound.session.scalar(
                select(DataSourceModel).where(
                    DataSourceModel.tenant_id == tenant_ctx.tenant_id,
                    DataSourceModel.id == existing.id,
                )
            )
            if src_row is not None:
                src_row.dataset_id = ds_row.id
                src_row.status = "connected"

            bound.session.add(
                DataLineageEdgeModel(
                    tenant_id=tenant_ctx.tenant_id,
                    project_id=existing.project_id,
                    source_node_type="source",
                    source_node_id=str(existing.id),
                    source_label=existing.name,
                    target_node_type="dataset",
                    target_node_id=str(ds_row.id),
                    target_label=ds_row.name,
                    relationship="ingested_into",
                    metadata_json=sanitize_jsonb_value(
                        {"connector_type": existing.connector_type, "row_count": len(df)}
                    ),
                )
            )
            created_ds_id = ds_row.id

        return self._project_service.get_dataset_detail(
            tenant_ctx=tenant_ctx,
            dataset_id=created_ds_id,
            correlation_id=correlation_id,
        )

    # ── Approved Sales Analytics Project Bootstrap ───────────────────────────

    def bootstrap_sales_analytics(
        self,
        *,
        tenant_ctx: TenantContext,
        workspace_id: UUID,
        correlation_id: str,
    ) -> dict[str, Any]:
        self._project_service._verify_workspace_role(
            tenant_ctx=tenant_ctx,
            workspace_id=workspace_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
            resource_type="workspace",
            resource_id=workspace_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            projects = self._project_service._repo.list_projects(bound, workspace_id=workspace_id)
            sales_proj: ProjectRead | None = next(
                (p for p in projects if p.name.strip().lower() == "sales analytics"),
                None,
            )
            if sales_proj is None:
                sales_proj = self._project_service._repo.create_project(
                    bound,
                    ProjectCreate(
                        workspace_id=workspace_id,
                        name="Sales Analytics",
                        description="Multi-source sales analytics workspace (Excel, CSV, ERP API, Production DB).",
                        status="active",
                    ),
                )
            existing_sources = list(
                bound.session.scalars(
                    select(DataSourceModel).where(
                        DataSourceModel.tenant_id == tenant_ctx.tenant_id,
                        DataSourceModel.project_id == sales_proj.id,
                    )
                ).all()
            )
            existing_names = {s.name.strip().lower() for s in existing_sources}
            for spec in APPROVED_SALES_ANALYTICS_SOURCES:
                if spec["name"].lower() not in existing_names:
                    row = DataSourceModel(
                        tenant_id=tenant_ctx.tenant_id,
                        project_id=sales_proj.id,
                        name=spec["name"],
                        category=spec["category"],
                        connector_type=spec["connector_type"],
                        purpose=spec["purpose"],
                        status="not_configured",
                        config_json={},
                        created_by=tenant_ctx.user_id,
                    )
                    bound.session.add(row)
                    bound.session.flush()
                    existing_sources.append(row)

            return {
                "project": sales_proj.model_dump(mode="json"),
                "sources": [_to_source_read(s).model_dump(mode="json") for s in existing_sources],
            }

    # ── Lineage & Multi-Source Relationships / Integration ───────────────────

    def get_project_lineage(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> LineageGraphResponse:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            stmt = (
                select(DataLineageEdgeModel)
                .where(
                    DataLineageEdgeModel.tenant_id == tenant_ctx.tenant_id,
                    DataLineageEdgeModel.project_id == project_id,
                )
                .order_by(DataLineageEdgeModel.created_at.asc())
            )
            edges = [LineageEdgeRead.model_validate(r) for r in bound.session.scalars(stmt).all()]
            return LineageGraphResponse(project_id=project_id, edges=edges)

    def discover_relationships(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> list[RelationshipCandidateRead]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        datasets = self._project_service.list_project_datasets(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            include_archived=False,
            correlation_id=correlation_id,
        )
        ready = [d for d in datasets if d.status == "ready" and d.current_version_number is not None]
        frames: list[tuple[UUID, str, pd.DataFrame]] = []
        for ds in ready[:8]:
            try:
                loaded = self._eda_service.load_verified_dataset_bytes(
                    tenant_ctx=tenant_ctx,
                    dataset_id=ds.id,
                    version_number=ds.current_version_number,
                    correlation_id=correlation_id,
                )
                df = parse_dataset_bytes(
                    loaded.raw_bytes,
                    source_type=loaded.source_type,
                    worksheet_name=loaded.selected_worksheet,
                )
                frames.append((ds.id, ds.name, df))
            except Exception:
                continue

        candidates: list[RelationshipCandidateRead] = []
        for i in range(len(frames)):
            for j in range(i + 1, len(frames)):
                l_id, l_name, l_df = frames[i]
                r_id, r_name, r_df = frames[j]
                l_cols = {str(c).lower(): str(c) for c in l_df.columns}
                r_cols = {str(c).lower(): str(c) for c in r_df.columns}
                for low_col, l_orig in l_cols.items():
                    if low_col in r_cols:
                        r_orig = r_cols[low_col]
                        l_s = l_df[l_orig]
                        r_s = r_df[r_orig]
                        l_dups = int(l_s.dropna().duplicated().sum())
                        r_dups = int(r_s.dropna().duplicated().sum())
                        l_miss = int(l_s.isna().sum())
                        r_miss = int(r_s.isna().sum())
                        compat = (
                            pd.api.types.is_numeric_dtype(l_s) == pd.api.types.is_numeric_dtype(r_s)
                        )
                        if l_dups == 0 and r_dups == 0:
                            card = "one_to_one"
                        elif l_dups > 0 and r_dups > 0:
                            card = "many_to_many"
                        else:
                            card = "one_to_many"
                        warnings: list[str] = []
                        if not compat:
                            warnings.append("Column data types differ; cast before joining.")
                        if card == "many_to_many":
                            warnings.append("Many-to-many join may cause row multiplication.")
                        if l_miss > 0 or r_miss > 0:
                            warnings.append("Null join keys detected.")
                        candidates.append(
                            RelationshipCandidateRead(
                                left_dataset_id=l_id,
                                left_dataset_name=l_name,
                                left_column=l_orig,
                                right_dataset_id=r_id,
                                right_dataset_name=r_name,
                                right_column=r_orig,
                                cardinality_estimate=card,
                                left_duplicate_keys=l_dups,
                                right_duplicate_keys=r_dups,
                                left_missing_keys=l_miss,
                                right_missing_keys=r_miss,
                                type_compatible=compat,
                                warnings=warnings,
                            )
                        )
        return candidates

    def _compute_joined_df(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: DatasetIntegrateRequest,
        correlation_id: str,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[str]]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        l_loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=payload.left_dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        r_loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=payload.right_dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        l_df = parse_dataset_bytes(
            l_loaded.raw_bytes,
            source_type=l_loaded.source_type,
            worksheet_name=l_loaded.selected_worksheet,
        )
        r_df = parse_dataset_bytes(
            r_loaded.raw_bytes,
            source_type=r_loaded.source_type,
            worksheet_name=r_loaded.selected_worksheet,
        )
        if payload.left_key not in l_df.columns:
            raise DatasetServiceError(422, f"Left join key '{payload.left_key}' not found.")
        if payload.right_key not in r_df.columns:
            raise DatasetServiceError(422, f"Right join key '{payload.right_key}' not found.")

        warnings: list[str] = []
        merged = pd.merge(
            l_df,
            r_df,
            left_on=payload.left_key,
            right_on=payload.right_key,
            how=payload.join_type,
            suffixes=("", "_right"),
        )
        if len(merged) > max(len(l_df), len(r_df), 1):
            warnings.append(
                f"Output row count ({len(merged)}) exceeds largest input ({max(len(l_df), len(r_df))}); verify join cardinality."
            )
        return l_df, r_df, merged, warnings

    def preview_integration(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: DatasetIntegrateRequest,
        correlation_id: str,
    ) -> DatasetIntegratePreviewResponse:
        l_df, r_df, merged, warnings = self._compute_joined_df(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=correlation_id,
        )
        denom = max(len(l_df), 1)
        sample = sanitize_jsonb_value(merged.head(20).where(pd.notna(merged.head(20)), None).to_dict(orient="records"))
        return DatasetIntegratePreviewResponse(
            left_rows=len(l_df),
            right_rows=len(r_df),
            output_rows=len(merged),
            row_multiplication_ratio=round(len(merged) / denom, 3),
            columns=[str(c) for c in merged.columns],
            sample_rows=sample,
            warnings=warnings,
        )

    def execute_integration(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: DatasetIntegrateRequest,
        correlation_id: str,
    ) -> DatasetDetailRead:
        _, _, merged, _ = self._compute_joined_df(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            payload=payload,
            correlation_id=correlation_id,
        )
        csv_bytes = merged.to_csv(index=False).encode("utf-8")
        checksum = hashlib.sha256(csv_bytes).hexdigest()

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            proj = self._project_service._repo.get_project_model(bound, project_id)
            assert proj is not None
            ds_row = DatasetMetadataModel(
                tenant_id=tenant_ctx.tenant_id,
                project_id=project_id,
                name=payload.output_dataset_name.strip(),
                source_type="csv",
                original_filename=f"{payload.output_dataset_name.strip()}.csv",
                content_type="text/csv",
                byte_size=len(csv_bytes),
                sha256_checksum=checksum,
                current_version_number=1,
                schema_metadata=sanitize_jsonb_value(
                    {
                        "columns": [str(c) for c in merged.columns],
                        "row_count": len(merged),
                        "integrated_from": [
                            str(payload.left_dataset_id),
                            str(payload.right_dataset_id),
                        ],
                    }
                ),
                status="ready",
            )
            bound.session.add(ds_row)
            bound.session.flush()

            version_id = uuid4()
            storage_key = build_dataset_object_key(
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=proj.workspace_id,
                project_id=project_id,
                dataset_id=ds_row.id,
                version_id=version_id,
                source_type="csv",
            )
            self._storage.store_stream(  # type: ignore[attr-defined]
                key=storage_key,
                chunks=[csv_bytes],
                expected_byte_size=len(csv_bytes),
                content_type="text/csv",
            )
            self._project_service._repo.create_dataset_version(
                bound,
                DatasetVersionCreate(
                    dataset_id=ds_row.id,
                    version_number=1,
                    storage_key=storage_key,
                    content_type="text/csv",
                    byte_size=len(csv_bytes),
                    sha256_checksum=checksum,
                    created_by=tenant_ctx.user_id,
                    schema_snapshot=sanitize_jsonb_value({"columns": [str(c) for c in merged.columns]}),
                    metadata_snapshot=sanitize_jsonb_value(
                        {
                            "source_type": "csv",
                            "join_type": payload.join_type,
                            "left_dataset_id": str(payload.left_dataset_id),
                            "right_dataset_id": str(payload.right_dataset_id),
                        }
                    ),
                ),
            )
            ds_row.storage_key = storage_key

            for src_ds_id in (payload.left_dataset_id, payload.right_dataset_id):
                bound.session.add(
                    DataLineageEdgeModel(
                        tenant_id=tenant_ctx.tenant_id,
                        project_id=project_id,
                        source_node_type="dataset",
                        source_node_id=str(src_ds_id),
                        source_label=str(src_ds_id),
                        target_node_type="dataset",
                        target_node_id=str(ds_row.id),
                        target_label=ds_row.name,
                        relationship="integrated_into",
                        metadata_json=sanitize_jsonb_value({"join_type": payload.join_type}),
                    )
                )
            created_id = ds_row.id

        return self._project_service.get_dataset_detail(
            tenant_ctx=tenant_ctx,
            dataset_id=created_id,
            correlation_id=correlation_id,
        )
