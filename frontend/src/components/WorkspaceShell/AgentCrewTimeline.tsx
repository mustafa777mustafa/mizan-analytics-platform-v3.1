import { CheckCircle2, RotateCcw } from "lucide-react";

import { Badge } from "@/components/ui/badge";

export interface AgentStage {
  stage: string;
  agent_role: string;
  output: Record<string, unknown>;
  guardrail_retries: number;
}

const STAGE_LABELS: Record<string, { ar: string; en: string }> = {
  data_quality: { ar: "وكيل جودة البيانات", en: "Data Quality Agent" },
  data_analyst: { ar: "وكيل تحليل البيانات", en: "Data Analyst Agent" },
  business_intelligence: { ar: "وكيل ذكاء الأعمال", en: "Business Intelligence Agent" },
  insight_generation: { ar: "وكيل توليد الرؤى", en: "Insight Generation Agent" },
  report_generation: { ar: "وكيل إعداد التقرير", en: "Report Generation Agent" },
};

const OUTPUT_LABELS: Record<string, { ar: string; en: string }> = {
  findings: { ar: "النتائج", en: "Findings" },
  risks: { ar: "المخاطر", en: "Risks" },
  kpis: { ar: "المؤشرات", en: "KPIs" },
  insights: { ar: "الرؤى", en: "Insights" },
  recommendations: { ar: "التوصيات", en: "Recommendations" },
  warnings: { ar: "تحذيرات", en: "Warnings" },
};

export function isAgentStageList(value: unknown): value is AgentStage[] {
  return (
    Array.isArray(value) &&
    value.length > 0 &&
    value.every(
      (item) =>
        item !== null &&
        typeof item === "object" &&
        typeof (item as AgentStage).stage === "string" &&
        typeof (item as AgentStage).output === "object",
    )
  );
}

function toLines(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value.filter((v) => typeof v === "string" || typeof v === "number").map(String);
  }
  if (typeof value === "string" && value.trim()) return [value];
  return [];
}

export function AgentCrewTimeline({ isAr, stages }: { isAr: boolean; stages: AgentStage[] }) {
  return (
    <section
      data-testid="agent-crew-timeline"
      aria-label={isAr ? "مراحل فريق الوكلاء" : "Agent crew stages"}
      className="space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-[11px] font-semibold text-[var(--color-foreground-heading)]">
          {isAr ? "فريق الوكلاء الذكي (CrewAI)" : "AI Agent Crew (CrewAI)"}
        </h4>
        <span className="text-[10px] text-[var(--color-muted-foreground)]">
          {isAr
            ? "الأرقام محسوبة بـ Pandas؛ الوكلاء يفسّرون فقط"
            : "Numbers computed by Pandas; agents only interpret"}
        </span>
      </header>

      <ol className="space-y-2">
        {stages.map((stage, idx) => {
          const label = STAGE_LABELS[stage.stage];
          const title = label ? (isAr ? label.ar : label.en) : stage.agent_role;
          const sections = Object.entries(stage.output).filter(
            ([key, val]) => key !== "summary_ar" && key !== "summary_en" && toLines(val).length > 0,
          );
          const summary = isAr ? stage.output.summary_ar : stage.output.summary_en;
          return (
            <li
              key={stage.stage}
              className="relative rounded border border-[var(--color-border)]/70 bg-[var(--color-surface-muted)]/40 p-2"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span
                  aria-hidden="true"
                  className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[var(--color-brand-soft)] text-[10px] font-bold text-[var(--color-brand)]"
                >
                  {idx + 1}
                </span>
                <span className="text-[11px] font-semibold text-[var(--color-foreground)]">
                  {title}
                </span>
                <span className="text-[10px] text-[var(--color-muted-foreground)]">
                  {stage.agent_role}
                </span>
                {stage.guardrail_retries > 0 ? (
                  <Badge tone="warning">
                    <RotateCcw className="me-1 inline h-3 w-3" aria-hidden="true" />
                    {isAr
                      ? `صُحّح بعد ${stage.guardrail_retries} رفض رقمي`
                      : `Corrected after ${stage.guardrail_retries} grounding rejection(s)`}
                  </Badge>
                ) : (
                  <Badge tone="positive">
                    <CheckCircle2 className="me-1 inline h-3 w-3" aria-hidden="true" />
                    {isAr ? "أرقام موثّقة" : "Grounded"}
                  </Badge>
                )}
              </div>

              {typeof summary === "string" && summary.trim() && (
                <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--color-foreground)]">
                  {summary}
                </p>
              )}

              {sections.map(([key, val]) => (
                <div key={key} className="mt-1.5">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-[var(--color-muted-foreground)]">
                    {OUTPUT_LABELS[key] ? (isAr ? OUTPUT_LABELS[key].ar : OUTPUT_LABELS[key].en) : key}
                  </p>
                  <ul className="ms-4 list-disc space-y-0.5 text-[11px] text-[var(--color-foreground)]">
                    {toLines(val).map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
