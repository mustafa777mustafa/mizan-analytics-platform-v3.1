import { CheckCircle2, Globe2, MessageSquareText, Newspaper, Sparkles, XCircle } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { createBusinessMemory } from "@/services/analyticsClient";
import {
  type BiAssistantResponse,
  type BusinessRecommendationItem,
  generateEvidenceRecommendations,
  type GeographicMarketContext,
  type MarketIntelligenceReport,
  queryBiAssistant,
  runMarketIntelligence,
} from "@/services/intelligenceClient";

interface MarketIntelligencePanelProps {
  projectId: string;
  datasetId: string | null;
  defaultIndustry?: string;
  isAr: boolean;
  csrfToken: string;
  canMutate: boolean;
  isAutoPresentation?: boolean;
}

export function MarketIntelligencePanel({
  projectId,
  datasetId,
  defaultIndustry = "",
  isAr,
  csrfToken,
  canMutate,
  isAutoPresentation = false,
}: MarketIntelligencePanelProps) {
  const [country, setCountry] = useState("");
  const [region, setRegion] = useState("");
  const [city, setCity] = useState("");
  const [industry, setIndustry] = useState(defaultIndustry);
  const [keywords, setKeywords] = useState("");
  const [freshnessDays, setFreshnessDays] = useState(30);
  const [marketReport, setMarketReport] = useState<MarketIntelligenceReport | null>(null);
  const [recommendations, setRecommendations] = useState<BusinessRecommendationItem[]>([]);
  const [question, setQuestion] = useState("");
  const [assistantReply, setAssistantReply] = useState<BiAssistantResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const geography: GeographicMarketContext = {
    country: country.trim() || null,
    region: region.trim() || null,
    city: city.trim() || null,
    explicit_source: "customer_selection",
  };

  const handleRunIntelligence = async () => {
    setBusy(true);
    setStatusMsg(null);
    try {
      const mkt = await runMarketIntelligence(
        {
          project_id: projectId,
          dataset_id: datasetId,
          industry: industry.trim() || "general",
          geography,
          keywords: keywords
            .split(",")
            .map((k) => k.trim())
            .filter(Boolean),
          freshness_days: freshnessDays,
        },
        csrfToken,
      );
      setMarketReport(mkt);
      if (datasetId && !mkt.needs_geographic_input) {
        const recRes = await generateEvidenceRecommendations(
          {
            project_id: projectId,
            dataset_id: datasetId,
            geography,
            market_report: mkt,
          },
          csrfToken,
        );
        setRecommendations(recRes.recommendations);
      }
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to run market intelligence.");
    } finally {
      setBusy(false);
    }
  };

  const handleAskAssistant = async () => {
    if (!question.trim()) return;
    setBusy(true);
    try {
      const reply = await queryBiAssistant(
        {
          project_id: projectId,
          dataset_id: datasetId,
          question: question.trim(),
          language: isAr ? "ar" : "en",
          geography,
          market_report: marketReport,
          recommendations,
        },
        csrfToken,
      );
      setAssistantReply(reply);
    } finally {
      setBusy(false);
    }
  };

  const handleRecAction = async (
    recId: string,
    action: "approved" | "rejected" | "saved_to_memory",
  ) => {
    setRecommendations((prev) =>
      prev.map((r) => (r.recommendation_id === recId ? { ...r, status: action } : r)),
    );
    if (action === "saved_to_memory" && canMutate) {
      const target = recommendations.find((r) => r.recommendation_id === recId);
      if (target) {
        await createBusinessMemory(
          projectId,
          {
            title: target.title,
            content: `${target.problem_or_opportunity} | ${target.expected_business_impact}`,
            tags: ["approved_recommendation", target.category],
          },
          csrfToken,
        ).catch(() => undefined);
      }
    }
  };

  return (
    <div
      data-testid="market-intelligence-panel"
      className="space-y-4 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold text-[var(--color-foreground-heading)]">
          <Globe2 className="h-4 w-4 text-[var(--color-primary)]" />
          <span>
            {isAr
              ? "ذكاء السوق والموقع الجغرافي والتوصيات المبنية على الأدلة"
              : "Market Intelligence, Geographic Context & Evidence-Based Recommendations"}
          </span>
        </div>
        <Button
          type="button"
          size="sm"
          variant="primary"
          disabled={busy}
          data-testid="run-market-intelligence-btn"
          onClick={() => void handleRunIntelligence()}
        >
          <Sparkles className="h-3.5 w-3.5" />
          <span>{busy ? (isAr ? "جارٍ التحليل..." : "Analyzing...") : isAr ? "تشغيل ذكاء السوق والتوصيات" : "Run Market Intelligence"}</span>
        </Button>
      </div>

      {/* Explicit Geographic Market & Industry Selection */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-5">
        <input
          type="text"
          value={country}
          onChange={(e) => setCountry(e.target.value)}
          placeholder={isAr ? "الدولة المستهدفة (مطلوب)" : "Target Country (e.g. Saudi Arabia)"}
          data-testid="geo-country-input"
          className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-1.5"
        />
        <input
          type="text"
          value={region}
          onChange={(e) => setRegion(e.target.value)}
          placeholder={isAr ? "المنطقة (اختياري)" : "Region (optional)"}
          className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-1.5"
        />
        <input
          type="text"
          value={city}
          onChange={(e) => setCity(e.target.value)}
          placeholder={isAr ? "المدينة (اختياري)" : "City (optional)"}
          className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-1.5"
        />
        <input
          type="text"
          value={industry}
          onChange={(e) => setIndustry(e.target.value)}
          placeholder={isAr ? "القطاع / الصناعة" : "Industry / Sector"}
          className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-1.5"
        />
        <div className="flex items-center gap-1.5">
          <input
            type="text"
            value={keywords}
            onChange={(e) => setKeywords(e.target.value)}
            placeholder={isAr ? "كلمات مفتاحية..." : "Keywords..."}
            className="min-w-0 flex-1 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-1.5"
          />
          {!isAutoPresentation && (
            <select
              value={freshnessDays}
              onChange={(e) => setFreshnessDays(Number(e.target.value))}
              aria-label="News freshness window"
              className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1.5"
            >
              <option value={7}>7d</option>
              <option value={30}>30d</option>
              <option value={90}>90d</option>
            </select>
          )}
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-xl bg-[var(--color-danger-soft)] p-2.5 text-[var(--color-danger)]">
          {statusMsg}
        </div>
      )}

      {marketReport && (
        <div className="space-y-2 rounded-xl bg-[var(--color-surface-muted)] p-3" data-testid="market-intelligence-report">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 font-semibold">
              <Newspaper className="h-3.5 w-3.5 text-[var(--color-primary)]" />
              {isAr ? "ملخص أخبار السوق" : "Market Intelligence Report"}
            </span>
            <Badge tone={marketReport.needs_geographic_input ? "warning" : "positive"}>
              {marketReport.items.length} {isAr ? "خبر موثق" : "verified item(s)"}
            </Badge>
          </div>
          <p className="text-[var(--color-text-secondary)]">{marketReport.executive_summary}</p>
          {marketReport.items.length > 0 && (
            <ul className="space-y-1.5">
              {marketReport.items.slice(0, isAutoPresentation ? 3 : 8).map((item) => (
                <li key={item.item_id} className="rounded-lg bg-[var(--color-surface)] p-2">
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <a
                      href={item.original_url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-semibold text-[var(--color-primary)] hover:underline"
                    >
                      {item.headline}
                    </a>
                    <Badge tone={item.impact_direction === "positive" ? "positive" : item.impact_direction === "negative" ? "danger" : "neutral"}>
                      {item.impact_direction} · {item.source}
                    </Badge>
                  </div>
                  <div className="mt-0.5 text-[11px] text-[var(--color-muted-foreground)]">
                    {item.publication_date ?? "Recent"} · {item.potential_business_impact}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {recommendations.length > 0 && (
        <div className="space-y-2" data-testid="evidence-recommendations-list">
          <div className="font-semibold text-[var(--color-foreground-heading)]">
            {isAr ? "التوصيات المبنية على الأدلة" : "Evidence-Based Business Recommendations"}
          </div>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {recommendations.map((rec) => (
              <div key={rec.recommendation_id} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="font-semibold">{rec.title}</span>
                  <div className="flex items-center gap-1">
                    <Badge tone={rec.priority === "high" ? "warning" : "neutral"}>{rec.priority}</Badge>
                    <Badge tone="positive">{rec.evidence_support_type}</Badge>
                  </div>
                </div>
                <p className="text-[var(--color-text-secondary)]">{rec.problem_or_opportunity}</p>
                <p className="text-[11px] text-[var(--color-muted-foreground)]">
                  <strong>{isAr ? "الأثر المتوقع:" : "Expected impact:"}</strong> {rec.expected_business_impact}
                </p>
                {canMutate && (
                  <div className="flex flex-wrap gap-1 pt-1">
                    <Button type="button" size="sm" variant={rec.status === "approved" ? "primary" : "secondary"} onClick={() => void handleRecAction(rec.recommendation_id, "approved")}>
                      <CheckCircle2 className="h-3 w-3" />
                      {isAr ? "اعتماد" : "Approve"}
                    </Button>
                    <Button type="button" size="sm" variant="secondary" onClick={() => void handleRecAction(rec.recommendation_id, "saved_to_memory")}>
                      {isAr ? "حفظ في الذاكرة" : "Save to Memory"}
                    </Button>
                    <Button type="button" size="sm" variant="ghost" onClick={() => void handleRecAction(rec.recommendation_id, "rejected")}>
                      <XCircle className="h-3 w-3" />
                      {isAr ? "رفض" : "Reject"}
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Interactive Business Intelligence Assistant */}
      <div className="space-y-2 border-t border-[var(--color-border)] pt-3" data-testid="bi-assistant-panel">
        <div className="flex items-center gap-1.5 font-semibold text-[var(--color-foreground-heading)]">
          <MessageSquareText className="h-3.5 w-3.5 text-[var(--color-primary)]" />
          <span>{isAr ? "مساعد ذكاء الأعمال التفاعلي" : "Interactive Business Intelligence Assistant"}</span>
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={
              isAr
                ? "اسأل عن نتائج بياناتك، الأخبار المؤثرة، أو سبب التوصيات..."
                : "Ask about dataset findings, relevant market news, or recommendation evidence..."
            }
            data-testid="bi-assistant-input"
            className="min-w-0 flex-1 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-1.5"
          />
          <Button
            type="button"
            size="sm"
            variant="primary"
            disabled={busy || !question.trim()}
            data-testid="bi-assistant-ask-btn"
            onClick={() => void handleAskAssistant()}
          >
            {isAr ? "اسأل المساعد" : "Ask Assistant"}
          </Button>
        </div>
        {assistantReply && (
          <div className="rounded-xl bg-[var(--color-surface-muted)] p-3 space-y-1" data-testid="bi-assistant-reply">
            <Badge tone={assistantReply.allowed ? "positive" : "danger"}>
              {assistantReply.allowed
                ? isAr ? "إجابة موثقة بالسياق" : "Grounded Response"
                : isAr ? "مرفوض بواسطة حوكمة الذكاء" : "Blocked by Guardrail"}
            </Badge>
            <p className="whitespace-pre-line text-[var(--color-text-primary)]">{assistantReply.answer}</p>
          </div>
        )}
      </div>
    </div>
  );
}
