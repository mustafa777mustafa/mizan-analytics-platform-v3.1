"""Tenant-isolated preprocessing service with policy enforcement, versioned execution, and recommendation lifecycle."""

from __future__ import annotations

import hashlib
import io
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.interfaces import ObjectStorageAdapter
from app.core.monitoring import error_registry, langfuse_bridge, metrics_registry
from app.db.session import tenant_scoped_transaction
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.tenants.schemas import TenantContext
from app.modules.preprocessing.detection import (
    MAX_ANALYSIS_SAMPLE_ROWS,
    build_affected_data,
    detect_affected,
    json_safe,
    profile_dataframe,
)
from app.modules.preprocessing.engine import (
    OperationPlan,
    PreprocessingValidationError,
    bilingual,
    generate_profile_recommendations,
    parse_dataset_for_preprocessing,
    run_deterministic_operation,
    validate_operation_plan,
)
from app.modules.preprocessing.registry import PREPROCESSING_OPERATIONS
from app.modules.preprocessing.models import (
    PreprocessingOperationLogModel,
    PreprocessingRecommendationModel,
)
from app.modules.preprocessing.schemas import (
    PolicyUpdateResponse,
    PreprocessingExecuteRequest,
    PreprocessingOperationLogRead,
    PreprocessingPreviewRequest,
    PreprocessingPreviewResponse,
    OperationDetectionRead,
    PreprocessingAnalysisResponse,
    PreprocessingHistoryDeleteResponse,
    PreprocessingRecommendationRead,
    RecommendationDecisionRequest,
)
from app.modules.projects.models import DatasetVersionModel
from app.modules.projects.schemas import DatasetVersionCreate
from app.modules.projects.service import DatasetServiceError, ProjectDatasetService
from app.modules.sources.models import DataLineageEdgeModel
from app.modules.storage.validation import build_dataset_object_key
from app.modules.workflows.decision_policy import (
    PolicyConflictError,
    PolicyOverrideConfig,
    resolve_effective_policy,
    validate_policy_hierarchy,
)
from app.modules.workflows.models import WorkflowRunModel


ANALYSIS_MAX_ROWS = 200_000
_KNOWN_FORMATS = ("csv", "xlsx", "parquet", "json")


def _resolve_version_source_type(
    *,
    storage_key: str | None,
    content_type: str | None,
    metadata_snapshot: Any,
    fallback: str,
) -> str:
    """Infer the byte format of a specific version (v1 may be xlsx, derived versions are csv)."""
    meta_source = metadata_snapshot.get("source_type") if isinstance(metadata_snapshot, dict) else None
    if isinstance(meta_source, str) and meta_source in _KNOWN_FORMATS:
        return meta_source
    if storage_key and "." in storage_key.rsplit("/", 1)[-1]:
        ext = storage_key.rsplit(".", 1)[-1].lower()
        if ext in _KNOWN_FORMATS:
            return ext
    ctype = (content_type or "").lower()
    if "csv" in ctype:
        return "csv"
    if "spreadsheetml" in ctype or "excel" in ctype:
        return "xlsx"
    if "parquet" in ctype:
        return "parquet"
    if "json" in ctype:
        return "json"
    return fallback


