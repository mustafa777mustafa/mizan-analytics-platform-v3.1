"""Central Error Registry, Prometheus metrics exposition, and Langfuse-compatible correlation telemetry."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.logging import get_logger

logger = get_logger(__name__)


class ErrorRecord(BaseModel):
    """Sanitized central error record linked by correlation ID across workflow/stage/operation/agent."""

    error_id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    correlation_id: str
    category: str
    severity: str = "error"
    message: str
    tenant_id: str | None = None
    project_id: str | None = None
    session_id: str | None = None
    workflow_run_id: str | None = None
    stage_number: int | None = None
    operation_key: str | None = None
    agent_id: str | None = None
    resolved: bool = False


class CentralErrorRegistry:
    """Thread-safe ring-buffered error registry integrated with structured logging and Admin API."""

    def __init__(self, *, max_records: int = 500) -> None:
        self._lock = threading.Lock()
        self._max_records = max_records
        self._records: list[ErrorRecord] = []

    def record_error(
        self,
        *,
        correlation_id: str,
        category: str,
        message: str,
        severity: str = "error",
        tenant_id: str | None = None,
        project_id: str | None = None,
        session_id: str | None = None,
        workflow_run_id: str | None = None,
        stage_number: int | None = None,
        operation_key: str | None = None,
        agent_id: str | None = None,
    ) -> ErrorRecord:
        entry = ErrorRecord(
            correlation_id=correlation_id,
            category=category,
            severity=severity,
            message=message[:500],
            tenant_id=tenant_id,
            project_id=project_id,
            session_id=session_id,
            workflow_run_id=workflow_run_id,
            stage_number=stage_number,
            operation_key=operation_key,
            agent_id=agent_id,
        )
        with self._lock:
            self._records.append(entry)
            if len(self._records) > self._max_records:
                self._records = self._records[-self._max_records :]

        logger.error(
            "central_error_recorded",
            error_id=entry.error_id,
            correlation_id=correlation_id,
            category=category,
            severity=severity,
            tenant_id=tenant_id,
            project_id=project_id,
            workflow_run_id=workflow_run_id,
            stage_number=stage_number,
            operation_key=operation_key,
            agent_id=agent_id,
        )
        return entry

    def list_recent(
        self,
        *,
        limit: int = 50,
        category: str | None = None,
        severity: str | None = None,
        resolved: bool | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = self._records
            if category:
                items = [r for r in items if r.category == category]
            if severity:
                items = [r for r in items if r.severity == severity]
            if resolved is not None:
                items = [r for r in items if r.resolved is resolved]
            return [r.model_dump(mode="json") for r in reversed(items[-limit:])]

    def resolve_error(self, error_id: str) -> bool:
        with self._lock:
            for rec in self._records:
                if rec.error_id == error_id:
                    rec.resolved = True
                    return True
        return False

    def summary(self) -> dict[str, Any]:
        with self._lock:
            by_category: dict[str, int] = {}
            by_severity: dict[str, int] = {}
            for rec in self._records:
                by_category[rec.category] = by_category.get(rec.category, 0) + 1
                by_severity[rec.severity] = by_severity.get(rec.severity, 0) + 1
            return {
                "total_recorded": len(self._records),
                "unresolved_count": sum(1 for r in self._records if not r.resolved),
                "by_category": by_category,
                "by_severity": by_severity,
                "recent": [r.model_dump(mode="json") for r in reversed(self._records[-20:])],
            }


def persist_error_event(
    session_factory: Any,
    entry: ErrorRecord,
    *,
    internal_detail: str | None = None,
) -> None:
    """Best-effort persistence of a sanitized error record into platform_error_events."""
    if session_factory is None:
        return
    try:
        from sqlalchemy import text
        from app.core.sanitization import sanitize_text_for_pg

        with session_factory() as session, session.begin():
            session.execute(
                text(
                    "INSERT INTO platform_error_events "
                    "(id, correlation_id, severity, service, tenant_id, project_id, workflow_run_id, "
                    "stage_number, safe_message, internal_detail, resolved) "
                    "VALUES (:id, :corr, :sev, :svc, :tid, :pid, :rid, :st, :msg, :det, false)"
                ),
                {
                    "id": entry.error_id,
                    "corr": sanitize_text_for_pg(entry.correlation_id)[:128],
                    "sev": entry.severity[:32],
                    "svc": entry.category[:64],
                    "tid": entry.tenant_id,
                    "pid": entry.project_id,
                    "rid": entry.workflow_run_id,
                    "st": entry.stage_number,
                    "msg": sanitize_text_for_pg(entry.message)[:500],
                    "det": sanitize_text_for_pg(internal_detail)[:1000] if internal_detail else None,
                },
            )
    except Exception:
        pass


def persist_platform_audit(
    session_factory: Any,
    *,
    actor_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    correlation_id: str,
    metadata: dict[str, Any],
) -> None:
    """Best-effort persistence of platform admin audit events into platform_audit_records."""
    if session_factory is None:
        return
    try:
        import json
        from sqlalchemy import text
        from app.core.sanitization import sanitize_jsonb_value

        clean_meta = json.dumps(sanitize_jsonb_value(metadata))
        with session_factory() as session, session.begin():
            session.execute(
                text(
                    "INSERT INTO platform_audit_records "
                    "(actor_id, action, resource_type, resource_id, event_metadata, correlation_id) "
                    "VALUES (:aid, :act, :rt, :rid, CAST(:meta AS jsonb), :corr)"
                ),
                {
                    "aid": actor_id,
                    "act": action[:128],
                    "rt": resource_type[:64],
                    "rid": resource_id[:128] if resource_id else None,
                    "meta": clean_meta,
                    "corr": correlation_id[:128],
                },
            )
    except Exception:
        pass


class LangfuseTraceEvent(BaseModel):
    """Correlation-linked trace span compatible with Langfuse ingestion & local Admin inspection."""

    trace_id: str
    span_id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    name: str
    correlation_id: str
    tenant_id: str | None = None
    project_id: str | None = None
    workflow_run_id: str | None = None
    stage_number: int | None = None
    operation_key: str | None = None
    agent_id: str | None = None
    status: str = "ok"
    duration_ms: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class LangfuseTelemetryBridge:
    """Emits sanitized workflow/preprocessing/agent trace spans with correlation IDs."""

    def __init__(self, *, max_spans: int = 500) -> None:
        self._lock = threading.Lock()
        self._max_spans = max_spans
        self._spans: list[LangfuseTraceEvent] = []

    def emit_span(
        self,
        *,
        name: str,
        correlation_id: str,
        status: str = "ok",
        duration_ms: float = 0.0,
        tenant_id: str | None = None,
        project_id: str | None = None,
        workflow_run_id: str | None = None,
        stage_number: int | None = None,
        operation_key: str | None = None,
        agent_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LangfuseTraceEvent:
        span = LangfuseTraceEvent(
            trace_id=correlation_id,
            name=name,
            correlation_id=correlation_id,
            tenant_id=tenant_id,
            project_id=project_id,
            workflow_run_id=workflow_run_id,
            stage_number=stage_number,
            operation_key=operation_key,
            agent_id=agent_id,
            status=status,
            duration_ms=round(duration_ms, 2),
            metadata=metadata or {},
        )
        with self._lock:
            self._spans.append(span)
            if len(self._spans) > self._max_spans:
                self._spans = self._spans[-self._max_spans :]
        return span

    def summary(self, *, limit: int = 25) -> dict[str, Any]:
        with self._lock:
            return {
                "total_spans": len(self._spans),
                "recent_spans": [s.model_dump(mode="json") for s in reversed(self._spans[-limit:])],
            }


class MizanMetricsRegistry:
    """Thread-safe Prometheus text-format metrics registry for workflow, preprocessing, AI, and errors."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        self._duration_sum: dict[str, float] = {}
        self._duration_count: dict[str, int] = {}

    def inc(self, name: str, labels: dict[str, str] | None = None, value: float = 1.0) -> None:
        label_tuple = tuple(sorted((labels or {}).items()))
        key = (name, label_tuple)
        with self._lock:
            self._counters[key] = self._counters.get(key, 0.0) + value

    def observe_duration(self, metric_name: str, duration_seconds: float) -> None:
        with self._lock:
            self._duration_sum[metric_name] = (
                self._duration_sum.get(metric_name, 0.0) + max(0.0, duration_seconds)
            )
            self._duration_count[metric_name] = self._duration_count.get(metric_name, 0) + 1

    def render_prometheus_text(self) -> str:
        lines: list[str] = []
        with self._lock:
            emitted_headers: set[str] = set()
            for (name, label_tuple), value in sorted(self._counters.items()):
                if name not in emitted_headers:
                    lines.append(f"# TYPE {name} counter")
                    emitted_headers.add(name)
                if label_tuple:
                    rendered_labels = ",".join(
                        f'{k}="{v.replace(chr(34), "")}"' for k, v in label_tuple
                    )
                    lines.append(f"{name}{{{rendered_labels}}} {value}")
                else:
                    lines.append(f"{name} {value}")

            for name, total_sum in sorted(self._duration_sum.items()):
                count = self._duration_count.get(name, 0)
                lines.append(f"# TYPE {name} summary")
                lines.append(f"{name}_sum {round(total_sum, 6)}")
                lines.append(f"{name}_count {count}")
        return "\n".join(lines) + ("\n" if lines else "")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            counters = [
                {"name": name, "labels": dict(label_tuple), "value": val}
                for (name, label_tuple), val in sorted(self._counters.items())
            ]
            durations = {
                name: {
                    "sum_seconds": round(self._duration_sum[name], 6),
                    "count": self._duration_count.get(name, 0),
                }
                for name in sorted(self._duration_sum.keys())
            }
            return {"counters": counters, "durations": durations}


error_registry = CentralErrorRegistry()
metrics_registry = MizanMetricsRegistry()
langfuse_bridge = LangfuseTelemetryBridge()
