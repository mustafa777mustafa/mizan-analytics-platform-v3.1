"""Tenant-scoped persistence repository for Phase 04 ExecutionProposals."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.db.session import TenantBoundSession
from app.modules.agents.models import ExecutionProposalModel
from app.modules.agents.schemas import ExecutionProposalRead


class ExecutionProposalRepository:
    """Persists and transitions approval-gated ExecutionProposals under FORCE RLS."""

    def create(
        self,
        bound: TenantBoundSession,
        *,
        project_id: UUID,
        dataset_id: UUID,
        dataset_version_id: UUID,
        agent_role: str,
        operation_kind: str,
        mutates_data: bool,
        summary_ar: str,
        summary_en: str,
        python_code: str | None,
        validation_rules: list[str],
        expected_changes: list[str],
        created_by: UUID | None,
    ) -> ExecutionProposalModel:
        row = ExecutionProposalModel(
            tenant_id=bound.tenant_context.tenant_id,
            project_id=project_id,
            dataset_id=dataset_id,
            dataset_version_id=dataset_version_id,
            agent_role=agent_role,
            operation_kind=operation_kind,
            mutates_data=mutates_data,
            approval_status="pending_approval",
            summary_ar=summary_ar,
            summary_en=summary_en,
            python_code=python_code,
            validation_rules=validation_rules,
            expected_changes=expected_changes,
            created_by=created_by,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return row

    def get_model(
        self,
        bound: TenantBoundSession,
        proposal_id: UUID,
        *,
        for_update: bool = False,
    ) -> ExecutionProposalModel | None:
        stmt = select(ExecutionProposalModel).where(
            ExecutionProposalModel.tenant_id == bound.tenant_context.tenant_id,
            ExecutionProposalModel.id == proposal_id,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return bound.session.scalar(stmt)

    def list_for_dataset(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
    ) -> list[ExecutionProposalRead]:
        stmt = (
            select(ExecutionProposalModel)
            .where(
                ExecutionProposalModel.tenant_id == bound.tenant_context.tenant_id,
                ExecutionProposalModel.dataset_id == dataset_id,
            )
            .order_by(ExecutionProposalModel.created_at.desc())
        )
        rows = bound.session.scalars(stmt).all()
        return [ExecutionProposalRead.model_validate(r) for r in rows]

    def mark_approved(
        self,
        bound: TenantBoundSession,
        row: ExecutionProposalModel,
        *,
        decided_by: UUID | None,
        resulting_version_id: UUID | None,
        resulting_version_number: int | None,
        execution_result: dict[str, Any],
    ) -> ExecutionProposalModel:
        row.approval_status = "approved"
        row.decided_by = decided_by
        row.decided_at = datetime.now(UTC)
        row.resulting_version_id = resulting_version_id
        row.resulting_version_number = resulting_version_number
        row.execution_result = execution_result
        bound.session.flush()
        bound.session.refresh(row)
        return row

    def mark_rejected(
        self,
        bound: TenantBoundSession,
        row: ExecutionProposalModel,
        *,
        decided_by: UUID | None,
        note: str | None,
    ) -> ExecutionProposalModel:
        row.approval_status = "rejected"
        row.decided_by = decided_by
        row.decided_at = datetime.now(UTC)
        if note:
            row.execution_result = {"rejection_note": note}
        bound.session.flush()
        bound.session.refresh(row)
        return row