class PreprocessingService:
    """Orchestrates safe deterministic preprocessing, AI recommendations, and decision policies."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker,
        project_service: ProjectDatasetService,
        storage_adapter: ObjectStorageAdapter,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._project_service = project_service
        self._storage = storage_adapter
        self._audit = audit_repo or AuditRepository()

    def _load_dataframe(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int | None,
        correlation_id: str,
        allowed_roles: tuple[str, ...] = ("owner", "admin", "analyst", "viewer"),
    ) -> tuple[pd.DataFrame, Any, Any, int]:
        _ws_id, ds_meta = self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=allowed_roles,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds = self._project_service._repo.get_dataset_model(bound, ds_meta.id)
            if ds is None:
                raise DatasetServiceError(status_code=404, detail="Dataset not found.")
            proj = self._project_service._repo.get_project_model(bound, ds.project_id)
            if proj is None:
                raise DatasetServiceError(status_code=404, detail="Project not found.")
            target_ver = version_number or ds.current_version_number or 1
            matched_ver = bound.session.scalars(
                select(DatasetVersionModel).where(
                    DatasetVersionModel.dataset_id == ds.id,
                    DatasetVersionModel.version_number == target_ver,
                )
            ).first()
            if version_number is not None and matched_ver is None:
                raise DatasetServiceError(
                    status_code=404,
                    detail=bilingual(
                        f"الإصدار v{version_number} غير موجود لهذه البيانات.",
                        f"Dataset version v{version_number} does not exist.",
                    ),
                )
            storage_key = matched_ver.storage_key if matched_ver is not None else ds.storage_key
            # Each version keeps its own format: v1 may be xlsx while derived versions are csv.
            source_type = _resolve_version_source_type(
                storage_key=storage_key,
                content_type=matched_ver.content_type if matched_ver is not None else ds.content_type,
                metadata_snapshot=matched_ver.metadata_snapshot if matched_ver is not None else None,
                fallback=ds.source_type,
            )
            worksheet = (
                ds.schema_metadata.get("selected_worksheet")
                if isinstance(ds.schema_metadata, dict) and source_type == "xlsx"
                else None
            )
            if not storage_key:
                raise DatasetServiceError(
                    status_code=422,
                    detail=bilingual(
                        "لا توجد ملفات مخزنة لهذه البيانات بعد.",
                        "Dataset has no stored version bytes yet.",
                    ),
                )
        try:
            raw_bytes = self._storage.read_object_bytes(storage_key, max_bytes=100 * 1024 * 1024)
        except FileNotFoundError as exc:
            raise DatasetServiceError(
                status_code=404,
                detail=bilingual(
                    "ملف هذا الإصدار غير موجود في التخزين؛ أعد رفع الملف.",
                    "The stored file for this dataset version is missing; please re-upload it.",
                ),
            ) from exc
        try:
            df = parse_dataset_for_preprocessing(
                raw_bytes, source_type=source_type, worksheet_name=worksheet
            )
        except Exception as exc:  # noqa: BLE001 - unreadable bytes are a client-visible 422
            raise DatasetServiceError(
                status_code=422,
                detail=bilingual(
                    f"تعذرت قراءة ملف البيانات ({source_type}).",
                    f"The dataset file could not be parsed as {source_type}: {str(exc)[:200]}",
                ),
            ) from exc
        return df, ds, proj, target_ver

    def preview_operation(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: PreprocessingPreviewRequest,
        correlation_id: str,
    ) -> PreprocessingPreviewResponse:
        started = time.perf_counter()
        df, ds, _proj, target_ver = self._load_dataframe(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=payload.version_number,
            correlation_id=correlation_id,
        )
        try:
            spec, cols, params = validate_operation_plan(
                df=df,
                plan=OperationPlan(
                    operation_key=payload.operation_key,
                    columns=payload.columns,
                    parameters=payload.parameters,
                ),
                user_role=tenant_ctx.role,
                explicit_approval=True,
            )
            _result_df, output = run_deterministic_operation(
                df=df, spec=spec, columns=cols, parameters=params
            )
        except PreprocessingValidationError as exc:
            error_registry.record_error(
                correlation_id=correlation_id,
                category="preprocessing_validation",
                message=exc.detail,
                severity="warning",
                tenant_id=str(tenant_ctx.tenant_id),
                project_id=str(ds.project_id),
                operation_key=payload.operation_key,
            )
            raise DatasetServiceError(status_code=exc.status_code, detail=exc.detail) from exc

        metrics_registry.inc(
            "mizan_preprocessing_previews_total",
            {"operation": spec.key, "category": spec.category},
        )
        metrics_registry.observe_duration(
            "mizan_preprocessing_duration_seconds", time.perf_counter() - started
        )
        return PreprocessingPreviewResponse(
            dataset_id=dataset_id,
            source_version_number=target_ver,
            operation_key=output.operation_key,
            category=output.category,
            is_destructive=spec.is_destructive,
            risk_level=spec.risk_level,
            affected_rows=output.affected_rows,
            affected_columns=output.affected_columns,
            rows_before=output.rows_before,
            rows_after=output.rows_after,
            cols_before=output.cols_before,
            cols_after=output.cols_after,
            before_preview=output.before_preview,
            after_preview=output.after_preview,
            validation_passed=output.validation_passed,
            validation_report=output.validation_report,
            warnings=output.warnings,
            affected_data=output.affected_data,
            processing_results=output.processing_results,
            output_sample=output.output_sample,
            column_detection={**output.column_detection, "auto_detected": not payload.columns},
        )

    def execute_operation(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        payload: PreprocessingExecuteRequest,
        correlation_id: str,
        recommendation_id: UUID | None = None,
    ) -> PreprocessingOperationLogRead:
        started = time.perf_counter()
        df, ds, proj, source_ver = self._load_dataframe(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=payload.version_number,
            correlation_id=correlation_id,
            allowed_roles=("owner", "admin", "analyst"),
        )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            wf_run = (
                bound.session.get(WorkflowRunModel, payload.workflow_run_id)
                if payload.workflow_run_id
                else None
            )
            policy = resolve_effective_policy(
                project_policy=proj.policy_config,
                session_policy=wf_run.policy_config if wf_run else None,
                session_mode=wf_run.execution_mode if wf_run else None,
                stage_number=5,
                operation_key=payload.operation_key,
                is_destructive=False,  # re-evaluated below once spec is loaded
            )

        try:
            # Resolve spec first so is_destructive feeds into policy check
            from app.modules.preprocessing.registry import get_operation_spec

            try:
                prelim_spec = get_operation_spec(payload.operation_key)
            except KeyError as exc:
                raise PreprocessingValidationError(str(exc)) from exc

            policy = resolve_effective_policy(
                project_policy=proj.policy_config,
                session_policy=wf_run.policy_config if wf_run else None,
                session_mode=wf_run.execution_mode if wf_run else None,
                stage_number=5,
                operation_key=prelim_spec.key,
                is_destructive=prelim_spec.is_destructive,
            )

            spec, cols, params = validate_operation_plan(
                df=df,
                plan=OperationPlan(
                    operation_key=payload.operation_key,
                    columns=payload.columns,
                    parameters=payload.parameters,
                ),
                user_role=tenant_ctx.role,
                policy=policy,
                explicit_approval=payload.explicit_approval,
            )
            result_df, output = run_deterministic_operation(
                df=df, spec=spec, columns=cols, parameters=params
            )
        except (PreprocessingValidationError, PolicyConflictError) as exc:
            detail = exc.detail if isinstance(exc, PreprocessingValidationError) else str(exc)
            status_code = exc.status_code if isinstance(exc, PreprocessingValidationError) else 422
            error_registry.record_error(
                correlation_id=correlation_id,
                category="preprocessing_execution_blocked",
                message=detail,
                severity="warning",
                tenant_id=str(tenant_ctx.tenant_id),
                project_id=str(ds.project_id),
                workflow_run_id=str(payload.workflow_run_id) if payload.workflow_run_id else None,
                stage_number=5,
                operation_key=payload.operation_key,
            )
            metrics_registry.inc(
                "mizan_preprocessing_operations_total",
                {"operation": payload.operation_key, "status": "blocked"},
            )
            raise DatasetServiceError(status_code=status_code, detail=detail) from exc

        csv_buf = io.StringIO()
        result_df.to_csv(csv_buf, index=False)
        new_bytes = csv_buf.getvalue().encode("utf-8")
        checksum = hashlib.sha256(new_bytes).hexdigest()

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ds_locked = self._project_service._repo.get_dataset_model(bound, dataset_id)
            assert ds_locked is not None
            proj_locked = self._project_service._repo.get_project_model(bound, ds_locked.project_id)
            assert proj_locked is not None
            next_ver = (ds_locked.current_version_number or 1) + 1
            version_id = uuid4()
            storage_key = build_dataset_object_key(
                tenant_id=tenant_ctx.tenant_id,
                workspace_id=proj_locked.workspace_id,
                project_id=ds_locked.project_id,
                dataset_id=ds_locked.id,
                version_id=version_id,
                source_type="csv",
            )
            self._storage.store_stream(  # type: ignore[attr-defined]
                key=storage_key,
                chunks=[new_bytes],
                expected_byte_size=len(new_bytes),
                content_type="text/csv",
            )
            created_ver = self._project_service._repo.create_dataset_version(
                bound,
                DatasetVersionCreate(
                    dataset_id=ds_locked.id,
                    version_number=next_ver,
                    storage_key=storage_key,
                    content_type="text/csv",
                    byte_size=len(new_bytes),
                    sha256_checksum=checksum,
                    metadata_snapshot={
                        "reason": f"preprocessing:{spec.key}",
                        "source_version_number": source_ver,
                    },
                    created_by=tenant_ctx.user_id,
                ),
            )
            ds_locked.storage_key = storage_key
            ds_locked.byte_size = len(new_bytes)
            ds_locked.sha256_checksum = checksum
            ds_locked.current_version_number = next_ver
            ds_locked.source_type = "csv"

            log_row = PreprocessingOperationLogModel(
                tenant_id=tenant_ctx.tenant_id,
                project_id=ds_locked.project_id,
                dataset_id=ds_locked.id,
                workflow_run_id=payload.workflow_run_id,
                recommendation_id=recommendation_id,
                source_version_number=source_ver,
                target_version_number=next_ver,
                operation_key=spec.key,
                category=spec.category,
                decision_mode=policy.canonical_mode,
                parameters=json_safe(params),
                affected_columns=output.affected_columns,
                affected_rows=output.affected_rows,
                before_preview=output.before_preview,
                after_preview=output.after_preview,
                validation_report=json_safe(output.validation_report),
                rollback_metadata={
                    **json_safe(output.rollback_metadata),
                    "source_version_number": source_ver,
                    "target_version_number": next_ver,
                    "target_version_id": str(created_ver.id),
                },
                correlation_id=correlation_id,
                executed_by=tenant_ctx.user_id,
            )
            bound.session.add(log_row)
            bound.session.add(
                DataLineageEdgeModel(
                    tenant_id=tenant_ctx.tenant_id,
                    project_id=ds_locked.project_id,
                    source_node_type="dataset_version",
                    source_node_id=f"{ds_locked.id}:v{source_ver}",
                    source_label=f"{ds_locked.name} v{source_ver}",
                    target_node_type="dataset_version",
                    target_node_id=f"{ds_locked.id}:v{next_ver}",
                    target_label=f"{ds_locked.name} v{next_ver}",
                    relationship="transformed_into",
                    workflow_run_id=payload.workflow_run_id,
                    stage_number=6,
                    metadata_json={
                        "operation_key": spec.key,
                        "affected_rows": output.affected_rows,
                        "recommendation_id": str(recommendation_id) if recommendation_id else None,
                    },
                )
            )
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="dataset.preprocessing_executed",
                    resource_type="dataset",
                    resource_id=str(ds_locked.id),
                    metadata={
                        "operation_key": spec.key,
                        "source_version": source_ver,
                        "target_version": next_ver,
                        "affected_rows": output.affected_rows,
                    },
                    correlation_id=correlation_id,
                ),
            )
            bound.session.flush()
            bound.session.refresh(log_row)

        duration_s = time.perf_counter() - started
        metrics_registry.inc(
            "mizan_preprocessing_operations_total",
            {"operation": spec.key, "status": "success"},
        )
        metrics_registry.observe_duration("mizan_preprocessing_duration_seconds", duration_s)
        langfuse_bridge.emit_span(
            name=f"preprocessing.{spec.key}",
            correlation_id=correlation_id,
            status="ok",
            duration_ms=duration_s * 1000.0,
            tenant_id=str(tenant_ctx.tenant_id),
            project_id=str(ds.project_id),
            workflow_run_id=str(payload.workflow_run_id) if payload.workflow_run_id else None,
            stage_number=5,
            operation_key=spec.key,
            metadata={"affected_rows": output.affected_rows, "target_version": next_ver},
        )
        result = PreprocessingOperationLogRead.model_validate(log_row)
        return result.model_copy(
            update={
                "affected_data": output.affected_data,
                "processing_results": output.processing_results,
                "output_sample": output.output_sample,
                "column_detection": {**output.column_detection, "auto_detected": not payload.columns},
            }
        )

    def generate_recommendations(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        workflow_run_id: UUID | None,
        version_number: int | None,
        correlation_id: str,
    ) -> list[PreprocessingRecommendationRead]:
        df, ds, proj, _ver = self._load_dataframe(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            wf_run = bound.session.get(WorkflowRunModel, workflow_run_id) if workflow_run_id else None
            policy = resolve_effective_policy(
                project_policy=proj.policy_config,
                session_policy=wf_run.policy_config if wf_run else None,
                session_mode=wf_run.execution_mode if wf_run else None,
                stage_number=5,
            )
            try:
                drafts = generate_profile_recommendations(
                    df=df, decision_mode=policy.canonical_mode
                )
            except Exception as exc:  # noqa: BLE001 - data-dependent profiling failure -> 422
                raise DatasetServiceError(
                    status_code=422,
                    detail=bilingual(
                        "تعذر تحليل البيانات لتوليد التوصيات.",
                        f"Recommendations could not be generated for this data ({type(exc).__name__}).",
                    ),
                ) from exc
            created: list[PreprocessingRecommendationRead] = []
            for d in drafts:
                rec = PreprocessingRecommendationModel(
                    tenant_id=tenant_ctx.tenant_id,
                    project_id=ds.project_id,
                    dataset_id=ds.id,
                    workflow_run_id=workflow_run_id,
                    detected_issue=d.detected_issue,
                    affected_columns=d.affected_columns,
                    evidence=d.evidence,
                    recommended_operation=d.recommended_operation,
                    recommended_parameters=d.recommended_parameters,
                    alternative_operations=d.alternative_operations,
                    explanation=d.explanation,
                    expected_impact=d.expected_impact,
                    risk_level=d.risk_level,
                    confidence_score=d.confidence_score,
                    decision_mode=d.decision_mode,
                    approval_status="pending",
                    decision_history=[
                        {
                            "event": "generated",
                            "timestamp": datetime.now(UTC).isoformat(),
                            "correlation_id": correlation_id,
                            "decision_mode": d.decision_mode,
                        }
                    ],
                    correlation_id=correlation_id,
                    created_by=tenant_ctx.user_id,
                )
                bound.session.add(rec)
                bound.session.flush()
                bound.session.refresh(rec)
                created.append(PreprocessingRecommendationRead.model_validate(rec))

        metrics_registry.inc(
            "mizan_ai_recommendations_generated_total",
            {"mode": policy.canonical_mode},
            value=float(len(created)),
        )
        return created

    def list_recommendations(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> list[PreprocessingRecommendationRead]:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            stmt = (
                select(PreprocessingRecommendationModel)
                .where(PreprocessingRecommendationModel.dataset_id == dataset_id)
                .order_by(PreprocessingRecommendationModel.created_at.desc())
            )
            rows = list(bound.session.scalars(stmt).all())
            return [PreprocessingRecommendationRead.model_validate(r) for r in rows]

    def decide_recommendation(
        self,
        *,
        tenant_ctx: TenantContext,
        recommendation_id: UUID,
        payload: RecommendationDecisionRequest,
        correlation_id: str,
    ) -> PreprocessingRecommendationRead:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            rec = bound.session.get(PreprocessingRecommendationModel, recommendation_id)
            if rec is None:
                raise DatasetServiceError(status_code=404, detail="Recommendation not found.")
            rec_dataset_id = rec.dataset_id
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=rec_dataset_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            rec = bound.session.get(PreprocessingRecommendationModel, recommendation_id)
            assert rec is not None

            history = list(rec.decision_history or [])
            now_iso = datetime.now(UTC).isoformat()

            if payload.action in ("reject", "skip", "defer"):
                status_map = {
                    "reject": "rejected",
                    "skip": "skipped",
                    "defer": "deferred",
                }
                rec.approval_status = status_map[payload.action]
                history.append(
                    {
                        "event": payload.action,
                        "actor_id": str(tenant_ctx.user_id),
                        "rationale": payload.rationale,
                        "timestamp": now_iso,
                        "correlation_id": correlation_id,
                        "approved": False,
                    }
                )
                rec.decision_history = history
                rec.correlation_id = correlation_id
                self._audit.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=tenant_ctx.user_id,
                        actor_type="user",
                        action=f"preprocessing.recommendation_{payload.action}",
                        resource_type="preprocessing_recommendation",
                        resource_id=str(rec.id),
                        metadata={"approved": False, "rationale": payload.rationale},
                        correlation_id=correlation_id,
                    ),
                )
                bound.session.flush()
                bound.session.refresh(rec)
                metrics_registry.inc(
                    "mizan_ai_recommendations_decisions_total",
                    {"action": payload.action},
                )
                return PreprocessingRecommendationRead.model_validate(rec)

            if rec.approval_status in ("rejected", "approved_executed", "modified_executed"):
                raise DatasetServiceError(
                    409,
                    f"Recommendation is already '{rec.approval_status}' and cannot be executed.",
                )

            op_key = (
                payload.modified_operation
                if payload.action == "modify" and payload.modified_operation
                else rec.recommended_operation
            )
            cols = (
                payload.modified_columns
                if payload.action == "modify" and payload.modified_columns is not None
                else list(rec.affected_columns)
            )
            params = (
                payload.modified_parameters
                if payload.action == "modify" and payload.modified_parameters is not None
                else dict(rec.recommended_parameters)
            )
            if payload.action == "modify" and payload.require_reapproval:
                rec.modified_operation = op_key
                rec.modified_parameters = params
                rec.recommended_operation = op_key
                rec.affected_columns = cols
                rec.recommended_parameters = params
                rec.approval_status = "pending"
                history = list(rec.decision_history or [])
                history.append(
                    {
                        "event": "modified_pending_reapproval",
                        "actor_id": str(tenant_ctx.user_id),
                        "operation_key": op_key,
                        "rationale": payload.rationale,
                        "timestamp": datetime.now(UTC).isoformat(),
                        "correlation_id": correlation_id,
                        "approved": False,
                    }
                )
                rec.decision_history = history
                bound.session.flush()
                bound.session.refresh(rec)
                return PreprocessingRecommendationRead.model_validate(rec)
            dataset_id = rec.dataset_id
            wf_run_id = rec.workflow_run_id

        # Execute deterministically outside the lock before finalizing status
        log_read = self.execute_operation(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=PreprocessingExecuteRequest(
                operation_key=op_key,
                columns=cols,
                parameters=params,
                workflow_run_id=wf_run_id,
                explicit_approval=True,
            ),
            correlation_id=correlation_id,
            recommendation_id=recommendation_id,
        )

        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            rec = bound.session.get(PreprocessingRecommendationModel, recommendation_id)
            assert rec is not None
            history = list(rec.decision_history or [])
            rec.approval_status = (
                "modified_executed" if payload.action == "modify" else "approved_executed"
            )
            if payload.action == "modify":
                rec.modified_operation = op_key
                rec.modified_parameters = params
            ver_id_str = log_read.rollback_metadata.get("target_version_id")
            rec.result_version_id = UUID(ver_id_str) if ver_id_str else None
            history.append(
                {
                    "event": payload.action,
                    "actor_id": str(tenant_ctx.user_id),
                    "operation_key": op_key,
                    "target_version": log_read.target_version_number,
                    "rationale": payload.rationale,
                    "timestamp": datetime.now(UTC).isoformat(),
                    "correlation_id": correlation_id,
                    "approved": True,
                }
            )
            rec.decision_history = history
            rec.correlation_id = correlation_id
            bound.session.flush()
            bound.session.refresh(rec)
            metrics_registry.inc(
                "mizan_ai_recommendations_decisions_total",
                {"action": payload.action},
            )
            return PreprocessingRecommendationRead.model_validate(rec)

    def list_history(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        correlation_id: str,
    ) -> list[PreprocessingOperationLogRead]:
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            stmt = (
                select(PreprocessingOperationLogModel)
                .where(PreprocessingOperationLogModel.dataset_id == dataset_id)
                .order_by(PreprocessingOperationLogModel.created_at.desc())
            )
            rows = list(bound.session.scalars(stmt).all())
            return [PreprocessingOperationLogRead.model_validate(r) for r in rows]

    def analyze_dataset(
        self,
        *,
        tenant_ctx: TenantContext,
        dataset_id: UUID,
        version_number: int | None,
        correlation_id: str,
    ) -> PreprocessingAnalysisResponse:
        """Stage-1 profile + per-operation affected-column detection (read-only, viewer allowed)."""
        df, ds, _proj, target_ver = self._load_dataframe(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            version_number=version_number,
            correlation_id=correlation_id,
        )
        sampled = len(df) > ANALYSIS_MAX_ROWS
        frame = df.head(ANALYSIS_MAX_ROWS) if sampled else df
        profile = profile_dataframe(frame)
        if sampled:
            profile["row_count"] = int(len(df))
        operations: list[OperationDetectionRead] = []
        for spec in PREPROCESSING_OPERATIONS:
            detection = detect_affected(
                frame,
                operation_key=spec.key,
                category=spec.category,
                parameters={p.name: p.default for p in spec.parameters if p.default is not None},
            )
            sample = build_affected_data(frame, detection, limit=MAX_ANALYSIS_SAMPLE_ROWS)
            operations.append(
                OperationDetectionRead(
                    operation_key=spec.key,
                    category=spec.category,
                    recommended=detection.recommended,
                    reason_ar=detection.reason_ar,
                    reason_en=detection.reason_en,
                    detected_columns=list(detection.columns),
                    detection_reliable=detection.reliable,
                    affected_row_count=int(sample["total_affected_rows"]),
                    affected_cells_count=int(sample["affected_cells_count"]),
                    per_column_counts=sample["per_column_counts"],
                    sample=sample,
                )
            )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            ver = bound.session.scalars(
                select(DatasetVersionModel).where(
                    DatasetVersionModel.dataset_id == ds.id,
                    DatasetVersionModel.version_number == target_ver,
                )
            ).first()
            version_count = len(
                bound.session.scalars(
                    select(DatasetVersionModel.id).where(DatasetVersionModel.dataset_id == ds.id)
                ).all()
            )
            source = {
                "name": ds.name,
                "source_type": ds.source_type,
                "original_filename": ds.original_filename,
                "content_type": (ver.content_type if ver is not None else None) or ds.content_type,
                "byte_size": (ver.byte_size if ver is not None else None) or ds.byte_size,
                "status": ds.status,
                "current_version_number": ds.current_version_number,
                "analyzed_version_number": target_ver,
                "version_count": version_count,
                "created_at": ds.created_at.isoformat() if ds.created_at else None,
                "version_created_at": ver.created_at.isoformat() if ver is not None and ver.created_at else None,
                "selected_worksheet": (
                    ds.schema_metadata.get("selected_worksheet")
                    if isinstance(ds.schema_metadata, dict)
                    else None
                ),
            }
        metrics_registry.inc("mizan_preprocessing_analysis_total", {"status": "success"})
        return PreprocessingAnalysisResponse(
            dataset_id=dataset_id,
            version_number=target_ver,
            source=json_safe(source),
            profile=profile,
            operations=operations,
            analyzed_rows=int(len(frame)),
            sampled=sampled,
        )

    def delete_history_entry(
        self,
        *,
        tenant_ctx: TenantContext,
        log_id: UUID,
        correlation_id: str,
    ) -> PreprocessingHistoryDeleteResponse:
        """Delete a saved preparation result (history entry). Dataset versions stay immutable."""
        not_found = DatasetServiceError(
            status_code=404,
            detail=bilingual("سجل التجهيز غير موجود.", "Preprocessing history entry not found."),
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.get(PreprocessingOperationLogModel, log_id)
            if row is None:
                raise not_found
            ds_id = row.dataset_id
        # Workspace role check (owner/admin/analyst); viewers and other workspaces get 403.
        self._project_service._require_dataset_access(
            tenant_ctx=tenant_ctx,
            dataset_id=ds_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            row = bound.session.get(PreprocessingOperationLogModel, log_id)
            if row is None:
                raise not_found
            meta = {
                "dataset_id": str(row.dataset_id),
                "operation_key": row.operation_key,
                "source_version": row.source_version_number,
                "target_version": row.target_version_number,
            }
            bound.session.delete(row)
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="preprocessing.history_entry_deleted",
                    resource_type="preprocessing_operation_log",
                    resource_id=str(log_id),
                    metadata=meta,
                    correlation_id=correlation_id,
                ),
            )
            bound.session.flush()
        metrics_registry.inc("mizan_preprocessing_history_deleted_total", {"status": "success"})
        return PreprocessingHistoryDeleteResponse(id=log_id, deleted=True)

    def update_project_policy(
        self,
        *,
        tenant_ctx: TenantContext,
        project_id: UUID,
        policy: PolicyOverrideConfig,
        correlation_id: str,
    ) -> PolicyUpdateResponse:
        try:
            validate_policy_hierarchy(project_policy=policy)
        except PolicyConflictError as exc:
            raise DatasetServiceError(status_code=422, detail=str(exc)) from exc

        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=project_id,
            allowed_roles=("owner", "admin"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            proj = self._project_service._repo.get_project_model(bound, project_id)
            assert proj is not None
            proj.policy_config = policy.model_dump(mode="json")
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="project.policy_updated",
                    resource_type="project",
                    resource_id=str(project_id),
                    metadata={"policy": proj.policy_config},
                    correlation_id=correlation_id,
                ),
            )
            bound.session.flush()
            return PolicyUpdateResponse(
                scope="project", target_id=project_id, policy=proj.policy_config
            )

    def update_workflow_policy(
        self,
        *,
        tenant_ctx: TenantContext,
        run_id: UUID,
        policy: PolicyOverrideConfig,
        correlation_id: str,
    ) -> PolicyUpdateResponse:
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            wf = bound.session.get(WorkflowRunModel, run_id)
            if wf is None:
                raise DatasetServiceError(status_code=404, detail="Workflow run not found.")
            wf_project_id = wf.project_id
        self._project_service._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=wf_project_id,
            allowed_roles=("owner", "admin", "analyst"),
            correlation_id=correlation_id,
        )
        with tenant_scoped_transaction(self._session_factory, tenant_ctx) as bound:
            wf = bound.session.get(WorkflowRunModel, run_id)
            proj = self._project_service._repo.get_project_model(bound, wf_project_id)
            assert wf is not None and proj is not None
            try:
                proj_cfg = PolicyOverrideConfig.model_validate(proj.policy_config or {})
                validate_policy_hierarchy(project_policy=proj_cfg, session_policy=policy)
            except PolicyConflictError as exc:
                raise DatasetServiceError(status_code=422, detail=str(exc)) from exc

            wf.policy_config = policy.model_dump(mode="json")
            if policy.default_mode is not None:
                wf.execution_mode = policy.default_mode
            self._audit.append(
                bound,
                AuditRecordCreate(
                    actor_id=tenant_ctx.user_id,
                    actor_type="user",
                    action="workflow.policy_updated",
                    resource_type="workflow_run",
                    resource_id=str(run_id),
                    metadata={"policy": wf.policy_config},
                    correlation_id=correlation_id,
                ),
            )
            bound.session.flush()
            return PolicyUpdateResponse(
                scope="session", target_id=run_id, policy=wf.policy_config
            )
