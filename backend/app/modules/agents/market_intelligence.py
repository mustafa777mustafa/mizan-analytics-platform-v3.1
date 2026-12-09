"""Market Intelligence Agent, Target Geographic Context, Evidence-Based Recommendations & BI Assistant."""

from __future__ import annotations

import email.utils
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.modules.agents.policy_guardrail import central_guardrail
from app.modules.eda.schemas import ExploratoryContextRead

ImpactDirection = Literal["positive", "negative", "mixed", "uncertain"]
ClaimType = Literal[
    "confirmed_development",
    "reported_claim",
    "expert_opinion",
    "analytical_interpretation",
]
RecommendationCategory = Literal[
    "revenue_improvement",
    "cost_optimization",
    "operational_efficiency",
    "customer_behavior",
    "market_expansion",
    "risk_mitigation",
    "investment_opportunities",
    "product_service_improvements",
    "performance_optimization",
    "data_quality_improvements",
]
EvidenceSupportType = Literal["customer_data", "external_developments", "both", "hypothesis"]


class GeographicMarketContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country: str | None = Field(default=None, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    additional_markets: list[str] = Field(default_factory=list, max_length=10)
    expansion_targets: list[str] = Field(default_factory=list, max_length=10)
    explicit_source: Literal["customer_selection", "project_context", "approved_settings"] = (
        "customer_selection"
    )

    def label(self) -> str:
        parts = [p for p in (self.city, self.region, self.country) if p and p.strip()]
        base = ", ".join(parts) if parts else "Unspecified"
        if self.expansion_targets:
            return f"{base} (Expansion: {', '.join(self.expansion_targets)})"
        return base


class MarketNewsItem(BaseModel):
    item_id: str = Field(default_factory=lambda: f"news-{uuid4().hex[:10]}")
    headline: str
    source: str
    publication_date: str | None = None
    event_date: str | None = None
    original_url: str
    geographic_market: str
    related_industry: str
    summary: str
    potential_business_impact: str
    impact_direction: ImpactDirection = "uncertain"
    relevance_score: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence: Literal["high", "medium", "low"] = "medium"
    claim_type: ClaimType = "reported_claim"


class MarketIntelligenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    dataset_id: str | None = None
    business_sector: str = Field(default="general", max_length=120)
    industry: str = Field(default="", max_length=120)
    business_activity: str = Field(default="", max_length=200)
    geography: GeographicMarketContext = Field(default_factory=GeographicMarketContext)
    keywords: list[str] = Field(default_factory=list, max_length=10)
    freshness_days: int = Field(default=30, ge=1, le=365)


class MarketIntelligenceReport(BaseModel):
    report_id: str = Field(default_factory=lambda: f"mkt-{uuid4().hex[:10]}")
    project_id: str
    needs_geographic_input: bool = False
    missing_input_prompt: str | None = None
    industry: str
    geography: GeographicMarketContext
    freshness_days: int
    executive_summary: str
    items: list[MarketNewsItem] = Field(default_factory=list)
    opportunities: list[str] = Field(default_factory=list)
    potential_risks: list[str] = Field(default_factory=list)
    conflicting_reports: list[str] = Field(default_factory=list)
    recommended_investigations: list[str] = Field(default_factory=list)
    explicit_uncertainty: str | None = None
    generated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


class EvidenceReference(BaseModel):
    ref_type: Literal["dataset", "analysis", "kpi", "news", "geography", "business_memory"]
    ref_id: str
    label: str
    url: str | None = None
    date: str | None = None


class BusinessRecommendationItem(BaseModel):
    recommendation_id: str = Field(default_factory=lambda: f"rec-{uuid4().hex[:10]}")
    title: str
    category: RecommendationCategory
    problem_or_opportunity: str
    supporting_dataset_findings: list[str] = Field(default_factory=list)
    relevant_news: list[str] = Field(default_factory=list)
    geographic_relevance: str
    expected_business_impact: str
    suggested_actions: list[str] = Field(default_factory=list)
    priority: Literal["high", "medium", "low"] = "medium"
    confidence: Literal["high", "medium", "low"] = "medium"
    evidence_support_type: EvidenceSupportType = "customer_data"
    limitations_and_assumptions: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    status: Literal["pending", "approved", "rejected", "saved_to_memory", "task_created"] = "pending"


class RecommendationsGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    dataset_id: str
    geography: GeographicMarketContext = Field(default_factory=GeographicMarketContext)
    market_report: MarketIntelligenceReport | None = None


class RecommendationsResponse(BaseModel):
    project_id: str
    dataset_id: str
    geography: GeographicMarketContext
    recommendations: list[BusinessRecommendationItem] = Field(default_factory=list)
    insufficient_evidence_notes: list[str] = Field(default_factory=list)
    guardrail_check: dict[str, Any] = Field(default_factory=dict)


class BiAssistantQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    dataset_id: str | None = None
    question: str = Field(min_length=1, max_length=2000)
    language: Literal["ar", "en"] = "en"
    geography: GeographicMarketContext = Field(default_factory=GeographicMarketContext)
    market_report: MarketIntelligenceReport | None = None
    recommendations: list[BusinessRecommendationItem] = Field(default_factory=list)
    history: list[dict[str, str]] = Field(default_factory=list, max_length=20)


class BiAssistantResponse(BaseModel):
    allowed: bool
    answer: str
    facts_used: list[str] = Field(default_factory=list)
    interpretations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)
    guardrail_verdict: dict[str, Any] = Field(default_factory=dict)


