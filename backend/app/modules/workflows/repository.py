"""Tenant-scoped persistence repository for workflow runs, stages, and KPIs."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.workflows.models import (
    KpiDefinitionModel,
    WorkflowRunModel,
    WorkflowStageModel,
)
from app.modules.workflows.schemas import WORKFLOW_STAGE_DEFINITIONS


class WorkflowRepository:
    """CRUD operations for persistent 12-stage workflows and KPI definitions."""

    def create_workflow_run(
        self,
        session: Session,
        *,
        tenant_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dataset_id: UUID | None,
        execution_mode: str,
        business_context: str,
        custom_context_label: str | None,
        source_type: str,
        created_by: UUID | None,
    ) -> tuple[WorkflowRunModel, list[WorkflowStageModel]]:
        run = WorkflowRunModel(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            dataset_id=dataset_id,
            execution_mode=execution_mode,
            status="idle",
            business_context=business_context,
            custom_context_label=custom_context_label,
            source_type=source_type,
            current_stage_number=1,
            created_by=created_by,
        )
        session.add(run)
        session.flush()

        stages: list[WorkflowStageModel] = []
        for num, key, _ar, _en in WORKFLOW_STAGE_DEFINITIONS:
            stage = WorkflowStageModel(
                tenant_id=tenant_id,
                workflow_run_id=run.id,
                stage_number=num,
                stage_key=key,
                status="pending",
            )
            session.add(stage)
            stages.append(stage)
        session.flush()
        return run, stages

    def get_workflow_run(self, session: Session, run_id: UUID) -> WorkflowRunModel | None:
        return session.scalar(select(WorkflowRunModel).where(WorkflowRunModel.id == run_id))

    def list_project_workflow_runs(
        self, session: Session, project_id: UUID
    ) -> list[WorkflowRunModel]:
        stmt = (
            select(WorkflowRunModel)
            .where(WorkflowRunModel.project_id == project_id)
            .order_by(WorkflowRunModel.created_at.desc())
        )
        return list(session.scalars(stmt).all())

    def list_stages(self, session: Session, run_id: UUID) -> list[WorkflowStageModel]:
        stmt = (
            select(WorkflowStageModel)
            .where(WorkflowStageModel.workflow_run_id == run_id)
            .order_by(WorkflowStageModel.stage_number.asc())
        )
        return list(session.scalars(stmt).all())

    def get_stage(
        self, session: Session, run_id: UUID, stage_number: int
    ) -> WorkflowStageModel | None:
        stmt = select(WorkflowStageModel).where(
            WorkflowStageModel.workflow_run_id == run_id,
            WorkflowStageModel.stage_number == stage_number,
        )
        return session.scalar(stmt)

    def create_kpi(self, session: Session, model: KpiDefinitionModel) -> KpiDefinitionModel:
        session.add(model)
        session.flush()
        return model

    def list_kpis_for_dataset(self, session: Session, dataset_id: UUID) -> list[KpiDefinitionModel]:
        stmt = (
            select(KpiDefinitionModel)
            .where(KpiDefinitionModel.dataset_id == dataset_id)
            .order_by(KpiDefinitionModel.created_at.asc())
        )
        return list(session.scalars(stmt).all())

    def list_kpis_for_project(self, session: Session, project_id: UUID) -> list[KpiDefinitionModel]:
        stmt = (
            select(KpiDefinitionModel)
            .where(KpiDefinitionModel.project_id == project_id)
            .order_by(KpiDefinitionModel.created_at.asc())
        )
        return list(session.scalars(stmt).all())

    def get_kpi(self, session: Session, kpi_id: UUID) -> KpiDefinitionModel | None:
        return session.scalar(select(KpiDefinitionModel).where(KpiDefinitionModel.id == kpi_id))

    def delete_kpi(self, session: Session, kpi_id: UUID) -> bool:
        row = self.get_kpi(session, kpi_id)
        if row is None:
            return False
        session.delete(row)
        session.flush()
        return True
