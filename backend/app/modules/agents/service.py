"""WorkflowOrchestrator uniting CrewAI, RuleNarrator, 5% Guardrail, and Approval Gate."""

import hashlib
import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import jsonschema
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import REPO_ROOT, Settings
from app.core.interfaces import ObjectStorageAdapter
from app.db.session import tenant_scoped_transaction
from app.modules.agents.crew_errors import CrewGroundingError, CrewPipelineError
from app.modules.agents.crewai_adapter import CrewAIAdapter
from app.modules.agents.guardrail import NumericGroundingGuardrail
from app.modules.agents.providers.base import AIProviderError
from app.modules.agents.repository import ExecutionProposalRepository
from app.modules.agents.rule_narrator import RuleNarrator
from app.modules.agents.schemas import (
    AgentAnalyzeResponse,
    ExecutionProposalCreateRequest,
    ExecutionProposalRead,
    GroundingCheckRead,
)
from app.modules.analytics.repository import AnalyticsWorkbenchRepository
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.eda.profiling import run_sandbox_dataset_profile
from app.modules.eda.schemas import ExploratoryContextRead
from app.modules.eda.service import EdaService
from app.modules.projects.schemas import DatasetVersionCreate
from app.modules.projects.service import DatasetServiceError, ProjectDatasetService
from app.modules.sandbox.runner import SandboxRunner
from app.modules.sandbox_policy.validator import AstSandboxPolicyValidator
from app.modules.storage.validation import build_dataset_object_key
from app.modules.tenants.schemas import TenantContext

_PROPOSAL_SCHEMA_PATH = REPO_ROOT / "contracts" / "schemas" / "execution_proposal.schema.json"
_EXECUTION_PROPOSAL_SCHEMA = json.loads(_PROPOSAL_SCHEMA_PATH.read_text(encoding="utf-8"))


