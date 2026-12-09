import { Check, Clock, SkipForward, Sliders, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  type BeforeAfterComparisonData,
  DataBeforeAfterExplorer,
} from "@/components/WorkspaceShell/DataBeforeAfterExplorer";
import { NaturalLanguageCopilot } from "@/components/WorkspaceShell/NaturalLanguageCopilot";
import { OperationWorkbench } from "@/components/WorkspaceShell/prep/OperationWorkbench";
import { PrepHistoryList } from "@/components/WorkspaceShell/prep/PrepHistoryList";
import { PREP_STAGES } from "@/components/WorkspaceShell/prep/prepStages";
import { StageOneIngestion } from "@/components/WorkspaceShell/prep/StageOneIngestion";
import {
  decidePreprocessingRecommendation,
  getPreprocessingAnalysis,
  listPreprocessingCatalog,
  listPreprocessingHistory,
  listPreprocessingRecommendations,
  type PrepOperationDetection,
  type PreprocessingAnalysisResponse,
  type PreprocessingOperationLogItem,
  type PreprocessingOperationSpec,
  type PreprocessingRecommendationItem,
  type RecommendationAction,
} from "@/services/preprocessingClient";

interface PreprocessingCenterPanelProps {
  datasetId: string;
  datasetName: string;
  columns: string[];
  canMutate: boolean;
  csrfToken: string;
  onDatasetVersionCreated: () => Promise<void>;
}

const OPERATION_STAGES = new Set([2, 3, 4, 6]);

