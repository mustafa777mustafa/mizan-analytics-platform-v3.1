"""Tenant-scoped repositories for Phase 05 Dashboards and BusinessMemory."""

from uuid import UUID

from sqlalchemy import select

from app.db.session import TenantBoundSession
from app.modules.analytics.models import BusinessMemoryModel, DashboardModel, FinalReportModel
from app.modules.analytics.schemas import BusinessMemoryRead, DashboardRead, FinalReportRead

# Saved charts are stored in one hidden dashboard row per dataset (existing JSONB columns, no
# extra table). The row is tagged through ``ai_proposal_snapshot`` because ``dashboards.state``
# is constrained by a CHECK to the user-facing states.
CHART_LIBRARY_MARKER = [{"kind": "chart_library"}]
_IS_LIBRARY = DashboardModel.ai_proposal_snapshot.contains(CHART_LIBRARY_MARKER)


class AnalyticsWorkbenchRepository:
    """Persists BusinessMemory and Plotly Dashboards under PostgreSQL FORCE RLS."""

    def create_business_memory(
        self,
        bound: TenantBoundSession,
        *,
        workspace_id: UUID,
        project_id: UUID,
        title: str,
        content: str,
        tags: list[str],
        created_by: UUID | None,
    ) -> BusinessMemoryRead:
        row = BusinessMemoryModel(
            tenant_id=bound.tenant_context.tenant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            title=title.strip(),
            content=content.strip(),
            tags=tags,
            created_by=created_by,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return BusinessMemoryRead.model_validate(row)

    def list_business_memory(
        self,
        bound: TenantBoundSession,
        project_id: UUID,
    ) -> list[BusinessMemoryRead]:
        stmt = (
            select(BusinessMemoryModel)
            .where(
                BusinessMemoryModel.tenant_id == bound.tenant_context.tenant_id,
                BusinessMemoryModel.project_id == project_id,
            )
            .order_by(BusinessMemoryModel.created_at.desc())
        )
        return [BusinessMemoryRead.model_validate(r) for r in bound.session.scalars(stmt).all()]

    def create_dashboard(
        self,
        bound: TenantBoundSession,
        *,
        project_id: UUID,
        dataset_id: UUID,
        title: str,
        description: str | None,
        widgets: list[dict],
        created_by: UUID | None,
        state: str = "ai_suggested",
        ai_proposal_snapshot: list[dict] | None = None,
        category: str = "general",
        filter_config: dict | None = None,
        layout_config: dict | None = None,
    ) -> DashboardRead:
        row = DashboardModel(
            tenant_id=bound.tenant_context.tenant_id,
            project_id=project_id,
            dataset_id=dataset_id,
            title=title.strip(),
            description=description.strip() if description else None,
            widgets=widgets,
            state=state,
            category=category or "general",
            filter_config=dict(filter_config or {}),
            layout_config=dict(layout_config or {}),
            version_number=1,
            ai_proposal_snapshot=[
                w
                for w in (ai_proposal_snapshot if ai_proposal_snapshot is not None else list(widgets))
                if not (isinstance(w, dict) and w.get("kind") == "chart_library")
            ],
            version_history=[],
            created_by=created_by,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return DashboardRead.model_validate(row)

    def list_dashboards(
        self,
        bound: TenantBoundSession,
        project_id: UUID,
    ) -> list[DashboardRead]:
        stmt = (
            select(DashboardModel)
            .where(
                DashboardModel.tenant_id == bound.tenant_context.tenant_id,
                DashboardModel.project_id == project_id,
                ~_IS_LIBRARY,
            )
            .order_by(DashboardModel.created_at.desc())
        )
        return [DashboardRead.model_validate(r) for r in bound.session.scalars(stmt).all()]

    def get_dashboard(
        self,
        bound: TenantBoundSession,
        dashboard_id: UUID,
        *,
        for_update: bool = False,
    ) -> DashboardModel | None:
        """Fetch a user-facing dashboard (the hidden per-dataset chart library is excluded)."""
        stmt = select(DashboardModel).where(
            DashboardModel.tenant_id == bound.tenant_context.tenant_id,
            DashboardModel.id == dashboard_id,
            ~_IS_LIBRARY,
        )
        if for_update:
            stmt = stmt.with_for_update()
        return bound.session.scalar(stmt)

    def get_chart_library(
        self,
        bound: TenantBoundSession,
        dataset_id: UUID,
        *,
        for_update: bool = False,
    ) -> DashboardModel | None:
        """Saved charts live in one hidden JSONB-backed row per dataset (no extra table)."""
        stmt = (
            select(DashboardModel)
            .where(
                DashboardModel.tenant_id == bound.tenant_context.tenant_id,
                DashboardModel.dataset_id == dataset_id,
                _IS_LIBRARY,
            )
            .order_by(DashboardModel.created_at.asc())
            .limit(1)
        )
        if for_update:
            stmt = stmt.with_for_update()
        return bound.session.scalar(stmt)

    def create_chart_library(
        self,
        bound: TenantBoundSession,
        *,
        project_id: UUID,
        dataset_id: UUID,
        created_by: UUID | None,
    ) -> DashboardModel:
        row = DashboardModel(
            tenant_id=bound.tenant_context.tenant_id,
            project_id=project_id,
            dataset_id=dataset_id,
            title="Saved chart library",
            description="Hidden storage row for saved charts of this dataset.",
            widgets=[],
            state="user_customized",
            version_number=1,
            ai_proposal_snapshot=list(CHART_LIBRARY_MARKER),
            version_history=[],
            created_by=created_by,
        )
        bound.session.add(row)
        bound.session.flush()
        return row

    def delete_dashboard_row(self, bound: TenantBoundSession, row: DashboardModel) -> None:
        bound.session.delete(row)
        bound.session.flush()

    def delete_final_report_row(self, bound: TenantBoundSession, row: FinalReportModel) -> None:
        bound.session.delete(row)
        bound.session.flush()

    def update_dashboard(
        self,
        bound: TenantBoundSession,
        *,
        dashboard_id: UUID,
        title: str | None,
        description: str | None,
        widgets: list[dict] | None,
        state: str | None = None,
        category: str | None = None,
        filter_config: dict | None = None,
        layout_config: dict | None = None,
    ) -> DashboardRead | None:
        row = self.get_dashboard(bound, dashboard_id)
        if row is None:
            return None
        history = list(row.version_history or [])
        history.append(
            {
                "version_number": row.version_number,
                "title": row.title,
                "description": row.description,
                "widgets": list(row.widgets or []),
                "state": row.state,
                "category": getattr(row, "category", "general"),
                "filter_config": dict(getattr(row, "filter_config", {}) or {}),
                "layout_config": dict(getattr(row, "layout_config", {}) or {}),
            }
        )
        row.version_history = history[-20:]
        row.version_number = (row.version_number or 1) + 1
        if title is not None:
            row.title = title.strip()
        if description is not None:
            row.description = description.strip() if description else None
        if widgets is not None:
            row.widgets = widgets
        if category is not None:
            row.category = category
        if filter_config is not None:
            row.filter_config = dict(filter_config)
        if layout_config is not None:
            row.layout_config = dict(layout_config)
        if state is not None:
            row.state = state
        elif row.state == "ai_suggested":
            row.state = "user_customized"
        bound.session.flush()
        bound.session.refresh(row)
        return DashboardRead.model_validate(row)

    def create_final_report(
        self,
        bound: TenantBoundSession,
        *,
        project_id: UUID,
        dataset_id: UUID,
        workflow_run_id: UUID | None,
        title: str,
        sections: list[dict],
        created_by: UUID | None,
    ) -> FinalReportRead:
        row = FinalReportModel(
            tenant_id=bound.tenant_context.tenant_id,
            project_id=project_id,
            dataset_id=dataset_id,
            workflow_run_id=workflow_run_id,
            title=title.strip(),
            state="draft",
            version_number=1,
            sections=sections,
            version_history=[],
            created_by=created_by,
        )
        bound.session.add(row)
        bound.session.flush()
        bound.session.refresh(row)
        return FinalReportRead.model_validate(row)

    def list_final_reports(
        self,
        bound: TenantBoundSession,
        project_id: UUID,
    ) -> list[FinalReportRead]:
        stmt = (
            select(FinalReportModel)
            .where(
                FinalReportModel.tenant_id == bound.tenant_context.tenant_id,
                FinalReportModel.project_id == project_id,
            )
            .order_by(FinalReportModel.created_at.desc())
        )
        return [FinalReportRead.model_validate(r) for r in bound.session.scalars(stmt).all()]

    def get_final_report(
        self,
        bound: TenantBoundSession,
        report_id: UUID,
    ) -> FinalReportModel | None:
        stmt = select(FinalReportModel).where(
            FinalReportModel.tenant_id == bound.tenant_context.tenant_id,
            FinalReportModel.id == report_id,
        )
        return bound.session.scalar(stmt)
