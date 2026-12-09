"""Application service for Phase 05 Grid Edits, Plotly Charts, Dashboards, Memory & Reports."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
from sqlalchemy.orm import Session, sessionmaker

from app.core.interfaces import ObjectStorageAdapter
from app.db.session import tenant_scoped_transaction
from app.modules.agents.rule_narrator import RuleNarrator
from app.modules.analytics.charts import (
    build_plotly_figure,
    recommend_charts,
    render_markdown_report,
)
from app.modules.analytics.exports import (
    render_csv_report,
    render_pdf_report,
    render_rich_html_report,
    render_xlsx_report,
)
from app.modules.analytics.repository import AnalyticsWorkbenchRepository
from app.modules.analytics.schemas import (
    BusinessMemoryCreateRequest,
    BusinessMemoryRead,
    ChartBuildRequest,
    ChartBuildResponse,
    ChartRecommendation,
    DashboardCreateRequest,
    DashboardRead,
    DashboardUpdateRequest,
    FinalReportAssembleRequest,
    FinalReportRead,
    FinalReportUpdateRequest,
    GridCommitRequest,
    GridCommitResponse,
    GridPreviewResponse,
    NativeChartResponse,
    NativeChartSpec,
    SavedChartRead,
    SavedChartUpsertRequest,
)
from app.modules.analytics.viz import (
    ChartSpecError,
    build_chart_data,
    infer_column_kinds,
    native_chart_payload,
    normalize_chart_spec,
    validate_chart_spec,
)
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.eda.pii import sanitize_rows_for_ai
from app.modules.eda.profiling import run_sandbox_dataset_profile
from app.modules.eda.schemas import ExploratoryContextRead
from app.modules.eda.service import EdaService
from app.modules.preprocessing.engine import parse_dataset_bytes
from app.modules.projects.schemas import DatasetVersionCreate
from app.modules.projects.service import DatasetServiceError, ProjectDatasetService
from app.modules.sandbox.runner import SandboxRunner
from app.modules.storage.validation import build_dataset_object_key
from app.modules.tenants.schemas import TenantContext
from app.modules.workflows.repository import WorkflowRepository


class AnalyticsWorkbenchService:
    """Orchestrates interactive grid commits, Plotly figures, BusinessMemory, and exports."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        storage_adapter: ObjectStorageAdapter,
        project_service: ProjectDatasetService,
        eda_service: EdaService,
        sandbox_runner: SandboxRunner,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage_adapter
        self._project_service = project_service
        self._eda_service = eda_service
        self._sandbox = sandbox_runner
        self._repo = AnalyticsWorkbenchRepository()
        self._audit = AuditRepository()
        self._narrator = RuleNarrator()

    def get_grid_preview(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        limit: int,
        correlation_id: str,
    ) -> GridPreviewResponse:
        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        res = self._sandbox.execute_on_dataset(
            code=(
                f"lim = {int(min(max(limit, 1), 200))}\n"
                "head_df = df.head(lim)\n"
                "rows_raw = head_df.where(pd.notnull(head_df), None).to_dict(orient='records')\n"
                "result = {'columns': [str(c) for c in df.columns], "
                "'rows': rows_raw, 'total_rows': int(len(df))}\n"
            ),
            dataset_bytes=loaded.raw_bytes,
            source_type=loaded.source_type,
        )
        if not res.success:
            raise DatasetServiceError(422, res.error or "Failed to load grid rows.")
        sanitized = sanitize_rows_for_ai(res.result.get("rows", []))
        return GridPreviewResponse(
            dataset_id=dataset_id,
            version_number=loaded.version_number,
            columns=[str(c) for c in res.result.get("columns", [])],
            rows=sanitized,
            total_rows=int(res.result.get("total_rows", 0)),
            pii_masked=True,
        )

    def commit_grid_edits(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: GridCommitRequest,
        correlation_id: str,
    ) -> GridCommitResponse:
        workspace_id, dataset_row = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        if dataset_row.status == "archived":
            raise DatasetServiceError(410, "Cannot edit an archived dataset.")

        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        edits_literal = repr([e.model_dump() for e in payload.edits])
        script = (
            f"edits = {edits_literal}\n"
            "applied = 0\n"
            "for item in edits:\n"
            "    r_idx = int(item['row_index'])\n"
            "    col = str(item['column'])\n"
            "    if 0 <= r_idx < len(df) and col in df.columns:\n"
            "        df.at[df.index[r_idx], col] = item['new_value']\n"
            "        applied += 1\n"
            "result = {'applied': int(applied), 'row_count': int(len(df))}\n"
        )
        sandbox_res = self._sandbox.execute_on_dataset(
            code=script,
            dataset_bytes=loaded.raw_bytes,
            source_type=loaded.source_type,
            allow_output_df=True,
        )
        if not sandbox_res.success or sandbox_res.output_csv_bytes is None:
            raise DatasetServiceError(422, sandbox_res.error or "Grid commit failed in sandbox.")

        out_bytes = sandbox_res.output_csv_bytes
        sha256_hex = hashlib.sha256(out_bytes).hexdigest()
        new_version_id = uuid4()

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            locked_ds = self._project_service._repo.get_dataset_model(
                bound,
                dataset_id,
                for_update=True,
            )
            assert locked_ds is not None
            next_ver = self._project_service._repo.get_next_version_number(bound, dataset_id)
            object_key = build_dataset_object_key(
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=workspace_id,
                project_id=locked_ds.project_id,
                dataset_id=dataset_id,
                version_id=new_version_id,
                source_type="csv",
            )
            stored = self._storage.store_stream(  # type: ignore[attr-defined]
                key=object_key,
                chunks=[out_bytes],
                expected_byte_size=len(out_bytes),
                content_type="text/csv",
            )
            created_ver = self._project_service._repo.create_dataset_version(
                bound,
                DatasetVersionCreate(
                    dataset_id=dataset_id,
                    version_number=next_ver,
                    storage_key=object_key,
                    content_type="text/csv",
                    byte_size=len(out_bytes),
                    sha256_checksum=sha256_hex,
                    etag=stored.etag,
                    created_by=tenant_ctx.user_id,
                    schema_snapshot={},
                    metadata_snapshot={"grid_summary": payload.summary},
                ),
            )
            locked_ds.current_version_number = next_ver
            locked_ds.storage_key = object_key
            locked_ds.source_type = "csv"
            locked_ds.content_type = "text/csv"
            locked_ds.byte_size = len(out_bytes)
            locked_ds.sha256_checksum = sha256_hex
            if locked_ds.original_filename:
                stem = Path(locked_ds.original_filename).stem
                locked_ds.original_filename = f"{stem}_v{next_ver}.csv"

            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.grid_edited",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "new_version_number": next_ver,
                        "applied_edits": sandbox_res.result.get("applied", 0),
                    },
                    correlation_id=correlation_id,
                ),
            )

        new_ctx = run_sandbox_dataset_profile(
            sandbox_runner=self._sandbox,
            dataset_id=dataset_id,
            dataset_name=dataset_row.name,
            version_number=next_ver,
            source_type="csv",
            dataset_bytes=out_bytes,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            self._eda_service._repo.upsert_profile(
                bound,
                dataset_id=dataset_id,
                dataset_version_id=created_ver.id,
                version_number=next_ver,
                context=new_ctx,
                created_by=tenant_ctx.user_id,
            )

        return GridCommitResponse(
            dataset_id=dataset_id,
            new_version_number=next_ver,
            applied_edits=int(sandbox_res.result.get("applied", 0)),
            row_count=int(sandbox_res.result.get("row_count", 0)),
        )

    def build_chart(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: ChartBuildRequest,
        correlation_id: str,
    ) -> ChartBuildResponse:
        grid = self.get_grid_preview(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            limit=200,
            correlation_id=correlation_id,
        )
        if payload.x_column not in grid.columns:
            raise DatasetServiceError(422, f"Column '{payload.x_column}' does not exist.")
        if payload.y_column and payload.y_column not in grid.columns:
            raise DatasetServiceError(422, f"Column '{payload.y_column}' does not exist.")
        if payload.series_column and payload.series_column not in grid.columns:
            raise DatasetServiceError(422, f"Series column '{payload.series_column}' does not exist.")

        title = payload.title or (
            f"{payload.y_column} vs {payload.x_column}" if payload.y_column else payload.x_column
        )
        figure = build_plotly_figure(
            chart_type=payload.chart_type,
            rows=grid.rows,
            x_column=payload.x_column,
            y_column=payload.y_column,
            title=title,
            series_column=payload.series_column,
            aggregation=payload.aggregation,
            filters=payload.filters,
            sorting=payload.sorting,
            colors=payload.colors,
            labels=payload.labels,
            legend_visible=payload.legend_visible,
            unit=payload.unit,
        )
        return ChartBuildResponse(
            dataset_id=dataset_id,
            version_number=grid.version_number,
            chart_type=payload.chart_type,
            title=title,
            plotly_figure=figure,
        )

    def recommend_dataset_charts(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> list[ChartRecommendation]:
        prof = self._eda_service.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        return recommend_charts(prof.context)

    def list_dashboards(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> list[DashboardRead]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            return self._repo.list_dashboards(bound, project_id)

    def create_dashboard(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: DashboardCreateRequest,
        correlation_id: str,
    ) -> DashboardRead:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert ds is not None
            created = self._repo.create_dashboard(
                bound,
                project_id=ds.project_id,
                dataset_id=dataset_id,
                title=payload.title,
                description=payload.description,
                widgets=payload.widgets,
                created_by=tenant_ctx.user_id,
                category=payload.category,
                filter_config=payload.filter_config,
                layout_config=payload.layout_config,
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dashboard.created",
                    resource_type="dashboard",
                    resource_id=str(created.id),
                    metadata={"project_id": str(ds.project_id), "dataset_id": str(dataset_id)},
                    correlation_id=correlation_id,
                ),
            )
            return created

    def update_dashboard(
        self,
        *,
        tenant_ctx: TenantContext,
        dashboard_id: UUID,
        payload: DashboardUpdateRequest,
        correlation_id: str,
    ) -> DashboardRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            existing = self._repo.get_dashboard(bound, dashboard_id)
            if existing is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            project_id = existing.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            updated = self._repo.update_dashboard(
                bound,
                dashboard_id=dashboard_id,
                title=payload.title,
                description=payload.description,
                widgets=payload.widgets,
                state=payload.state,
                category=payload.category,
                filter_config=payload.filter_config,
                layout_config=payload.layout_config,
            )
            assert updated is not None
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dashboard.updated",
                    resource_type="dashboard",
                    resource_id=str(dashboard_id),
                    metadata={"project_id": str(project_id), "widget_count": len(updated.widgets)},
                    correlation_id=correlation_id,
                ),
            )
            return updated

    def auto_generate_dashboard(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
        title: str | None = None,
    ) -> DashboardRead:
        _, ds = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        grid = self.get_grid_preview(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            limit=200,
            correlation_id=correlation_id,
        )
        profile_res = self._eda_service.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=ds.current_version_number,
            correlation_id=correlation_id,
        )
        numeric_cols = [c.name for c in profile_res.context.columns if c.semantic_kind == "numeric"]
        cat_cols = [c.name for c in profile_res.context.columns if c.semantic_kind != "numeric"]

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            kpis = WorkflowRepository().list_kpis_for_dataset(bound.session, dataset_id)

        widgets: list[dict[str, Any]] = []
        for idx, kpi in enumerate(kpis[:4]):
            widgets.append(
                {
                    "id": f"kpi-{idx}",
                    "kind": "kpi_card",
                    "title": kpi.name,
                    "label_ar": kpi.label_ar or kpi.name,
                    "value": kpi.computed_value,
                    "unit": kpi.unit or "",
                    "formula": kpi.formula,
                    "col_span": 1,
                    "order": idx,
                }
            )

        try:
            native_frame: pd.DataFrame | None = self._load_dataset_frame(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                version_number=None,
                correlation_id=correlation_id,
            )[0]
        except DatasetServiceError:
            native_frame = None

        def _native(spec: dict[str, Any]) -> dict[str, Any] | None:
            if native_frame is None:
                return None
            return self.native_chart_for_rows(
                frame=native_frame,
                raw_spec=spec,
                dataset_id=dataset_id,
                version_number=ds.current_version_number,
            )

        if cat_cols and numeric_cols:
            fig1 = build_plotly_figure(
                rows=grid.rows,
                chart_type="bar",
                x_column=cat_cols[0],
                y_column=numeric_cols[0],
                title=f"{numeric_cols[0]} by {cat_cols[0]}",
            )
            widgets.append(
                {
                    "id": "chart-1",
                    "kind": "chart",
                    "chart_type": "bar",
                    "x_column": cat_cols[0],
                    "y_column": numeric_cols[0],
                    "title": f"{numeric_cols[0]} by {cat_cols[0]}",
                    "plotly_figure": fig1,
                    "native": _native(
                        {
                            "chart_type": "bar",
                            "x_field": cat_cols[0],
                            "y_field": numeric_cols[0],
                            "aggregation": "sum",
                            "title": f"{numeric_cols[0]} by {cat_cols[0]}",
                        }
                    ),
                    "col_span": 2,
                    "order": len(widgets),
                }
            )
        if len(numeric_cols) >= 2:
            x_col = (
                cat_cols[1] if len(cat_cols) > 1 else (cat_cols[0] if cat_cols else numeric_cols[0])
            )
            y_col = numeric_cols[1]
            fig2 = build_plotly_figure(
                rows=grid.rows,
                chart_type="line",
                x_column=x_col,
                y_column=y_col,
                title=f"{y_col} Trend ({x_col})",
            )
            widgets.append(
                {
                    "id": "chart-2",
                    "kind": "chart",
                    "chart_type": "line",
                    "x_column": x_col,
                    "y_column": y_col,
                    "title": f"{y_col} Trend ({x_col})",
                    "plotly_figure": fig2,
                    "native": _native(
                        {
                            "chart_type": "line" if x_col != y_col else "histogram",
                            "x_field": x_col,
                            "y_field": y_col,
                            "aggregation": "sum",
                            "title": f"{y_col} Trend ({x_col})",
                        }
                    ),
                    "col_span": 2,
                    "order": len(widgets),
                }
            )

        return self.create_dashboard(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=DashboardCreateRequest(
                title=title or f"{ds.name} — Executive Dashboard",
                description=(
                    f"Auto-generated from {profile_res.context.row_count} rows, "
                    f"{len(kpis)} KPIs, and {len(numeric_cols)} numeric metrics."
                ),
                widgets=widgets,
            ),
            correlation_id=correlation_id,
        )

    def list_business_memory(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> list[BusinessMemoryRead]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            return self._repo.list_business_memory(bound, project_id)

    def create_business_memory(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: BusinessMemoryCreateRequest,
        correlation_id: str,
    ) -> BusinessMemoryRead:
        workspace_id, _ = self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            created = self._repo.create_business_memory(
                bound,
                workspace_id=workspace_id,
                project_id=project_id,
                title=payload.title,
                content=payload.content,
                tags=payload.tags,
                created_by=tenant_ctx.user_id,
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="business_memory.created",
                    resource_type="business_memory",
                    resource_id=str(created.id),
                    metadata={"project_id": str(project_id)},
                    correlation_id=correlation_id,
                ),
            )
            return created

    def export_dataset_report(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        fmt: str,
        correlation_id: str,
    ) -> tuple[bytes, str, str]:
        _, ds = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        if ds.status == "archived":
            raise DatasetServiceError(410, "Archived datasets cannot be exported.")

        profile_res = self._eda_service.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=ds.current_version_number,
            correlation_id=correlation_id,
        )
        context: ExploratoryContextRead = profile_res.context

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            mem_rows = self._repo.list_business_memory(bound, ds.project_id)
            dash_rows = self._repo.list_dashboards(bound, ds.project_id)
            wf_repo = WorkflowRepository()
            kpi_rows = wf_repo.list_kpis_for_dataset(bound.session, dataset_id)
            runs = wf_repo.list_project_workflow_runs(bound.session, ds.project_id)
            stages = wf_repo.list_stages(bound.session, runs[0].id) if runs else []

        notes = [f"{m.title}: {m.content}" for m in mem_rows]
        synth = self._narrator.synthesize(context=context, business_context_notes=notes)

        cleaning_summary: list[str] = []
        ai_recommendations: list[str] = []
        for st in stages:
            if st.stage_number in (5, 6) and st.status == "completed":
                cleaning_summary.append(
                    f"Stage {st.stage_number} ({st.stage_key}): {json.dumps(st.output_summary, ensure_ascii=False)}"
                )
            for rec in st.recommendations[:2]:
                if isinstance(rec, dict) and rec.get("title"):
                    ai_recommendations.append(
                        f"Stage {st.stage_number}: {rec.get('title')} — {rec.get('rationale', '')}"
                    )

        from datetime import UTC, datetime
        from app.modules.analytics.viz import build_chart_data, normalize_chart_spec

        # Exclude internal chart_library rows from user-facing dashboards in reports
        visible_dashboards = [
            d
            for d in dash_rows
            if not (
                isinstance(d.ai_proposal_snapshot, list)
                and len(d.ai_proposal_snapshot) == 1
                and isinstance(d.ai_proposal_snapshot[0], dict)
                and d.ai_proposal_snapshot[0].get("kind") == "chart_library"
            )
        ]

        # Materialize chart data on dashboard widgets so PDF/XLSX exports include visual charts
        hydrated_dashboards: list[dict[str, Any]] = []
        applied_filters: list[dict[str, Any]] = []
        df_cache: pd.DataFrame | None = None
        for d in visible_dashboards:
            d_dict = d.model_dump(mode="json")
            if d_dict.get("filter_config"):
                applied_filters.append(
                    {"dashboard": d_dict.get("title"), "filters": d_dict.get("filter_config")}
                )
            hydrated_widgets: list[dict[str, Any]] = []
            for w in d_dict.get("widgets") or []:
                if not isinstance(w, dict):
                    continue
                w_copy = dict(w)
                spec = normalize_chart_spec(w_copy.get("spec") or w_copy.get("native") or w_copy)
                has_data = isinstance(w_copy.get("spec"), dict) and isinstance(
                    w_copy["spec"].get("data"), dict
                )
                if spec is not None and not has_data:
                    if df_cache is None:
                        try:
                            df_cache, _ = self._load_dataset_frame(
                                tenant_ctx=tenant_ctx,
                                dataset_id=dataset_id,
                                version_number=ds.current_version_number,
                                correlation_id=correlation_id,
                            )
                        except Exception:
                            df_cache = pd.DataFrame()
                    if df_cache is not None and len(df_cache) > 0:
                        try:
                            w_copy["rendered_data"] = build_chart_data(df_cache, spec).model_dump(
                                mode="json"
                            )
                        except Exception:
                            pass
                hydrated_widgets.append(w_copy)
            d_dict["widgets"] = hydrated_widgets
            hydrated_dashboards.append(d_dict)

        report_data: dict[str, Any] = {
            "dataset_id": str(context.dataset_id),
            "project_id": str(ds.project_id),
            "dataset_name": context.dataset_name,
            "version_number": context.version_number,
            "generated_at": datetime.now(UTC).isoformat(),
            "row_count": context.row_count,
            "column_count": context.column_count,
            "duplicate_rows": context.duplicate_row_count,
            "masked_columns": [p.column for p in context.pii_summary],
            "summary_ar": synth.summary_ar,
            "summary_en": synth.summary_en,
            "methodology": (
                "Deterministic Pandas/NumPy profiling and aggregation over the active dataset "
                "version, combined with approved KPI formulas and dashboard filter state."
            ),
            "applied_filters": applied_filters,
            "quality_findings": [f.model_dump(mode="json") for f in context.quality_warnings],
            "cleaning_summary": cleaning_summary,
            "kpis": [
                {
                    "name": k.name,
                    "formula": k.formula,
                    "aggregation": k.aggregation,
                    "value_column": k.value_column,
                    "computed_value": k.computed_value,
                    "unit": k.unit or "",
                    "business_value": k.business_value or "",
                    "is_valid": k.is_valid,
                }
                for k in kpi_rows
            ],
            "dashboards": hydrated_dashboards,
            "ai_recommendations": ai_recommendations,
            "business_memory": notes,
            "limitations": [
                "All numeric calculations are grounded deterministically via Pandas/NumPy within 5% tolerance.",
                "PII-sensitive columns remain masked in analytical previews and AI prompts.",
            ],
        }

        safe_stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in context.dataset_name)
        if fmt == "html":
            return (
                render_rich_html_report(report_data).encode("utf-8"),
                f"{safe_stem}_report.html",
                "text/html; charset=utf-8",
            )
        if fmt == "pdf":
            return (
                render_pdf_report(report_data),
                f"{safe_stem}_report.pdf",
                "application/pdf",
            )
        if fmt == "xlsx":
            return (
                render_xlsx_report(report_data),
                f"{safe_stem}_report.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        if fmt == "csv":
            return (
                render_csv_report(report_data).encode("utf-8"),
                f"{safe_stem}_report.csv",
                "text/csv; charset=utf-8",
            )
        if fmt == "md":
            body = render_markdown_report(
                context=context,
                narrative_ar=synth.summary_ar,
                narrative_en=synth.summary_en,
                business_notes=notes,
            ).encode("utf-8")
            return body, f"{safe_stem}_report.md", "text/markdown; charset=utf-8"

        report_data["exploratory_context"] = context.model_dump(mode="json")
        return (
            json.dumps(report_data, indent=2, ensure_ascii=False).encode("utf-8"),
            f"{safe_stem}_report.json",
            "application/json",
        )

    def restore_dashboard_version(
        self,
        *,
        tenant_ctx: TenantContext,
        dashboard_id: UUID,
        version_number: int,
        correlation_id: str,
    ) -> DashboardRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            existing = self._repo.get_dashboard(bound, dashboard_id)
            if existing is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            project_id = existing.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_dashboard(bound, dashboard_id)
            assert row is not None
            snap = next(
                (v for v in (row.version_history or []) if v.get("version_number") == version_number),
                None,
            )
            if snap is None:
                raise DatasetServiceError(404, f"Dashboard version v{version_number} not found.")
            updated = self._repo.update_dashboard(
                bound,
                dashboard_id=dashboard_id,
                title=snap.get("title"),
                description=snap.get("description"),
                widgets=snap.get("widgets"),
                state="user_customized",
            )
            assert updated is not None
            return updated

    def reset_dashboard_to_ai(
        self,
        *,
        tenant_ctx: TenantContext,
        dashboard_id: UUID,
        correlation_id: str,
    ) -> DashboardRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            existing = self._repo.get_dashboard(bound, dashboard_id)
            if existing is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            project_id = existing.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_dashboard(bound, dashboard_id)
            assert row is not None
            proposal = list(row.ai_proposal_snapshot or row.widgets or [])
            updated = self._repo.update_dashboard(
                bound,
                dashboard_id=dashboard_id,
                title=None,
                description=None,
                widgets=proposal,
                state="ai_suggested",
            )
            assert updated is not None
            return updated

    def _build_report_sections(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> tuple[str, list[dict[str, Any]]]:
        from sqlalchemy import select

        from app.modules.preprocessing.models import PreprocessingOperationLogModel
        from app.modules.sources.models import DataLineageEdgeModel
        from app.modules.workflows.repository import WorkflowRepository

        prof = self._eda_service.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        ctx = prof.context
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert ds is not None
            kpis = WorkflowRepository().list_kpis_for_dataset(bound.session, dataset_id)
            prep_logs = list(
                bound.session.scalars(
                    select(PreprocessingOperationLogModel)
                    .where(PreprocessingOperationLogModel.dataset_id == dataset_id)
                    .order_by(PreprocessingOperationLogModel.created_at.asc())
                ).all()
            )
            lineage_edges = list(
                bound.session.scalars(
                    select(DataLineageEdgeModel)
                    .where(DataLineageEdgeModel.project_id == ds.project_id)
                    .order_by(DataLineageEdgeModel.created_at.asc())
                ).all()
            )
            notes = [m.content for m in self._repo.list_business_memory(bound, ds.project_id)]

        synth = self._narrator.synthesize(context=ctx, business_context_notes=notes)
        ds_ref = f"dataset:{dataset_id}:v{ctx.version_number}"

        sections = [
            {
                "key": "executive_summary",
                "title_en": "1. Executive Summary",
                "title_ar": "1. الملخص التنفيذي",
                "content": f"{synth.summary_en}\n\n{synth.summary_ar}",
                "authored_by": "ai",
                "evidence_refs": [ds_ref],
                "order": 1,
            },
            {
                "key": "dataset_overview",
                "title_en": "2. Dataset Overview",
                "title_ar": "2. نظرة عامة على البيانات",
                "content": f"Dataset '{ctx.dataset_name}' (v{ctx.version_number}, {ctx.source_type}): {ctx.row_count} rows, {ctx.column_count} columns, {ctx.duplicate_row_count} duplicate row(s).",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 2,
            },
            {
                "key": "data_quality",
                "title_en": "3. Data Quality Assessment",
                "title_ar": "3. تقييم جودة البيانات",
                "content": "\n".join(f"- [{w.severity}] {w.message_en}" for w in ctx.quality_warnings)
                or "No critical data quality warnings detected.",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 3,
            },
            {
                "key": "preparation_history",
                "title_en": "4. Data Preparation History",
                "title_ar": "4. سجل تجهيز البيانات",
                "content": "\n".join(
                    f"- {log.operation_key}: v{log.source_version_number} -> v{log.target_version_number} ({log.affected_rows} rows affected)"
                    for log in prep_logs
                )
                or "No preprocessing transformations applied yet.",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 4,
            },
            {
                "key": "kpis",
                "title_en": "5. Key Performance Indicators (KPIs)",
                "title_ar": "5. مؤشرات الأداء الرئيسية",
                "content": "\n".join(
                    f"- {k.label_en}: {k.computed_value} ({k.formula})"
                    for k in kpis
                    if k.is_valid
                )
                or "\n".join(f"- {k.label_en}: {k.formatted_value}" for k in ctx.kpi_candidates)
                or "No KPIs defined yet.",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 5,
            },
            {
                "key": "analytical_findings",
                "title_en": "6. Analytical Findings",
                "title_ar": "6. النتائج التحليلية",
                "content": "\n".join(
                    f"- {p.column_a} vs {p.column_b}: Pearson r = {p.pearson_r}"
                    for p in ctx.numeric_correlations
                )
                or "No strong linear correlations detected among non-identifier numeric columns.",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 6,
            },
            {
                "key": "visualizations",
                "title_en": "7. Trends & Visualizations",
                "title_ar": "7. الاتجاهات والتصورات",
                "content": "\n".join(
                    f"- {ch.chart_type.upper()}: {ch.title} ({ch.reason})"
                    for ch in recommend_charts(ctx)
                )
                or "No chart specifications generated.",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 7,
            },
            {
                "key": "business_insights",
                "title_en": "8. Business Insights",
                "title_ar": "8. الرؤى التجارية",
                "content": synth.summary_en,
                "authored_by": "ai",
                "evidence_refs": [ds_ref],
                "order": 8,
            },
            {
                "key": "recommendations",
                "title_en": "9. Recommendations",
                "title_ar": "9. التوصيات",
                "content": "\n".join(
                    f"- [{r.priority}] {r.title_en}: {r.rationale_en}"
                    for r in ctx.recommendations
                )
                or "No pending recommendations.",
                "authored_by": "ai",
                "evidence_refs": [ds_ref],
                "order": 9,
            },
            {
                "key": "risks_limitations",
                "title_en": "10. Risks & Limitations",
                "title_ar": "10. المخاطر والقيود",
                "content": (
                    f"Sample size: {ctx.row_count} rows. "
                    + ("Small dataset warning active; treat statistical inferences cautiously." if ctx.row_count < 30 else "Sample size meets minimum exploratory threshold.")
                ),
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 10,
            },
            {
                "key": "methodology",
                "title_en": "11. Methodology",
                "title_ar": "11. المنهجية",
                "content": "All numerical profiling, KPIs, and transformations are executed deterministically in isolated Python/Pandas sandboxes; AI agents only interpret grounded metadata.",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 11,
            },
            {
                "key": "data_lineage",
                "title_en": "12. Data Lineage",
                "title_ar": "12. سلسلة تتبع البيانات",
                "content": "\n".join(
                    f"- {e.source_label} --[{e.relationship}]--> {e.target_label}"
                    for e in lineage_edges[-15:]
                )
                or "No lineage edges recorded yet.",
                "authored_by": "deterministic",
                "evidence_refs": [ds_ref],
                "order": 12,
            },
        ]
        return ctx.dataset_name, sections

    def assemble_final_report(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: FinalReportAssembleRequest,
        correlation_id: str,
    ) -> FinalReportRead:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        ds_name, sections = self._build_report_sections(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert ds is not None
            return self._repo.create_final_report(
                bound,
                project_id=ds.project_id,
                dataset_id=dataset_id,
                workflow_run_id=payload.workflow_run_id,
                title=payload.title or f"{ds_name} Executive Report",
                sections=sections,
                created_by=tenant_ctx.user_id,
            )

    def list_final_reports(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> list[FinalReportRead]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            return self._repo.list_final_reports(bound, project_id)

    def update_final_report(
        self,
        *,
        tenant_ctx: TenantContext,
        report_id: UUID,
        payload: FinalReportUpdateRequest,
        correlation_id: str,
    ) -> FinalReportRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            if row is None:
                raise DatasetServiceError(404, "Report not found.")
            project_id = row.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            assert row is not None
            history = list(row.version_history or [])
            history.append(
                {
                    "version_number": row.version_number,
                    "title": row.title,
                    "state": row.state,
                    "sections": list(row.sections or []),
                }
            )
            row.version_history = history[-20:]
            row.version_number = (row.version_number or 1) + 1
            if payload.title is not None:
                row.title = payload.title.strip()
            if payload.state is not None:
                row.state = payload.state
            if payload.sections is not None:
                row.sections = [s.model_dump(mode="json") for s in payload.sections]
            bound.session.flush()
            bound.session.refresh(row)
            return FinalReportRead.model_validate(row)

    def regenerate_report_section(
        self,
        *,
        tenant_ctx: TenantContext,
        report_id: UUID,
        section_key: str,
        correlation_id: str,
    ) -> FinalReportRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            if row is None:
                raise DatasetServiceError(404, "Report not found.")
            project_id = row.project_id
            dataset_id = row.dataset_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        _, fresh_sections = self._build_report_sections(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=correlation_id,
        )
        fresh_sec = next((s for s in fresh_sections if s["key"] == section_key), None)
        if fresh_sec is None:
            raise DatasetServiceError(404, f"Section '{section_key}' cannot be regenerated.")

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            assert row is not None
            history = list(row.version_history or [])
            history.append(
                {
                    "version_number": row.version_number,
                    "title": row.title,
                    "state": row.state,
                    "sections": list(row.sections or []),
                }
            )
            row.version_history = history[-20:]
            row.version_number = (row.version_number or 1) + 1
            updated_sections = []
            replaced = False
            for sec in row.sections or []:
                if sec.get("key") == section_key:
                    updated_sections.append(fresh_sec)
                    replaced = True
                else:
                    updated_sections.append(sec)
            if not replaced:
                updated_sections.append(fresh_sec)
            row.sections = updated_sections
            bound.session.flush()
            bound.session.refresh(row)
            return FinalReportRead.model_validate(row)

    def restore_final_report(
        self,
        *,
        tenant_ctx: TenantContext,
        report_id: UUID,
        version_number: int,
        correlation_id: str,
    ) -> FinalReportRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            if row is None:
                raise DatasetServiceError(404, "Report not found.")
            project_id = row.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            assert row is not None
            snap = next(
                (v for v in (row.version_history or []) if v.get("version_number") == version_number),
                None,
            )
            if snap is None:
                raise DatasetServiceError(404, f"Report version v{version_number} not found.")
            history = list(row.version_history or [])
            history.append(
                {
                    "version_number": row.version_number,
                    "title": row.title,
                    "state": row.state,
                    "sections": list(row.sections or []),
                }
            )
            row.version_history = history[-20:]
            row.version_number = (row.version_number or 1) + 1
            row.title = snap.get("title", row.title)
            row.state = snap.get("state", "draft")
            row.sections = list(snap.get("sections", []))
            bound.session.flush()
            bound.session.refresh(row)
            return FinalReportRead.model_validate(row)

    # ------------------------------------------------------------------
    # Unified native chart engine (AI-generated + manual charts)
    # ------------------------------------------------------------------

    def _load_dataset_frame(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int | None,
        correlation_id: str,
    ) -> tuple[pd.DataFrame, int]:
        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=correlation_id,
        )
        try:
            frame = parse_dataset_bytes(
                loaded.raw_bytes,
                source_type=loaded.source_type,
                worksheet_name=loaded.selected_worksheet,
            )
        except ValueError as exc:
            raise DatasetServiceError(422, "Dataset could not be parsed for charting.") from exc
        frame.columns = [str(c) for c in frame.columns]
        return frame, loaded.version_number

    def build_native_chart(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        spec: NativeChartSpec,
        correlation_id: str,
        source: str = "user_created",
    ) -> NativeChartResponse:
        """Deterministically aggregate dataset rows for any of the 10 native chart types."""
        frame, ver = self._load_dataset_frame(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=spec.version_number,
            correlation_id=correlation_id,
        )
        data = build_chart_data(frame, spec)
        return NativeChartResponse(
            source=source,
            dataset_id=dataset_id,
            version_number=ver,
            spec=spec,
            data=data,
        )

    def build_chart_from_ai_spec(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        raw_spec: dict[str, Any],
        correlation_id: str,
    ) -> NativeChartResponse:
        spec = normalize_chart_spec(raw_spec)
        if spec is None:
            raise ChartSpecError(
                "not_a_chart_spec",
                "The payload is not a recognisable chart specification.",
                "المحتوى ليس مواصفة رسم بياني صالحة.",
            )
        return self.build_native_chart(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            spec=spec,
            correlation_id=correlation_id,
            source="ai_generated",
        )

    def native_chart_for_rows(
        self,
        *,
        frame: pd.DataFrame,
        raw_spec: dict[str, Any] | NativeChartSpec,
        dataset_id: UUID | None = None,
        version_number: int | None = None,
        source: str = "ai_generated",
    ) -> dict[str, Any] | None:
        """Best-effort native chart envelope for AI/workflow outputs (None if not a chart)."""
        spec = raw_spec if isinstance(raw_spec, NativeChartSpec) else normalize_chart_spec(raw_spec)
        if spec is None:
            return None
        try:
            data = build_chart_data(frame, spec)
        except ChartSpecError:
            return native_chart_payload(
                spec, None, dataset_id=str(dataset_id) if dataset_id else None,
                version_number=version_number, source=source,
            )
        return native_chart_payload(
            spec,
            data,
            dataset_id=str(dataset_id) if dataset_id else None,
            version_number=version_number,
            source=source,
        )

    # ---------------- RBAC / ownership helper for destructive actions -------------

    def _authorize_owned_mutation(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        created_by: UUID | None,
        resource_type: str,
        resource_id: str,
        correlation_id: str,
    ) -> None:
        """owner/admin may delete anything in the project; analysts only what they created."""
        workspace_id, _ = self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        role = self._project_service._auth_service.verify_workspace_access(
            user_id=tenant_ctx.user_id,
            tenant_id=tenant_ctx.tenant_id,
            workspace_id=workspace_id,
        )
        if role == "analyst" and created_by is not None and created_by != tenant_ctx.user_id:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action="authorization.delete_denied",
                        resource_type=resource_type,
                        resource_id=resource_id,
                        metadata={"reason": "not_resource_owner"},
                        correlation_id=correlation_id,
                    ),
                )
            raise DatasetServiceError(403, "Only the creator or a workspace admin can delete this item.")

    # ---------------- Saved charts (hidden per-dataset JSONB library) -------------

    @staticmethod
    def _saved_chart_read(dataset_id: UUID, item: dict[str, Any]) -> SavedChartRead:
        return SavedChartRead(
            id=str(item["id"]),
            dataset_id=dataset_id,
            spec=NativeChartSpec.model_validate(item["spec"]),
            source=str(item.get("source") or "user_created"),
            size=str(item.get("size") or "md"),
            created_by=item.get("created_by"),
            created_at=item.get("created_at"),
            updated_at=item.get("updated_at"),
        )

    def list_saved_charts(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> list[SavedChartRead]:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            lib = self._repo.get_chart_library(bound, dataset_id)
            items = list(lib.widgets or []) if lib is not None else []
        out: list[SavedChartRead] = []
        for item in items:
            try:
                out.append(self._saved_chart_read(dataset_id, item))
            except Exception:  # noqa: BLE001 - skip corrupt entries rather than fail listing
                continue
        return out

    def _validate_spec_against_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        spec: NativeChartSpec,
        correlation_id: str,
    ) -> None:
        frame, _ = self._load_dataset_frame(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        validate_chart_spec(spec, infer_column_kinds(frame))

    def upsert_saved_chart(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: SavedChartUpsertRequest,
        correlation_id: str,
        chart_id: str | None = None,
    ) -> SavedChartRead:
        _, ds = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        self._validate_spec_against_dataset(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, spec=payload.spec, correlation_id=correlation_id
        )
        now = datetime.now(UTC).isoformat()
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            lib = self._repo.get_chart_library(bound, dataset_id, for_update=True)
            if lib is None:
                lib = self._repo.create_chart_library(
                    bound,
                    project_id=ds.project_id,
                    dataset_id=dataset_id,
                    created_by=tenant_ctx.user_id,
                )
            items = list(lib.widgets or [])
            spec_json = payload.spec.model_dump(mode="json")
            if chart_id is None:
                item = {
                    "id": f"chart-{uuid4().hex[:12]}",
                    "spec": spec_json,
                    "source": payload.source,
                    "size": payload.size,
                    "created_by": str(tenant_ctx.user_id) if tenant_ctx.user_id else None,
                    "created_at": now,
                    "updated_at": now,
                }
                items.insert(0, item)
                action = "chart.saved"
            else:
                idx = next((i for i, it in enumerate(items) if str(it.get("id")) == chart_id), None)
                if idx is None:
                    raise DatasetServiceError(404, "Saved chart not found.")
                item = {
                    **items[idx],
                    "spec": spec_json,
                    "source": payload.source,
                    "size": payload.size,
                    "updated_at": now,
                }
                items[idx] = item
                action = "chart.updated"
            lib.widgets = items
            bound.session.flush()
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action=action,
                    resource_type="chart",
                    resource_id=str(item["id"]),
                    metadata={
                        "dataset_id": str(dataset_id),
                        "project_id": str(ds.project_id),
                        "chart_type": payload.spec.chart_type,
                    },
                    correlation_id=correlation_id,
                ),
            )
        return self._saved_chart_read(dataset_id, item)

    def delete_saved_chart(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        chart_id: str,
        correlation_id: str,
    ) -> None:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            lib = self._repo.get_chart_library(bound, dataset_id)
            item = (
                next((it for it in (lib.widgets or []) if str(it.get("id")) == chart_id), None)
                if lib is not None
                else None
            )
            if lib is None or item is None:
                raise DatasetServiceError(404, "Saved chart not found.")
            project_id = lib.project_id
            owner_raw = item.get("created_by")
        self._authorize_owned_mutation(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            created_by=UUID(owner_raw) if owner_raw else None,
            resource_type="chart",
            resource_id=chart_id,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            lib = self._repo.get_chart_library(bound, dataset_id, for_update=True)
            items = list(lib.widgets or []) if lib is not None else []
            remaining = [it for it in items if str(it.get("id")) != chart_id]
            if lib is None or len(remaining) == len(items):
                raise DatasetServiceError(404, "Saved chart not found.")
            lib.widgets = remaining
            bound.session.flush()
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="chart.deleted",
                    resource_type="chart",
                    resource_id=chart_id,
                    metadata={"dataset_id": str(dataset_id), "project_id": str(project_id)},
                    correlation_id=correlation_id,
                ),
            )

    # ---------------- Dashboard / widget / report deletion -------------

    def delete_dashboard(
        self,
        *,
        tenant_ctx: TenantContext,
        dashboard_id: UUID,
        correlation_id: str,
    ) -> None:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            existing = self._repo.get_dashboard(bound, dashboard_id)
            if existing is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            project_id = existing.project_id
            created_by = existing.created_by
        self._authorize_owned_mutation(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            created_by=created_by,
            resource_type="dashboard",
            resource_id=str(dashboard_id),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_dashboard(bound, dashboard_id, for_update=True)
            if row is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            meta = {
                "project_id": str(project_id),
                "dataset_id": str(row.dataset_id),
                "title": row.title,
                "widget_count": len(row.widgets or []),
            }
            # Widgets are embedded JSONB on the dashboard row: deleting the row removes them
            # atomically, so no orphaned widget records can remain.
            self._repo.delete_dashboard_row(bound, row)
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dashboard.deleted",
                    resource_type="dashboard",
                    resource_id=str(dashboard_id),
                    metadata=meta,
                    correlation_id=correlation_id,
                ),
            )

    # ------------------------------------------------------------------
    # Intelligent Chart Publishing, Multi-Dashboards & Shared Filtering
    # ------------------------------------------------------------------

    @staticmethod
    def _chart_signature(raw: dict[str, Any]) -> tuple[str, ...]:
        inner = raw.get("spec") if isinstance(raw.get("spec"), dict) else raw
        if not isinstance(inner, dict):
            return ("", "", "", "", "")
        return (
            str(inner.get("chart_type") or raw.get("chart_type") or "").strip().lower(),
            str(inner.get("x_field") or "").strip(),
            str(inner.get("y_field") or "").strip(),
            str(inner.get("series_field") or "").strip(),
            str(inner.get("aggregation") or "sum").strip().lower(),
        )

    def publish_chart_to_dashboard(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: Any,
        correlation_id: str,
    ) -> Any:
        from uuid import uuid4
        from app.modules.analytics.schemas import PublishChartToDashboardResponse

        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )

        category_titles = {
            "general": "General Overview Dashboard",
            "data_quality": "Data Quality Dashboard",
            "financial": "Financial Analytics Dashboard",
            "performance_kpi": "Performance & KPI Dashboard",
            "operational": "Operational Dashboard",
            "project_specific": "Project Analytics Dashboard",
        }

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            if ds is None:
                raise DatasetServiceError(404, "Dataset not found.")

            target_dash = None
            created_new = False
            if payload.dashboard_id is not None:
                target_dash = self._repo.get_dashboard(bound, payload.dashboard_id, for_update=True)
                if target_dash is None or target_dash.project_id != ds.project_id:
                    raise DatasetServiceError(404, "Target dashboard not found.")
            elif payload.create_dashboard_title:
                created_new = True
                target_dash = self._repo.create_dashboard(
                    bound,
                    project_id=ds.project_id,
                    dataset_id=dataset_id,
                    title=payload.create_dashboard_title,
                    description=None,
                    widgets=[],
                    created_by=tenant_ctx.user_id,
                    state="user_customized",
                    category=payload.category,
                )
            else:
                existing_list = [
                    d
                    for d in self._repo.list_dashboards(bound, ds.project_id)
                    if d.dataset_id == dataset_id
                    and not (
                        isinstance(d.ai_proposal_snapshot, list)
                        and len(d.ai_proposal_snapshot) == 1
                        and isinstance(d.ai_proposal_snapshot[0], dict)
                        and d.ai_proposal_snapshot[0].get("kind") == "chart_library"
                    )
                ]
                match_cat = next(
                    (d for d in existing_list if getattr(d, "category", "general") == payload.category),
                    None,
                )
                if match_cat is not None:
                    target_dash = self._repo.get_dashboard(bound, match_cat.id, for_update=True)
                else:
                    created_new = True
                    target_dash = self._repo.create_dashboard(
                        bound,
                        project_id=ds.project_id,
                        dataset_id=dataset_id,
                        title=category_titles.get(payload.category, "General Overview Dashboard"),
                        description=None,
                        widgets=[],
                        created_by=tenant_ctx.user_id,
                        state="user_customized",
                        category=payload.category,
                    )

            assert target_dash is not None
            widgets = list(target_dash.widgets or [])
            sig = self._chart_signature(payload.spec)
            match_idx: int | None = None
            for i, w in enumerate(widgets):
                if not isinstance(w, dict):
                    continue
                if payload.chart_id and (
                    str(w.get("chart_id") or "") == payload.chart_id
                    or str(w.get("id") or "") == payload.chart_id
                ):
                    match_idx = i
                    break
                if any(sig) and self._chart_signature(w) == sig:
                    match_idx = i
                    break

            if match_idx is not None and not payload.update_if_exists:
                raise DatasetServiceError(
                    409,
                    "This chart is already published on the selected dashboard.",
                )

            widget_id = (
                str(widgets[match_idx].get("id") or uuid4())
                if match_idx is not None
                else str(uuid4())
            )
            spec_obj = payload.spec
            is_native = isinstance(spec_obj, dict) and (
                spec_obj.get("mizan_chart") == 1
                or isinstance(spec_obj.get("spec"), dict)
                or spec_obj.get("chart_type") is not None
            )
            new_widget = {
                "id": widget_id,
                "kind": "native_chart" if is_native else "plotly",
                "title": payload.title.strip(),
                "source": payload.source,
                "size": payload.size,
                "col_span": payload.col_span,
                "chart_id": payload.chart_id,
                "spec": spec_obj,
                "approved": True,
            }

            if match_idx is not None:
                widgets[match_idx] = new_widget
                action = "updated_existing"
            else:
                widgets.append(new_widget)
                action = "created_dashboard_and_published" if created_new else "published"

            updated_dash = self._repo.update_dashboard(
                bound,
                dashboard_id=target_dash.id,
                title=None,
                description=None,
                widgets=widgets,
                state="published" if target_dash.state == "published" else "user_customized",
            )
            assert updated_dash is not None
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dashboard.chart_published",
                    resource_type="dashboard",
                    resource_id=str(updated_dash.id),
                    metadata={
                        "dataset_id": str(dataset_id),
                        "widget_id": widget_id,
                        "action": action,
                    },
                    correlation_id=correlation_id,
                ),
            )
            return PublishChartToDashboardResponse(
                dashboard=updated_dash,
                widget_id=widget_id,
                action=action,  # type: ignore[arg-type]
            )

    def suggest_multi_dashboards(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> Any:
        from uuid import uuid4
        from app.modules.analytics.schemas import (
            MultiDashboardSuggestionItem,
            MultiDashboardSuggestionsResponse,
        )

        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        df, _ = self._load_dataset_frame(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        cols = [str(c) for c in df.columns]
        lower_map = {c.lower(): c for c in cols}
        num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
        cat_cols = [c for c in cols if c not in num_cols and df[c].nunique(dropna=True) <= 40]
        date_cols = [
            c
            for c in cols
            if "date" in c.lower() or "time" in c.lower() or "month" in c.lower() or "year" in c.lower()
        ]

        fin_keywords = ("rev", "sales", "amount", "price", "cost", "profit", "portfolio", "value", "balance", "margin")
        fin_nums = [c for c in num_cols if any(k in c.lower() for k in fin_keywords)]
        op_cats = [c for c in cat_cols if any(k in c.lower() for k in ("region", "channel", "dept", "department", "branch", "status", "category", "sector"))]

        suggestions: list[MultiDashboardSuggestionItem] = []

        # 1. General Executive Summary Dashboard (always concise, not overloaded)
        gen_widgets: list[dict[str, Any]] = [
            {
                "id": str(uuid4()),
                "kind": "kpi",
                "title": "Dataset Coverage",
                "value": f"{len(df):,} rows · {len(cols)} cols",
                "source": "ai_generated",
                "col_span": 1,
            }
        ]
        if num_cols and (cat_cols or date_cols):
            xf = date_cols[0] if date_cols else cat_cols[0]
            yf = fin_nums[0] if fin_nums else num_cols[0]
            gen_widgets.append(
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"{yf} by {xf}",
                    "source": "ai_generated",
                    "col_span": 2,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "line" if date_cols and xf == date_cols[0] else "bar",
                            "x_field": xf,
                            "y_field": yf,
                            "aggregation": "sum",
                            "title": f"{yf} by {xf}",
                        },
                    },
                }
            )
        suggestions.append(
            MultiDashboardSuggestionItem(
                category="general",
                title="General Executive Dashboard",
                title_ar="اللوحة العامة التنفيذية",
                description="High-level KPIs, main analytical trends, and navigation links to specialized dashboards.",
                description_ar="المؤشرات الرئيسية والاتجاهات العامة وروابط اللوحات المتخصصة دون ازدحام.",
                reason="Keeps the executive overview focused on top-level metrics.",
                reason_ar="تحافظ على وضوح النظرة العامة بالتركيز على أهم المؤشرات فقط.",
                widget_count=len(gen_widgets),
                sample_titles=[str(w["title"]) for w in gen_widgets],
                widgets=gen_widgets,
            )
        )

        # 2. Data Quality Dashboard
        null_counts = {c: int(df[c].isna().sum()) for c in cols if int(df[c].isna().sum()) > 0}
        dup_count = int(df.duplicated().sum())
        dq_widgets: list[dict[str, Any]] = [
            {
                "id": str(uuid4()),
                "kind": "kpi",
                "title": "Completeness & Duplicates",
                "value": f"{sum(null_counts.values()):,} nulls · {dup_count:,} duplicates",
                "source": "ai_generated",
                "col_span": 1,
            }
        ]
        if num_cols:
            dq_widgets.append(
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"Distribution & Outliers: {num_cols[0]}",
                    "source": "ai_generated",
                    "col_span": 1,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "histogram",
                            "x_field": num_cols[0],
                            "bins": 10,
                            "title": f"Distribution of {num_cols[0]}",
                        },
                    },
                }
            )
        if null_counts or num_cols:
            suggestions.append(
                MultiDashboardSuggestionItem(
                    category="data_quality",
                    title="Data Quality Dashboard",
                    title_ar="لوحة جودة البيانات",
                    description="Tracks missing values, duplicate rows, and distribution outliers.",
                    description_ar="تتابع القيم المفقودة والسجلات المكررة والقيم الشاذة.",
                    reason=f"Detected {len(null_counts)} columns with nulls and {dup_count} duplicate rows."
                    if null_counts or dup_count
                    else "Provides distribution and quality baselines for numeric columns.",
                    reason_ar=f"تم رصد {len(null_counts)} أعمدة بها قيم مفقودة و{dup_count} سجل مكرر."
                    if null_counts or dup_count
                    else "توفر خط أساس لجودة وتوزيع الأعمدة الرقمية.",
                    widget_count=len(dq_widgets),
                    sample_titles=[str(w["title"]) for w in dq_widgets],
                    widgets=dq_widgets,
                )
            )

        # 3. Financial Analytics Dashboard (only if financial columns exist)
        if fin_nums:
            fin_widgets: list[dict[str, Any]] = []
            for yf in fin_nums[:2]:
                xf = date_cols[0] if date_cols else (cat_cols[0] if cat_cols else cols[0])
                fin_widgets.append(
                    {
                        "id": str(uuid4()),
                        "kind": "native_chart",
                        "title": f"{yf} by {xf}",
                        "source": "ai_generated",
                        "col_span": 1,
                        "spec": {
                            "mizan_chart": 1,
                            "spec": {
                                "chart_type": "area" if xf in date_cols else "bar",
                                "x_field": xf,
                                "y_field": yf,
                                "aggregation": "sum",
                                "title": f"{yf} by {xf}",
                            },
                        },
                    }
                )
            suggestions.append(
                MultiDashboardSuggestionItem(
                    category="financial",
                    title="Financial Analytics Dashboard",
                    title_ar="لوحة التحليلات المالية",
                    description="Dedicated view for financial metrics, portfolio value, revenue, and cost trends.",
                    description_ar="لوحة مخصصة للمؤشرات المالية والإيرادات والمحافظ والتكاليف.",
                    reason=f"Detected financial columns: {', '.join(fin_nums[:4])}.",
                    reason_ar=f"تم اكتشاف أعمدة مالية: {', '.join(fin_nums[:4])}.",
                    widget_count=len(fin_widgets),
                    sample_titles=[str(w["title"]) for w in fin_widgets],
                    widgets=fin_widgets,
                )
            )

        # 4. Operational Dashboard (only if operational dimensions exist)
        if (op_cats or cat_cols) and num_cols:
            dim = op_cats[0] if op_cats else cat_cols[0]
            metric = num_cols[0]
            op_widgets: list[dict[str, Any]] = [
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"{metric} Breakdown by {dim}",
                    "source": "ai_generated",
                    "col_span": 1,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "horizontal_bar",
                            "x_field": dim,
                            "y_field": metric,
                            "aggregation": "sum",
                            "title": f"{metric} by {dim}",
                        },
                    },
                },
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"{dim} Share",
                    "source": "ai_generated",
                    "col_span": 1,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "donut",
                            "x_field": dim,
                            "aggregation": "count",
                            "title": f"{dim} Share",
                        },
                    },
                },
            ]
            suggestions.append(
                MultiDashboardSuggestionItem(
                    category="operational",
                    title="Operational Breakdown Dashboard",
                    title_ar="لوحة الأداء التشغيلي",
                    description="Compares segments, regions, channels, and operational activity.",
                    description_ar="تقارن الأداء حسب الأقسام والمناطق والقنوات التشغيلية.",
                    reason=f"Detected operational dimension '{dim}' alongside numeric metrics.",
                    reason_ar=f"تم اكتشاف بُعد تشغيلي '{dim}' مع مقاييس رقمية.",
                    widget_count=len(op_widgets),
                    sample_titles=[str(w["title"]) for w in op_widgets],
                    widgets=op_widgets,
                )
            )

        return MultiDashboardSuggestionsResponse(dataset_id=dataset_id, suggestions=suggestions)

    def auto_organize_dashboards(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        categories: list[str] | None,
        correlation_id: str,
    ) -> Any:
        from app.modules.analytics.schemas import AutoOrganizeDashboardsResponse

        sug = self.suggest_multi_dashboards(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, correlation_id=correlation_id
        )
        selected = [
            s for s in sug.suggestions if not categories or s.category in categories
        ]
        results: list[DashboardRead] = []
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert ds is not None
            existing = [
                d
                for d in self._repo.list_dashboards(bound, ds.project_id)
                if d.dataset_id == dataset_id
                and not (
                    isinstance(d.ai_proposal_snapshot, list)
                    and len(d.ai_proposal_snapshot) == 1
                    and isinstance(d.ai_proposal_snapshot[0], dict)
                    and d.ai_proposal_snapshot[0].get("kind") == "chart_library"
                )
            ]
            for s in selected:
                found = next(
                    (d for d in existing if getattr(d, "category", "general") == s.category),
                    None,
                )
                if found is not None:
                    updated = self._repo.update_dashboard(
                        bound,
                        dashboard_id=found.id,
                        title=None,
                        description=s.description,
                        widgets=s.widgets if not found.widgets else None,
                        state=None,
                        category=s.category,
                    )
                    if updated is not None:
                        results.append(updated)
                else:
                    created = self._repo.create_dashboard(
                        bound,
                        project_id=ds.project_id,
                        dataset_id=dataset_id,
                        title=s.title,
                        description=s.description,
                        widgets=s.widgets,
                        created_by=tenant_ctx.user_id,
                        state="ai_suggested",
                        category=s.category,
                    )
                    results.append(created)
        return AutoOrganizeDashboardsResponse(dataset_id=dataset_id, created_or_updated=results)

    def apply_dashboard_filters(
        self,
        *,
        tenant_ctx: TenantContext,
        dashboard_id: UUID,
        payload: Any,
        correlation_id: str,
    ) -> Any:
        from app.modules.analytics.schemas import (
            DashboardFilterApplyResponse,
            FilteredWidgetResult,
        )
        from app.modules.analytics.viz import (
            build_chart_data,
            infer_column_kinds,
            normalize_chart_spec,
        )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dash = self._repo.get_dashboard(bound, dashboard_id)
            if dash is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            dataset_id = dash.dataset_id
            widgets = list(dash.widgets or [])
            project_id = dash.project_id

        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )

        df, _ = self._load_dataset_frame(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        total_rows = int(len(df))
        kinds = infer_column_kinds(df)
        available_columns: list[dict[str, Any]] = []
        for col in df.columns:
            c = str(col)
            k = kinds.get(c, "categorical")
            entry: dict[str, Any] = {"name": c, "kind": k}
            if k == "numeric":
                ser = pd.to_numeric(df[c], errors="coerce").dropna()
                if len(ser) > 0:
                    entry["min"] = float(ser.min())
                    entry["max"] = float(ser.max())
            elif k in ("categorical", "datetime"):
                vals = [str(v) for v in df[c].dropna().astype(str).unique()[:30]]
                entry["values"] = vals
            available_columns.append(entry)

        invalid_fields: list[str] = []
        shared_mask = pd.Series(True, index=df.index)
        active_filter_count = 0

        if payload.date_column and (payload.date_from or payload.date_to):
            if payload.date_column not in df.columns:
                invalid_fields.append(payload.date_column)
            else:
                dt = pd.to_datetime(df[payload.date_column], errors="coerce")
                if payload.date_from:
                    active_filter_count += 1
                    shared_mask &= dt >= pd.to_datetime(payload.date_from, errors="coerce")
                if payload.date_to:
                    active_filter_count += 1
                    shared_mask &= dt <= pd.to_datetime(payload.date_to, errors="coerce")

        for col_name, allowed_vals in (payload.categorical or {}).items():
            if not allowed_vals:
                continue
            if col_name not in df.columns:
                invalid_fields.append(col_name)
                continue
            active_filter_count += 1
            shared_mask &= df[col_name].astype(str).isin([str(v) for v in allowed_vals])

        for col_name, rng in (payload.numeric_ranges or {}).items():
            if rng.min is None and rng.max is None:
                continue
            if col_name not in df.columns:
                invalid_fields.append(col_name)
                continue
            num_s = pd.to_numeric(df[col_name], errors="coerce")
            if rng.min is not None:
                active_filter_count += 1
                shared_mask &= num_s >= float(rng.min)
            if rng.max is not None:
                active_filter_count += 1
                shared_mask &= num_s <= float(rng.max)

        if payload.department:
            dept_col = next(
                (
                    c
                    for c in df.columns
                    if str(c).lower() in ("department", "dept", "category", "sector", "region")
                ),
                None,
            )
            if dept_col is not None:
                active_filter_count += 1
                shared_mask &= df[dept_col].astype(str) == payload.department

        shared_df = df[shared_mask]
        matched_rows = int(len(shared_df))

        widget_results: dict[str, FilteredWidgetResult] = {}
        for idx, w in enumerate(widgets):
            if not isinstance(w, dict):
                continue
            wid = str(w.get("id") or f"index-{idx}")
            spec = normalize_chart_spec(w.get("spec") or w.get("native") or w)
            if spec is None:
                continue

            w_df = shared_df
            skipped: list[str] = []
            w_flt = (payload.widget_filters or {}).get(wid) or {}
            if isinstance(w_flt, dict):
                w_mask = pd.Series(True, index=w_df.index)
                for fc, fv in w_flt.items():
                    if fc not in w_df.columns:
                        skipped.append(fc)
                        continue
                    if isinstance(fv, list) and fv:
                        w_mask &= w_df[fc].astype(str).isin([str(x) for x in fv])
                w_df = w_df[w_mask]

            if len(w_df) == 0:
                widget_results[wid] = FilteredWidgetResult(
                    widget_id=wid,
                    matched_rows=0,
                    data=None,
                    skipped_filters=skipped,
                    empty=True,
                )
                continue

            try:
                chart_data = build_chart_data(w_df, spec)
                widget_results[wid] = FilteredWidgetResult(
                    widget_id=wid,
                    matched_rows=int(len(w_df)),
                    data=chart_data.model_dump(mode="json"),
                    skipped_filters=skipped,
                    empty=False,
                )
            except Exception:
                widget_results[wid] = FilteredWidgetResult(
                    widget_id=wid,
                    matched_rows=int(len(w_df)),
                    data=None,
                    skipped_filters=skipped,
                    empty=True,
                )

        if payload.persist_to_dashboard:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                self._repo.update_dashboard(
                    bound,
                    dashboard_id=dashboard_id,
                    title=None,
                    description=None,
                    widgets=None,
                    filter_config=payload.model_dump(mode="json", exclude={"persist_to_dashboard"}),
                )

        return DashboardFilterApplyResponse(
            dashboard_id=dashboard_id,
            dataset_id=dataset_id,
            total_rows=total_rows,
            matched_rows=matched_rows,
            active_filter_count=active_filter_count,
            invalid_fields=sorted(set(invalid_fields)),
            available_columns=available_columns,
            widgets=widget_results,
        )

    def delete_dashboard_widget(
        self,
        *,
        tenant_ctx: TenantContext,
        dashboard_id: UUID,
        widget_id: str,
        correlation_id: str,
    ) -> DashboardRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            existing = self._repo.get_dashboard(bound, dashboard_id)
            if existing is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            project_id = existing.project_id
            created_by = existing.created_by
        self._authorize_owned_mutation(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            created_by=created_by,
            resource_type="dashboard_widget",
            resource_id=f"{dashboard_id}:{widget_id}",
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_dashboard(bound, dashboard_id, for_update=True)
            if row is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            widgets = list(row.widgets or [])
            idx = next(
                (
                    i
                    for i, w in enumerate(widgets)
                    if str(w.get("id")) == widget_id
                    or (w.get("asset_id") and str(w.get("asset_id")) == widget_id)
                ),
                None,
            )
            if idx is None and widget_id.startswith("index-"):
                try:
                    pos = int(widget_id.removeprefix("index-"))
                except ValueError:
                    pos = -1
                if 0 <= pos < len(widgets) and not widgets[pos].get("id"):
                    idx = pos
            if idx is None:
                in_history = any(
                    isinstance(hw, dict)
                    and (
                        str(hw.get("id")) == widget_id
                        or (hw.get("asset_id") and str(hw.get("asset_id")) == widget_id)
                    )
                    for hv in (row.version_history or [])
                    if isinstance(hv, dict)
                    for hw in (hv.get("widgets") or [])
                )
                if in_history:
                    raise DatasetServiceError(
                        409, "Dashboard widget was already removed in a previous version."
                    )
                raise DatasetServiceError(404, "Dashboard widget not found.")
            removed = widgets.pop(idx)
            updated = self._repo.update_dashboard(
                bound,
                dashboard_id=dashboard_id,
                title=None,
                description=None,
                widgets=widgets,
                state=None,
            )
            assert updated is not None
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dashboard.widget_deleted",
                    resource_type="dashboard",
                    resource_id=str(dashboard_id),
                    metadata={
                        "project_id": str(project_id),
                        "widget_id": widget_id,
                        "widget_kind": str(removed.get("kind") or "chart"),
                        "widget_title": str(removed.get("title") or "")[:200],
                        "remaining_widgets": len(widgets),
                    },
                    correlation_id=correlation_id,
                ),
            )
            return updated

    def delete_final_report(
        self,
        *,
        tenant_ctx: TenantContext,
        report_id: UUID,
        correlation_id: str,
    ) -> None:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            if row is None:
                raise DatasetServiceError(404, "Report not found.")
            project_id = row.project_id
            created_by = row.created_by
        self._authorize_owned_mutation(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            created_by=created_by,
            resource_type="report",
            resource_id=str(report_id),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_final_report(bound, report_id)
            if row is None:
                raise DatasetServiceError(404, "Report not found.")
            meta = {
                "project_id": str(project_id),
                "dataset_id": str(row.dataset_id),
                "title": row.title,
                "version_number": row.version_number,
            }
            self._repo.delete_final_report_row(bound, row)
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="report.deleted",
                    resource_type="report",
                    resource_id=str(report_id),
                    metadata=meta,
                    correlation_id=correlation_id,
                ),
            )

    # ------------------------------------------------------------------
    # Intelligent Chart Publishing, Multi-Dashboards & Shared Filtering
    # ------------------------------------------------------------------

    @staticmethod
    def _chart_signature(raw: dict[str, Any]) -> tuple[str, ...]:
        inner = raw.get("spec") if isinstance(raw.get("spec"), dict) else raw
        if not isinstance(inner, dict):
            return ("", "", "", "", "")
        return (
            str(inner.get("chart_type") or raw.get("chart_type") or "").strip().lower(),
            str(inner.get("x_field") or "").strip(),
            str(inner.get("y_field") or "").strip(),
            str(inner.get("series_field") or "").strip(),
            str(inner.get("aggregation") or "sum").strip().lower(),
        )

    def publish_chart_to_dashboard(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: Any,
        correlation_id: str,
    ) -> Any:
        from uuid import uuid4
        from app.modules.analytics.schemas import PublishChartToDashboardResponse

        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )

        category_titles = {
            "general": "General Overview Dashboard",
            "data_quality": "Data Quality Dashboard",
            "financial": "Financial Analytics Dashboard",
            "performance_kpi": "Performance & KPI Dashboard",
            "operational": "Operational Dashboard",
            "project_specific": "Project Analytics Dashboard",
        }

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            if ds is None:
                raise DatasetServiceError(404, "Dataset not found.")

            target_dash = None
            created_new = False
            if payload.dashboard_id is not None:
                target_dash = self._repo.get_dashboard(bound, payload.dashboard_id, for_update=True)
                if target_dash is None or target_dash.project_id != ds.project_id:
                    raise DatasetServiceError(404, "Target dashboard not found.")
            elif payload.create_dashboard_title:
                created_new = True
                target_dash = self._repo.create_dashboard(
                    bound,
                    project_id=ds.project_id,
                    dataset_id=dataset_id,
                    title=payload.create_dashboard_title,
                    description=None,
                    widgets=[],
                    created_by=tenant_ctx.user_id,
                    state="user_customized",
                    category=payload.category,
                )
            else:
                existing_list = [
                    d
                    for d in self._repo.list_dashboards(bound, ds.project_id)
                    if d.dataset_id == dataset_id
                    and not (
                        isinstance(d.ai_proposal_snapshot, list)
                        and len(d.ai_proposal_snapshot) == 1
                        and isinstance(d.ai_proposal_snapshot[0], dict)
                        and d.ai_proposal_snapshot[0].get("kind") == "chart_library"
                    )
                ]
                match_cat = next(
                    (d for d in existing_list if getattr(d, "category", "general") == payload.category),
                    None,
                )
                if match_cat is not None:
                    target_dash = self._repo.get_dashboard(bound, match_cat.id, for_update=True)
                else:
                    created_new = True
                    target_dash = self._repo.create_dashboard(
                        bound,
                        project_id=ds.project_id,
                        dataset_id=dataset_id,
                        title=category_titles.get(payload.category, "General Overview Dashboard"),
                        description=None,
                        widgets=[],
                        created_by=tenant_ctx.user_id,
                        state="user_customized",
                        category=payload.category,
                    )

            assert target_dash is not None
            widgets = list(target_dash.widgets or [])
            sig = self._chart_signature(payload.spec)
            match_idx: int | None = None
            for i, w in enumerate(widgets):
                if not isinstance(w, dict):
                    continue
                if payload.chart_id and (
                    str(w.get("chart_id") or "") == payload.chart_id
                    or str(w.get("id") or "") == payload.chart_id
                ):
                    match_idx = i
                    break
                if any(sig) and self._chart_signature(w) == sig:
                    match_idx = i
                    break

            if match_idx is not None and not payload.update_if_exists:
                raise DatasetServiceError(
                    409,
                    "This chart is already published on the selected dashboard.",
                )

            widget_id = (
                str(widgets[match_idx].get("id") or uuid4())
                if match_idx is not None
                else str(uuid4())
            )
            spec_obj = payload.spec
            is_native = isinstance(spec_obj, dict) and (
                spec_obj.get("mizan_chart") == 1
                or isinstance(spec_obj.get("spec"), dict)
                or spec_obj.get("chart_type") is not None
            )
            new_widget = {
                "id": widget_id,
                "kind": "native_chart" if is_native else "plotly",
                "title": payload.title.strip(),
                "source": payload.source,
                "size": payload.size,
                "col_span": payload.col_span,
                "chart_id": payload.chart_id,
                "spec": spec_obj,
                "approved": True,
            }

            if match_idx is not None:
                widgets[match_idx] = new_widget
                action = "updated_existing"
            else:
                widgets.append(new_widget)
                action = "created_dashboard_and_published" if created_new else "published"

            updated_dash = self._repo.update_dashboard(
                bound,
                dashboard_id=target_dash.id,
                title=None,
                description=None,
                widgets=widgets,
                state="published" if target_dash.state == "published" else "user_customized",
            )
            assert updated_dash is not None
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dashboard.chart_published",
                    resource_type="dashboard",
                    resource_id=str(updated_dash.id),
                    metadata={
                        "dataset_id": str(dataset_id),
                        "widget_id": widget_id,
                        "action": action,
                    },
                    correlation_id=correlation_id,
                ),
            )
            return PublishChartToDashboardResponse(
                dashboard=updated_dash,
                widget_id=widget_id,
                action=action,  # type: ignore[arg-type]
            )

    def suggest_multi_dashboards(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> Any:
        from uuid import uuid4
        from app.modules.analytics.schemas import (
            MultiDashboardSuggestionItem,
            MultiDashboardSuggestionsResponse,
        )

        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        df, _ = self._load_dataset_frame(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        cols = [str(c) for c in df.columns]
        lower_map = {c.lower(): c for c in cols}
        num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
        cat_cols = [c for c in cols if c not in num_cols and df[c].nunique(dropna=True) <= 40]
        date_cols = [
            c
            for c in cols
            if "date" in c.lower() or "time" in c.lower() or "month" in c.lower() or "year" in c.lower()
        ]

        fin_keywords = ("rev", "sales", "amount", "price", "cost", "profit", "portfolio", "value", "balance", "margin")
        fin_nums = [c for c in num_cols if any(k in c.lower() for k in fin_keywords)]
        op_cats = [c for c in cat_cols if any(k in c.lower() for k in ("region", "channel", "dept", "department", "branch", "status", "category", "sector"))]

        suggestions: list[MultiDashboardSuggestionItem] = []

        # 1. General Executive Summary Dashboard (always concise, not overloaded)
        gen_widgets: list[dict[str, Any]] = [
            {
                "id": str(uuid4()),
                "kind": "kpi",
                "title": "Dataset Coverage",
                "value": f"{len(df):,} rows · {len(cols)} cols",
                "source": "ai_generated",
                "col_span": 1,
            }
        ]
        if num_cols and (cat_cols or date_cols):
            xf = date_cols[0] if date_cols else cat_cols[0]
            yf = fin_nums[0] if fin_nums else num_cols[0]
            gen_widgets.append(
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"{yf} by {xf}",
                    "source": "ai_generated",
                    "col_span": 2,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "line" if date_cols and xf == date_cols[0] else "bar",
                            "x_field": xf,
                            "y_field": yf,
                            "aggregation": "sum",
                            "title": f"{yf} by {xf}",
                        },
                    },
                }
            )
        suggestions.append(
            MultiDashboardSuggestionItem(
                category="general",
                title="General Executive Dashboard",
                title_ar="اللوحة العامة التنفيذية",
                description="High-level KPIs, main analytical trends, and navigation links to specialized dashboards.",
                description_ar="المؤشرات الرئيسية والاتجاهات العامة وروابط اللوحات المتخصصة دون ازدحام.",
                reason="Keeps the executive overview focused on top-level metrics.",
                reason_ar="تحافظ على وضوح النظرة العامة بالتركيز على أهم المؤشرات فقط.",
                widget_count=len(gen_widgets),
                sample_titles=[str(w["title"]) for w in gen_widgets],
                widgets=gen_widgets,
            )
        )

        # 2. Data Quality Dashboard
        null_counts = {c: int(df[c].isna().sum()) for c in cols if int(df[c].isna().sum()) > 0}
        dup_count = int(df.duplicated().sum())
        dq_widgets: list[dict[str, Any]] = [
            {
                "id": str(uuid4()),
                "kind": "kpi",
                "title": "Completeness & Duplicates",
                "value": f"{sum(null_counts.values()):,} nulls · {dup_count:,} duplicates",
                "source": "ai_generated",
                "col_span": 1,
            }
        ]
        if num_cols:
            dq_widgets.append(
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"Distribution & Outliers: {num_cols[0]}",
                    "source": "ai_generated",
                    "col_span": 1,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "histogram",
                            "x_field": num_cols[0],
                            "bins": 10,
                            "title": f"Distribution of {num_cols[0]}",
                        },
                    },
                }
            )
        if null_counts or num_cols:
            suggestions.append(
                MultiDashboardSuggestionItem(
                    category="data_quality",
                    title="Data Quality Dashboard",
                    title_ar="لوحة جودة البيانات",
                    description="Tracks missing values, duplicate rows, and distribution outliers.",
                    description_ar="تتابع القيم المفقودة والسجلات المكررة والقيم الشاذة.",
                    reason=f"Detected {len(null_counts)} columns with nulls and {dup_count} duplicate rows."
                    if null_counts or dup_count
                    else "Provides distribution and quality baselines for numeric columns.",
                    reason_ar=f"تم رصد {len(null_counts)} أعمدة بها قيم مفقودة و{dup_count} سجل مكرر."
                    if null_counts or dup_count
                    else "توفر خط أساس لجودة وتوزيع الأعمدة الرقمية.",
                    widget_count=len(dq_widgets),
                    sample_titles=[str(w["title"]) for w in dq_widgets],
                    widgets=dq_widgets,
                )
            )

        # 3. Financial Analytics Dashboard (only if financial columns exist)
        if fin_nums:
            fin_widgets: list[dict[str, Any]] = []
            for yf in fin_nums[:2]:
                xf = date_cols[0] if date_cols else (cat_cols[0] if cat_cols else cols[0])
                fin_widgets.append(
                    {
                        "id": str(uuid4()),
                        "kind": "native_chart",
                        "title": f"{yf} by {xf}",
                        "source": "ai_generated",
                        "col_span": 1,
                        "spec": {
                            "mizan_chart": 1,
                            "spec": {
                                "chart_type": "area" if xf in date_cols else "bar",
                                "x_field": xf,
                                "y_field": yf,
                                "aggregation": "sum",
                                "title": f"{yf} by {xf}",
                            },
                        },
                    }
                )
            suggestions.append(
                MultiDashboardSuggestionItem(
                    category="financial",
                    title="Financial Analytics Dashboard",
                    title_ar="لوحة التحليلات المالية",
                    description="Dedicated view for financial metrics, portfolio value, revenue, and cost trends.",
                    description_ar="لوحة مخصصة للمؤشرات المالية والإيرادات والمحافظ والتكاليف.",
                    reason=f"Detected financial columns: {', '.join(fin_nums[:4])}.",
                    reason_ar=f"تم اكتشاف أعمدة مالية: {', '.join(fin_nums[:4])}.",
                    widget_count=len(fin_widgets),
                    sample_titles=[str(w["title"]) for w in fin_widgets],
                    widgets=fin_widgets,
                )
            )

        # 4. Operational Dashboard (only if operational dimensions exist)
        if (op_cats or cat_cols) and num_cols:
            dim = op_cats[0] if op_cats else cat_cols[0]
            metric = num_cols[0]
            op_widgets: list[dict[str, Any]] = [
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"{metric} Breakdown by {dim}",
                    "source": "ai_generated",
                    "col_span": 1,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "horizontal_bar",
                            "x_field": dim,
                            "y_field": metric,
                            "aggregation": "sum",
                            "title": f"{metric} by {dim}",
                        },
                    },
                },
                {
                    "id": str(uuid4()),
                    "kind": "native_chart",
                    "title": f"{dim} Share",
                    "source": "ai_generated",
                    "col_span": 1,
                    "spec": {
                        "mizan_chart": 1,
                        "spec": {
                            "chart_type": "donut",
                            "x_field": dim,
                            "aggregation": "count",
                            "title": f"{dim} Share",
                        },
                    },
                },
            ]
            suggestions.append(
                MultiDashboardSuggestionItem(
                    category="operational",
                    title="Operational Breakdown Dashboard",
                    title_ar="لوحة الأداء التشغيلي",
                    description="Compares segments, regions, channels, and operational activity.",
                    description_ar="تقارن الأداء حسب الأقسام والمناطق والقنوات التشغيلية.",
                    reason=f"Detected operational dimension '{dim}' alongside numeric metrics.",
                    reason_ar=f"تم اكتشاف بُعد تشغيلي '{dim}' مع مقاييس رقمية.",
                    widget_count=len(op_widgets),
                    sample_titles=[str(w["title"]) for w in op_widgets],
                    widgets=op_widgets,
                )
            )

        return MultiDashboardSuggestionsResponse(dataset_id=dataset_id, suggestions=suggestions)

    def auto_organize_dashboards(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        categories: list[str] | None,
        correlation_id: str,
    ) -> Any:
        from app.modules.analytics.schemas import AutoOrganizeDashboardsResponse

        sug = self.suggest_multi_dashboards(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, correlation_id=correlation_id
        )
        selected = [
            s for s in sug.suggestions if not categories or s.category in categories
        ]
        results: list[DashboardRead] = []
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert ds is not None
            existing = [
                d
                for d in self._repo.list_dashboards(bound, ds.project_id)
                if d.dataset_id == dataset_id
                and not (
                    isinstance(d.ai_proposal_snapshot, list)
                    and len(d.ai_proposal_snapshot) == 1
                    and isinstance(d.ai_proposal_snapshot[0], dict)
                    and d.ai_proposal_snapshot[0].get("kind") == "chart_library"
                )
            ]
            for s in selected:
                found = next(
                    (d for d in existing if getattr(d, "category", "general") == s.category),
                    None,
                )
                if found is not None:
                    updated = self._repo.update_dashboard(
                        bound,
                        dashboard_id=found.id,
                        title=None,
                        description=s.description,
                        widgets=s.widgets if not found.widgets else None,
                        state=None,
                        category=s.category,
                    )
                    if updated is not None:
                        results.append(updated)
                else:
                    created = self._repo.create_dashboard(
                        bound,
                        project_id=ds.project_id,
                        dataset_id=dataset_id,
                        title=s.title,
                        description=s.description,
                        widgets=s.widgets,
                        created_by=tenant_ctx.user_id,
                        state="ai_suggested",
                        category=s.category,
                    )
                    results.append(created)
        return AutoOrganizeDashboardsResponse(dataset_id=dataset_id, created_or_updated=results)

    def apply_dashboard_filters(
        self,
        *,
        tenant_ctx: TenantContext,
        dashboard_id: UUID,
        payload: Any,
        correlation_id: str,
    ) -> Any:
        from app.modules.analytics.schemas import (
            DashboardFilterApplyResponse,
            FilteredWidgetResult,
        )
        from app.modules.analytics.viz import (
            build_chart_data,
            infer_column_kinds,
            normalize_chart_spec,
        )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dash = self._repo.get_dashboard(bound, dashboard_id)
            if dash is None:
                raise DatasetServiceError(404, "Dashboard not found.")
            dataset_id = dash.dataset_id
            widgets = list(dash.widgets or [])
            project_id = dash.project_id

        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )

        df, _ = self._load_dataset_frame(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        total_rows = int(len(df))
        kinds = infer_column_kinds(df)
        available_columns: list[dict[str, Any]] = []
        for col in df.columns:
            c = str(col)
            k = kinds.get(c, "categorical")
            entry: dict[str, Any] = {"name": c, "kind": k}
            if k == "numeric":
                ser = pd.to_numeric(df[c], errors="coerce").dropna()
                if len(ser) > 0:
                    entry["min"] = float(ser.min())
                    entry["max"] = float(ser.max())
            elif k in ("categorical", "datetime"):
                vals = [str(v) for v in df[c].dropna().astype(str).unique()[:30]]
                entry["values"] = vals
            available_columns.append(entry)

        invalid_fields: list[str] = []
        shared_mask = pd.Series(True, index=df.index)
        active_filter_count = 0

        if payload.date_column and (payload.date_from or payload.date_to):
            if payload.date_column not in df.columns:
                invalid_fields.append(payload.date_column)
            else:
                dt = pd.to_datetime(df[payload.date_column], errors="coerce")
                if payload.date_from:
                    active_filter_count += 1
                    shared_mask &= dt >= pd.to_datetime(payload.date_from, errors="coerce")
                if payload.date_to:
                    active_filter_count += 1
                    shared_mask &= dt <= pd.to_datetime(payload.date_to, errors="coerce")

        for col_name, allowed_vals in (payload.categorical or {}).items():
            if not allowed_vals:
                continue
            if col_name not in df.columns:
                invalid_fields.append(col_name)
                continue
            active_filter_count += 1
            shared_mask &= df[col_name].astype(str).isin([str(v) for v in allowed_vals])

        for col_name, rng in (payload.numeric_ranges or {}).items():
            if rng.min is None and rng.max is None:
                continue
            if col_name not in df.columns:
                invalid_fields.append(col_name)
                continue
            num_s = pd.to_numeric(df[col_name], errors="coerce")
            if rng.min is not None:
                active_filter_count += 1
                shared_mask &= num_s >= float(rng.min)
            if rng.max is not None:
                active_filter_count += 1
                shared_mask &= num_s <= float(rng.max)

        if payload.department:
            dept_col = next(
                (
                    c
                    for c in df.columns
                    if str(c).lower() in ("department", "dept", "category", "sector", "region")
                ),
                None,
            )
            if dept_col is not None:
                active_filter_count += 1
                shared_mask &= df[dept_col].astype(str) == payload.department

        shared_df = df[shared_mask]
        matched_rows = int(len(shared_df))

        widget_results: dict[str, FilteredWidgetResult] = {}
        for idx, w in enumerate(widgets):
            if not isinstance(w, dict):
                continue
            wid = str(w.get("id") or f"index-{idx}")
            spec = normalize_chart_spec(w.get("spec") or w.get("native") or w)
            if spec is None:
                continue

            w_df = shared_df
            skipped: list[str] = []
            w_flt = (payload.widget_filters or {}).get(wid) or {}
            if isinstance(w_flt, dict):
                w_mask = pd.Series(True, index=w_df.index)
                for fc, fv in w_flt.items():
                    if fc not in w_df.columns:
                        skipped.append(fc)
                        continue
                    if isinstance(fv, list) and fv:
                        w_mask &= w_df[fc].astype(str).isin([str(x) for x in fv])
                w_df = w_df[w_mask]

            if len(w_df) == 0:
                widget_results[wid] = FilteredWidgetResult(
                    widget_id=wid,
                    matched_rows=0,
                    data=None,
                    skipped_filters=skipped,
                    empty=True,
                )
                continue

            try:
                chart_data = build_chart_data(w_df, spec)
                widget_results[wid] = FilteredWidgetResult(
                    widget_id=wid,
                    matched_rows=int(len(w_df)),
                    data=chart_data.model_dump(mode="json"),
                    skipped_filters=skipped,
                    empty=False,
                )
            except Exception:
                widget_results[wid] = FilteredWidgetResult(
                    widget_id=wid,
                    matched_rows=int(len(w_df)),
                    data=None,
                    skipped_filters=skipped,
                    empty=True,
                )

        if payload.persist_to_dashboard:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                self._repo.update_dashboard(
                    bound,
                    dashboard_id=dashboard_id,
                    title=None,
                    description=None,
                    widgets=None,
                    filter_config=payload.model_dump(mode="json", exclude={"persist_to_dashboard"}),
                )

        return DashboardFilterApplyResponse(
            dashboard_id=dashboard_id,
            dataset_id=dataset_id,
            total_rows=total_rows,
            matched_rows=matched_rows,
            active_filter_count=active_filter_count,
            invalid_fields=sorted(set(invalid_fields)),
            available_columns=available_columns,
            widgets=widget_results,
        )