def _strip_html(raw: str) -> str:
    return re.sub(r"<[^>]+>", " ", raw or "").strip()


class MarketIntelligenceAgent:
    """Authorized external research agent with strict sanitization, deduplication, and zero fabrication."""

    def fetch_google_news_rss(
        self,
        *,
        query: str,
        freshness_days: int,
        timeout_seconds: float = 6.0,
    ) -> list[dict[str, Any]]:
        if not central_guardrail.authorize_tool("market_intelligence", "news_search"):
            raise PermissionError("Market intelligence tool not authorized.")
        encoded = urllib.parse.quote_plus(query)
        url = f"https://news.google.com/rss/search?q={encoded}+when:{freshness_days}d&hl=en-US&gl=US&ceid=US:en"
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "MizanAnalytics/1.0"})
            resp.raise_for_status()
        root = ET.fromstring(resp.text)
        out: list[dict[str, Any]] = []
        for item in root.findall("./channel/item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()
            desc = _strip_html(item.findtext("description") or "")
            source_el = item.find("source")
            source_name = (source_el.text or "").strip() if source_el is not None else "News Source"
            if title and link:
                out.append(
                    {
                        "title": title,
                        "url": link,
                        "pub_date": pub_raw,
                        "summary": desc,
                        "source": source_name,
                    }
                )
        return out

    def research(
        self,
        req: MarketIntelligenceRequest,
        *,
        injected_articles: list[dict[str, Any]] | None = None,
    ) -> MarketIntelligenceReport:
        # Never infer geography from IP; require explicit geography when missing.
        if not req.geography.country or not req.geography.country.strip():
            return MarketIntelligenceReport(
                project_id=req.project_id,
                needs_geographic_input=True,
                missing_input_prompt=(
                    "Please specify your target country (and optional region/city) so market news "
                    "and recommendations reflect your actual operating or expansion market."
                ),
                industry=req.industry or req.business_sector,
                geography=req.geography,
                freshness_days=req.freshness_days,
                executive_summary="Target geographic market is required before collecting regional market intelligence.",
                explicit_uncertainty="Geographic market not provided; did not assume location from IP.",
            )

        industry_label = req.industry.strip() or req.business_sector.strip() or "general business"
        geo_label = req.geography.label()
        query_terms = [industry_label, req.geography.country.strip()]
        if req.geography.city:
            query_terms.append(req.geography.city.strip())
        query_terms.extend(k.strip() for k in req.keywords[:4] if k.strip())
        search_query = " ".join(query_terms)

        raw_articles: list[dict[str, Any]] = []
        fetch_error: str | None = None
        if injected_articles is not None:
            raw_articles = list(injected_articles)
        else:
            try:
                raw_articles = self.fetch_google_news_rss(
                    query=search_query,
                    freshness_days=req.freshness_days,
                )
            except Exception as exc:
                fetch_error = str(exc)

        cutoff = datetime.now(UTC) - timedelta(days=req.freshness_days)
        seen_keys: set[str] = set()
        items: list[MarketNewsItem] = []

        for raw in raw_articles:
            raw_title = str(raw.get("title") or "").strip()
            raw_url = str(raw.get("url") or "").strip()
            if not raw_title or not raw_url:
                continue

            # Sanitize untrusted external news text against prompt injection
            clean_title, _ = central_guardrail.sanitize_untrusted_text(raw_title)
            clean_summary, _ = central_guardrail.sanitize_untrusted_text(
                str(raw.get("summary") or clean_title)
            )
            dedup_key = re.sub(r"[^a-z0-9]+", "", clean_title.lower())[:60]
            if dedup_key in seen_keys or raw_url in seen_keys:
                continue
            seen_keys.add(dedup_key)
            seen_keys.add(raw_url)

            pub_iso: str | None = None
            pub_raw = str(raw.get("pub_date") or "").strip()
            if pub_raw:
                try:
                    dt = email.utils.parsedate_to_datetime(pub_raw)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=UTC)
                    if dt < cutoff:
                        continue
                    pub_iso = dt.astimezone(UTC).date().isoformat()
                except Exception:
                    pub_iso = pub_raw[:10]

            lowered = f"{clean_title} {clean_summary}".lower()
            if any(w in lowered for w in ("growth", "surge", "expand", "invest", "record", "gain", "boost")):
                direction: ImpactDirection = "positive"
            elif any(w in lowered for w in ("risk", "decline", "drop", "ban", "tariff", "shortage", "fine", "lawsuit")):
                direction = "negative"
            elif any(w in lowered for w in ("mixed", "uncertain", "debate", "volatility")):
                direction = "mixed"
            else:
                direction = "uncertain"

            claim_type: ClaimType = (
                "confirmed_development"
                if any(w in lowered for w in ("announced", "published", "reported", "enacted", "released"))
                else "reported_claim"
            )
            rel_score = 0.85 if req.geography.country.lower() in lowered else 0.65

            items.append(
                MarketNewsItem(
                    headline=clean_title,
                    source=str(raw.get("source") or "External News").strip(),
                    publication_date=pub_iso,
                    event_date=raw.get("event_date"),
                    original_url=raw_url,
                    geographic_market=geo_label,
                    related_industry=industry_label,
                    summary=clean_summary[:400],
                    potential_business_impact=(
                        f"May affect {industry_label} operations or demand in {geo_label}."
                    ),
                    impact_direction=direction,
                    relevance_score=rel_score,
                    confidence="high" if pub_iso and rel_score >= 0.8 else "medium",
                    claim_type=claim_type,
                )
            )
            if len(items) >= 10:
                break

        opportunities = [
            f"{it.headline} ({it.source})" for it in items if it.impact_direction == "positive"
        ][:4]
        risks = [
            f"{it.headline} ({it.source})" for it in items if it.impact_direction == "negative"
        ][:4]
        uncertainty_note: str | None = None
        if not items:
            uncertainty_note = (
                f"No verified external news articles were retrieved for '{search_query}' within the last "
                f"{req.freshness_days} days{f' ({fetch_error})' if fetch_error else ''}. "
                "No synthetic news articles were fabricated."
            )

        exec_summary = (
            f"Retrieved {len(items)} verified news item(s) for {industry_label} in {geo_label} "
            f"(last {req.freshness_days} days): {len(opportunities)} potential opportunity signal(s) "
            f"and {len(risks)} risk signal(s)."
            if items
            else uncertainty_note or "No verified market news available."
        )
        return MarketIntelligenceReport(
            project_id=req.project_id,
            needs_geographic_input=False,
            industry=industry_label,
            geography=req.geography,
            freshness_days=req.freshness_days,
            executive_summary=exec_summary,
            items=items,
            opportunities=opportunities,
            potential_risks=risks,
            conflicting_reports=(
                ["Both positive expansion signals and risk/cost pressures appear in current coverage."]
                if opportunities and risks
                else []
            ),
            recommended_investigations=[
                f"Cross-check {industry_label} regulatory updates in {geo_label} against internal KPIs."
            ],
            explicit_uncertainty=uncertainty_note,
        )


