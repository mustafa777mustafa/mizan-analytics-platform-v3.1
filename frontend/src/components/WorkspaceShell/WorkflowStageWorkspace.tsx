import {
  CheckCircle2,
  Clock,
  RotateCcw,
  SkipForward,
  Sparkles,
  Wrench,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DatasetExplorerPanel } from "@/components/WorkspaceShell/DatasetExplorerPanel";
import { DatasetWorkbenchPanel } from "@/components/WorkspaceShell/DatasetWorkbenchPanel";
import { FeatureAdvisorPanel } from "@/components/WorkspaceShell/FeatureAdvisorPanel";
import { ClientTestExplanations } from "@/components/WorkspaceShell/ClientTestExplanations";
import { KpiManagerPanel } from "@/components/WorkspaceShell/KpiManagerPanel";
import { MarketIntelligencePanel } from "@/components/WorkspaceShell/MarketIntelligencePanel";
import { NaturalLanguageCopilot } from "@/components/WorkspaceShell/NaturalLanguageCopilot";
import { PreprocessingCenterPanel } from "@/components/WorkspaceShell/PreprocessingCenterPanel";
import { StructuredOutputRenderer } from "@/components/WorkspaceShell/StructuredOutputRenderer";
import { type CopilotSection } from "@/services/copilotClient";
import { type DatasetProfileResponse, getDatasetProfile } from "@/services/datasetClient";
import {
  type WorkflowRunItem,
  type WorkflowStageItem,
} from "@/services/workflowClient";

export type StageActionType =
  | "execute_ai"
  | "execute_manual"
  | "show_recommendations"
  | "accept"
  | "reject"
  | "skip"
  | "retry"
  | "return_to_previous";

export interface StageGroupDef {
  id: string;
  range: [number, number];
  ar: string;
  en: string;
}

interface WorkflowStageWorkspaceProps {
  isAr: boolean;
  projectId: string;
  activeRun: WorkflowRunItem;
  selectedStage: WorkflowStageItem;
  stageGroup?: StageGroupDef;
  stageLabel: string;
  stageObjective: string;
  selectedDatasetId: string | null;
  selectedDatasetName?: string | null;
  stage4Profile: DatasetProfileResponse | null;
  stage4Loading: boolean;
  setStage4Profile: (profile: DatasetProfileResponse | null) => void;
  canMutate: boolean;
  busy: boolean;
  csrfToken: string;
  confirmSkipStage: number | null;
  setConfirmSkipStage: (num: number | null) => void;
  onStageAction: (action: StageActionType) => Promise<void>;
  onSelectStage: (stageNum: number) => void;
  onAuthFailure?: (err: unknown) => void;
  onWorkflowUpdated?: () => Promise<void> | void;
  statusTone: (status: string) => "positive" | "warning" | "danger" | "neutral";
  isAutoPresentation?: boolean;
}

const STAGE_AGENT_ROLES: Record<
  number,
  {
    primary: string;
    primaryAr: string;
    supporting: string[];
    parallel: string[];
    capability: string;
    defaultModel: string;
    tools: string[];
  }
