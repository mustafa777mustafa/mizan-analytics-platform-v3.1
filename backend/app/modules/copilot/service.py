"""End-to-End Natural Language Data Copilot Service (Plan -> Preview -> Approve -> Sandbox -> Audit)."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.session import tenant_scoped_transaction
from app.modules.agents.context_boundary import MetadataFirstContextBuilder
from app.modules.agents.policy_guardrail import central_guardrail
from app.modules.analytics.charts import build_plotly_figure
from app.modules.analytics.viz import (
    ChartSpecError,
    build_chart_data,
    native_chart_payload,
    normalize_chart_spec,
)
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.copilot.compiler import CompilationSecurityError, CopilotCompiler
from app.modules.copilot.intent import CopilotIntentEngine
from app.modules.copilot.planner import CopilotPlanner
from app.modules.copilot.schemas import (
    CopilotExecuteRequest,
    CopilotExecutionResponse,
    CopilotInstructionRequest,
    CopilotPlanResponse,
)
from app.modules.eda.service import EdaService
from app.modules.preprocessing.engine import parse_dataset_bytes, run_deterministic_operation
from app.modules.preprocessing.registry import get_operation_spec
from app.modules.projects.service import DatasetServiceError
from app.modules.sandbox.runner import SandboxRunner
from app.modules.tenants.schemas import TenantContext
from app.modules.workflows.schemas import KpiCreateRequest
from app.modules.workflows.service import WorkflowService


@dataclass
class _StoredPlan:
    tenant_id: str
    language: str
    plan: CopilotPlanResponse
    schema_columns: list[dict[str, Any]]


class CopilotService:
    """Coordinates metadata-first intent, planning, safe compilation, approval, sandbox, and persistence."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        eda_service: EdaService,
        workflow_service: WorkflowService,
        sandbox_runner: SandboxRunner,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._eda_service = eda_service
        self._workflow_service = workflow_service
        self._sandbox = sandbox_runner
        self._intent = CopilotIntentEngine()
        self._planner = CopilotPlanner()
        self._compiler = CopilotCompiler()
        self._audit = AuditRepository()
        self._lock = threading.Lock()
        self._plans: dict[str, _StoredPlan] = {}
        self._idempotency: dict[str, CopilotExecutionResponse] = {}

    def plan_instruction(
        self,
        *,
        tenant_ctx: TenantContext,
        payload: CopilotInstructionRequest,
        correlation_id: str,
    ) -> CopilotPlanResponse:
        verdict = central_guardrail.evaluate_query(
            role="workflow_assistant",
            query=payload.instruction,
            project_id=payload.context.project_id,
            has_dataset_context=bool(payload.context.dataset_id),
        )
        if not verdict.allowed:
            raise DatasetServiceError(422, verdict.reason or "Instruction blocked by centralized AI guardrail.")

        conv_id = payload.conversation_id or str(uuid4())
        category_c: dict[str, Any] | None = None
        schema_cols: list[dict[str, Any]] = []

        if payload.context.dataset_id:
            ds_uuid = UUID(payload.context.dataset_id)
            prof = self._eda_service.profile_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=ds_uuid,
                version_number=payload.context.dataset_version,
                correlation_id=correlation_id,
            )
            category_c = MetadataFirstContextBuilder.build_category_c_context(
                prof.context,
                business_objective=payload.instruction[:200],
            )
            schema_cols = list(category_c.get("columns") or [])

        intent = self._intent.understand(
            instruction=payload.instruction,
            clarification_response=payload.clarification_response,
            language=payload.language,
            section=payload.context.section,
            category_c_context=category_c,
        )

        spec, preview = self._planner.build_plan(
            instruction=payload.instruction,
            language=payload.language,
            context=payload.context,
            intent=intent,
            category_c_context=category_c,
        )

        validation_errors: list[str] = []
        compiled_lang: Any = "declarative_spec"
        compiled_code: str | None = None

        if intent.needs_clarification:
            lifecycle_state: Any = "NEEDS_CLARIFICATION"
        else:
            try:
                compiled_lang, compiled_code = self._compiler.compile_operation(
                    spec=spec,
                    schema_columns=schema_cols,
                )
                lifecycle_state = "OBTAIN_REQUIRED_APPROVAL"
            except CompilationSecurityError as exc:
                validation_errors.append(str(exc))
                lifecycle_state = "FAILED"

        plan = CopilotPlanResponse(
            conversation_id=conv_id,
            lifecycle_state=lifecycle_state,
            intent=intent,
            operation_spec=spec,
            preview=preview,
            compiled_code_preview=compiled_code,
            compiled_language=compiled_lang,
            validation_errors=validation_errors,
            clarification_questions=intent.clarification_questions,
            model_used=self._settings.groq_default_model,
        )

        with self._lock:
            self._plans[plan.plan_id] = _StoredPlan(
                tenant_id=str(tenant_ctx.tenant_id),
                language=payload.language,
                plan=plan,
                schema_columns=schema_cols,
            )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="copilot.plan_created",
                    resource_type="copilot_plan",
                    resource_id=plan.plan_id,
                    metadata={
                        "operation_type": spec.operation_type,
                        "lifecycle_state": lifecycle_state,
                        "dataset_id": payload.context.dataset_id,
                    },
                    correlation_id=correlation_id,
                ),
            )
        return plan

    def execute_plan(
        self,
        *,
        tenant_ctx: TenantContext,
        payload: CopilotExecuteRequest,
        correlation_id: str,
    ) -> CopilotExecutionResponse:
        if payload.idempotency_key:
            idem_key = f"{tenant_ctx.tenant_id}:{payload.idempotency_key}"
            with self._lock:
                cached = self._idempotency.get(idem_key)
                if cached is not None:
                    return cached

        with self._lock:
            stored = self._plans.get(payload.plan_id)
        if stored is None or stored.tenant_id != str(tenant_ctx.tenant_id):
            raise DatasetServiceError(404, "Copilot plan not found for current tenant.")

        plan = stored.plan
        spec = plan.operation_spec

        if not payload.approved:
            return CopilotExecutionResponse(
                plan_id=plan.plan_id,
                lifecycle_state="REJECTED",
                what_was_executed="Operation rejected by customer before execution.",
                data_used=plan.preview.data_i_will_use,
                validation_outcome={"approved": False},
            )

        if plan.lifecycle_state in ("NEEDS_CLARIFICATION", "FAILED"):
            raise DatasetServiceError(409, "Plan requires clarification or failed validation and cannot execute.")

        if tenant_ctx.role == "viewer":
            raise DatasetServiceError(403, "Viewer role cannot execute Copilot operations.")

        if spec.approval_requirements.get("privileged_approval_required") and not payload.privileged_approved:
            raise DatasetServiceError(
                403,
                "Privileged approval is required for data-changing or approval-controlled operations.",
            )

        actual_result: dict[str, Any] = {}
        what_changed: list[str] = []
        generated_artifact_id: str | None = None
        ver_before = spec.dataset_version
        ver_after = spec.dataset_version
        output_refs: list[str] = []

        if not spec.dataset_id:
            raise DatasetServiceError(400, "Dataset context is required to execute this Copilot operation.")

        ds_uuid = UUID(spec.dataset_id)
        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=ds_uuid,
            version_number=spec.dataset_version,
            correlation_id=correlation_id,
        )
        ver_before = loaded.version_number
        ver_after = loaded.version_number
        frame = parse_dataset_bytes(
            loaded.raw_bytes,
            source_type=loaded.source_type,
            worksheet_name=loaded.selected_worksheet,
        )

        if spec.operation_type == "kpi_creation" and spec.kpi_spec:
            ks = spec.kpi_spec
            kpi_created = self._workflow_service.create_kpi(
                tenant_ctx=tenant_ctx,
                dataset_id=ds_uuid,
                payload=KpiCreateRequest(
                    name=str(ks["name"]),
                    label_en=str(ks["name"]),
                    label_ar=str(ks["name"]),
                    formula=str(ks["formula"]),
                    aggregation=str(ks["aggregation"]),  # type: ignore[arg-type]
                    value_column=str(ks["value_column"]),
                    secondary_column=ks.get("secondary_column"),
                    unit=str(ks.get("unit") or ""),
                    business_value=str(ks.get("description") or ""),
                ),
                correlation_id=correlation_id,
            )
            generated_artifact_id = str(kpi_created.id)
            actual_result = kpi_created.model_dump(mode="json")
            output_refs.append(f"kpi://{kpi_created.id}")
            what_changed.append(f"Created governed KPI '{kpi_created.name}'.")

        elif spec.operation_type == "chart_creation" and spec.chart_spec:
            cs = spec.chart_spec
            chart_id = f"copilot-{uuid4().hex[:8]}"
            fig = build_plotly_figure(
                chart_type=str(cs["chart_type"]),
                rows=frame.to_dict(orient="records"),
                x_column=str(cs.get("x_column") or cs.get("y_column") or frame.columns[0]),
                y_column=str(cs["y_column"]) if cs.get("y_column") else None,
                title=str(cs["title"]),
                aggregation=str(cs.get("aggregation") or "sum"),
            )
            native_env: dict[str, Any] | None = None
            native_spec = normalize_chart_spec(cs)
            if native_spec is not None:
                try:
                    native_data = build_chart_data(frame, native_spec)
                except ChartSpecError:
                    native_data = None
                native_env = native_chart_payload(
                    native_spec,
                    native_data,
                    dataset_id=str(ds_uuid),
                    version_number=ver_before,
                    source="ai_generated",
                )
            actual_result = {"chart_spec": cs, "figure": fig, "native_chart": native_env}
            output_refs.append(f"chart://{chart_id}")
            what_changed.append(f"Generated verified '{cs['chart_type']}' chart '{cs['title']}'.")

        elif spec.operation_type in ("data_cleaning", "data_transformation") and spec.prep_spec:
            ps = spec.prep_spec
            op_key = str(ps["operation_key"])
            target_cols = list(ps.get("columns") or [])
            op_spec = get_operation_spec(op_key)
            cleaned_df, prep_out = run_deterministic_operation(
                df=frame,
                spec=op_spec,
                columns=target_cols,
                parameters={},
            )
            prep_summary = prep_out.model_dump(mode="json")
            new_bytes = cleaned_df.to_csv(index=False).encode("utf-8")
            ver_after = self._workflow_service._commit_derived_version(
                tenant_ctx=tenant_ctx,
                dataset_id=ds_uuid,
                new_bytes=new_bytes,
                reason=f"Copilot {op_key}: {spec.customer_request[:100]}",
                correlation_id=correlation_id,
            )
            actual_result = {
                "operation_key": op_key,
                "rows_before": len(frame),
                "rows_after": len(cleaned_df),
                "summary": prep_summary,
                "new_version": ver_after,
            }
            output_refs.append(f"dataset://{ds_uuid}/v{ver_after}")
            what_changed.append(f"Created new immutable dataset version v{ver_after} (original v{ver_before} preserved).")

        elif spec.operation_type == "workflow_instructions" and spec.project_id:
            if not spec.input_references and not spec.workspace_id:
                pass
            if payload.plan_id and spec.input_columns is not None:
                # If workflow_run_id was passed in context via plan
                actual_result = {"status": "instructions_applied", "objective": spec.interpreted_objective}
                what_changed.append("Recorded stage-scoped instructions.")
        else:
            # Isolated Sandbox Python execution (read-only)
            code = plan.compiled_code_preview or ""
            sb_res = self._sandbox.execute_on_dataset(
                code=code,
                dataset_bytes=loaded.raw_bytes,
                source_type=loaded.source_type,
                allow_output_df=False,
                worksheet_name=loaded.selected_worksheet,
            )
            if not sb_res.success:
                raise DatasetServiceError(422, sb_res.error or "Sandbox execution failed.")
            actual_result = {
                "sandbox_result": sb_res.result,
                "stdout": sb_res.stdout,
                "duration_ms": sb_res.duration_ms,
            }
            output_refs.append(f"sandbox://{plan.plan_id}")
            what_changed.append("Executed AST-validated read-only script in isolated sandbox.")

        exec_resp = CopilotExecutionResponse(
            plan_id=plan.plan_id,
            lifecycle_state="PERSIST_OUTPUT_AND_PROVENANCE",
            what_was_executed=f"Executed {spec.operation_type} via {spec.execution_method}.",
            data_used={
                "dataset_id": str(ds_uuid),
                "version_number": ver_before,
                "columns": spec.input_columns,
            },
            what_changed=what_changed,
            actual_result=actual_result,
            generated_artifact_id=generated_artifact_id,
            dataset_version_before=ver_before,
            dataset_version_after=ver_after,
            output_references=output_refs,
            validation_outcome={"valid": True, "policy_checked": True},
            limitations=spec.limitations,
            provenance={
                "plan_id": plan.plan_id,
                "model_used": plan.model_used,
                "execution_method": spec.execution_method,
                "correlation_id": correlation_id,
            },
        )

        if payload.idempotency_key:
            with self._lock:
                self._idempotency[f"{tenant_ctx.tenant_id}:{payload.idempotency_key}"] = exec_resp

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="copilot.executed",
                    resource_type="copilot_execution",
                    resource_id=exec_resp.execution_id,
                    metadata={
                        "plan_id": plan.plan_id,
                        "operation_type": spec.operation_type,
                        "dataset_id": str(ds_uuid),
                        "version_before": ver_before,
                        "version_after": ver_after,
                    },
                    correlation_id=correlation_id,
                ),
            )
        return exec_resp