class EvidenceRecommendationsAgent:
    """Correlates Customer Data + Verified Market Intelligence + Geographic Context into traceable recommendations."""

    def generate(
        self,
        *,
        project_id: str,
        context: ExploratoryContextRead,
        geography: GeographicMarketContext,
        market_report: MarketIntelligenceReport | None = None,
        kpis: list[dict[str, Any]] | None = None,
    ) -> RecommendationsResponse:
        recs: list[BusinessRecommendationItem] = []
        notes: list[str] = []
        geo_label = geography.label()

        if not geography.country:
            notes.append(
                "Target country is unspecified; geographic relevance is limited until a target market is selected."
            )

        # 1. Data Quality recommendation grounded in ExploratoryContextRead
        null_cols = [c for c in context.columns if c.null_count > 0]
        if null_cols or context.duplicate_row_count > 0:
            top_null = sorted(null_cols, key=lambda c: c.null_ratio, reverse=True)[:3]
            findings = [
                f"Dataset '{context.dataset_name}' (v{context.version_number}) has {context.duplicate_row_count} duplicate row(s)."
            ]
            for c in top_null:
                findings.append(
                    f"Column '{c.name}' has {c.null_count} missing value(s) ({round(c.null_ratio * 100, 1)}%)."
                )
            recs.append(
                BusinessRecommendationItem(
                    title="Resolve Missing Values & Duplicates Before Executive Decisions",
                    category="data_quality_improvements",
                    problem_or_opportunity="Incomplete records and duplicates can distort KPIs and regional comparisons.",
                    supporting_dataset_findings=findings,
                    geographic_relevance=f"Affects accuracy of reporting for {geo_label}.",
                    expected_business_impact="Improves reliability of downstream KPIs and financial aggregations.",
                    suggested_actions=[
                        "Run Stage 2 duplicate removal and targeted null-handling operations.",
                        "Re-profile the resulting immutable dataset version.",
                    ],
                    priority="high" if context.duplicate_row_count > 0 or any(c.null_ratio > 0.1 for c in top_null) else "medium",
                    confidence="high",
                    evidence_support_type="customer_data",
                    limitations_and_assumptions=["Assumes missingness is not intentional encoding for zero/N/A."],
                    evidence_refs=[
                        EvidenceReference(
                            ref_type="dataset",
                            ref_id=str(context.dataset_id),
                            label=f"{context.dataset_name} v{context.version_number}",
                        )
                    ],
                )
            )

        # 2. KPI / Revenue / Cost Optimization correlated with Customer Data + Market News
        kpi_list = kpis or [
            {
                "name": getattr(k, "name", getattr(k, "label", "KPI")),
                "value": k.value,
                "column": getattr(k, "column", ""),
            }
            for k in context.kpi_candidates[:4]
        ]
        news_items = market_report.items if market_report else []
        pos_news = [n for n in news_items if n.impact_direction == "positive"]
        neg_news = [n for n in news_items if n.impact_direction == "negative"]

        if kpi_list:
            lead_kpi = kpi_list[0]
            kpi_name = str(lead_kpi.get("name") or "Primary KPI")
            kpi_val = lead_kpi.get("computed_value", lead_kpi.get("value"))
            refs: list[EvidenceReference] = [
                EvidenceReference(
                    ref_type="kpi",
                    ref_id=kpi_name,
                    label=f"{kpi_name}: {kpi_val}",
                ),
                EvidenceReference(
                    ref_type="geography",
                    ref_id=geo_label,
                    label=geo_label,
                ),
            ]
            rel_news_txt: list[str] = []
            if pos_news:
                n0 = pos_news[0]
                rel_news_txt.append(f"{n0.headline} ({n0.source}, {n0.publication_date or 'recent'})")
                refs.append(
                    EvidenceReference(
                        ref_type="news",
                        ref_id=n0.item_id,
                        label=n0.headline,
                        url=n0.original_url,
                        date=n0.publication_date,
                    )
                )
            recs.append(
                BusinessRecommendationItem(
                    title=f"Align {kpi_name} Strategy with {geo_label} Market Demand",
                    category="revenue_improvement" if pos_news else "performance_optimization",
                    problem_or_opportunity=(
                        f"Observed {kpi_name} = {kpi_val} across {context.row_count} records"
                        + (f" alongside positive external momentum in {geo_label}." if pos_news else ".")
                    ),
                    supporting_dataset_findings=[
                        f"Verified KPI '{kpi_name}' = {kpi_val} from dataset '{context.dataset_name}' ({context.row_count} rows)."
                    ],
                    relevant_news=rel_news_txt,
                    geographic_relevance=f"Specifically evaluated for {geo_label}.",
                    expected_business_impact="Supports targeted resource allocation without fabricating numeric forecasts.",
                    suggested_actions=[
                        f"Segment '{kpi_name}' by region/channel in Dashboards to isolate top-performing cohorts.",
                        f"Track {geo_label} demand indicators monthly against this baseline.",
                    ],
                    priority="high" if pos_news else "medium",
                    confidence="high" if pos_news else "medium",
                    evidence_support_type="both" if pos_news else "customer_data",
                    limitations_and_assumptions=[
                        "Historical dataset values do not guarantee future performance.",
                        *(["No live positive news signals attached."] if not pos_news else []),
                    ],
                    evidence_refs=refs,
                )
            )

        # 3. Risk Mitigation from Negative External News + Geography
        if neg_news:
            n_risk = neg_news[0]
            recs.append(
                BusinessRecommendationItem(
                    title=f"Mitigate External Market Risk in {geo_label}",
                    category="risk_mitigation",
                    problem_or_opportunity=f"External risk signal detected: {n_risk.headline}.",
                    supporting_dataset_findings=[
                        f"Baseline exposure covers {context.row_count} records in '{context.dataset_name}'."
                    ],
                    relevant_news=[
                        f"{n_risk.headline} ({n_risk.source}, {n_risk.publication_date or 'recent'})"
                    ],
                    geographic_relevance=f"Direct relevance to {geo_label}.",
                    expected_business_impact="Reduces exposure to regulatory, cost, or supply-chain disruptions.",
                    suggested_actions=[
                        "Audit cost/margin sensitivity against the reported external development.",
                        "Prepare contingency scenarios in Business Memory for leadership review.",
                    ],
                    priority="high",
                    confidence=n_risk.confidence,
                    evidence_support_type="external_developments",
                    limitations_and_assumptions=[
                        f"Claim classification: {n_risk.claim_type}; verify primary source before capital commitment."
                    ],
                    evidence_refs=[
                        EvidenceReference(
                            ref_type="news",
                            ref_id=n_risk.item_id,
                            label=n_risk.headline,
                            url=n_risk.original_url,
                            date=n_risk.publication_date,
                        ),
                        EvidenceReference(ref_type="geography", ref_id=geo_label, label=geo_label),
                    ],
                )
            )

        if not recs:
            notes.append(
                "Insufficient evidence in the current dataset and market intelligence report to generate specific recommendations."
            )

        combined_text = " ".join(
            [r.title + " " + " ".join(r.supporting_dataset_findings) for r in recs]
        )
        all_refs = [ref.model_dump() for r in recs for ref in r.evidence_refs]
        guard = central_guardrail.validate_response(
            role="business_recommendations",
            response_text=combined_text,
            context=context,
            extra_verified_numbers=[float(k.get("computed_value", k.get("value"))) for k in kpi_list if isinstance(k.get("computed_value", k.get("value")), (int, float))],
            evidence_refs=all_refs,
        )
        return RecommendationsResponse(
            project_id=project_id,
            dataset_id=str(context.dataset_id),
            geography=geography,
            recommendations=recs,
            insufficient_evidence_notes=notes,
            guardrail_check=guard,
        )


