"""Persistent 12-stage Workflow Orchestration, Execution Modes, Data Sources & KPIs."""

import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.interfaces import ObjectStorageAdapter
from app.db.session import tenant_scoped_transaction
from app.modules.agents.orchestrator import Phase3MultiAgentOrchestrator
from app.modules.agents.service import AgentOrchestrationService
from app.modules.analytics.service import AnalyticsWorkbenchService
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.eda.advisor import evaluate_feature_suitability
from app.modules.eda.service import EdaService
from app.core.sanitization import sanitize_jsonb_value
from app.modules.preprocessing.engine import parse_dataset_bytes
from app.modules.sources.models import DataLineageEdgeModel
from app.modules.preprocessing.models import (
    PreprocessingOperationLogModel,
    PreprocessingRecommendationModel,
)
from app.modules.projects.schemas import DatasetMetadataCreate, DatasetVersionCreate
from app.modules.projects.service import DatasetServiceError, ProjectDatasetService
from app.modules.storage.validation import build_dataset_object_key
from app.modules.tenants.schemas import TenantContext
from app.modules.workflows.kpi_engine import (
    compute_kpi_value,
    discover_domain_kpis,
    read_csv_bytes_safely,
)
from app.modules.workflows.models import KpiDefinitionModel, WorkflowRunModel, WorkflowStageModel
from app.modules.workflows.repository import WorkflowRepository
from app.modules.workflows.schemas import (
    DataSourceIngestRequest,
    DataSourcePreviewResponse,
    KpiCreateRequest,
    KpiDefinitionRead,
    KpiUpdateRequest,
    StageActionRequest,
    WorkflowCheckpointSaveRequest,
    WorkflowClassificationOverrideRequest,
    WorkflowModeSwitchRequest,
    WorkflowRecoveryResponse,
    WorkflowRunCreateRequest,
    WorkflowRunRead,
    WorkflowStageRead,
)
from app.modules.workflows.sources import (
    classify_dataset_domain,
    ingest_json_text,
    ingest_rest_api,
    ingest_safe_sqlite_query,
)

