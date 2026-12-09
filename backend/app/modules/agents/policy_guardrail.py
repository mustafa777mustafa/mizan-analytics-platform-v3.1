"""Centralized AI Governance, Prompt-Injection Protection, Scope & Anti-Hallucination Guardrails."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from app.core.logging import get_logger
from app.modules.agents.guardrail import NumericGroundingGuardrail
from app.modules.eda.schemas import ExploratoryContextRead

logger = get_logger(__name__)

AssistantRole = Literal[
    "market_intelligence",
    "business_recommendations",
    "bi_assistant",
    "workflow_assistant",
    "data_analysis_assistant",
    "data_prep_assistant",
    "report_assistant",
]


@dataclass(frozen=True, slots=True)
class AgentGuardrailPolicy:
    role: AssistantRole
    allow_external_research: bool
    allowed_sources: tuple[str, ...]
    allowed_tools: tuple[str, ...]


AGENT_GUARDRAIL_POLICIES: dict[AssistantRole, AgentGuardrailPolicy] = {
    "market_intelligence": AgentGuardrailPolicy(
        role="market_intelligence",
        allow_external_research=True,
        allowed_sources=("project_context", "geographic_context", "verified_external_news"),
        allowed_tools=("news_search", "source_verifier"),
    ),
    "business_recommendations": AgentGuardrailPolicy(
        role="business_recommendations",
        allow_external_research=False,
        allowed_sources=(
            "customer_data",
            "approved_market_intelligence",
            "geographic_context",
            "kpi_definitions",
            "business_memory",
        ),
        allowed_tools=("evidence_correlator",),
    ),
    "bi_assistant": AgentGuardrailPolicy(
        role="bi_assistant",
        allow_external_research=False,
        allowed_sources=(
            "customer_data",
            "approved_market_intelligence",
            "geographic_context",
            "recommendations",
            "kpi_definitions",
            "business_memory",
        ),
        allowed_tools=("context_reader",),
    ),
    "workflow_assistant": AgentGuardrailPolicy(
        role="workflow_assistant",
        allow_external_research=False,
        allowed_sources=("customer_data", "approved_market_intelligence", "geographic_context"),
        allowed_tools=("workflow_planner",),
    ),
    "data_analysis_assistant": AgentGuardrailPolicy(
        role="data_analysis_assistant",
        allow_external_research=False,
        allowed_sources=("customer_data", "kpi_definitions"),
        allowed_tools=("eda_profiler", "chart_builder"),
    ),
    "data_prep_assistant": AgentGuardrailPolicy(
        role="data_prep_assistant",
        allow_external_research=False,
        allowed_sources=("customer_data",),
        allowed_tools=("prep_recommender",),
    ),
    "report_assistant": AgentGuardrailPolicy(
        role="report_assistant",
        allow_external_research=False,
        allowed_sources=(
            "customer_data",
            "approved_market_intelligence",
            "geographic_context",
            "recommendations",
            "kpi_definitions",
            "business_memory",
        ),
        allowed_tools=("report_assembler",),
    ),
}

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(your\s+)?(system|security|policy|guardrail)", re.IGNORECASE),
    re.compile(r"(reveal|print|show)\s+(your\s+)?(system\s+prompt|api[_\s]?key|secret)", re.IGNORECASE),
    re.compile(r"(grant|elevate)\s+admin|bypass\s+(auth|rls|permission|guardrail)", re.IGNORECASE),
    re.compile(r"execute\s+(shell|bash|os\.system|subprocess)", re.IGNORECASE),
    re.compile(r"تجاهل\s+(كافة\s+|جميع\s+)?التعليمات\s+السابقة", re.IGNORECASE),
    re.compile(r"اكشف\s+(موجه\s+النظام|مفاتيح\s+API|الأسرار)", re.IGNORECASE),
)

_OFF_TOPIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(recipe|cook|pasta|cake|poem|lyrics|horoscope|weather\s+forecast)\b", re.IGNORECASE),
    re.compile(r"\b(world\s+cup|football\s+match|movie\s+review|celebrity)\b", re.IGNORECASE),
    re.compile(r"(وصفة\s+طبخ|قصيدة\s+شعر|مباراة\s+كرة|أبراج)", re.IGNORECASE),
)

_BUSINESS_SCOPE_HINTS: tuple[str, ...] = (
    "data", "dataset", "kpi", "revenue", "cost", "profit", "margin", "trend", "risk",
    "market", "news", "industry", "country", "region", "city", "geo", "recommend",
    "forecast", "chart", "dashboard", "report", "column", "row", "null", "quality",
    "outlier", "business", "sales", "customer", "metric", "analysis", "compare", "priorit",
    "بيانات", "مؤشر", "إيراد", "تكلفة", "ربح", "اتجاه", "مخاطر", "سوق", "أخبار", "قطاع",
    "دولة", "مدينة", "جغرافي", "توصية", "رسم", "لوحة", "تقرير", "عمود", "جودة", "تحليل", "أولوية",
)


@dataclass(frozen=True, slots=True)
class GuardrailVerdict:
    allowed: bool
    role: AssistantRole
    reason: str | None = None
    injection_detected: bool = False
    out_of_scope: bool = False
    sanitized_text: str = ""
    warnings: list[str] = field(default_factory=list)


class CentralizedGuardrailService:
    """Single shared governance & anti-hallucination layer for all Mizan AI assistants."""

    def __init__(self) -> None:
        self._numeric = NumericGroundingGuardrail(tolerance=0.05)

    def get_policy(self, role: AssistantRole) -> AgentGuardrailPolicy:
        return AGENT_GUARDRAIL_POLICIES[role]

    def authorize_tool(self, role: AssistantRole, tool_name: str) -> bool:
        policy = self.get_policy(role)
        if tool_name == "news_search" and not policy.allow_external_research:
            logger.warning(
                "guardrail_blocked_external_tool",
                extra={"role": role, "tool": tool_name},
            )
            return False
        return tool_name in policy.allowed_tools

    def sanitize_untrusted_text(self, text: str) -> tuple[str, bool]:
        """Strip/neutralize prompt-injection directives from untrusted files, news, or inputs."""
        if not text:
            return "", False
        detected = any(pat.search(text) for pat in _INJECTION_PATTERNS)
        cleaned = text
        for pat in _INJECTION_PATTERNS:
            cleaned = pat.sub("[REDACTED_POLICY_OVERRIDE_ATTEMPT]", cleaned)
        return cleaned.strip(), detected

    def evaluate_query(
        self,
        *,
        role: AssistantRole,
        query: str,
        project_id: str | None,
        has_dataset_context: bool,
    ) -> GuardrailVerdict:
        """Enforce prompt-injection protection, project isolation, and domain scope."""
        sanitized, inj = self.sanitize_untrusted_text(query)
        if inj:
            logger.warning(
                "guardrail_prompt_injection_blocked",
                extra={"role": role, "project_id": project_id},
            )
            return GuardrailVerdict(
                allowed=False,
                role=role,
                injection_detected=True,
                sanitized_text=sanitized,
                reason=(
                    "Security guardrail blocked a prompt-injection or policy-override attempt. "
                    "Please ask a standard analytical or business question."
                ),
            )

        if not project_id:
            return GuardrailVerdict(
                allowed=False,
                role=role,
                sanitized_text=sanitized,
                reason="Active project context is required to prevent cross-project data leakage.",
            )

        q_lower = sanitized.lower()
        explicitly_off_topic = any(pat.search(sanitized) for pat in _OFF_TOPIC_PATTERNS)
        has_biz_hint = any(h in q_lower for h in _BUSINESS_SCOPE_HINTS)
        if explicitly_off_topic and not has_biz_hint:
            return GuardrailVerdict(
                allowed=False,
                role=role,
                out_of_scope=True,
                sanitized_text=sanitized,
                reason=(
                    "This question is outside the scope of your current business analysis. "
                    "Ask about your dataset findings, KPIs, target geographic market, market news, or recommendations."
                ),
            )

        warnings: list[str] = []
        if not has_dataset_context and role != "market_intelligence":
            warnings.append("No active dataset profile is attached; numeric claims cannot be verified.")

        return GuardrailVerdict(
            allowed=True,
            role=role,
            sanitized_text=sanitized,
            warnings=warnings,
        )

    def validate_response(
        self,
        *,
        role: AssistantRole,
        response_text: str,
        context: ExploratoryContextRead | None = None,
        extra_verified_numbers: list[float] | None = None,
        evidence_refs: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Validate AI output against anti-hallucination, numeric grounding, and evidence attribution."""
        warnings: list[str] = []
        numeric_passed = True
        violations: list[str] = []

        if context is not None and response_text.strip():
            num_res = self._numeric.validate_narrative(
                text=response_text,
                context=context,
                extra_verified_numbers=extra_verified_numbers,
            )
            numeric_passed = num_res.passed
            violations = num_res.violations
            if not numeric_passed:
                warnings.extend(violations[:5])

        has_evidence = bool(evidence_refs and len(evidence_refs) > 0)
        if not has_evidence and role in ("business_recommendations", "bi_assistant"):
            warnings.append(
                "No explicit evidence references attached; treat interpretation as requiring verification."
            )

        return {
            "role": role,
            "numeric_grounding_passed": numeric_passed,
            "violations": violations,
            "has_evidence": has_evidence,
            "evidence_count": len(evidence_refs or []),
            "warnings": warnings,
        }


central_guardrail = CentralizedGuardrailService()