class AgentOrchestrationService:
    """Coordinates read-only analysis, 5% grounding guardrail, and approval-gated transforms."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        storage_adapter: ObjectStorageAdapter,
        project_service: ProjectDatasetService,
        eda_service: EdaService,
        sandbox_runner: SandboxRunner,
        crewai_adapter: CrewAIAdapter | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._storage = storage_adapter
        self._project_service = project_service
        self._eda_service = eda_service
        self._sandbox = sandbox_runner
        self._crewai = crewai_adapter or CrewAIAdapter(settings=settings)
        self._narrator = RuleNarrator()
        self._guardrail = NumericGroundingGuardrail(tolerance=settings.numeric_grounding_tolerance)
        self._ast_validator = AstSandboxPolicyValidator()
        self._repo = ExecutionProposalRepository()
        self._memory_repo = AnalyticsWorkbenchRepository()
        self._audit = AuditRepository()

    def _get_or_compute_context(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int | None,
        correlation_id: str,
    ) -> tuple[UUID, UUID, ExploratoryContextRead]:
        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            dataset_row = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert dataset_row is not None
            project_id = dataset_row.project_id
            cached = self._eda_service._repo.get_by_dataset_version(
                bound,
                dataset_id=dataset_id,
                version_number=loaded.version_number,
            )
            if cached is not None:
                return (
                    project_id,
                    loaded.dataset_version_id,
                    ExploratoryContextRead.model_validate(cached.profile_payload),
                )

        prof = self._eda_service.profile_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=loaded.version_number,
            correlation_id=correlation_id,
        )
        return project_id, prof.dataset_version_id, prof.context

    def analyze_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        question: str,
        version_number: int | None,
        correlation_id: str,
        business_context_notes: list[str] | None = None,
    ) -> AgentAnalyzeResponse:
        project_id, _, context = self._get_or_compute_context(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=correlation_id,
        )
        effective_notes = list(business_context_notes or [])
        if not effective_notes:
            with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
                entries = self._memory_repo.list_business_memory(bound, project_id)
                effective_notes = [f"{e.title}: {e.content}" for e in entries[:5]]

        deterministic = self._narrator.synthesize(
            context=context,
            question=question,
            business_context_notes=effective_notes,
        )

        summary_ar = deterministic.summary_ar
        summary_en = deterministic.summary_en
        mode = deterministic.mode
        provider = "offline"
        model = "rule_narrator"
        insights: list[str] = []
        recommendations: list[str] = []
        warnings: list[str] = [w.message_en for w in context.quality_warnings[:5]]
        usage: dict[str, int] | None = None
        routing_metadata: dict[str, Any] | None = None
        agents_consulted = ["orchestrator", "eda", "kpi_metrics", "insights"]
        agent_stages: list[dict[str, Any]] = []

        if self._crewai.is_llm_configured():
            try:
                llm_out = self._crewai.run_bilingual_analysis(
                    context=context,
                    question=question,
                    business_notes=effective_notes,
                    tenant_id=str(tenant_ctx.tenant_id),
                )
                candidate_ar = str(llm_out.get("summary_ar", ""))
                candidate_en = str(llm_out.get("summary_en", ""))
                check_llm = self._guardrail.validate_narrative(
                    text=f"{candidate_ar}\n{candidate_en}",
                    context=context,
                )
                if check_llm.passed:
                    summary_ar = candidate_ar
                    summary_en = candidate_en
                    provider = str(
                        llm_out.get("provider") or self._settings.effective_ai_provider()
                    )
                    model = str(llm_out.get("model") or self._settings.effective_ai_model())
                    mode = f"crewai_{provider}"
                    if llm_out.get("agent_stages"):
                        mode = f"crewai_crew_{provider}"
                        agent_stages = list(llm_out.get("agent_stages") or [])
                        agents_consulted = list(llm_out.get("agents_consulted") or agents_consulted)
                    insights = list(llm_out.get("insights") or [])
                    recommendations = list(llm_out.get("recommendations") or [])
                    warnings = [*warnings, *list(llm_out.get("warnings") or [])]
                    usage = llm_out.get("usage") if isinstance(llm_out.get("usage"), dict) else None
                    routing_metadata = (
                        llm_out.get("routing_metadata")
                        if isinstance(llm_out.get("routing_metadata"), dict)
                        else None
                    )
                    grounding_check = check_llm
                else:
                    # Reject ungrounded LLM claims exceeding 5% tolerance and fall back cleanly
                    mode = "crewai_fallback_guardrail_triggered"
                    grounding_check = check_llm
                    summary_ar = (
                        f"[تحذير الحماية الرقمية 5%] تم رفض استنتاج لغوي غير مطابق للإحصاءات "
                        f"والاعتماد على الملخص الموثق: {deterministic.summary_ar}"
                    )
                    summary_en = (
                        f"[5% Grounding Guardrail] Rejected ungrounded LLM claim and restored "
                        f"verified figures: {deterministic.summary_en}"
                    )
            except (CrewGroundingError, CrewPipelineError) as exc:
                # The crew could not produce grounded output: keep the verified narrative.
                mode = (
                    "crewai_fallback_guardrail_triggered"
                    if isinstance(exc, CrewGroundingError)
                    else "fallback_crew_error"
                )
                warnings.append(str(exc))
                grounding_check = self._guardrail.validate_narrative(
                    text=f"{summary_ar}\n{summary_en}",
                    context=context,
                )
            except AIProviderError as exc:
                mode = f"fallback_{exc.code}"
                warnings.append(str(exc))
                grounding_check = self._guardrail.validate_narrative(
                    text=f"{summary_ar}\n{summary_en}",
                    context=context,
                )
        else:
            grounding_check = self._guardrail.validate_narrative(
                text=f"{summary_ar}\n{summary_en}",
                context=context,
            )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.analyzed",
                    resource_type="dataset",
                    resource_id=str(dataset_id),
                    metadata={
                        "mode": mode,
                        "grounding_passed": grounding_check.passed,
                        "numbers_checked": grounding_check.total_numbers_checked,
                    },
                    correlation_id=correlation_id,
                ),
            )

        return AgentAnalyzeResponse(
            dataset_id=dataset_id,
            version_number=context.version_number,
            mode=mode,
            provider=provider,
            model=model,
            summary_ar=summary_ar,
            summary_en=summary_en,
            insights=insights,
            recommendations=recommendations,
            warnings=warnings,
            usage=usage,
            routing_metadata=routing_metadata,
            highlights=deterministic.highlights,
            recommended_charts=deterministic.recommended_charts,
            grounding=GroundingCheckRead(
                passed=grounding_check.passed,
                tolerance=grounding_check.tolerance,
                total_numbers_checked=grounding_check.total_numbers_checked,
                violations=grounding_check.violations,
            ),
            agents_consulted=agents_consulted,
            agent_stages=agent_stages,
        )

    def create_proposal(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: ExecutionProposalCreateRequest,
        correlation_id: str,
    ) -> ExecutionProposalRead:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        project_id, version_id, context = self._get_or_compute_context(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=payload.version_number,
            correlation_id=correlation_id,
        )
        spec = self._narrator.propose_from_intent(
            context=context,
            intent=payload.intent,
            custom_python_code=payload.custom_python_code,
        )

        allowed, violations = self._ast_validator.validate(spec.python_code)
        if not allowed:
            raise DatasetServiceError(
                422,
                f"Proposed Python code blocked by AST sandbox policy: {'; '.join(violations)}",
            )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.create(
                bound,
                project_id=project_id,
                dataset_id=dataset_id,
                dataset_version_id=version_id,
                agent_role=spec.agent_role,
                operation_kind=spec.operation_kind,
                mutates_data=True,
                summary_ar=spec.summary_ar,
                summary_en=spec.summary_en,
                python_code=spec.python_code,
                validation_rules=spec.validation_rules,
                expected_changes=spec.expected_changes,
                created_by=tenant_ctx.user_id,
            )
            contract_payload = {
                "proposal_id": str(row.id),
                "tenant_id": str(row.tenant_id),
                "project_id": str(row.project_id),
                "dataset_version_id": str(row.dataset_version_id),
                "agent_role": row.agent_role,
                "operation_kind": row.operation_kind,
                "mutates_data": row.mutates_data,
                "approval_status": row.approval_status,
                "summary_ar": row.summary_ar,
                "summary_en": row.summary_en,
                "python_code": row.python_code,
                "validation_rules": list(row.validation_rules),
                "expected_changes": list(row.expected_changes),
            }
            jsonschema.validate(instance=contract_payload, schema=_EXECUTION_PROPOSAL_SCHEMA)
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="proposal.created",
                    resource_type="execution_proposal",
                    resource_id=str(row.id),
                    metadata={
                        "dataset_id": str(dataset_id),
                        "agent_role": row.agent_role,
                        "operation_kind": row.operation_kind,
                    },
                    correlation_id=correlation_id,
                ),
            )
            return ExecutionProposalRead.model_validate(row)

    def list_dataset_proposals(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> list[ExecutionProposalRead]:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            return self._repo.list_for_dataset(bound, dataset_id)

    def approve_and_execute_proposal(
        self,
        *,
        tenant_ctx: TenantContext,
        proposal_id: UUID,
        correlation_id: str,
    ) -> ExecutionProposalRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_model(bound, proposal_id)
            if row is None:
                raise DatasetServiceError(403, "Insufficient workspace permissions.")
            dataset_id = row.dataset_id
            python_code = row.python_code
            approval_status = row.approval_status

        workspace_id, dataset_row = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        if approval_status != "pending_approval":
            raise DatasetServiceError(409, f"Proposal is already '{approval_status}'.")
        if dataset_row.status == "archived":
            raise DatasetServiceError(410, "Cannot mutate an archived dataset.")
        if not python_code:
            raise DatasetServiceError(422, "Proposal contains no executable transform code.")

        loaded = self._eda_service.load_verified_dataset_bytes(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=None,
            correlation_id=correlation_id,
        )
        sandbox_res = self._sandbox.execute_on_dataset(
            code=python_code,
            dataset_bytes=loaded.raw_bytes,
            source_type=loaded.source_type,
            allow_output_df=True,
        )
        if not sandbox_res.success or sandbox_res.output_csv_bytes is None:
            raise DatasetServiceError(
                422,
                sandbox_res.error or "Approved transform failed inside sandbox.",
            )

        out_bytes = sandbox_res.output_csv_bytes
        sha256_hex = hashlib.sha256(out_bytes).hexdigest()
        new_version_id = uuid4()

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            locked_prop = self._repo.get_model(bound, proposal_id, for_update=True)
            if locked_prop is None or locked_prop.approval_status != "pending_approval":
                raise DatasetServiceError(409, "Proposal was concurrently modified.")
            locked_ds = self._project_service._repo.get_dataset_model(
                bound,
                dataset_id,
                for_update=True,
            )
            assert locked_ds is not None
            next_version_number = self._project_service._repo.get_next_version_number(
                bound,
                dataset_id,
            )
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
                    version_number=next_version_number,
                    storage_key=object_key,
                    content_type="text/csv",
                    byte_size=len(out_bytes),
                    sha256_checksum=sha256_hex,
                    etag=stored.etag,
                    created_by=tenant_ctx.user_id,
                    schema_snapshot={},
                    metadata_snapshot={"proposal_id": str(proposal_id)},
                ),
            )
            created_version_id = created_ver.id
            locked_ds.current_version_number = next_version_number
            locked_ds.storage_key = object_key
            locked_ds.source_type = "csv"
            locked_ds.content_type = "text/csv"
            locked_ds.byte_size = len(out_bytes)
            locked_ds.sha256_checksum = sha256_hex
            if locked_ds.original_filename:
                stem = Path(locked_ds.original_filename).stem
                locked_ds.original_filename = f"{stem}_v{next_version_number}.csv"

            exec_summary = {
                "sandbox_duration_ms": sandbox_res.duration_ms,
                "sandbox_result": sandbox_res.result,
                "new_version_number": next_version_number,
            }
            updated = self._repo.mark_approved(
                bound,
                locked_prop,
                decided_by=tenant_ctx.user_id,
                resulting_version_id=created_ver.id,
                resulting_version_number=next_version_number,
                execution_result=exec_summary,
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="proposal.approved_and_executed",
                    resource_type="execution_proposal",
                    resource_id=str(proposal_id),
                    metadata={
                        "dataset_id": str(dataset_id),
                        "resulting_version_number": next_version_number,
                    },
                    correlation_id=correlation_id,
                ),
            )
            result_read = ExecutionProposalRead.model_validate(updated)

        # Immediately refresh EDA profile for new immutable version inside sandbox
        new_context = run_sandbox_dataset_profile(
            sandbox_runner=self._sandbox,
            dataset_id=dataset_id,
            dataset_name=dataset_row.name,
            version_number=next_version_number,
            source_type="csv",
            dataset_bytes=out_bytes,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            self._eda_service._repo.upsert_profile(
                bound,
                dataset_id=dataset_id,
                dataset_version_id=created_version_id,
                version_number=next_version_number,
                context=new_context,
                created_by=tenant_ctx.user_id,
            )

        return result_read

    def reject_proposal(
        self,
        *,
        tenant_ctx: TenantContext,
        proposal_id: UUID,
        note: str | None,
        correlation_id: str,
    ) -> ExecutionProposalRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = self._repo.get_model(bound, proposal_id)
            if row is None:
                raise DatasetServiceError(403, "Insufficient workspace permissions.")
            dataset_id = row.dataset_id

        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            locked = self._repo.get_model(bound, proposal_id, for_update=True)
            if locked is None:
                raise DatasetServiceError(403, "Insufficient workspace permissions.")
            if locked.approval_status != "pending_approval":
                raise DatasetServiceError(409, f"Proposal is already '{locked.approval_status}'.")
            updated = self._repo.mark_rejected(
                bound,
                locked,
                decided_by=tenant_ctx.user_id,
                note=note,
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="proposal.rejected",
                    resource_type="execution_proposal",
                    resource_id=str(proposal_id),
                    metadata={"dataset_id": str(dataset_id)},
                    correlation_id=correlation_id,
                ),
            )
            return ExecutionProposalRead.model_validate(updated)