# Stage dependencies: stage_number -> prerequisite stage numbers that cannot be skipped if downstream runs
_STAGE_PREREQS: dict[int, tuple[int, ...]] = {
    1: (),
    2: (1,),
    3: (2,),
    4: (2, 3),
    5: (2,),
    6: (2,),
    7: (2, 3),
    8: (3, 7),
    9: (3,),
    10: (3,),
    11: (9, 10),
    12: (3,),
}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class WorkflowService:
    """Orchestrates 12-stage workflows across Autonomous, Guided, and Manual modes."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        storage_adapter: ObjectStorageAdapter,
        project_service: ProjectDatasetService,
        eda_service: EdaService,
        agent_service: AgentOrchestrationService,
        workbench_service: AnalyticsWorkbenchService,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage_adapter
        self._project_service = project_service
        self._eda_service = eda_service
        self._agent_service = agent_service
        self._workbench = workbench_service
        self._p3_orchestrator = Phase3MultiAgentOrchestrator(settings=agent_service._settings)
        self._repo = WorkflowRepository()
        self._audit = AuditRepository()

    def _to_run_read(
        self, run: WorkflowRunModel, stages: list[WorkflowStageModel]
    ) -> WorkflowRunRead:
        done_count = sum(1 for s in stages if s.status in ("completed", "skipped"))
        progress = round((done_count / 12) * 100)
        return WorkflowRunRead(
            id=run.id,
            tenant_id=run.tenant_id,
            workspace_id=run.workspace_id,
            project_id=run.project_id,
            dataset_id=run.dataset_id,
            execution_mode=run.execution_mode,
            status=run.status,
            business_context=run.business_context,
            custom_context_label=run.custom_context_label,
            detected_classification=run.detected_classification,
            classification_override=run.classification_override,
            source_type=run.source_type,
            current_stage_number=run.current_stage_number,
            progress_percent=progress,
            policy_config=run.policy_config or {},
            recovery_checkpoint=run.recovery_checkpoint or {},
            last_checkpoint_at=run.last_checkpoint_at,
            stages=[WorkflowStageRead.model_validate(s) for s in stages],
            created_by=run.created_by,
            created_at=run.created_at,
            updated_at=run.updated_at,
        )

    def create_workflow_run(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: WorkflowRunCreateRequest,
        correlation_id: str,
    ) -> WorkflowRunRead:
        workspace_id, _ = self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        if payload.dataset_id is not None:
            self._project_service._require_dataset_access(
                tenant_ctx=tenant_ctx,
                dataset_id=payload.dataset_id,
                allowed_roles=("owner", "admin", "analyst"),
                correlation_id=correlation_id,
            )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run, stages = self._repo.create_workflow_run(
                bound.session,
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=workspace_id,
                project_id=project_id,
                dataset_id=payload.dataset_id,
                execution_mode=payload.execution_mode,
                business_context=payload.business_context,
                custom_context_label=payload.custom_context_label,
                source_type=payload.source_type,
                created_by=tenant_ctx.user_id,
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="workflow.created",
                    resource_type="workflow_run",
                    resource_id=str(run.id),
                    metadata={
                        "project_id": str(project_id),
                        "execution_mode": payload.execution_mode,
                        "business_context": payload.business_context,
                    },
                    correlation_id=correlation_id,
                ),
            )
            return self._to_run_read(run, stages)

    def list_project_workflows(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        correlation_id: str,
    ) -> list[WorkflowRunRead]:
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            runs = self._repo.list_project_workflow_runs(bound.session, project_id)
            return [self._to_run_read(r, self._repo.list_stages(bound.session, r.id)) for r in runs]

    def get_workflow_run(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        correlation_id: str,
    ) -> WorkflowRunRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            if run is None:
                raise DatasetServiceError(404, "Workflow run not found.")
            project_id = run.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            assert run is not None
            stages = self._repo.list_stages(bound.session, run.id)
            return self._to_run_read(run, stages)

    def switch_mode(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        payload: WorkflowModeSwitchRequest,
        correlation_id: str,
    ) -> WorkflowRunRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            if run is None:
                raise DatasetServiceError(404, "Workflow run not found.")
            project_id = run.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            assert run is not None
            prev_mode = run.execution_mode
            run.execution_mode = payload.execution_mode
            if payload.action == "pause":
                run.status = "paused"
            elif payload.action == "resume" and run.status == "paused":
                run.status = "idle"
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action=f"workflow.{payload.action}",
                    resource_type="workflow_run",
                    resource_id=str(run.id),
                    metadata={
                        "previous_mode": prev_mode,
                        "new_mode": payload.execution_mode,
                        "status": run.status,
                    },
                    correlation_id=correlation_id,
                ),
            )
            stages = self._repo.list_stages(bound.session, run.id)
            return self._to_run_read(run, stages)

    def override_classification(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        payload: WorkflowClassificationOverrideRequest,
        correlation_id: str,
    ) -> WorkflowRunRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            if run is None:
                raise DatasetServiceError(404, "Workflow run not found.")
            project_id = run.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            assert run is not None
            run.business_context = payload.business_context
            run.custom_context_label = payload.custom_context_label
            run.classification_override = (
                payload.classification_override or payload.business_context
            )
            stages = self._repo.list_stages(bound.session, run.id)
            return self._to_run_read(run, stages)

    def ingest_data_source(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        payload: DataSourceIngestRequest,
        correlation_id: str,
    ) -> DataSourcePreviewResponse:
        workspace_id, _ = self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        try:
            if payload.source_type == "json":
                if not payload.json_payload:
                    raise ValueError("json_payload is required for JSON ingestion.")
                csv_bytes = ingest_json_text(payload.json_payload)
            elif payload.source_type == "sql":
                if not payload.sql_query:
                    raise ValueError("sql_query is required for SQL ingestion.")
                csv_bytes = ingest_safe_sqlite_query(payload.sql_query, payload.sqlite_sample_data)
            elif payload.source_type == "rest_api":
                if not payload.rest_api_url:
                    raise ValueError("rest_api_url is required for REST API ingestion.")
                csv_bytes = ingest_rest_api(payload.rest_api_url)
            else:
                raise ValueError(f"Unsupported source_type '{payload.source_type}'.")
        except Exception as exc:
            raise DatasetServiceError(422, f"Source ingestion failed: {exc}") from exc

        frame = read_csv_bytes_safely(csv_bytes)
        columns = [str(c) for c in frame.columns]
        domain, confidence = classify_dataset_domain(columns)
        checksum = hashlib.sha256(csv_bytes).hexdigest()
        version_id = uuid4()

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.create_dataset_metadata(
                bound,
                DatasetMetadataCreate(
                    project_id=project_id,
                    name=payload.name,
                    source_type="csv",
                    schema_metadata={
                        "connector_type": payload.source_type,
                        "business_context": payload.business_context,
                        "detected_classification": domain,
                    },
                    status="ready",
                ),
            )
            storage_key = build_dataset_object_key(
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=workspace_id,
                project_id=project_id,
                dataset_id=ds.id,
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
                    dataset_id=ds.id,
                    version_number=1,
                    storage_key=storage_key,
                    content_type="text/csv",
                    byte_size=len(csv_bytes),
                    sha256_checksum=checksum,
                    created_by=tenant_ctx.user_id,
                ),
            )
            ds_row = self._project_service._repo.get_dataset_model(bound, ds.id)
            assert ds_row is not None
            ds_row.storage_key = storage_key
            ds_row.original_filename = f"{payload.name}.csv"
            ds_row.content_type = "text/csv"
            ds_row.byte_size = len(csv_bytes)
            ds_row.sha256_checksum = checksum
            ds_row.current_version_number = 1
            ds_row.status = "ready"
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.source_ingested",
                    resource_type="dataset",
                    resource_id=str(ds.id),
                    metadata={"connector": payload.source_type, "domain": domain},
                    correlation_id=correlation_id,
                ),
            )

        preview_rows = (
            frame.head(10).where(pd.notnull(frame.head(10)), None).to_dict(orient="records")
        )
        return DataSourcePreviewResponse(
            dataset_id=ds.id,
            source_type=payload.source_type,
            detected_classification=domain,
            classification_confidence=confidence,
            columns=columns,
            preview_rows=preview_rows,
            row_count=int(len(frame)),
        )

    def _build_stage_recommendation(
        self, stage_num: int, run: WorkflowRunModel
    ) -> list[dict[str, Any]]:
        recs: dict[int, dict[str, Any]] = {
            1: {
                "title": "Confirm Data Source & Business Context",
                "rationale": f"Align pipeline metrics with '{run.business_context}' context.",
                "action": "validate_source",
            },
            2: {
                "title": "Verify Ingested Dataset Integrity",
                "rationale": "Validate SHA-256 checksum and preview rows before profiling.",
                "action": "verify_ingestion",
            },
            3: {
                "title": "Profile Schema & Classify Domain",
                "rationale": "Run sandboxed Pandas/NumPy profiling and detect domain classification.",
                "action": "run_profiling",
            },
            4: {
                "title": "Assess Nulls, Duplicates & Outliers",
                "rationale": "Quantify quality risks and PII masking coverage before transformation.",
                "action": "assess_quality",
            },
            5: {
                "title": "Clean Whitespace & Exact Duplicate Rows",
                "rationale": "Produce a clean immutable DatasetVersion without altering raw history.",
                "action": "safe_clean",
            },
            6: {
                "title": "Compute Derived Analytical Margins",
                "rationale": "Add deterministic derived fields when revenue/profit/cost columns exist.",
                "action": "derive_features",
            },
            7: {
                "title": "Run Exploratory Correlations & Distributions",
                "rationale": "Identify significant numeric relationships inside isolated sandbox.",
                "action": "run_eda",
            },
            8: {
                "title": "Synthesize Grounded Business Insights",
                "rationale": "Run CrewAI/RuleNarrator with 5% NumericGroundingGuardrail and BusinessMemory.",
                "action": "synthesize_insights",
            },
            9: {
                "title": "Discover & Compute Domain KPIs",
                "rationale": "Generate deterministic KPI formulas aligned with business context.",
                "action": "discover_kpis",
            },
            10: {
                "title": "Generate Plotly Visualizations",
                "rationale": "Select Bar/Line charts tailored to categorical and numeric columns.",
                "action": "generate_charts",
            },
            11: {
                "title": "Assemble Executive Dashboard",
                "rationale": "Combine KPI cards and Plotly charts into a saved customizable dashboard.",
                "action": "build_dashboard",
            },
            12: {
                "title": "Compile & Export Executive Report",
                "rationale": "Bundle summary, KPIs, quality findings, and recommendations for export.",
                "action": "prepare_report",
            },
        }
        return [recs[stage_num]]

    def _execute_single_stage(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        stage_num: int,
        instructions: str | None,
        correlation_id: str,
    ) -> dict[str, Any]:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            assert run is not None
            dataset_id = run.dataset_id
            project_id = run.project_id
            biz_ctx = run.classification_override or run.business_context
            source_type = run.source_type

        if stage_num >= 2 and dataset_id is None:
            raise DatasetServiceError(422, "Upload or select a dataset before running Stage 2+.")

        if stage_num == 1:
            return {"source_type": source_type, "business_context": biz_ctx, "verified": True}

        assert dataset_id is not None
        if stage_num == 2:
            grid = self._workbench.get_grid_preview(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                limit=10,
                correlation_id=correlation_id,
            )
            return {
                "dataset_id": str(dataset_id),
                "version_number": grid.version_number,
                "total_rows": grid.total_rows,
                "columns": grid.columns,
            }

        if stage_num == 3:
            prof = self._eda_service.profile_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                version_number=None,
                correlation_id=correlation_id,
            )
            cols = [c.name for c in prof.context.columns]
            domain, conf = classify_dataset_domain(cols)
            pkg, explore_out = self._p3_orchestrator.run_initial_parallel_understanding(
                workflow_id=str(run_id),
                tenant_id=str(tenant_ctx.tenant_id),
                workspace_id=None,
                project_id=str(dataset_id),
                dataset_id=str(dataset_id),
                dataset_version=prof.version_number,
                business_objective=domain,
                context=prof.context,
                correlation_id=correlation_id,
            )
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                run_row = self._repo.get_workflow_run(bound.session, run_id)
                if run_row is not None:
                    run_row.detected_classification = domain
            return {
                "row_count": prof.context.row_count,
                "column_count": prof.context.column_count,
                "detected_classification": domain,
                "confidence": conf,
                "context_package_id": pkg.package_id,
                "agent_trace": self._p3_orchestrator.build_stage_trace_summary(
                    stage_number=3,
                    agent_outputs=[pkg.data_understanding, pkg.domain_research, explore_out],
                ),
            }

        if stage_num == 4:
            prof = self._eda_service.profile_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                version_number=None,
                correlation_id=correlation_id,
            )
            advisor = evaluate_feature_suitability(prof.context)
            return {
                "duplicate_rows": prof.context.duplicate_row_count,
                "masked_columns": [p.column for p in prof.context.pii_summary],
                "quality_findings": [
                    f.model_dump(mode="json") for f in prof.context.quality_warnings
                ],
                "eda_summary": {
                    "row_count": prof.context.row_count,
                    "column_count": prof.context.column_count,
                    "correlations_count": len(prof.context.numeric_correlations),
                    "kpi_candidates_count": len(prof.context.kpi_candidates),
                },
                "feature_advisor": advisor.model_dump(mode="json"),
            }

        if stage_num == 5:
            loaded = self._eda_service.load_verified_dataset_bytes(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                version_number=None,
                correlation_id=correlation_id,
            )
            frame = parse_dataset_bytes(
                loaded.raw_bytes,
                source_type=loaded.source_type,
                worksheet_name=loaded.selected_worksheet,
            )
            before_rows = len(frame)
            cleaned = frame.drop_duplicates().copy()
            for col in cleaned.select_dtypes(include=["object", "string"]).columns:
                cleaned[col] = cleaned[col].astype(str).str.strip()
            after_rows = len(cleaned)
            if after_rows != before_rows or not cleaned.equals(frame):
                new_bytes = cleaned.to_csv(index=False).encode("utf-8")
                self._commit_derived_version(
                    tenant_ctx=tenant_ctx,
                    dataset_id=dataset_id,
                    new_bytes=new_bytes,
                    reason="Stage 5 automated cleaning (dedup & trim)",
                    correlation_id=correlation_id,
                )
            return {
                "rows_before": before_rows,
                "rows_after": after_rows,
                "duplicates_removed": before_rows - after_rows,
                "instructions_applied": instructions or "Standard trim & deduplication",
            }

        if stage_num == 6:
            loaded = self._eda_service.load_verified_dataset_bytes(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                version_number=None,
                correlation_id=correlation_id,
            )
            frame = parse_dataset_bytes(
                loaded.raw_bytes,
                source_type=loaded.source_type,
                worksheet_name=loaded.selected_worksheet,
            )
            added_cols: list[str] = []
            lower_map = {c.lower(): c for c in frame.columns}
            rev = next(
                (orig for low, orig in lower_map.items() if "revenue" in low or "sales" in low),
                None,
            )
            prof_col = next((orig for low, orig in lower_map.items() if "profit" in low), None)
            if rev and prof_col and "profit_margin_pct" not in frame.columns:
                r_num = pd.to_numeric(frame[rev], errors="coerce").replace(0, pd.NA)
                p_num = pd.to_numeric(frame[prof_col], errors="coerce")
                frame["profit_margin_pct"] = ((p_num / r_num) * 100.0).round(2)
                added_cols.append("profit_margin_pct")
                self._commit_derived_version(
                    tenant_ctx=tenant_ctx,
                    dataset_id=dataset_id,
                    new_bytes=frame.to_csv(index=False).encode("utf-8"),
                    reason="Stage 6 transformation (profit_margin_pct)",
                    correlation_id=correlation_id,
                )
            return {"derived_columns": added_cols, "columns_total": len(frame.columns)}

        if stage_num == 7:
            prof = self._eda_service.profile_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                version_number=None,
                correlation_id=correlation_id,
            )
            return {
                "correlations": [c.model_dump(mode="json") for c in prof.context.numeric_correlations],
                "kpi_candidates": [k.model_dump(mode="json") for k in prof.context.kpi_candidates],
            }

        if stage_num == 8:
            question = (
                instructions or f"Provide executive statistical insights for {biz_ctx} dataset."
            )
            analysis = self._agent_service.analyze_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                question=question,
                version_number=None,
                correlation_id=correlation_id,
            )
            return analysis.model_dump(mode="json")

        if stage_num == 9:
            kpis = self.discover_kpis_for_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                business_context=biz_ctx,
                correlation_id=correlation_id,
            )
            return {"kpi_count": len(kpis), "kpis": [k.model_dump(mode="json") for k in kpis]}

        if stage_num == 10:
            prof = self._eda_service.profile_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                version_number=None,
                correlation_id=correlation_id,
            )
            num_cols = [c.name for c in prof.context.columns if c.semantic_kind == "numeric"]
            cat_cols = [c.name for c in prof.context.columns if c.semantic_kind != "numeric"]
            # Native chart envelopes (real aggregated data) so the UI renders charts, not text.
            native_specs: list[dict[str, Any]] = []
            if cat_cols and num_cols:
                native_specs.append(
                    {"chart_type": "bar", "x_field": cat_cols[0], "y_field": num_cols[0],
                     "aggregation": "sum", "title": f"{num_cols[0]} by {cat_cols[0]}"}
                )
            if num_cols:
                native_specs.append(
                    {"chart_type": "histogram", "x_field": num_cols[0], "bins": 10,
                     "title": f"Distribution of {num_cols[0]}"}
                )
            native_charts: list[dict[str, Any]] = []
            if native_specs:
                try:
                    frame, ver = self._workbench._load_dataset_frame(
                        tenant_ctx=tenant_ctx,
                        dataset_id=dataset_id,
                        version_number=None,
                        correlation_id=correlation_id,
                    )
                    for raw in native_specs:
                        env = self._workbench.native_chart_for_rows(
                            frame=frame, raw_spec=raw, dataset_id=dataset_id, version_number=ver
                        )
                        if env is not None and env.get("data") is not None:
                            native_charts.append(env)
                except DatasetServiceError:
                    native_charts = []
            return {"charts_generated": len(native_charts), "charts": native_charts}

        if stage_num == 11:
            dash = self._workbench.auto_generate_dashboard(
                tenant_ctx=tenant_ctx,
                dataset_id=dataset_id,
                correlation_id=correlation_id,
            )
            return {"dashboard_id": str(dash.id), "title": dash.title, "widgets": len(dash.widgets)}

        # Stage 12
        _, filename, _ = self._workbench.export_dataset_report(
            tenant_ctx=tenant_ctx, dataset_id=dataset_id, fmt="html", correlation_id=correlation_id
        )
        return {
            "report_ready": True,
            "default_filename": filename,
            "formats": ["pdf", "xlsx", "csv", "html", "md", "json"],
            "project_id": str(project_id),
        }

    def _commit_derived_version(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        new_bytes: bytes,
        reason: str,
        correlation_id: str,
    ) -> int:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert ds is not None
            next_ver = (ds.current_version_number or 1) + 1
            version_id = uuid4()
            storage_key = build_dataset_object_key(
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=ds.tenant_id,
                project_id=ds.project_id,
                dataset_id=ds.id,
                version_id=version_id,
                source_type="csv",
            )
            # Use project's workspace_id for exact path
            proj = self._project_service._repo.get_project_model(bound, ds.project_id)
            if proj is not None:
                storage_key = build_dataset_object_key(
                    tenant_id=tenant_ctx.tenant_id,
                    workspace_id=proj.workspace_id,
                    project_id=ds.project_id,
                    dataset_id=ds.id,
                    version_id=version_id,
                    source_type="csv",
                )
            checksum = hashlib.sha256(new_bytes).hexdigest()
            self._storage.store_stream(  # type: ignore[attr-defined]
                key=storage_key,
                chunks=[new_bytes],
                expected_byte_size=len(new_bytes),
                content_type="text/csv",
            )
            self._project_service._repo.create_dataset_version(
                bound,
                DatasetVersionCreate(
                    dataset_id=ds.id,
                    version_number=next_ver,
                    storage_key=storage_key,
                    content_type="text/csv",
                    byte_size=len(new_bytes),
                    sha256_checksum=checksum,
                    metadata_snapshot={"reason": reason},
                    created_by=tenant_ctx.user_id,
                ),
            )
            ds.storage_key = storage_key
            bound.session.add(
                DataLineageEdgeModel(
                    tenant_id=tenant_ctx.tenant_id,
                    project_id=ds.project_id,
                    source_node_type="dataset_version",
                    source_node_id=f"{ds.id}:v{next_ver - 1}",
                    source_label=f"{ds.name} v{next_ver - 1}",
                    target_node_type="dataset_version",
                    target_node_id=f"{ds.id}:v{next_ver}",
                    target_label=f"{ds.name} v{next_ver}",
                    relationship="derived_version",
                    metadata_json=sanitize_jsonb_value({"reason": reason}),
                )
            )
            ds.byte_size = len(new_bytes)
            ds.sha256_checksum = checksum
            ds.current_version_number = next_ver
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="workflow.version_created",
                    resource_type="dataset",
                    resource_id=str(ds.id),
                    metadata={"version": next_ver, "reason": reason},
                    correlation_id=correlation_id,
                ),
            )
            return next_ver

    def run_autonomous_pipeline(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        correlation_id: str,
    ) -> WorkflowRunRead:
        run_read = self.get_workflow_run(
            tenant_ctx=tenant_ctx, run_id=run_id, correlation_id=correlation_id
        )
        if run_read.execution_mode not in ("auto", "autonomous"):
            raise DatasetServiceError(
                409, "Workflow must be in 'auto' (autonomous) mode to execute full autonomous pipeline."
            )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run_row = self._repo.get_workflow_run(bound.session, run_id)
            assert run_row is not None
            run_row.status = "running"

        for st in run_read.stages:
            if st.stage_number < run_read.current_stage_number:
                continue
            if st.status in ("completed", "skipped"):
                continue
            try:
                recs = self._build_stage_recommendation(st.stage_number, run_row)
                output = self._execute_single_stage(
                    tenant_ctx=tenant_ctx,
                    run_id=run_id,
                    stage_num=st.stage_number,
                    instructions=st.custom_instructions,
                    correlation_id=correlation_id,
                )
                with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                    stage_row = self._repo.get_stage(bound.session, run_id, st.stage_number)
                    run_row = self._repo.get_workflow_run(bound.session, run_id)
                    assert stage_row is not None and run_row is not None
                    if not isinstance(output, dict) or not output:
                        raise ValueError(f"Stage {st.stage_number} produced empty output.")
                    stage_row.input_summary = sanitize_jsonb_value(
                        {
                            "project_id": str(run_row.project_id),
                            "dataset_id": str(run_row.dataset_id) if run_row.dataset_id else None,
                            "source_type": run_row.source_type,
                            "stage_number": st.stage_number,
                            "stage_key": st.stage_key,
                        }
                    )
                    stage_row.status = "completed"
                    stage_row.recommendations = sanitize_jsonb_value(recs)
                    stage_row.output_summary = sanitize_jsonb_value(output)
                    stage_row.validation_results = {"valid": True}
                    stage_row.errors = []
                    stage_row.execution_history = [
                        *stage_row.execution_history,
                        {"at": _now_iso(), "mode": run_row.execution_mode, "action": "completed"},
                    ]
                    if run_row.dataset_id is not None:
                        bound.session.add(
                            DataLineageEdgeModel(
                                tenant_id=tenant_ctx.tenant_id,
                                project_id=run_row.project_id,
                                source_node_type="dataset",
                                source_node_id=str(run_row.dataset_id),
                                source_label=str(run_row.dataset_id),
                                target_node_type="workflow_stage",
                                target_node_id=f"{run_id}:stage-{st.stage_number}",
                                target_label=f"Stage {st.stage_number}: {st.stage_key}",
                                relationship="stage_input",
                                workflow_run_id=run_id,
                                stage_number=st.stage_number,
                                metadata_json=sanitize_jsonb_value({"mode": run_row.execution_mode}),
                            )
                        )
                    run_row.current_stage_number = min(12, st.stage_number + 1)
                    if st.stage_number == 12:
                        run_row.status = "completed"
            except Exception as exc:
                with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                    stage_row = self._repo.get_stage(bound.session, run_id, st.stage_number)
                    run_row = self._repo.get_workflow_run(bound.session, run_id)
                    assert stage_row is not None and run_row is not None
                    stage_row.status = "failed"
                    stage_row.errors = [str(exc)]
                    stage_row.execution_history = [
                        *stage_row.execution_history,
                        {
                            "at": _now_iso(),
                            "mode": "autonomous",
                            "action": "failed",
                            "error": str(exc),
                        },
                    ]
                    run_row.status = "paused"
                    run_row.current_stage_number = st.stage_number
                break

        return self.get_workflow_run(
            tenant_ctx=tenant_ctx, run_id=run_id, correlation_id=correlation_id
        )

    def act_on_stage(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        stage_number: int,
        payload: StageActionRequest,
        correlation_id: str,
    ) -> WorkflowRunRead:
        if stage_number < 1 or stage_number > 12:
            raise DatasetServiceError(400, "Stage number must be between 1 and 12.")

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            if run is None:
                raise DatasetServiceError(404, "Workflow run not found.")
            project_id = run.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            stage = self._repo.get_stage(bound.session, run_id, stage_number)
            all_stages = self._repo.list_stages(bound.session, run_id)
            assert run is not None and stage is not None

            if payload.idempotency_key and run.last_idempotency_key == payload.idempotency_key:
                return self._to_run_read(run, all_stages)

            if payload.idempotency_key:
                run.last_idempotency_key = payload.idempotency_key

            if payload.custom_instructions:
                from app.modules.agents.policy_guardrail import central_guardrail

                clean_instr, inj = central_guardrail.sanitize_untrusted_text(
                    payload.custom_instructions
                )
                if inj:
                    raise DatasetServiceError(
                        422,
                        "Security guardrail blocked a prompt-injection attempt in stage instructions.",
                    )
                stage.custom_instructions = clean_instr

            self._update_recovery_checkpoint(run, all_stages)

            if payload.action == "return_to_previous":
                prev = max(1, stage_number - 1)
                run.current_stage_number = prev
                run.status = "idle"
                stage.execution_history = [
                    *stage.execution_history,
                    {"at": _now_iso(), "action": "return_to_previous", "target": prev},
                ]
                return self._to_run_read(run, all_stages)

            if payload.action == "skip":
                if stage_number in (1, 2):
                    raise DatasetServiceError(
                        409, "Data Source Selection and Upload/Ingestion cannot be skipped."
                    )
                stage.status = "skipped"
                stage.execution_history = [
                    *stage.execution_history,
                    {"at": _now_iso(), "action": "skipped"},
                ]
                run.current_stage_number = min(12, stage_number + 1)
                if stage_number == 12:
                    run.status = "completed"
                return self._to_run_read(run, all_stages)

            if payload.action == "show_recommendations":
                stage.recommendations = self._build_stage_recommendation(stage_number, run)
                stage.status = "awaiting_approval"
                run.status = "awaiting_approval"
                stage.execution_history = [
                    *stage.execution_history,
                    {"at": _now_iso(), "action": "recommendations_generated"},
                ]
                return self._to_run_read(run, all_stages)

            if payload.action == "reject":
                stage.status = "awaiting_approval"
                stage.warnings = [
                    *stage.warnings,
                    "Recommendation rejected by customer; awaiting custom instruction.",
                ]
                stage.execution_history = [
                    *stage.execution_history,
                    {"at": _now_iso(), "action": "rejected"},
                ]
                return self._to_run_read(run, all_stages)

            if payload.action == "custom_instructions":
                stage.recommendations = self._build_stage_recommendation(stage_number, run)
                stage.status = "awaiting_approval"
                stage.execution_history = [
                    *stage.execution_history,
                    {"at": _now_iso(), "action": "custom_instructions_saved"},
                ]
                return self._to_run_read(run, all_stages)

            # Validate prerequisites before execution
            stage_map = {s.stage_number: s for s in all_stages}
            for req_num in _STAGE_PREREQS.get(stage_number, ()):
                if stage_map[req_num].status != "completed":
                    raise DatasetServiceError(
                        409,
                        f"Cannot execute Stage {stage_number} because prerequisite Stage {req_num} is '{stage_map[req_num].status}' (must be completed).",
                    )

        # Execute stage deterministically + AI outside open transaction if needed
        try:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                run = self._repo.get_workflow_run(bound.session, run_id)
                assert run is not None
                recs = self._build_stage_recommendation(stage_number, run)
            output = self._execute_single_stage(
                tenant_ctx=tenant_ctx,
                run_id=run_id,
                stage_num=stage_number,
                instructions=payload.custom_instructions,
                correlation_id=correlation_id,
            )
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                run = self._repo.get_workflow_run(bound.session, run_id)
                stage = self._repo.get_stage(bound.session, run_id, stage_number)
                assert run is not None and stage is not None
                if not isinstance(output, dict) or not output:
                    raise ValueError(f"Stage {stage_number} produced empty output.")
                if "agent_trace" not in output:
                    stage_outputs = []
                    if stage_number in (7, 8, 12):
                        news_out = self._p3_orchestrator.run_parallel_news_branch(
                            workflow_id=str(run_id),
                            stage_id=stage_number,
                            tenant_id=str(tenant_ctx.tenant_id),
                            workspace_id=str(run.workspace_id) if run.workspace_id else None,
                            project_id=str(run.project_id),
                            dataset_id=str(run.dataset_id) if run.dataset_id else None,
                            domain=run.classification_override or run.detected_classification or run.business_context,
                            correlation_id=correlation_id,
                        )
                        stage_outputs.append(news_out)
                        output["external_news_context"] = {
                            "status": news_out.status,
                            "summary": news_out.summary,
                            "articles": news_out.findings,
                            "warnings": news_out.warnings,
                        }
                    output["agent_trace"] = self._p3_orchestrator.build_stage_trace_summary(
                        stage_number=stage_number,
                        agent_outputs=stage_outputs,
                    )
                stage.input_summary = sanitize_jsonb_value(
                    {
                        "project_id": str(run.project_id),
                        "dataset_id": str(run.dataset_id) if run.dataset_id else None,
                        "source_type": run.source_type,
                        "stage_number": stage_number,
                        "stage_key": stage.stage_key,
                    }
                )
                stage.recommendations = sanitize_jsonb_value(recs)
                stage.output_summary = sanitize_jsonb_value(output)
                stage.status = "completed"
                stage.errors = []
                stage.validation_results = {"valid": True}
                stage.execution_history = [
                    *stage.execution_history,
                    {"at": _now_iso(), "action": payload.action, "outcome": "completed"},
                ]
                if run.dataset_id is not None:
                    bound.session.add(
                        DataLineageEdgeModel(
                            tenant_id=tenant_ctx.tenant_id,
                            project_id=run.project_id,
                            source_node_type="dataset",
                            source_node_id=str(run.dataset_id),
                            source_label=str(run.dataset_id),
                            target_node_type="workflow_stage",
                            target_node_id=f"{run_id}:stage-{stage_number}",
                            target_label=f"Stage {stage_number}: {stage.stage_key}",
                            relationship="stage_input",
                            workflow_run_id=run_id,
                            stage_number=stage_number,
                            metadata_json=sanitize_jsonb_value({"action": payload.action}),
                        )
                    )
                run.current_stage_number = min(12, stage_number + 1)
                run.status = "completed" if stage_number == 12 else "idle"
                stages = self._repo.list_stages(bound.session, run_id)
                return self._to_run_read(run, stages)
        except Exception as exc:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                run = self._repo.get_workflow_run(bound.session, run_id)
                stage = self._repo.get_stage(bound.session, run_id, stage_number)
                assert run is not None and stage is not None
                stage.status = "failed"
                stage.errors = [str(exc)]
                stage.execution_history = [
                    *stage.execution_history,
                    {
                        "at": _now_iso(),
                        "action": payload.action,
                        "outcome": "failed",
                        "error": str(exc),
                    },
                ]
                run.status = "failed"
                stages = self._repo.list_stages(bound.session, run_id)
                return self._to_run_read(run, stages)

    def discover_kpis_for_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        business_context: str,
        correlation_id: str,
    ) -> list[KpiDefinitionRead]:
        _, ds = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=ds.current_version_number,
            correlation_id=correlation_id,
        )
        discovered = discover_domain_kpis(
            loaded.raw_bytes,
            business_context=business_context,
            source_type=loaded.source_type,
            worksheet_name=loaded.selected_worksheet,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            existing_names = {
                k.name for k in self._repo.list_kpis_for_dataset(bound.session, dataset_id)
            }
            for item in discovered:
                if item["name"] in existing_names:
                    continue
                self._repo.create_kpi(
                    bound.session,
                    KpiDefinitionModel(
                        tenant_id=tenant_ctx.tenant_id,
                        project_id=ds.project_id,
                        dataset_id=dataset_id,
                        name=item["name"],
                        label_ar=item["label_ar"],
                        label_en=item["label_en"],
                        formula=item["formula"],
                        aggregation=item["aggregation"],
                        value_column=item["value_column"],
                        secondary_column=item["secondary_column"],
                        unit=item["unit"],
                        number_format=item["number_format"],
                        business_value=item["business_value"],
                        required_columns=item["required_columns"],
                        computed_value=item["computed_value"],
                        is_valid=item["is_valid"],
                        validation_message=item["validation_message"],
                        is_ai_generated=True,
                        created_by=tenant_ctx.user_id,
                    ),
                )
            rows = self._repo.list_kpis_for_dataset(bound.session, dataset_id)
            return [KpiDefinitionRead.model_validate(r) for r in rows]

    def list_kpis_for_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> list[KpiDefinitionRead]:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            return [
                KpiDefinitionRead.model_validate(r)
                for r in self._repo.list_kpis_for_dataset(bound.session, dataset_id)
            ]

    def create_kpi(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: KpiCreateRequest,
        correlation_id: str,
    ) -> KpiDefinitionRead:
        _, ds = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        frame = parse_dataset_bytes(
            loaded.raw_bytes,
            source_type=loaded.source_type,
            worksheet_name=loaded.selected_worksheet,
        )
        val, ok, msg, req = compute_kpi_value(
            frame,
            aggregation=payload.aggregation,
            value_column=payload.value_column,
            secondary_column=payload.secondary_column,
        )
        req = sanitize_jsonb_value(req)
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.create_kpi(
                bound.session,
                KpiDefinitionModel(
                    tenant_id=tenant_ctx.tenant_id,
                    project_id=ds.project_id,
                    dataset_id=dataset_id,
                    name=payload.name.strip(),
                    label_ar=payload.label_ar or payload.name.strip(),
                    label_en=payload.label_en or payload.name.strip(),
                    formula=payload.formula.strip(),
                    aggregation=payload.aggregation,
                    value_column=payload.value_column,
                    secondary_column=payload.secondary_column,
                    unit=payload.unit,
                    number_format=payload.number_format,
                    business_value=payload.business_value,
                    required_columns=req,
                    computed_value=val,
                    is_valid=ok,
                    validation_message=msg,
                    is_ai_generated=False,
                    created_by=tenant_ctx.user_id,
                ),
            )
            return KpiDefinitionRead.model_validate(row)

    def update_kpi(
        self,
        *,
        tenant_ctx: TenantContext,
        kpi_id: UUID,
        payload: KpiUpdateRequest,
        correlation_id: str,
    ) -> KpiDefinitionRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_kpi(bound.session, kpi_id)
            if row is None:
                raise DatasetServiceError(404, "KPI not found.")
            dataset_id = row.dataset_id
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        frame = parse_dataset_bytes(
            loaded.raw_bytes,
            source_type=loaded.source_type,
            worksheet_name=loaded.selected_worksheet,
        )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_kpi(bound.session, kpi_id)
            assert row is not None
            if payload.name is not None:
                row.name = payload.name.strip()
            if payload.label_ar is not None:
                row.label_ar = payload.label_ar
            if payload.label_en is not None:
                row.label_en = payload.label_en
            if payload.formula is not None:
                row.formula = payload.formula.strip()
            if payload.aggregation is not None:
                row.aggregation = payload.aggregation
            if payload.value_column is not None:
                row.value_column = payload.value_column
            if payload.secondary_column is not None:
                row.secondary_column = payload.secondary_column
            if payload.unit is not None:
                row.unit = payload.unit
            if payload.number_format is not None:
                row.number_format = payload.number_format
            if payload.business_value is not None:
                row.business_value = payload.business_value

            val, ok, msg, req = compute_kpi_value(
                frame,
                aggregation=row.aggregation,
                value_column=row.value_column,
                secondary_column=row.secondary_column,
            )
            row.computed_value = val
            row.is_valid = ok
            row.validation_message = msg
            row.required_columns = req
            bound.session.flush()
            bound.session.refresh(row)
            return KpiDefinitionRead.model_validate(row)

    def delete_kpi(
        self,
        *,
        tenant_ctx: TenantContext,
        kpi_id: UUID,
        correlation_id: str,
    ) -> dict[str, bool]:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_kpi(bound.session, kpi_id)
            if row is None:
                raise DatasetServiceError(404, "KPI not found.")
            dataset_id = row.dataset_id
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            deleted = self._repo.delete_kpi(bound.session, kpi_id)
            return {"deleted": deleted}

    def _update_recovery_checkpoint(
        self,
        run: WorkflowRunModel,
        stages: list[WorkflowStageModel],
        *,
        dataset_version_number: int | None = None,
        preprocessing_config: dict[str, Any] | None = None,
        client_state: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(UTC)
        existing = dict(run.recovery_checkpoint or {})
        completed = [s.stage_number for s in stages if s.status == "completed"]
        pending_approvals = [s.stage_number for s in stages if s.status == "awaiting_approval"]
        existing.update(
            {
                "project_id": str(run.project_id),
                "dataset_id": str(run.dataset_id) if run.dataset_id else None,
                "workflow_run_id": str(run.id),
                "current_stage_number": run.current_stage_number,
                "execution_mode": run.execution_mode,
                "completed_stages": completed,
                "pending_approval_stages": pending_approvals,
                "policy_config": run.policy_config or {},
                "checkpoint_at": now.isoformat(),
            }
        )
        if dataset_version_number is not None:
            existing["dataset_version_number"] = dataset_version_number
        if preprocessing_config:
            existing["preprocessing_config"] = preprocessing_config
        if client_state:
            existing["client_state"] = client_state
        run.recovery_checkpoint = existing
        run.last_checkpoint_at = now

    def save_checkpoint(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        payload: WorkflowCheckpointSaveRequest,
        correlation_id: str,
    ) -> WorkflowRunRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            if run is None:
                raise DatasetServiceError(404, "Workflow run not found.")
            project_id = run.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            run = self._repo.get_workflow_run(bound.session, run_id)
            stages = self._repo.list_stages(bound.session, run_id)
            assert run is not None
            if payload.selected_stage_number is not None:
                run.current_stage_number = payload.selected_stage_number
            self._update_recovery_checkpoint(
                run,
                stages,
                dataset_version_number=payload.dataset_version_number,
                preprocessing_config=payload.preprocessing_config or None,
                client_state=payload.client_state or None,
            )
            bound.session.flush()
            return self._to_run_read(run, stages)

    def get_latest_recovery(
        self,
        *,
        tenant_ctx: TenantContext,
        correlation_id: str,
    ) -> WorkflowRecoveryResponse:
        _ = correlation_id
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            latest_run = bound.session.scalars(
                select(WorkflowRunModel)
                .order_by(WorkflowRunModel.updated_at.desc())
                .limit(1)
            ).first()
            if latest_run is None:
                return WorkflowRecoveryResponse(has_active_recovery=False)

            stages = self._repo.list_stages(bound.session, latest_run.id)
            ds_ver: int | None = None
            pending_rec_ids: list[UUID] = []
            preproc_count = 0
            if latest_run.dataset_id is not None:
                ds_row = self._project_service._repo.get_dataset_model(
                    bound, latest_run.dataset_id
                )
                if ds_row is not None:
                    ds_ver = ds_row.current_version_number
                pending_recs = list(
                    bound.session.scalars(
                        select(PreprocessingRecommendationModel).where(
                            PreprocessingRecommendationModel.dataset_id == latest_run.dataset_id,
                            PreprocessingRecommendationModel.approval_status == "pending",
                        )
                    ).all()
                )
                pending_rec_ids = [r.id for r in pending_recs]
                preproc_count = len(
                    list(
                        bound.session.scalars(
                            select(PreprocessingOperationLogModel).where(
                                PreprocessingOperationLogModel.dataset_id == latest_run.dataset_id
                            )
                        ).all()
                    )
                )

            pending_stage_approvals = sum(
                1 for s in stages if s.status == "awaiting_approval"
            )
            return WorkflowRecoveryResponse(
                has_active_recovery=True,
                workspace_id=latest_run.workspace_id,
                project_id=latest_run.project_id,
                dataset_id=latest_run.dataset_id,
                dataset_version_number=ds_ver,
                workflow_run=self._to_run_read(latest_run, stages),
                pending_approvals_count=pending_stage_approvals + len(pending_rec_ids),
                pending_recommendation_ids=pending_rec_ids,
                preprocessing_history_count=preproc_count,
                last_checkpoint_at=latest_run.last_checkpoint_at or latest_run.updated_at,
            )
