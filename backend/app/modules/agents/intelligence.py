"""Phase 3 Specialized Engines: Data Understanding, Parallel Domain Research, and News Intelligence."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote_plus
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.modules.agents.context_boundary import (
    MetadataFirstContextBuilder,
    sanitize_untrusted_text,
)
from app.modules.agents.contracts import (
    StandardAgentInputContract,
    StandardAgentOutputContract,
    TokenUsageMetrics,
    ToolCallTrace,
)
from app.modules.agents.routing.hybrid_router import HybridAIRouter
from app.modules.agents.tools import ToolRegistry, tool_registry
from app.modules.eda.schemas import ExploratoryContextRead
from app.modules.workflows.sources import classify_dataset_domain

_DOMAIN_GLOSSARY: dict[str, dict[str, Any]] = {
    "sales": {
        "terminology": ["Gross Revenue", "Net Sales", "Average Order Value (AOV)", "Conversion Rate", "Sales Velocity"],
        "kpis": ["Total Revenue", "Order Count", "Average Order Value", "Revenue Growth %", "Discount Rate %"],
        "methodologies": ["Cohort Revenue Trend", "Channel Attribution", "Discount Elasticity Analysis"],
    },
    "finance": {
        "terminology": ["Gross Margin", "Operating Cash Flow", "EBITDA", "Accounts Receivable", "Budget Variance"],
        "kpis": ["Gross Profit Margin %", "Net Profit", "Operating Expense Ratio", "Cash Conversion Cycle"],
        "methodologies": ["Variance Decomposition", "Ratio & Margin Benchmarking", "Anomaly Detection on Ledger Entries"],
    },
    "customers": {
        "terminology": ["Customer Lifetime Value (CLV)", "Churn Rate", "Retention Cohort", "NPS", "Active Accounts"],
        "kpis": ["Retention Rate %", "Churn Rate %", "Customer Lifetime Value", "Repeat Purchase Rate"],
        "methodologies": ["RFM Segmentation", "Churn Risk Classification", "Cohort Retention Curves"],
    },
    "inventory": {
        "terminology": ["Stock Keeping Unit (SKU)", "Days of Inventory", "Stockout Rate", "Reorder Point", "Carrying Cost"],
        "kpis": ["Inventory Turnover", "Stockout Frequency", "Fill Rate %", "Dead Stock Ratio"],
        "methodologies": ["ABC-XYZ Inventory Classification", "Demand Forecasting", "Safety Stock Optimization"],
    },
    "hr": {
        "terminology": ["Headcount", "Voluntary Attrition", "Time-to-Hire", "Span of Control", "Compensation Ratio"],
        "kpis": ["Attrition Rate %", "Average Tenure", "Headcount Growth", "Cost per Hire"],
        "methodologies": ["Attrition Survival Analysis", "Departmental Retention Benchmarking"],
    },
    "marketing": {
        "terminology": ["Customer Acquisition Cost (CAC)", "ROAS", "Click-Through Rate (CTR)", "Lead-to-Close"],
        "kpis": ["Return on Ad Spend (ROAS)", "CAC", "Conversion Rate %", "Pipeline Attribution"],
        "methodologies": ["Channel Mix Modeling", "Funnel Drop-off Analysis"],
    },
    "operations": {
        "terminology": ["Cycle Time", "Throughput", "SLA Compliance", "Defect Rate", "Capacity Utilization"],
        "kpis": ["On-Time Delivery %", "Mean Time to Resolution", "Utilization Rate %", "Defect Rate %"],
        "methodologies": ["Bottleneck & Queuing Analysis", "Statistical Process Control"],
    },
    "general": {
        "terminology": ["Primary Measure", "Grouping Dimension", "Data Completeness", "Temporal Trend"],
        "kpis": ["Record Volume", "Completeness Score %", "Distinct Entity Count"],
        "methodologies": ["Descriptive Profiling", "Correlation Screening", "Outlier Detection"],
    },
}


class VersionedContextPackage(BaseModel):
    """Merged metadata-first context package produced after parallel Branch A + Branch B."""

    model_config = ConfigDict(extra="forbid")

    package_id: str = Field(default_factory=lambda: str(uuid4()))
    dataset_id: str | None = None
    dataset_version: int = Field(default=1, ge=1)
    category_c_context: dict[str, Any]
    data_understanding: StandardAgentOutputContract
    domain_research: StandardAgentOutputContract
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    schema_version: str = "3.0.0"


class DataUnderstandingEngine:
    """Agent 2: Understands datasets strictly from Category C metadata and formulates exploration questions."""

    def __init__(
        self,
        *,
        tools: ToolRegistry | None = None,
        router: HybridAIRouter | None = None,
    ) -> None:
        self._tools = tools or tool_registry
        self._router = router

    def run(
        self,
        *,
        contract: StandardAgentInputContract,
        context: ExploratoryContextRead | dict[str, Any],
        granted_permissions: list[str],
    ) -> StandardAgentOutputContract:
        started = time.perf_counter()
        category_c = MetadataFirstContextBuilder.build_category_c_context(
            context,
            business_objective=contract.business_objective,
        )
        tool_traces: list[ToolCallTrace] = []

        meta_out, meta_trace = self._tools.execute_tool(
            tool_id="metadata_inspector",
            agent_id="data_understanding",
            granted_permissions=granted_permissions,
            allowed_scope=contract.allowed_data_scope,
            requested_scope="category_c",
            arguments={"dataset_id": contract.dataset_id or "pending"},
            handler=lambda _args: {
                "row_count": category_c["row_count"],
                "column_count": category_c["column_count"],
                "columns": category_c["columns"],
            },
        )
        tool_traces.append(meta_trace)

        columns = meta_out.get("columns") or []
        dimensions = [c["name"] for c in columns if c.get("semantic_kind") in ("categorical", "text", "boolean")]
        measures = [c["name"] for c in columns if c.get("semantic_kind") in ("numeric", "currency", "metric")]
        temporal = [c["name"] for c in columns if c.get("semantic_kind") in ("datetime", "date", "temporal")]
        identifiers = [c["name"] for c in columns if c.get("semantic_kind") == "identifier"]
        pii_cols = [c["name"] for c in columns if c.get("is_pii")]

        exploration_questions: list[str] = []
        if measures and dimensions:
            exploration_questions.append(
                f"How do primary measures ({', '.join(measures[:3])}) vary across key dimensions ({', '.join(dimensions[:3])})?"
            )
        if temporal and measures:
            exploration_questions.append(
                f"What temporal trends or seasonality appear along {temporal[0]} for {measures[0]}?"
            )
        if any((c.get("null_count") or 0) > 0 for c in columns):
            exploration_questions.append("Which columns have material missingness requiring preparation review?")
        if not exploration_questions:
            exploration_questions.append("Profile baseline distributions, uniqueness, and missingness across columns.")

        limitations: list[str] = [
            "Analysis performed strictly on Category C metadata without raw record inspection."
        ]
        if pii_cols:
            limitations.append(f"PII-flagged columns ({', '.join(pii_cols)}) are excluded from unmasked value inspection.")

        model_used = "deterministic-metadata-profiler"
        token_usage: TokenUsageMetrics | None = None
        summary = (
            f"Metadata profile built for '{category_c['dataset_name']}' "
            f"({category_c['row_count']} rows, {category_c['column_count']} cols): "
            f"{len(measures)} measures, {len(dimensions)} dimensions, {len(temporal)} temporal fields."
        )

        return StandardAgentOutputContract(
            execution_id=contract.execution_id,
            task_id=contract.task_id,
            agent_id="data_understanding",
            stage_id=contract.stage_id,
            status="completed",
            summary=summary,
            findings=[
                {
                    "type": "data_understanding_profile",
                    "business_entities": identifiers[:5] or dimensions[:3],
                    "dimensions": dimensions,
                    "measures": measures,
                    "temporal_fields": temporal,
                    "identifiers": identifiers,
                    "pii_columns": pii_cols,
                    "exploration_questions": exploration_questions,
                    "metadata_gaps": [] if columns else ["No column metadata available yet."],
                }
            ],
            evidence_references=[
                f"metadata://{contract.dataset_id or 'unknown'}/v{contract.dataset_version or 1}"
            ],
            output_references=[f"understanding://{contract.execution_id}"],
            recommendations=[
                {"title": "Targeted Exploration Plan", "rationale": q, "action": "explore"}
                for q in exploration_questions[:3]
            ],
            warnings=[f"PII columns detected: {', '.join(pii_cols)}"] if pii_cols else [],
            assumptions=["Column semantic kinds reflect current dataset schema."],
            limitations=limitations,
            confidence=0.88 if columns else 0.35,
            model_used=model_used,
            tool_usage=tool_traces,
            token_usage=token_usage,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )


class DomainResearchEngine:
    """Agent 3: Parallel Domain Research from metadata & business context (never filename alone)."""

    def __init__(
        self,
        *,
        tools: ToolRegistry | None = None,
        router: HybridAIRouter | None = None,
    ) -> None:
        self._tools = tools or tool_registry
        self._router = router

    def run(
        self,
        *,
        contract: StandardAgentInputContract,
        context: ExploratoryContextRead | dict[str, Any],
        granted_permissions: list[str],
    ) -> StandardAgentOutputContract:
        started = time.perf_counter()
        category_c = MetadataFirstContextBuilder.build_category_c_context(
            context,
            business_objective=contract.business_objective,
        )
        col_names = [str(c.get("name", "")) for c in (category_c.get("columns") or [])]

        # Classify from column metadata (not filename alone)
        domain, confidence = classify_dataset_domain(columns=col_names)
        if domain == "general" and contract.business_objective and contract.business_objective != "general":
            domain = contract.business_objective.strip().lower()
            confidence = max(confidence, 0.6)
        glossary = _DOMAIN_GLOSSARY.get(domain, _DOMAIN_GLOSSARY["general"])

        tool_traces: list[ToolCallTrace] = []
        ref_out, ref_trace = self._tools.execute_tool(
            tool_id="domain_reference_tool",
            agent_id="domain_research",
            granted_permissions=granted_permissions,
            allowed_scope=contract.allowed_data_scope,
            requested_scope="category_c",
            arguments={"domain": domain},
            handler=lambda _args: {"kpis": glossary["kpis"], "terminology": glossary["terminology"]},
        )
        tool_traces.append(ref_trace)

        model_used = "deterministic-domain-taxonomy"
        token_usage: TokenUsageMetrics | None = None

        return StandardAgentOutputContract(
            execution_id=contract.execution_id,
            task_id=contract.task_id,
            agent_id="domain_research",
            stage_id=contract.stage_id,
            status="completed",
            summary=(
                f"Classified business domain as '{domain}' (confidence {round(confidence * 100)}%) "
                f"from {len(col_names)} column definitions and objective '{contract.business_objective}'."
            ),
            findings=[
                {
                    "type": "domain_research_profile",
                    "domain": domain,
                    "confidence": confidence,
                    "business_terminology": ref_out["terminology"],
                    "relevant_kpis": ref_out["kpis"],
                    "methodologies": glossary["methodologies"],
                    "source_references": ["Mizan Internal Domain Taxonomy v3"],
                }
            ],
            evidence_references=[f"domain://{domain}"],
            output_references=[f"domain_research://{contract.execution_id}"],
            recommendations=[
                {
                    "title": f"Evaluate {kpi}",
                    "rationale": f"Standard KPI for {domain} domain.",
                    "action": "kpi_candidate",
                }
                for kpi in glossary["kpis"][:3]
            ],
            assumptions=["Domain inference enriches analysis without overriding dataset evidence."],
            limitations=["Domain classification relies on column names and business context metadata."],
            confidence=confidence,
            model_used=model_used,
            tool_usage=tool_traces,
            token_usage=token_usage,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )


class NewsIntelligenceEngine:
    """Agent 14: External market & regulatory intelligence with strict citation preservation."""

    def __init__(
        self,
        *,
        tools: ToolRegistry | None = None,
        http_get: Any | None = None,
    ) -> None:
        self._tools = tools or tool_registry
        self._http_get = http_get

    def run(
        self,
        *,
        contract: StandardAgentInputContract,
        domain: str,
        granted_permissions: list[str],
    ) -> StandardAgentOutputContract:
        started = time.perf_counter()
        retrieval_iso = datetime.now(UTC).isoformat()
        tool_traces: list[ToolCallTrace] = []
        articles: list[dict[str, Any]] = []
        warnings: list[str] = []

        def _fetch_news(args: dict[str, Any]) -> dict[str, Any]:
            query = str(args.get("domain", domain))
            url = f"https://api.duckduckgo.com/?q={quote_plus(query + ' market industry trends')}&format=json&no_html=1"
            try:
                if self._http_get is not None:
                    raw = self._http_get(url)
                else:
                    with httpx.Client(timeout=4.0) as client:
                        resp = client.get(url)
                        raw = resp.json() if resp.status_code == 200 else {}
            except Exception as exc:
                return {"items": [], "unavailable_reason": str(exc)}

            items: list[dict[str, Any]] = []
            seen_urls: set[str] = set()
            abstract_url = str(raw.get("AbstractURL") or "").strip()
            abstract_text = str(raw.get("AbstractText") or "").strip()
            if abstract_url and abstract_text and abstract_url not in seen_urls:
                seen_urls.add(abstract_url)
                items.append(
                    {
                        "source_name": str(raw.get("AbstractSource") or "External Reference"),
                        "original_url": abstract_url,
                        "publication_date": "unspecified",
                        "retrieval_date": retrieval_iso,
                        "excerpt": sanitize_untrusted_text(abstract_text, max_chars=500),
                        "domain_relevance": query,
                        "evidence_classification": "external_market_context",
                    }
                )
            for topic in (raw.get("RelatedTopics") or [])[:4]:
                if not isinstance(topic, dict):
                    continue
                first_url = str(topic.get("FirstURL") or "").strip()
                text = str(topic.get("Text") or "").strip()
                if first_url and text and first_url not in seen_urls:
                    seen_urls.add(first_url)
                    items.append(
                        {
                            "source_name": "DuckDuckGo Topic Reference",
                            "original_url": first_url,
                            "publication_date": "unspecified",
                            "retrieval_date": retrieval_iso,
                            "excerpt": sanitize_untrusted_text(text, max_chars=400),
                            "domain_relevance": query,
                            "evidence_classification": "external_market_context",
                        }
                    )
            return {"items": items}

        res, trace = self._tools.execute_tool(
            tool_id="news_discovery_tool",
            agent_id="news_intelligence",
            granted_permissions=granted_permissions,
            allowed_scope=contract.allowed_data_scope,
            requested_scope="category_c",
            arguments={"domain": domain},
            handler=_fetch_news,
        )
        tool_traces.append(trace)
        articles = list(res.get("items") or [])
        if res.get("unavailable_reason") or not articles:
            warnings.append(
                "External market intelligence unavailable or returned no verified results; no citations fabricated."
            )

        return StandardAgentOutputContract(
            execution_id=contract.execution_id,
            task_id=contract.task_id,
            agent_id="news_intelligence",
            stage_id=contract.stage_id,
            status="completed" if articles else "partial",
            summary=(
                f"Retrieved {len(articles)} verified external references for domain '{domain}'."
                if articles
                else f"No verified external news articles retrieved for '{domain}'; analytical pipeline unaffected."
            ),
            findings=articles,
            evidence_references=[a["original_url"] for a in articles if a.get("original_url")],
            output_references=[f"news://{contract.execution_id}"],
            warnings=warnings,
            assumptions=["External intelligence provides market context only, never proof of internal dataset findings."],
            limitations=["External sources are untrusted text sanitized before synthesis."],
            model_used="tool-backed-retrieval",
            tool_usage=tool_traces,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
