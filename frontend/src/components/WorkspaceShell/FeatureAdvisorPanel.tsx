import { AlertTriangle, CheckCircle2, Compass, Info, Sparkles, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/context/AuthContext";
import {
  type FeatureAdvisorResponse,
  type FeatureSuitabilityStatus,
  fetchFeatureAdvisor,
} from "@/services/datasetClient";

interface FeatureAdvisorPanelProps {
  datasetId: string;
  versionNumber?: number;
}

const STATUS_BADGE_MAP: Record<
  FeatureSuitabilityStatus,
  { tone: "positive" | "warning" | "danger" | "neutral"; en: string; ar: string }
> = {
  recommended_now: { tone: "positive", en: "Recommended now", ar: "موصى به الآن" },
  potentially_useful: { tone: "warning", en: "Potentially useful", ar: "مفيد مع بيانات أكثر" },
  not_suitable: { tone: "danger", en: "Not suitable", ar: "غير مناسب" },
  redundant: { tone: "neutral", en: "Redundant", ar: "مكرر / مستبعد" },
  low_value: { tone: "neutral", en: "Low analytical value", ar: "قيمة تحليلية منخفضة" },
  requires_additional_data: {
    tone: "warning",
    en: "Needs additional data",
    ar: "يتطلب بيانات إضافية",
  },
};

export function FeatureAdvisorPanel({ datasetId, versionNumber }: FeatureAdvisorPanelProps) {
  const { i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";
  const { csrfToken, handleAuthFailure } = useAuth();
  const [advisor, setAdvisor] = useState<FeatureAdvisorResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAdvisor = useCallback(async () => {
    if (!datasetId || !csrfToken) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchFeatureAdvisor(datasetId, versionNumber, csrfToken);
      setAdvisor(res);
    } catch (err) {
      handleAuthFailure(err);
      setError(err instanceof Error ? err.message : "Failed to evaluate feature suitability.");
    } finally {
      setLoading(false);
    }
  }, [datasetId, versionNumber, csrfToken, handleAuthFailure]);

  useEffect(() => {
    void loadAdvisor();
  }, [loadAdvisor]);

  const statusIcon = (st: FeatureSuitabilityStatus) => {
    if (st === "recommended_now") return <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--md-sys-color-success)]" aria-hidden="true" />;
    if (st === "not_suitable") return <XCircle className="h-4 w-4 shrink-0 text-[var(--md-sys-color-error)]" aria-hidden="true" />;
    if (st === "potentially_useful" || st === "requires_additional_data") {
      return <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--md-sys-color-warning)]" aria-hidden="true" />;
    }
    return <Info className="h-4 w-4 shrink-0 text-[var(--md-sys-color-on-surface-variant)]" aria-hidden="true" />;
  };

  return (
    <Card variant="outlined">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-3">
        <div className="flex min-w-0 items-center gap-3">
          <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--md-sys-shape-medium)] bg-[var(--md-sys-color-primary-container)] text-[var(--md-sys-color-on-primary-container)]">
            <Compass className="h-5 w-5" aria-hidden="true" />
          </span>
          <CardTitle>
            {isAr
              ? "مستشار ملاءمة الميزات التحليلية (AI Feature Advisor)"
              : "AI Feature Suitability Advisor"}
          </CardTitle>
        </div>
        <Button
          size="sm"
          variant="tonal"
          disabled={loading}
          onClick={() => void loadAdvisor()}
          data-testid="refresh-feature-advisor-btn"
        >
          <Sparkles aria-hidden="true" />
          {loading
            ? isAr
              ? "جارٍ التقييم..."
              : "Evaluating..."
            : isAr
              ? "إعادة التقييم"
              : "Re-evaluate"}
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        {error ? (
          <div role="alert" className="rounded-[var(--md-sys-shape-small)] bg-[var(--md-sys-color-error-container)] px-3 py-2 text-xs text-[var(--md-sys-color-on-error-container)]">
            {error}
          </div>
        ) : null}
        {advisor ? (
          <>
            <p className="md-body-medium text-[var(--md-sys-color-on-surface-variant)]">
              {isAr ? advisor.summary_ar : advisor.summary_en}
            </p>
            <div className="grid max-h-[420px] gap-3 overflow-y-auto pe-1 md:grid-cols-2">
              {advisor.recommendations.map((item) => {
                const meta = STATUS_BADGE_MAP[item.status];
                return (
                  <div
                    key={item.feature_key}
                    className="rounded-[var(--md-sys-shape-medium)] bg-[var(--md-sys-color-surface-container-high)] p-3 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="md-title-small flex min-w-0 items-center gap-1.5 text-[var(--md-sys-color-on-surface)]">
                        {statusIcon(item.status)}
                        <span>{isAr ? item.title_ar : item.title_en}</span>
                      </div>
                      <Badge tone={meta.tone}>
                        {isAr ? meta.ar : meta.en}
                      </Badge>
                    </div>
                    <p className="mt-1.5 text-[var(--md-sys-color-on-surface-variant)]">
                      {isAr ? item.rationale_ar : item.rationale_en}
                    </p>
                    {item.matched_columns.length > 0 ? (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {item.matched_columns.map((col) => (
                          <Badge key={col} tone="neutral">
                            {col}
                          </Badge>
                        ))}
                      </div>
                    ) : null}
                    {item.missing_prerequisites.length > 0 ? (
                      <p className="mt-1.5 text-[11px] text-[var(--md-sys-color-warning)]">
                        {isAr ? "ينقصها: " : "Missing: "}
                        {item.missing_prerequisites.join(", ")}
                      </p>
                    ) : null}
                    <p className="mt-1.5 text-[11px] font-medium text-[var(--md-sys-color-primary)]">
                      {isAr ? item.suggested_next_step_ar : item.suggested_next_step_en}
                    </p>
                  </div>
                );
              })}
            </div>
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}
