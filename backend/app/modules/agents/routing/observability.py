"""Sanitized AI routing, usage, budget, and reliability observability store."""

import threading
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


_EXCHANGE_RATES: dict[str, tuple[float, str]] = {
    "USD": (1.0, "Base currency (1:1)"),
    "SAR": (3.75, "SAMA fixed peg (2026-12-09)"),
    "EGP": (49.50, "CBE reference rate (2026-12-09)"),
    "EUR": (0.92, "ECB reference rate (2026-12-09)"),
}


class RoutingTelemetryRecord(BaseModel):
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    tenant_id: str
    user_id: str | None = None
    project_id: str | None = None
    agent_id: str
    task_category: str
    routing_tier: str
    provider: str
    model: str
    primary_model: str | None = None
    key_id: str
    routing_reason: str
    status: str
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None
    input_cost_usd: float | None = None
    output_cost_usd: float | None = None
    original_currency: str = "USD"
    cost_basis: str = "estimated"
    pricing_config_date: str = "2026-12-09"
    retry_count: int = 0
    fallback_reason: str | None = None
    error_category: str | None = None


class RoutingObservabilityStore:
    """Tracks sanitized per-tenant, per-model, and reliability metrics (zero secrets/prompts)."""

    def __init__(self, *, max_events: int = 500) -> None:
        self._lock = threading.Lock()
        self._max_events = max_events
        self._events: list[RoutingTelemetryRecord] = []
        self._tenant_tokens: dict[str, int] = {}

    def record(self, event: RoutingTelemetryRecord) -> None:
        with self._lock:
            self._events.append(event)
            if len(self._events) > self._max_events:
                self._events = self._events[-self._max_events :]
            if event.total_tokens > 0:
                self._tenant_tokens[event.tenant_id] = (
                    self._tenant_tokens.get(event.tenant_id, 0) + event.total_tokens
                )

    def get_tenant_token_usage(self, tenant_id: str) -> int:
        with self._lock:
            return self._tenant_tokens.get(tenant_id, 0)

    def summary(
        self,
        *,
        reporting_currency: str = "USD",
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        cur = reporting_currency.upper()
        rate, rate_source = _EXCHANGE_RATES.get(cur, (1.0, "Fallback USD 1:1"))
        rate_date = datetime.now(UTC).date().isoformat()

        with self._lock:
            events = list(self._events)
            if date_from:
                events = [e for e in events if e.timestamp.date().isoformat() >= date_from]
            if date_to:
                events = [e for e in events if e.timestamp.date().isoformat() <= date_to]

            total = len(events)
            successes = sum(1 for e in events if e.status == "success")
            failures = total - successes
            fallbacks = sum(1 for e in events if e.fallback_reason)
            retry_total = sum(e.retry_count for e in events)
            input_tokens = sum(e.prompt_tokens for e in events)
            output_tokens = sum(e.completion_tokens for e in events)
            total_tokens = sum(e.total_tokens for e in events)
            avg_latency = (
                round(sum(e.latency_ms for e in events) / total, 2) if total > 0 else 0.0
            )
            avg_tokens = round(total_tokens / total, 1) if total > 0 else 0.0

            by_model: dict[str, int] = {}
            by_model_detail: dict[str, dict[str, Any]] = {}
            by_provider: dict[str, dict[str, Any]] = {}
            by_user: dict[str, int] = {}
            by_project: dict[str, int] = {}
            daily_usage: dict[str, dict[str, Any]] = {}

            est_input_usd = 0.0
            est_output_usd = 0.0
            confirmed_usd = 0.0

            for e in events:
                by_model[e.model] = by_model.get(e.model, 0) + 1
                md = by_model_detail.setdefault(
                    e.model,
                    {
                        "provider": e.provider,
                        "model": e.model,
                        "requests": 0,
                        "successful_requests": 0,
                        "failed_requests": 0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "total_tokens": 0,
                        "latency_sum_ms": 0.0,
                        "estimated_cost_usd": 0.0,
                    },
                )
                md["requests"] += 1
                if e.status == "success":
                    md["successful_requests"] += 1
                else:
                    md["failed_requests"] += 1
                md["input_tokens"] += e.prompt_tokens
                md["output_tokens"] += e.completion_tokens
                md["total_tokens"] += e.total_tokens
                md["latency_sum_ms"] += e.latency_ms

                ev_cost = float(e.estimated_cost_usd or 0.0)
                ev_in = float(e.input_cost_usd or (ev_cost * 0.4))
                ev_out = float(e.output_cost_usd or (ev_cost * 0.6))
                if e.cost_basis == "confirmed_provider_charge":
                    confirmed_usd += ev_cost
                else:
                    est_input_usd += ev_in
                    est_output_usd += ev_out
                md["estimated_cost_usd"] += ev_cost

                pv = by_provider.setdefault(
                    e.provider,
                    {
                        "provider": e.provider,
                        "requests": 0,
                        "failed_requests": 0,
                        "total_tokens": 0,
                        "estimated_cost_usd": 0.0,
                    },
                )
                pv["requests"] += 1
                if e.status != "success":
                    pv["failed_requests"] += 1
                pv["total_tokens"] += e.total_tokens
                pv["estimated_cost_usd"] += ev_cost

                if e.user_id:
                    by_user[e.user_id] = by_user.get(e.user_id, 0) + e.total_tokens
                if e.project_id:
                    by_project[e.project_id] = by_project.get(e.project_id, 0) + e.total_tokens

                day_key = e.timestamp.date().isoformat()
                dy = daily_usage.setdefault(
                    day_key,
                    {"date": day_key, "requests": 0, "total_tokens": 0, "estimated_cost_usd": 0.0},
                )
                dy["requests"] += 1
                dy["total_tokens"] += e.total_tokens
                dy["estimated_cost_usd"] += ev_cost

            model_rows: list[dict[str, Any]] = []
            for m_data in by_model_detail.values():
                req_cnt = m_data["requests"]
                model_rows.append(
                    {
                        "provider": m_data["provider"],
                        "model": m_data["model"],
                        "requests": req_cnt,
                        "successful_requests": m_data["successful_requests"],
                        "failed_requests": m_data["failed_requests"],
                        "error_rate": (
                            round(m_data["failed_requests"] / req_cnt, 4) if req_cnt else 0.0
                        ),
                        "input_tokens": m_data["input_tokens"],
                        "output_tokens": m_data["output_tokens"],
                        "total_tokens": m_data["total_tokens"],
                        "avg_latency_ms": (
                            round(m_data["latency_sum_ms"] / req_cnt, 2) if req_cnt else 0.0
                        ),
                        "utilization_pct": round((req_cnt / total) * 100, 1) if total else 0.0,
                        "estimated_cost_usd": round(m_data["estimated_cost_usd"], 6),
                        "estimated_cost_reporting": round(m_data["estimated_cost_usd"] * rate, 6),
                    }
                )

            total_est_usd = est_input_usd + est_output_usd
            return {
                "total_requests": total,
                "successful_requests": successes,
                "failed_requests": failures,
                "failure_rate": round(failures / total, 4) if total > 0 else 0.0,
                "fallback_count": fallbacks,
                "primary_model_requests": total - fallbacks,
                "retry_count_total": retry_total,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "avg_tokens_per_request": avg_tokens,
                "avg_latency_ms": avg_latency,
                "requests_by_model": by_model,
                "models": model_rows,
                "providers": list(by_provider.values()),
                "tokens_by_tenant": dict(self._tenant_tokens),
                "tokens_by_user": by_user,
                "tokens_by_project": by_project,
                "daily_usage": sorted(daily_usage.values(), key=lambda x: x["date"]),
                "financial": {
                    "original_currency": "USD",
                    "reporting_currency": cur if cur in _EXCHANGE_RATES else "USD",
                    "exchange_rate": rate,
                    "exchange_rate_date": rate_date,
                    "exchange_rate_source": rate_source,
                    "input_cost_original": round(est_input_usd, 6),
                    "output_cost_original": round(est_output_usd, 6),
                    "total_estimated_cost_original": round(total_est_usd, 6),
                    "total_estimated_cost_reporting": round(total_est_usd * rate, 6),
                    "confirmed_provider_charges_original": round(confirmed_usd, 6),
                    "confirmed_provider_charges_reporting": round(confirmed_usd * rate, 6),
                    "cost_basis": "estimated_unless_confirmed",
                },
                "recent_events": [e.model_dump(mode="json") for e in events[-20:]],
            }