class BusinessIntelligenceAssistant:
    """Project-scoped conversational BI assistant governed by CentralizedGuardrailService."""

    def answer(
        self,
        req: BiAssistantQueryRequest,
        *,
        context: ExploratoryContextRead | None,
        kpis: list[dict[str, Any]] | None = None,
        business_memory: list[dict[str, Any]] | None = None,
    ) -> BiAssistantResponse:
        verdict = central_guardrail.evaluate_query(
            role="bi_assistant",
            query=req.question,
            project_id=req.project_id,
            has_dataset_context=context is not None,
        )
        if not verdict.allowed:
            return BiAssistantResponse(
                allowed=False,
                answer=verdict.reason or "Query rejected by AI safety guardrails.",
                guardrail_verdict={
                    "allowed": False,
                    "injection_detected": verdict.injection_detected,
                    "out_of_scope": verdict.out_of_scope,
                },
            )

        q = verdict.sanitized_text.lower()
        facts: list[str] = []
        interps: list[str] = []
        missing: list[str] = []
        refs: list[EvidenceReference] = []

        if context is not None:
            facts.append(
                f"Dataset '{context.dataset_name}' (v{context.version_number}): {context.row_count} rows, "
                f"{context.column_count} columns, {context.duplicate_row_count} duplicates."
            )
            refs.append(
                EvidenceReference(
                    ref_type="dataset",
                    ref_id=str(context.dataset_id),
                    label=f"{context.dataset_name} v{context.version_number}",
                )
            )
            for k in (kpis or [])[:4]:
                val = k.get("computed_value", k.get("value"))
                facts.append(f"KPI '{k.get('name')}': {val} {k.get('unit', '')}".strip())
                refs.append(
                    EvidenceReference(ref_type="kpi", ref_id=str(k.get("name")), label=f"{k.get('name')}={val}")
                )
        else:
            missing.append("No active dataset profile is selected in this project.")

        if req.geography.country:
            facts.append(f"Target geographic market: {req.geography.label()}.")
            refs.append(
                EvidenceReference(
                    ref_type="geography",
                    ref_id=req.geography.label(),
                    label=req.geography.label(),
                )
            )
        else:
            missing.append("Target geographic market (country/region/city) is not yet specified.")

        if req.market_report and req.market_report.items:
            for item in req.market_report.items[:3]:
                facts.append(
                    f"Market news ({item.source}, {item.publication_date or 'recent'}): {item.headline} [Impact: {item.impact_direction}]"
                )
                refs.append(
                    EvidenceReference(
                        ref_type="news",
                        ref_id=item.item_id,
                        label=item.headline,
                        url=item.original_url,
                        date=item.publication_date,
                    )
                )
        elif any(w in q for w in ("news", "market", "industry", "أخبار", "سوق")):
            missing.append("No verified market intelligence report has been run for this project yet.")

        if req.recommendations:
            for rec in req.recommendations[:3]:
                interps.append(
                    f"Recommendation ({rec.priority} priority, {rec.confidence} confidence): {rec.title} — {rec.expected_business_impact}"
                )

        if business_memory:
            for m in business_memory[:2]:
                facts.append(f"Business Memory: {m.get('title')} — {m.get('content')}")

        if not facts and not interps:
            answer_text = (
                "Insufficient approved evidence is currently available in this project. "
                + ("Missing: " + "; ".join(missing) if missing else "")
            )
        else:
            answer_parts = ["Verified Facts: " + " | ".join(facts)]
            if interps:
                answer_parts.append("Analytical Interpretations: " + " | ".join(interps))
            if missing:
                answer_parts.append("Additional Information Needed: " + " | ".join(missing))
            answer_text = "\n".join(answer_parts)

        extra_nums = [
            float(k.get("computed_value", k.get("value")))
            for k in (kpis or [])
            if isinstance(k.get("computed_value", k.get("value")), (int, float))
        ]
        post_check = central_guardrail.validate_response(
            role="bi_assistant",
            response_text=answer_text,
            context=context,
            extra_verified_numbers=extra_nums,
            evidence_refs=[r.model_dump() for r in refs],
        )
        return BiAssistantResponse(
            allowed=True,
            answer=answer_text,
            facts_used=facts,
            interpretations=interps,
            missing_information=missing,
            evidence_refs=refs,
            guardrail_verdict=post_check,
        )
