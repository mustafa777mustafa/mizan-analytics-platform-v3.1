"""Unit tests for intelligent decision modes, policy precedence, conflict detection, and monitoring."""

from app.core.monitoring import (
    CentralErrorRegistry,
    LangfuseTelemetryBridge,
    MizanMetricsRegistry,
)
from app.modules.workflows.decision_policy import (
    PolicyConflictError,
    PolicyOverrideConfig,
    normalize_decision_mode,
    resolve_effective_policy,
    validate_policy_hierarchy,
)
import pytest


def test_decision_mode_normalization_and_canonical_semantics() -> None:
    assert normalize_decision_mode(None) == "human_approval"
    assert normalize_decision_mode("guided") == "human_approval"
    assert normalize_decision_mode("advisor") == "advisor"
    assert normalize_decision_mode("human_approval") == "human_approval"
    assert normalize_decision_mode("autonomous") == "autonomous"
    assert normalize_decision_mode("manual") == "manual"
    with pytest.raises(PolicyConflictError):
        normalize_decision_mode("unknown_mode")


def test_policy_precedence_operation_stage_session_project() -> None:
    project_cfg = {
        "default_mode": "manual",
        "stage_overrides": {"5": "advisor"},
        "operation_overrides": {"missing_median": "autonomous"},
    }
    session_cfg = {
        "default_mode": "human_approval",
        "stage_overrides": {"5": "advisor"},
        "operation_overrides": {"missing_median": "autonomous", "dup_remove": "autonomous"},
    }

    # Project default wins over system default
    p0 = resolve_effective_policy(project_policy=project_cfg)
    assert p0.canonical_mode == "manual"
    assert p0.resolved_from == "project"
    assert not p0.allow_autonomous_decision

    # Session overrides project
    p1 = resolve_effective_policy(project_policy=project_cfg, session_policy=session_cfg)
    assert p1.canonical_mode == "human_approval"
    assert p1.resolved_from == "session"
    assert p1.requires_explicit_approval

    # Stage overrides session
    p2 = resolve_effective_policy(
        project_policy=project_cfg, session_policy=session_cfg, stage_number=5
    )
    assert p2.canonical_mode == "advisor"
    assert p2.resolved_from == "stage"
    assert p2.ai_recommends and p2.requires_explicit_approval

    # Operation overrides stage: non-destructive auto-executes in autonomous
    p3 = resolve_effective_policy(
        project_policy=project_cfg,
        session_policy=session_cfg,
        stage_number=5,
        operation_key="missing_median",
        is_destructive=False,
    )
    assert p3.canonical_mode == "autonomous"
    assert p3.resolved_from == "operation"
    assert p3.auto_execute_safe is True
    assert p3.requires_explicit_approval is False

    # Destructive operation in autonomous mode STILL requires explicit approval
    p4 = resolve_effective_policy(
        project_policy=project_cfg,
        session_policy=session_cfg,
        stage_number=5,
        operation_key="dup_remove",
        is_destructive=True,
    )
    assert p4.canonical_mode == "autonomous"
    assert p4.auto_execute_destructive is False
    assert p4.requires_explicit_approval is True


def test_policy_conflict_validation_blocks_unsafe_combinations() -> None:
    with pytest.raises(PolicyConflictError):
        validate_policy_hierarchy(
            project_policy=PolicyOverrideConfig(
                default_mode="manual", allow_destructive_autonomous=True
            )
        )
    with pytest.raises(PolicyConflictError):
        validate_policy_hierarchy(
            project_policy=PolicyOverrideConfig(stage_overrides={"99": "advisor"})
        )
    with pytest.raises(PolicyConflictError):
        validate_policy_hierarchy(
            project_policy=PolicyOverrideConfig(default_mode="manual"),
            session_policy=PolicyOverrideConfig(
                operation_overrides={"missing_mean": "autonomous"}
            ),
        )


def test_monitoring_error_registry_prometheus_and_langfuse() -> None:
    err_reg = CentralErrorRegistry(max_records=10)
    rec = err_reg.record_error(
        correlation_id="corr-123",
        category="preprocessing_validation",
        message="Invalid column",
        project_id="proj-1",
        workflow_run_id="wf-1",
        stage_number=5,
        operation_key="missing_mean",
    )
    assert rec.correlation_id == "corr-123"
    summary = err_reg.summary()
    assert summary["total_recorded"] == 1
    assert summary["by_category"]["preprocessing_validation"] == 1
    assert len(err_reg.list_recent(category="preprocessing_validation")) == 1

    metrics = MizanMetricsRegistry()
    metrics.inc("mizan_preprocessing_operations_total", {"operation": "missing_mean", "status": "success"})
    metrics.observe_duration("mizan_preprocessing_duration_seconds", 0.125)
    prom_text = metrics.render_prometheus_text()
    assert "mizan_preprocessing_operations_total" in prom_text
    assert 'operation="missing_mean"' in prom_text
    assert "mizan_preprocessing_duration_seconds_count 1" in prom_text

    lf = LangfuseTelemetryBridge(max_spans=10)
    span = lf.emit_span(
        name="preprocessing.missing_mean",
        correlation_id="corr-123",
        workflow_run_id="wf-1",
        stage_number=5,
        operation_key="missing_mean",
        duration_ms=12.3,
    )
    assert span.trace_id == "corr-123"
    assert lf.summary()["total_spans"] == 1