export function PreprocessingCenterPanel({
  datasetId,
  datasetName,
  columns,
  canMutate,
  csrfToken,
  onDatasetVersionCreated,
}: PreprocessingCenterPanelProps) {
  const { i18n } = useTranslation("common");
  const isArabic = i18n.language.startsWith("ar");

  const [catalog, setCatalog] = useState<PreprocessingOperationSpec[]>([]);
  const [recommendations, setRecommendations] = useState<PreprocessingRecommendationItem[]>([]);
  const [history, setHistory] = useState<PreprocessingOperationLogItem[]>([]);
  const [analysis, setAnalysis] = useState<PreprocessingAnalysisResponse | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [activeLogicalStage, setActiveLogicalStage] = useState<number>(() => {
    try {
      const saved = sessionStorage.getItem(`mizan_prep_stage_${datasetId}`);
      return saved ? Math.min(7, Math.max(1, Number(saved))) : 1;
    } catch {
      return 1;
    }
  });
  const [completedStages, setCompletedStages] = useState<number[]>(() => {
    try {
      const raw = sessionStorage.getItem(`mizan_prep_done_${datasetId}`);
      return raw ? (JSON.parse(raw) as number[]) : [1];
    } catch {
      return [1];
    }
  });
  const [selectedHistoryLog, setSelectedHistoryLog] = useState<PreprocessingOperationLogItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  useEffect(() => {
    try {
      sessionStorage.setItem(`mizan_prep_stage_${datasetId}`, String(activeLogicalStage));
      sessionStorage.setItem(`mizan_prep_done_${datasetId}`, JSON.stringify(completedStages));
    } catch {
      // ignore storage unavailability
    }
  }, [datasetId, activeLogicalStage, completedStages]);

  const loadData = useCallback(async () => {
    const [ops, recs, logs] = await Promise.allSettled([
      listPreprocessingCatalog(),
      listPreprocessingRecommendations(datasetId),
      listPreprocessingHistory(datasetId),
    ]);
    if (ops.status === "fulfilled" && Array.isArray(ops.value)) setCatalog(ops.value);
    if (recs.status === "fulfilled" && Array.isArray(recs.value)) setRecommendations(recs.value);
    if (logs.status === "fulfilled" && Array.isArray(logs.value)) setHistory(logs.value);
  }, [datasetId]);

  const loadAnalysis = useCallback(async () => {
    setAnalysisLoading(true);
    setAnalysisError(null);
    try {
      const res = await getPreprocessingAnalysis(datasetId);
      setAnalysis(res && typeof res === "object" && res.profile ? res : null);
    } catch (err) {
      setAnalysis(null);
      setAnalysisError(err instanceof Error ? err.message : String(err));
    } finally {
      setAnalysisLoading(false);
    }
  }, [datasetId]);

  useEffect(() => {
    void loadData();
    void loadAnalysis();
  }, [loadData, loadAnalysis]);

  const detections = useMemo(() => {
    const map: Record<string, PrepOperationDetection> = {};
    for (const op of analysis?.operations ?? []) map[op.operation_key] = op;
    return map;
  }, [analysis]);

  const effectiveColumns = useMemo(() => {
    if (columns.length > 0) return columns;
    return (analysis?.profile?.columns ?? []).map((c) => c.name);
  }, [columns, analysis]);

  const recommendedCountByStage = useMemo(() => {
    const counts: Record<number, number> = {};
    for (const stage of PREP_STAGES) {
      counts[stage.step] = (analysis?.operations ?? []).filter(
        (o) => o.recommended && stage.cats.includes(o.category),
      ).length;
    }
    return counts;
  }, [analysis]);

  const handleExecuted = useCallback(async () => {
    setSelectedHistoryLog(null);
    await Promise.all([loadData(), loadAnalysis()]);
    await onDatasetVersionCreated();
  }, [loadData, loadAnalysis, onDatasetVersionCreated]);

  const handleDecideRecommendation = async (recId: string, action: RecommendationAction) => {
    setBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const updated = await decidePreprocessingRecommendation(recId, { action }, csrfToken);
      setRecommendations((prev) => prev.map((r) => (r.id === recId ? updated : r)));
      if (action === "approve_execute" || action === "modify") {
        await handleExecuted();
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const maxUnlocked = Math.min(7, (completedStages.length > 0 ? Math.max(...completedStages) : 1) + 1);
  const curMeta = PREP_STAGES.find((s) => s.step === activeLogicalStage) ?? PREP_STAGES[0];
  const pendingRecs = recommendations.filter((r) => r.approval_status === "pending");

  return (
    <Card className="min-w-0 space-y-4 p-3 sm:p-5" data-testid="preprocessing-center-panel">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <Sliders className="h-5 w-5 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
          <div className="min-w-0">
            <h3 className="text-base font-semibold text-[var(--color-foreground)]">
              {isArabic ? "مركز تجهيز البيانات المتقدم (7 مراحل)" : "Advanced Data Preparation Center (7 stages)"}
            </h3>
            <p className="text-xs text-[var(--color-muted-foreground)]">
              {isArabic
                ? "الملف الأصلي والإصدارات السابقة محفوظة ولا تتغير؛ كل تنفيذ يُنشئ إصداراً جديداً."
                : "The original upload and prior versions stay immutable; each execution creates a new version."}
            </p>
          </div>
        </div>
        <Badge tone="neutral" className="max-w-full truncate">
          {datasetName}
        </Badge>
      </div>

      {/* 7-stage sequential navigation */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--color-muted-foreground)]">
        <span>
          {isArabic
            ? `المرحلة الحالية: ${activeLogicalStage} من 7`
            : `Active stage: ${activeLogicalStage} of 7`}
        </span>
        <Badge tone="positive">
          {completedStages.length}/7 {isArabic ? "مكتمل" : "done"}
        </Badge>
      </div>
      <div
        data-testid="prep-7-step-sequence"
        className="grid grid-cols-1 gap-1.5 text-xs min-[420px]:grid-cols-2 sm:grid-cols-4 lg:grid-cols-7"
      >
        {PREP_STAGES.map((item) => {
          const isDone = completedStages.includes(item.step);
          const isUnlocked = item.step <= maxUnlocked || isDone;
          const recCount = recommendedCountByStage[item.step] ?? 0;
          return (
            <button
              key={item.step}
              type="button"
              disabled={!isUnlocked}
              onClick={() => setActiveLogicalStage(item.step)}
              aria-current={activeLogicalStage === item.step ? "step" : undefined}
              className={`min-w-0 rounded-[var(--radius-control)] border px-2 py-1.5 text-start transition ${
                activeLogicalStage === item.step
                  ? "border-[var(--color-primary)] bg-[var(--color-surface)] font-semibold"
                  : isDone
                    ? "border-[var(--color-positive)] bg-[var(--color-positive-soft)]"
                    : isUnlocked
                      ? "border-[var(--color-border)] bg-[var(--color-surface-muted)]"
                      : "cursor-not-allowed border-[var(--color-border)] opacity-50"
              }`}
              data-testid={`prep-step-btn-${item.step}`}
            >
              <div className="line-clamp-2">{isArabic ? item.ar : item.en}</div>
              <div className="flex items-center gap-1 text-[10px] text-[var(--color-muted-foreground)]">
                <span>
                  {isDone
                    ? isArabic
                      ? "مكتمل"
                      : "Completed"
                    : isUnlocked
                      ? isArabic
                        ? "متاح"
                        : "Ready"
                      : isArabic
                        ? "مقفل"
                        : "Locked"}
                </span>
                {recCount > 0 && (
                  <span className="rounded-[var(--radius-pill)] bg-[var(--color-warning-soft)] px-1.5 text-[var(--color-foreground)]">
                    {isArabic ? `${recCount} موصى` : `${recCount} rec.`}
                  </span>
                )}
              </div>
            </button>
          );
        })}
      </div>

      {/* Active stage workspace */}
      <div
        data-testid="prep-active-stage-workspace"
        className="min-w-0 space-y-3 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)] pb-2">
          <div className="min-w-0">
            <div className="text-sm font-semibold text-[var(--color-foreground)]" data-testid="prep-active-stage-title">
              {isArabic ? curMeta.ar : curMeta.en}
            </div>
            <p className="text-xs text-[var(--color-muted-foreground)]">
              {isArabic ? curMeta.descAr : curMeta.descEn}
            </p>
          </div>
          <Badge tone={completedStages.includes(activeLogicalStage) ? "positive" : "neutral"}>
            {completedStages.includes(activeLogicalStage)
              ? isArabic
                ? "مكتمل"
                : "Completed"
              : isArabic
                ? "قيد التنفيذ"
                : "In progress"}
          </Badge>
        </div>

        {activeLogicalStage === 1 && (
          <StageOneIngestion
            isAr={isArabic}
            datasetId={datasetId}
            datasetName={datasetName}
            columns={effectiveColumns}
            canMutate={canMutate}
            csrfToken={csrfToken}
            analysis={analysis}
            analysisLoading={analysisLoading}
            analysisError={analysisError}
            onReloadAnalysis={loadAnalysis}
            onDatasetVersionCreated={async () => {
              await onDatasetVersionCreated();
              await loadData();
            }}
          />
        )}

        {OPERATION_STAGES.has(activeLogicalStage) && (
          <>
            {analysisError && (
              <div
                role="alert"
                className="rounded-[var(--radius-control)] border border-[var(--color-destructive)] bg-[var(--color-destructive-soft)] p-2 text-xs text-[var(--color-destructive)]"
              >
                {analysisError}
              </div>
            )}
            <OperationWorkbench
              key={activeLogicalStage}
              isAr={isArabic}
              stage={activeLogicalStage}
              categories={curMeta.cats}
              catalog={catalog}
              detections={detections}
              columns={effectiveColumns}
              datasetId={datasetId}
              csrfToken={csrfToken}
              canMutate={canMutate}
              onExecuted={async () => {
                await handleExecuted();
              }}
            />
          </>
        )}

        {activeLogicalStage === 5 && (
          <div
            data-testid="prep-stage-5-merge-panel"
            className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3 text-xs"
          >
            <div className="font-semibold text-[var(--color-foreground)]">
              {isArabic ? "دمج وتكامل مجموعات البيانات" : "Dataset integration & merging"}
            </div>
            <p className="mt-1 text-xs text-[var(--color-muted-foreground)]">
              {isArabic
                ? "تحقق من المفاتيح المشتركة والعلاقات عبر مركز المصادر والنسب (المرحلة 1 — أ) أو استخدم مساعد البيانات باللغة الطبيعية لتخطيط الدمج قبل إنشاء إصدار جديد."
                : "Validate join keys and relationships via Sources & Lineage (Stage 1 — A) or use the Natural Language Data Copilot to plan a merge before publishing a derived dataset version."}
            </p>
          </div>
        )}

        {activeLogicalStage === 7 && (
          <div className="space-y-3" data-testid="prep-stage-7-review">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <div className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2">
                <div className="text-[11px] text-[var(--color-muted-foreground)]">{isArabic ? "عمليات منفذة" : "Executed operations"}</div>
                <div className="text-base font-semibold">{history.length}</div>
              </div>
              <div className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2">
                <div className="text-[11px] text-[var(--color-muted-foreground)]">{isArabic ? "الإصدار الحالي" : "Current version"}</div>
                <div className="text-base font-semibold">v{analysis?.source?.current_version_number ?? analysis?.version_number ?? "—"}</div>
              </div>
              <div className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2">
                <div className="text-[11px] text-[var(--color-muted-foreground)]">{isArabic ? "مؤشر الجودة" : "Quality score"}</div>
                <div className="text-base font-semibold">{analysis?.profile ? `${analysis.profile.quality_score}%` : "—"}</div>
              </div>
              <div className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2">
                <div className="text-[11px] text-[var(--color-muted-foreground)]">{isArabic ? "عمليات موصى بها متبقية" : "Remaining recommendations"}</div>
                <div className="text-base font-semibold">{(analysis?.operations ?? []).filter((o) => o.recommended).length}</div>
              </div>
            </div>

            {pendingRecs.length > 0 && (
              <div className="space-y-2" data-testid="preproc-recommendations-list">
                <h4 className="text-xs font-semibold text-[var(--color-foreground)]">
                  {isArabic ? "توصيات محفوظة بانتظار القرار" : "Saved recommendations awaiting a decision"}
                </h4>
                {pendingRecs.map((rec) => (
                  <div
                    key={rec.id}
                    className="space-y-2 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-semibold text-[var(--color-foreground)]">{rec.detected_issue}</p>
                        <p className="text-xs text-[var(--color-muted-foreground)]">
                          {rec.explanation} • {rec.expected_impact}
                        </p>
                      </div>
                      <Badge tone={rec.risk_level === "high" ? "warning" : "neutral"}>
                        {rec.recommended_operation}
                      </Badge>
                    </div>
                    {canMutate && (
                      <div className="flex flex-wrap gap-1.5">
                        <Button type="button" size="sm" variant="primary" disabled={busy} onClick={() => void handleDecideRecommendation(rec.id, "approve_execute")}>
                          <Check />
                          {isArabic ? "اعتماد وتنفيذ" : "Approve & execute"}
                        </Button>
                        <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={() => void handleDecideRecommendation(rec.id, "reject")}>
                          <X />
                          {isArabic ? "رفض" : "Reject"}
                        </Button>
                        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => void handleDecideRecommendation(rec.id, "skip")}>
                          <SkipForward />
                          {isArabic ? "تخطي" : "Skip"}
                        </Button>
                        <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => void handleDecideRecommendation(rec.id, "defer")}>
                          <Clock />
                          {isArabic ? "تأجيل" : "Defer"}
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-[var(--radius-control)] border border-[var(--color-destructive)] bg-[var(--color-destructive-soft)] p-2.5 text-xs text-[var(--color-destructive)]"
        >
          {errorMsg}
        </div>
      )}
      {successMsg && (
        <div
          role="status"
          className="rounded-[var(--radius-control)] border border-[var(--color-positive)] bg-[var(--color-positive-soft)] p-2.5 text-xs text-[var(--color-positive)]"
        >
          {successMsg}
        </div>
      )}

      {/* Unified Natural Language Data Assistant inside every Data Preparation stage */}
      <NaturalLanguageCopilot
        isAr={isArabic}
        context={{
          dataset_id: datasetId,
          stage_number: activeLogicalStage,
          section: "data_preparation",
        }}
        csrfToken={csrfToken}
        canMutate={canMutate}
        onExecuted={async () => {
          await onDatasetVersionCreated();
          await loadData();
          await loadAnalysis();
        }}
      />

      {/* Auditable transformation history (delete saved results with confirmation) */}
      {activeLogicalStage !== 1 && (
        <PrepHistoryList
          isAr={isArabic}
          history={history}
          catalog={catalog}
          canMutate={canMutate}
          csrfToken={csrfToken}
          selectedId={selectedHistoryLog?.id ?? null}
          limit={activeLogicalStage === 7 ? 50 : 5}
          onSelect={(item) => setSelectedHistoryLog((cur) => (cur?.id === item.id ? null : item))}
          onDeleted={async (id) => {
            if (selectedHistoryLog?.id === id) setSelectedHistoryLog(null);
            setHistory((prev) => prev.filter((h) => h.id !== id));
            setSuccessMsg(isArabic ? "تم حذف سجل التجهيز." : "Preparation history entry deleted.");
          }}
        />
      )}

      {selectedHistoryLog &&
        (() => {
          const comparison: BeforeAfterComparisonData = {
            operation_key: selectedHistoryLog.operation_key,
            category: selectedHistoryLog.category,
            source_version_number: selectedHistoryLog.source_version_number,
            target_version_number: selectedHistoryLog.target_version_number,
            rows_before: Number(selectedHistoryLog.rollback_metadata?.rows_before ?? selectedHistoryLog.before_preview.length),
            rows_after: Number(selectedHistoryLog.rollback_metadata?.rows_after ?? selectedHistoryLog.after_preview.length),
            affected_rows: selectedHistoryLog.affected_rows,
            affected_columns: selectedHistoryLog.affected_columns,
            before_preview: selectedHistoryLog.before_preview,
            after_preview: selectedHistoryLog.after_preview,
            validation_report: selectedHistoryLog.validation_report,
            parameters: selectedHistoryLog.parameters,
            rollback_metadata: selectedHistoryLog.rollback_metadata,
          };
          return (
            <div data-testid="preproc-preview-result">
              <DataBeforeAfterExplorer isAr={isArabic} data={comparison} />
            </div>
          );
        })()}

      {/* Sequential navigation footer */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-3">
        <Button
          type="button"
          size="sm"
          variant="ghost"
          disabled={activeLogicalStage <= 1}
          onClick={() => setActiveLogicalStage((s) => Math.max(1, s - 1))}
          data-testid="prep-prev-stage-btn"
        >
          {isArabic ? "المرحلة السابقة" : "Previous stage"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="primary"
          onClick={() => {
            setCompletedStages((prev) => (prev.includes(activeLogicalStage) ? prev : [...prev, activeLogicalStage]));
            setActiveLogicalStage((s) => Math.min(7, s + 1));
          }}
          data-testid="prep-next-stage-btn"
        >
          {activeLogicalStage < 7
            ? isArabic
              ? "اعتماد المرحلة والانتقال للتالية"
              : "Complete stage & next"
            : isArabic
              ? "حفظ ونشر مرحلة التجهيز"
              : "Confirm & finish preparation"}
        </Button>
      </div>
    </Card>
  );
}