> = {
  1: {
    primary: "workflow_orchestrator",
    primaryAr: "منسق سير العمل",
    supporting: ["data_understanding"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-20b",
    tools: ["metadata_inspector", "permission_verifier"],
  },
  2: {
    primary: "workflow_orchestrator",
    primaryAr: "منسق سير العمل",
    supporting: ["data_understanding", "validation_governance"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-20b",
    tools: ["metadata_inspector", "dataset_version_inspector"],
  },
  3: {
    primary: "data_understanding",
    primaryAr: "وكيل فهم البيانات",
    supporting: ["data_exploration", "validation_governance"],
    parallel: ["domain_research"],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-20b",
    tools: ["metadata_inspector", "schema_inspector", "domain_reference_tool"],
  },
  4: {
    primary: "data_quality",
    primaryAr: "وكيل جودة البيانات",
    supporting: ["data_exploration", "feature_engineering"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-20b",
    tools: ["data_profiler", "quality_checker", "statistical_summarizer"],
  },
  5: {
    primary: "data_preparation",
    primaryAr: "وكيل تجهيز البيانات",
    supporting: ["data_quality", "validation_governance"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["quality_checker", "dataset_version_inspector", "approval_inspector"],
  },
  6: {
    primary: "feature_engineering",
    primaryAr: "وكيل هندسة الخصائص",
    supporting: ["data_preparation", "validation_governance"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["schema_inspector", "feature_engineer", "approval_inspector"],
  },
  7: {
    primary: "statistical_analysis",
    primaryAr: "وكيل التحليل الإحصائي",
    supporting: ["analysis_planning", "data_exploration"],
    parallel: ["news_intelligence"],
    capability: "reasoning",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["data_profiler", "statistical_summarizer", "statistical_calculator"],
  },
  8: {
    primary: "result_interpretation",
    primaryAr: "وكيل تفسير النتائج",
    supporting: ["model_selection", "modeling_execution", "model_evaluation", "recommendations"],
    parallel: ["news_intelligence"],
    capability: "reasoning",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["model_runner", "model_evaluator", "evidence_linker"],
  },
  9: {
    primary: "recommendations",
    primaryAr: "وكيل التوصيات ومؤشرات الأداء",
    supporting: ["domain_research", "statistical_analysis"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["statistical_calculator", "domain_reference_tool", "evidence_linker"],
  },
  10: {
    primary: "recommendations",
    primaryAr: "وكيل التوصيات ومؤشرات الأداء",
    supporting: ["result_interpretation"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["viz_preparer"],
  },
  11: {
    primary: "recommendations",
    primaryAr: "وكيل التوصيات ومؤشرات الأداء",
    supporting: ["validation_governance"],
    parallel: [],
    capability: "structured_output",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["viz_preparer", "evidence_linker"],
  },
  12: {
    primary: "report_generation",
    primaryAr: "وكيل إعداد التقارير",
    supporting: ["recommendations", "validation_governance"],
    parallel: ["news_intelligence"],
    capability: "long_context",
    defaultModel: "openai/gpt-oss-120b",
    tools: ["report_composer", "evidence_linker", "export_generator"],
  },
};

export function WorkflowStageWorkspace({
  isAr,
  projectId,
  activeRun,
  selectedStage,
  stageGroup,
  stageLabel,
  stageObjective,
  selectedDatasetId,
  selectedDatasetName,
  stage4Profile,
  stage4Loading,
  setStage4Profile,
  canMutate,
  busy,
  csrfToken,
  confirmSkipStage,
  setConfirmSkipStage,
  onStageAction,
  onSelectStage,
  onAuthFailure,
  onWorkflowUpdated,
  statusTone,
  isAutoPresentation = false,
}: WorkflowStageWorkspaceProps) {
  const prevSt = activeRun.stages.find((s) => s.stage_number === selectedStage.stage_number - 1);
  const missingDataset = selectedStage.stage_number >= 2 && !selectedDatasetId;
  const missingPrereq = Boolean(
    prevSt && prevSt.status !== "completed" && prevSt.status !== "skipped",
  );
  const out = selectedStage.output_summary ?? {};
  const historyList = selectedStage.execution_history ?? [];

  return (
    <div
      className="space-y-3 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-4 text-xs"
      data-testid="selected-stage-detail"
    >
      {/* 1. Stage Overview & Objective */}
      <div
        className="flex flex-wrap items-center justify-between gap-2"
        data-testid="stage-overview-section"
      >
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-[var(--color-foreground-heading)]">
              {stageLabel}
            </span>
            {stageGroup && (
              <Badge tone="neutral">{isAr ? stageGroup.ar : stageGroup.en}</Badge>
            )}
            {[5, 6, 7].includes(selectedStage.stage_number) ? (
              <Badge tone="warning">{isAr ? "خاضع للموافقة" : "Approval-Controlled"}</Badge>
            ) : (
              <Badge tone="neutral">
                {selectedStage.stage_number <= 2
                  ? isAr
                    ? "إلزامي"
                    : "Mandatory"
                  : isAr
                    ? "قياسي"
                    : "Standard"}
              </Badge>
            )}
          </div>
          <p className="mt-0.5 text-[var(--color-muted-foreground)]">{stageObjective}</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="tabular-figures text-[11px] text-[var(--color-muted-foreground)]">
            {new Date(selectedStage.updated_at).toLocaleTimeString()}
          </span>
          <Badge tone={statusTone(selectedStage.status)}>{selectedStage.status}</Badge>
        </div>
      </div>

      {/* Multi-Agent Ownership, Model Routing & Parallel Activity */}
      {(() => {
        const fallbackRole = STAGE_AGENT_ROLES[selectedStage.stage_number] ?? STAGE_AGENT_ROLES[1];
        const trace = (out.agent_trace ?? null) as {
          primary_agent?: { agent_id?: string; name_en?: string; name_ar?: string; data_scope?: string };
          supporting_agents?: string[];
          parallel_agents?: string[];
          model_selected?: string;
          model_capability?: string;
          available_tools?: string[];
          executions?: Array<{
            agent_id?: string;
            status?: string;
            model_used?: string;
            duration_ms?: number;
            summary?: string;
            tool_usage?: Array<{ tool_id?: string; status?: string; duration_ms?: number }>;
            warnings?: string[];
          }>;
        } | null;
        const primaryName = isAr
          ? trace?.primary_agent?.name_ar ?? fallbackRole.primaryAr
          : trace?.primary_agent?.name_en ?? fallbackRole.primary;
        const modelSelected = trace?.model_selected ?? fallbackRole.defaultModel;
        const parallelList = trace?.parallel_agents ?? fallbackRole.parallel;
        const supportingList = trace?.supporting_agents ?? fallbackRole.supporting;
        const toolsList = trace?.available_tools ?? fallbackRole.tools;
        const executions = trace?.executions ?? [];

        return (
          <div
            data-testid="stage-multi-agent-panel"
            className="space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5 text-[11px]"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-semibold text-[var(--color-foreground-heading)]">
                  {isAr ? "الوكيل المسؤول:" : "Responsible Agent:"}
                </span>
                <Badge tone="neutral">{primaryName}</Badge>
                {parallelList.length > 0 && (
                  <Badge tone="positive">
                    {isAr ? `متوازي: ${parallelList.join(", ")}` : `Parallel: ${parallelList.join(", ")}`}
                  </Badge>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[var(--color-muted-foreground)]">
                  {isAr ? "النموذج:" : "Model:"}
                </span>
                <Badge tone="neutral">{modelSelected}</Badge>
              </div>
            </div>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-[var(--color-muted-foreground)]">
              <span>
                <strong>{isAr ? "الوكلاء المساندون:" : "Supporting:"}</strong>{" "}
                {supportingList.join(", ") || "-"}
              </span>
              <span>
                <strong>{isAr ? "الأدوات المعتمدة:" : "Authorized Tools:"}</strong>{" "}
                {toolsList.join(", ")}
              </span>
              <span>
                <strong>{isAr ? "نطاق البيانات:" : "Data Scope:"}</strong>{" "}
                {trace?.primary_agent?.data_scope ?? "category_c / category_b"}
              </span>
            </div>
            {executions.length > 0 && (
              <div data-testid="stage-agent-activity-list" className="space-y-1 border-t border-[var(--color-border)] pt-1.5">
                <div className="font-semibold text-[var(--color-foreground-heading)]">
                  {isAr ? "نشاط الوكلاء والأدوات:" : "Agent & Tool Execution Activity:"}
                </div>
                {executions.map((ex, i) => (
                  <div
                    key={i}
                    className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--color-surface-muted)]/60 px-2 py-1"
                  >
                    <span>
                      <strong>{ex.agent_id}</strong> — {ex.summary}
                    </span>
                    <span className="tabular-figures text-[var(--color-muted-foreground)]">
                      {ex.status} · {ex.model_used} · {ex.duration_ms ?? 0}ms
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })()}

      {/* Unified Natural Language Data Copilot (non-prep stages; prep stages embed Copilot inside 7-stage Center) */}
      {(() => {
        const stNum = selectedStage.stage_number;
        if (stNum === 5 || stNum === 6) return null;
        const section: CopilotSection =
          stNum === 9
            ? "kpi_builder"
            : stNum === 10 || stNum === 11
              ? "chart_builder"
              : stNum === 12
                ? "reports"
                : "exploration";
        return (
          <NaturalLanguageCopilot
            isAr={isAr}
            context={{
              project_id: projectId,
              dataset_id: selectedDatasetId,
              dataset_version: stage4Profile?.version_number ?? null,
              workflow_run_id: activeRun.id,
              stage_number: stNum,
              section,
            }}
            csrfToken={csrfToken}
            canMutate={canMutate}
            onExecuted={async () => {
              if (selectedDatasetId) {
                const refreshed = await getDatasetProfile(selectedDatasetId);
                setStage4Profile(refreshed);
              }
              await onWorkflowUpdated?.();
            }}
          />
        );
      })()}

      {/* Downstream Revalidation Notice */}
      {(selectedStage.status === "completed" || selectedStage.status === "skipped") &&
        activeRun.stages.some(
          (s) => s.stage_number > selectedStage.stage_number && s.status === "completed",
        ) && (
          <div
            data-testid="stage-downstream-notice"
            className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-[11px] text-[var(--color-muted-foreground)]"
          >
            {isAr
              ? "ملاحظة: إعادة تنفيذ هذه المرحلة قد يتطلب إعادة التحقق من المراحل اللاحقة المكتملة يدوياً."
              : "Note: Re-running this stage may require revalidating downstream completed stages."}
          </div>
        )}

      {/* 2. Input Data & Dependencies + 3. Agent Analysis & Findings */}
      {(() => {
        const ioCards = (
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2" data-testid="stage-io-cards">
        <div className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5 text-xs">
          <div className="mb-1 flex items-center justify-between font-semibold text-[var(--color-foreground-heading)]">
            <span>{isAr ? "بيانات الإدخال والاعتماديات" : "Input Data & Dependencies"}</span>
            <Badge tone={missingDataset || missingPrereq ? "warning" : "positive"}>
              {missingDataset || missingPrereq
                ? isAr
                  ? "تتطلب مدخلات"
                  : "Missing Inputs"
                : isAr
                  ? "جاهز"
                  : "Ready"}
            </Badge>
          </div>
          <ul className="space-y-1 text-[11px] text-[var(--color-muted-foreground)]">
            <li>
              <strong>{isAr ? "مجموعة البيانات:" : "Dataset:"}</strong>{" "}
              {selectedDatasetName ??
                (isAr ? "غير محددة (مطلوبة للمرحلة 2+)" : "Not selected (required for Stage 2+)")}
            </li>
            {stage4Profile && (
              <li>
                <strong>{isAr ? "الأبعاد:" : "Shape:"}</strong>{" "}
                {stage4Profile.context.row_count} {isAr ? "صف" : "rows"} ×{" "}
                {stage4Profile.context.column_count} {isAr ? "عمود" : "cols"} (v
                {stage4Profile.version_number})
              </li>
            )}
            {prevSt && (
              <li>
                <strong>{isAr ? "المرحلة السابقة:" : "Prerequisite:"}</strong> Stage{" "}
                {prevSt.stage_number} ({prevSt.status})
              </li>
            )}
          </ul>
          {prevSt && Object.keys(prevSt.output_summary || {}).length > 0 && (
            <div className="mt-2 space-y-1">
              <div className="text-[11px] font-semibold text-[var(--color-foreground-heading)]">
                {isAr
                  ? `مخرجات المرحلة السابقة (Stage ${prevSt.stage_number})`
                  : `Previous Stage Output (Stage ${prevSt.stage_number})`}
              </div>
              <StructuredOutputRenderer
                isAr={isAr}
                payload={prevSt.output_summary}
                mode="output"
                testId="prev-stage-structured-output"
                datasetId={selectedDatasetId}
              />
            </div>
          )}
          {Object.keys(selectedStage.input_summary || {}).length > 0 && (
            <div className="mt-2 space-y-1">
              <div className="text-[11px] font-semibold text-[var(--color-foreground-heading)]">
                {isAr ? "ملخص مدخلات المرحلة" : "Stage Input Parameters"}
              </div>
              <StructuredOutputRenderer
                isAr={isAr}
                payload={selectedStage.input_summary}
                mode="input"
                testId="stage-input-structured-table"
              />
            </div>
          )}
        </div>

        <div
          data-testid="stage-agent-analysis"
          className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5 text-xs"
        >
          <div className="mb-1 font-semibold text-[var(--color-foreground-heading)]">
            {isAr ? "تحليل الوكيل والملاحظات" : "Agent Analysis & Findings"}
          </div>
          <div className="space-y-1 text-[11px]">
            <div>
              <span className="font-medium text-[var(--color-foreground)]">
                {isAr ? "المشاهدات الفعلية:" : "Factual Observations:"}
              </span>{" "}
              <span className="text-[var(--color-muted-foreground)]">
                {activeRun.detected_classification
                  ? `${isAr ? "التصنيف المكتشف:" : "Detected Domain:"} ${activeRun.detected_classification}`
                  : isAr
                    ? "بانتظار توصيف البيانات."
                    : "Awaiting schema profiling."}
              </span>
            </div>
            <div>
              <span className="font-medium text-[var(--color-foreground)]">
                {isAr ? "التفسير المعتمد على الأدلة:" : "Grounded Interpretation:"}
              </span>{" "}
              <span className="text-[var(--color-muted-foreground)]">
                {selectedStage.recommendations[0]?.rationale ??
                  (isAr
                    ? "اضغط «عرض التوصيات» أو نفّذ المرحلة لعرض تحليل الوكيل."
                    : "Click Recommendations or execute the stage to view agent analysis.")}
              </span>
            </div>
          </div>
        </div>
      </div>
        );
        return isAutoPresentation ? (
          <details className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5 text-xs">
            <summary className="cursor-pointer font-semibold text-[var(--color-foreground-heading)]">
              {isAr ? "عرض تفاصيل المدخلات وتحليل الوكيل" : "View technical inputs & agent details"}
            </summary>
            <div className="mt-2">{ioCards}</div>
          </details>
        ) : (
          ioCards
        );
      })()}

      {/* 4. Recommendations & Alternatives */}
      <div
        data-testid="stage-recommendation-card"
        className="space-y-1.5 rounded border border-[var(--color-brand)]/30 bg-[var(--color-surface)] p-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-[var(--color-foreground)]">
              {isAr ? "الاختيار الموصى به سياقياً" : "Context-Aware Recommended Choice"}
            </span>
            {selectedStage.recommendations.length > 0 && (
              <Badge tone="positive">{isAr ? "موصى به" : "Recommended"}</Badge>
            )}
          </div>
          <Badge tone="neutral">{activeRun.execution_mode}</Badge>
        </div>
        {selectedStage.recommendations.length > 0 ? (
          selectedStage.recommendations.map((rec, i) => (
            <div key={i} className="space-y-1">
              <div className="font-medium text-[var(--color-brand)]">
                {rec.title || rec.action}
              </div>
              {rec.rationale && (
                <p className="text-[var(--color-muted-foreground)]">{rec.rationale}</p>
              )}
            </div>
          ))
        ) : (
          <p className="text-[var(--color-muted-foreground)]">
            {isAr
              ? `مبني على مجموعة البيانات (${selectedDatasetName ?? "-"}) والسياق (${activeRun.business_context}). اضغط "عرض التوصيات" لطلب تحليل مبرر من الوكيل.`
              : `Derived from dataset (${selectedDatasetName ?? "-"}) and business objective (${activeRun.business_context}). Click "Recommendations" to request an evidence-backed proposal.`}
          </p>
        )}
      </div>

      {/* 5. Execution Mode & User Decisions + 6. Progress */}
      {busy && (
        <div
          role="status"
          data-testid="stage-running-banner"
          className="flex items-center gap-2 rounded border border-[var(--color-brand)]/40 bg-[var(--color-brand-soft)]/30 px-3 py-2 text-xs text-[var(--color-foreground)]"
        >
          <Clock className="h-3.5 w-3.5 animate-spin text-[var(--color-brand)]" />
          <span>{isAr ? "جارٍ تنفيذ المرحلة على الخادم..." : "Executing stage on backend..."}</span>
        </div>
      )}

      {canMutate && (
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={busy}
              onClick={() => void onStageAction("execute_ai")}
              data-testid="stage-execute-ai"
            >
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{isAr ? "تنفيذ بالذكاء الاصطناعي" : "Execute AI"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => void onStageAction("show_recommendations")}
              data-testid="stage-show-recs"
            >
              <span>{isAr ? "عرض التوصيات" : "Recommendations"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => void onStageAction("accept")}
              data-testid="stage-accept"
            >
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{isAr ? "قبول" : "Accept"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => void onStageAction("reject")}
              data-testid="stage-reject"
            >
              <span>{isAr ? "رفض" : "Reject"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() => void onStageAction("execute_manual")}
              data-testid="stage-execute-manual"
            >
              <Wrench className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{isAr ? "تنفيذ يدوي" : "Execute Manual"}</span>
            </Button>
            {confirmSkipStage === selectedStage.stage_number ? (
              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => {
                    setConfirmSkipStage(null);
                    void onStageAction("skip");
                  }}
                  data-testid="stage-confirm-skip"
                >
                  <span>{isAr ? "تأكيد التخطي" : "Confirm Skip"}</span>
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setConfirmSkipStage(null)}
                >
                  <span>{isAr ? "إلغاء" : "Cancel"}</span>
                </Button>
              </div>
            ) : (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy || selectedStage.stage_number <= 2}
                onClick={() => setConfirmSkipStage(selectedStage.stage_number)}
                data-testid="stage-skip"
              >
                <SkipForward className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{isAr ? "تخطي" : "Skip"}</span>
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => void onStageAction("retry")}
              data-testid="stage-retry"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{isAr ? "إعادة المحاولة" : "Retry"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={busy || selectedStage.stage_number <= 1}
              onClick={() => void onStageAction("return_to_previous")}
              data-testid="stage-prev"
            >
              <span>{isAr ? "المرحلة السابقة" : "Previous"}</span>
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              disabled={selectedStage.stage_number >= 12}
              onClick={() => onSelectStage(Math.min(12, selectedStage.stage_number + 1))}
              data-testid="stage-next"
            >
              <span>{isAr ? "المرحلة التالية" : "Next"}</span>
            </Button>
          </div>
      )}

      {selectedStage.errors.length > 0 && (
        <div className="rounded border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-2 text-[var(--color-destructive)]">
          {selectedStage.errors.join("; ")}
        </div>
      )}

      {/* Stage-Specific Authoritative Integrations */}
      {selectedStage.stage_number === 4 && selectedDatasetId && (
        <div className="space-y-3" data-testid="stage-4-embedded-eda">
          {stage4Loading ? (
            <div className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs text-[var(--color-muted-foreground)]">
              {isAr ? "جارٍ تحميل التحليل الاستكشافي الكامل..." : "Loading full Exploratory Data Analysis..."}
            </div>
          ) : stage4Profile ? (
            <DatasetExplorerPanel context={stage4Profile.context} />
          ) : null}
          <FeatureAdvisorPanel
            datasetId={selectedDatasetId}
            versionNumber={stage4Profile?.version_number}
          />
        </div>
      )}

      {(selectedStage.stage_number === 1 || selectedStage.stage_number >= 7) && (
        <MarketIntelligencePanel
          projectId={projectId}
          datasetId={selectedDatasetId}
          defaultIndustry={activeRun.detected_classification ?? activeRun.business_context ?? ""}
          isAr={isAr}
          csrfToken={csrfToken}
          canMutate={canMutate}
          isAutoPresentation={isAutoPresentation}
        />
      )}

      {(selectedStage.stage_number === 5 || selectedStage.stage_number === 6) &&
        selectedDatasetId &&
        stage4Profile && (
          <div className="space-y-4" data-testid="workflow-prep-approval-embedded">
            <PreprocessingCenterPanel
              datasetId={stage4Profile.dataset_id}
              datasetName={stage4Profile.context.dataset_name}
              columns={stage4Profile.context.columns.map((c) => c.name)}
              canMutate={canMutate}
              csrfToken={csrfToken}
              onDatasetVersionCreated={async () => {
                const refreshed = await getDatasetProfile(stage4Profile.dataset_id);
                setStage4Profile(refreshed);
                await onWorkflowUpdated?.();
              }}
            />
          </div>
        )}

      {(selectedStage.stage_number === 7 || selectedStage.stage_number === 8) &&
        selectedDatasetId &&
        stage4Profile && (
          <div className="space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs" data-testid="workflow-agents-embedded">
            <div className="font-semibold text-[var(--color-foreground-heading)]">
              {isAr
                ? "محرك التحليل الإحصائي واستكشاف المؤشرات"
                : "Statistical Analysis & Discovery Engine"}
            </div>
            <DatasetExplorerPanel context={stage4Profile.context} />
          </div>
        )}

      {selectedStage.stage_number === 9 && selectedDatasetId && stage4Profile && (
        <div className="space-y-3" data-testid="workflow-kpi-embedded">
          <KpiManagerPanel
            datasetId={stage4Profile.dataset_id}
            columns={stage4Profile.context.columns.map((c) => c.name)}
            csrfToken={csrfToken}
            canMutate={canMutate}
          />
        </div>
      )}

      {selectedStage.stage_number >= 10 && selectedDatasetId && stage4Profile && (
        <details
          className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
          data-testid="workflow-workbench-embedded"
        >
          <summary className="cursor-pointer font-semibold text-[var(--color-foreground-heading)]">
            {isAr
              ? "معاينة مدمجة للوحات والتقارير (أو افتح قسم اللوحات / التقارير من الشريط العلوي)"
              : "Inline Dashboards & Reports Preview (or open Dashboards / Reports from main nav)"}
          </summary>
          <div className="mt-3">
            <DatasetWorkbenchPanel
              projectId={projectId}
              datasetId={stage4Profile.dataset_id}
              datasetName={stage4Profile.context.dataset_name}
              canMutate={canMutate}
              csrfToken={csrfToken}
              onAuthFailure={onAuthFailure ?? (() => {})}
              onDatasetVersionCreated={async () => {
                const refreshed = await getDatasetProfile(stage4Profile.dataset_id);
                setStage4Profile(refreshed);
                await onWorkflowUpdated?.();
              }}
            />
          </div>
        </details>
      )}

      {/* 7. Actual Operation Results & 8. Output Summary + 9. Execution History */}
      <div
        data-testid="stage-execution-results"
        className="space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold text-[var(--color-foreground-heading)]">
            {isAr ? "نتيجة تنفيذ المرحلة والمخرجات" : "Stage Execution Results & Outputs"}
          </span>
          <div className="flex items-center gap-2">
            <Badge tone={statusTone(selectedStage.status)}>{selectedStage.status}</Badge>
            <span className="tabular-figures text-[11px] text-[var(--color-muted-foreground)]">
              {new Date(selectedStage.updated_at).toLocaleString()}
            </span>
          </div>
        </div>

        {Object.keys(out).length === 0 ? (
          <p className="text-[11px] text-[var(--color-muted-foreground)]">
            {isAr
              ? "لم تُنفذ هذه المرحلة بعد. اختر إجراءً أعلاه للبدء."
              : "This stage has not produced outputs yet. Choose an execution action above."}
          </p>
        ) : (
          <div className="space-y-2">
            <div className="flex flex-wrap gap-2 text-[11px]">
              {typeof out.row_count === "number" && (
                <Badge tone="neutral">Rows: {out.row_count}</Badge>
              )}
              {typeof out.column_count === "number" && (
                <Badge tone="neutral">Cols: {out.column_count}</Badge>
              )}
              {typeof out.rows_before === "number" && typeof out.rows_after === "number" && (
                <Badge tone="positive">
                  {out.rows_before} → {out.rows_after} rows
                </Badge>
              )}
              {typeof out.duplicates_removed === "number" && (
                <Badge tone="neutral">Duplicates removed: {out.duplicates_removed}</Badge>
              )}
              {Array.isArray(out.kpi_candidates) && (
                <Badge tone="positive">KPIs: {out.kpi_candidates.length}</Badge>
              )}
            </div>
            <ClientTestExplanations
              stageKey={selectedStage.stage_key}
              out={out}
              isAr={isAr}
            />
            <StructuredOutputRenderer
              isAr={isAr}
              payload={out}
              mode="output"
              testId="stage-output-structured-table"
              datasetId={selectedDatasetId}
              csrfToken={csrfToken}
            />
            <details>
              <summary className="cursor-pointer text-[11px] text-[var(--color-muted-foreground)]">
                {isAr ? "بيانات المطور الخام (اختياري)" : "Developer Debug Payload (Optional)"}
              </summary>
              <pre
                className="mt-1 max-h-40 overflow-auto rounded bg-[var(--color-surface-muted)] p-2 text-[10px]"
                dir="ltr"
              >
                {JSON.stringify(out, null, 2)}
              </pre>
            </details>
          </div>
        )}

        <div data-testid="stage-history-timeline" className="border-t border-[var(--color-border)] pt-2">
          <div className="mb-1 text-[11px] font-semibold text-[var(--color-foreground-heading)]">
            {isAr ? "سجل التنفيذ لهذه المرحلة" : "Stage Execution History"}
          </div>
          {historyList.length === 0 ? (
            <p className="text-[11px] text-[var(--color-muted-foreground)]">
              {isAr ? "لا توجد محاولات تنفيذ مسجلة بعد." : "No execution attempts recorded yet."}
            </p>
          ) : (
            <ul className="space-y-1 text-[11px]">
              {historyList.slice(-5).map((entry, idx) => (
                <li
                  key={idx}
                  className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--color-surface-muted)]/60 px-2 py-1"
                >
                  <span className="font-medium">
                    {String(entry.action ?? "action")} ({String(entry.mode ?? "-")})
                  </span>
                  <span className="tabular-figures text-[var(--color-muted-foreground)]">
                    {entry.at ? String(entry.at) : ""}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
