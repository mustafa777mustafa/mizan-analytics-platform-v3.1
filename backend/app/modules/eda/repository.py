"""Tenant-scoped persistence repository for Phase 03 dataset EDA profiles."""

from uuid import UUID

from sqlalchemy import select

from app.db.session import TenantBoundSession
from app.modules.eda.models import DatasetProfileModel
from app.modules.eda.schemas import ExploratoryContextRead


class DatasetProfileRepository:
    """Stores and retrieves tenant-isolated EDA profiles via FORCE RLS."""

    def get_by_dataset_version(
        self,
        bound: TenantBoundSession,
        *,
        dataset_id: UUID,
        version_number: int | None = None,
    ) -> DatasetProfileModel | None:
        stmt = select(DatasetProfileModel).where(
            DatasetProfileModel.tenant_id == bound.tenant_context.tenant_id,
            DatasetProfileModel.dataset_id == dataset_id,
        )
        if version_number is not None:
            stmt = stmt.where(DatasetProfileModel.version_number == version_number)
        else:
            stmt = stmt.order_by(DatasetProfileModel.version_number.desc()).limit(1)
        return bound.session.scalar(stmt)

    def upsert_profile(
        self,
        bound: TenantBoundSession,
        *,
        dataset_id: UUID,
        dataset_version_id: UUID,
        version_number: int,
        context: ExploratoryContextRead,
        created_by: UUID | None,
    ) -> DatasetProfileModel:
        existing = self.get_by_dataset_version(
            bound,
            dataset_id=dataset_id,
            version_number=version_number,
        )
        payload = context.model_dump(mode="json")
        if existing is not None:
            existing.row_count = context.row_count
            existing.column_count = context.column_count
            existing.duplicate_row_count = context.duplicate_row_count
            existing.profile_payload = payload
            bound.session.flush()
            bound.session.refresh(existing)
            return existing

        row = DatasetProfileModel(
            tenant_id=bound.tenant_context.tenant_id,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            version_number=version_number,
            row_count=context.row_count,
            column_count=context.column_count,
            duplicate_row_count=context.duplicate_row_count,
            profile_payload=payload,
            created_by=created_by,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return row
