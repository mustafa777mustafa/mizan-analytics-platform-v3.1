import {
  CheckCircle2,
  Database,
  FastForward,
  Lock,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  Trash2,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { StructuredOutputRenderer } from "@/components/WorkspaceShell/StructuredOutputRenderer";
import { WorkflowStageWorkspace } from "@/components/WorkspaceShell/WorkflowStageWorkspace";
import { readWorkspaceUrlState, writeWorkspaceUrlState } from "@/lib/urlState";
import {
  type DatasetProfileResponse,
  type DatasetSummaryItem,
  getDatasetProfile,
  profileDataset,
} from "@/services/datasetClient";
import {
  actOnWorkflowStage,
  type BusinessContext,
  createWorkflowRun,
  deleteWorkflowRun,
  type DataSourcePreviewItem,
  type ExecutionMode,
  ingestDataSource,
  listProjectWorkflows,
  overrideWorkflowClassification,
  runAutonomousWorkflow,
  switchWorkflowMode,
  type WorkflowRunItem,
  type WorkflowStageItem,
} from "@/services/workflowClient";

interface WorkflowPipelinePanelProps {
  projectId: string;
  projectName?: string;
  datasets?: DatasetSummaryItem[];
  selectedDatasetId: string | null;
  selectedDatasetName?: string | null;
  onSelectDataset?: (datasetId: string) => void;
  onAuthFailure?: (err: unknown) => void;
  csrfToken: string;
  canMutate: boolean;
  onDatasetCreated?: (datasetId: string) => void;
  onWorkflowUpdated?: () => void;
}

const STAGE_GROUPS: Array<{ id: string; range: [number, number]; ar: string; en: string }> = [
  { id: "acquisition", range: [1, 3], ar: "1. تهيئة المشروع واقتناء البيانات", en: "1. Project Initialization & Data Acquisition" },
  { id: "preparation", range: [4, 6], ar: "2. تجهيز البيانات وضمان الجودة", en: "2. Data Preparation & Quality" },
  { id: "analysis", range: [7, 8], ar: "3. التحليل الذكي والاستكشاف", en: "3. Intelligent Analysis" },
  { id: "insights", range: [9, 11], ar: "4. الرؤى والتصورات والمؤشرات", en: "4. Insights & Visualization" },
  { id: "delivery", range: [12, 12], ar: "5. التقارير التنفيذية والتسليم", en: "5. Executive Reporting & Delivery" },
];

const STAGE_OBJECTIVES: Record<number, { ar: string; en: string }> = {
  1: { ar: "تحديد مصدر البيانات والسياق التجاري للمشروع.", en: "Confirm data source connector and business context." },
  2: { ar: "التحقق من سلامة البيانات المرفوعة وبصمة SHA-256.", en: "Verify ingested dataset integrity and SHA-256 checksum." },
  3: { ar: "توصيف الأعمدة والأنواع وتصنيف المجال تلقائياً.", en: "Profile schema, column types, and auto-classify domain." },
  4: { ar: "رصد القيم المفقودة والتكرارات والبيانات الشخصية PII.", en: "Assess nulls, duplicates, IQR outliers, and PII masking." },
  5: { ar: "تنظيف المسافات وإزالة التكرارات في نسخة جديدة غير مدمرة.", en: "Clean whitespace and duplicates into a new immutable version." },
  6: { ar: "اشتقاق الأعمدة التحليلية وهوامش الربح عند توفرها.", en: "Compute derived analytical features and margins." },
  7: { ar: "حساب الارتباطات العددية والتوزيعات في البيئة المعزولة.", en: "Compute Pearson correlations and distributions in sandbox." },
  8: { ar: "توليد الرؤى التنفيذية بالتحقق الرقمي (هامش 5%).", en: "Synthesize grounded insights with 5% numeric guardrail." },
  9: { ar: "اكتشاف وحساب مؤشرات الأداء KPIs حتمياً عبر Pandas.", en: "Discover and compute deterministic domain KPIs." },
  10: { ar: "بناء الرسوم البيانية التفاعلية عبر Plotly.", en: "Generate interactive Plotly chart specifications." },
  11: { ar: "تجميع بطاقات المؤشرات والرسوم في لوحة متكاملة.", en: "Construct customizable multi-widget KPI dashboard." },
  12: { ar: "إعداد وتصدير التقرير التنفيذي بصيغ PDF/Excel/CSV/HTML.", en: "Compile executive report for PDF/Excel/CSV/HTML export." },
};

const MODE_DESCRIPTIONS: Record<ExecutionMode, { ar: string; en: string }> = {
  advisor: {
    ar: "يحلل الذكاء الاصطناعي البيانات ويقترح التوصيات، وتقرر أنت التنفيذ أو التعديل أو الرفض أو التخطي.",
    en: "Advisor Mode: AI analyzes and recommends; you decide whether to execute, modify, reject, or skip.",
  },
  human_approval: {
    ar: "يُعد الذكاء الاصطناعي خطة تنفيذ متكاملة، ويتطلب التنفيذ موافقتك الصريحة.",
    en: "Human Approval Mode: AI prepares an execution plan; execution requires your explicit approval.",
  },
  autonomous: {
    ar: "ينفذ الذكاء الاصطناعي العمليات الآمنة تلقائياً مع فرض الموافقة الصريحة على العمليات الحساسة أو المدمرة.",
    en: "Autonomous Mode: AI executes permitted safe operations automatically and enforces approval for destructive ones.",
  },
  guided: {
    ar: "يقدم الذكاء الاصطناعي توصيات مفسرة عند كل مرحلة وتُطبَّق فقط بعد موافقتك.",
    en: "AI proposes explained recommendations at each stage; actions run only after your approval.",
  },
  manual: {
    ar: "تحكم يدوي كامل في اختيار العملية والمعاملات دون أي قرار أو تنفيذ ذاتي.",
    en: "Manual Mode: You select the operation and parameters with zero autonomous decisions or execution.",
  },
};

const STAGE_LABELS: Record<number, { ar: string; en: string }> = {
  1: { ar: "1. اختيار مصدر البيانات", en: "1. Data Source Selection" },
  2: { ar: "2. رفع واستيعاب البيانات", en: "2. Data Upload & Ingestion" },
  3: { ar: "3. توصيف وفهم البيانات", en: "3. Data Profiling & Understanding" },
  4: { ar: "4. تقييم جودة البيانات", en: "4. Data Quality Assessment" },
  5: { ar: "5. تنظيف وتجهيز البيانات", en: "5. Data Cleaning & Preparation" },
  6: { ar: "6. التحويل والنمذجة", en: "6. Data Transformation & Modeling" },
  7: { ar: "7. التحليل الاستكشافي", en: "7. Exploratory Data Analysis" },
  8: { ar: "8. الرؤى والتحليل الإحصائي", en: "8. Business Insights & Statistics" },
  9: { ar: "9. اكتشاف وتوليد المؤشرات", en: "9. KPI Discovery & Generation" },
  10: { ar: "10. توليد الرسوم والتصورات", en: "10. Chart & Visualization Generation" },
  11: { ar: "11. بناء لوحة المؤشرات", en: "11. Dashboard Construction" },
  12: { ar: "12. توليد وتصدير التقارير", en: "12. Report Generation & Export" },
};

function statusTone(status: string): "positive" | "warning" | "danger" | "neutral" {
  if (status === "completed") return "positive";
  if (status === "awaiting_approval" || status === "running" || status === "paused") return "warning";
  if (status === "failed") return "danger";
  return "neutral";
}

export function WorkflowPipelinePanel({
  projectId,
  projectName,
  datasets = [],
  selectedDatasetId,
  selectedDatasetName,
  onSelectDataset,
  onAuthFailure,
  csrfToken,
  canMutate,
  onDatasetCreated,
  onWorkflowUpdated,
}: WorkflowPipelinePanelProps) {
  const { i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";
  const [confirmSkipStage, setConfirmSkipStage] = useState<number | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({});
  const [stage4Profile, setStage4Profile] = useState<DatasetProfileResponse | null>(null);
  const [stage4Loading, setStage4Loading] = useState(false);

  const [_runs, setRuns] = useState<WorkflowRunItem[]>([]);
  const [activeRun, setActiveRun] = useState<WorkflowRunItem | null>(null);
  const [confirmDeleteRun, setConfirmDeleteRun] = useState(false);
  const [deletingRun, setDeletingRun] = useState(false);
  const [deleteRunError, setDeleteRunError] = useState<string | null>(null);
  const [selectedStageNum, setSelectedStageNum] = useState<number>(
    () => readWorkspaceUrlState().stage ?? 1,
  );

  useEffect(() => {
    const current = readWorkspaceUrlState();
    if (current.tab === "workflow") {
      writeWorkspaceUrlState({ ...current, stage: selectedStageNum }, true);
    }
  }, [selectedStageNum]);
  const [execMode, setExecMode] = useState<ExecutionMode>("guided");
  const [bizContext, setBizContext] = useState<BusinessContext>("sales");
  const [customCtxLabel, setCustomCtxLabel] = useState("");
  const [sourceType, setSourceType] = useState<"csv" | "xlsx" | "json" | "sql" | "rest_api">("csv");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Connector ingest state (JSON / SQL / REST API)
  const [showConnector, setShowConnector] = useState(false);
  const [connType, setConnType] = useState<"json" | "sql" | "rest_api">("json");
  const [connName, setConnName] = useState("");
  const [connJson, setConnJson] = useState('[{"region":"Riyadh","sales_revenue":12000,"profit":4800}]');
  const [connSql, setConnSql] = useState("SELECT * FROM source_records");
  const [connUrl, setConnUrl] = useState("");
  const [preview, setPreview] = useState<DataSourcePreviewItem | null>(null);

  useEffect(() => {
    if (selectedStageNum < 3 || !selectedDatasetId) return;
    let cancelled = false;
    setStage4Loading(true);
    getDatasetProfile(selectedDatasetId)
      .then((res) => {
        if (!cancelled) setStage4Profile(res);
      })
      .catch(async () => {
        if (!csrfToken || cancelled) return;
        try {
          const prof = await profileDataset(selectedDatasetId, undefined, csrfToken);
          if (!cancelled) setStage4Profile(prof);
        } catch {
          // ignore if unprofiled
        }
      })
      .finally(() => {
        if (!cancelled) setStage4Loading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedStageNum, selectedDatasetId, csrfToken]);

  const loadRuns = useCallback(async () => {
    try {
      const list = await listProjectWorkflows(projectId);
      setRuns(list);
      if (list.length > 0) {
        setActiveRun((prev) => {
          const matched = prev ? list.find((r) => r.id === prev.id) ?? list[0] : list[0];
          if (!prev && matched) {
            setSelectedStageNum(matched.current_stage_number);
          }
          return matched;
        });
      } else {
        setActiveRun(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workflows");
    }
  }, [projectId]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  const handleConfirmDeleteRun = async () => {
    if (!activeRun) return;
    const runId = activeRun.id;
    setDeletingRun(true);
    setDeleteRunError(null);
    try {
      await deleteWorkflowRun(runId, csrfToken);
      setConfirmDeleteRun(false);
      const remaining = _runs.filter((r) => r.id !== runId);
      const next = remaining[0] ?? null;
      setRuns(remaining);
      setActiveRun(next);
      if (next) setSelectedStageNum(next.current_stage_number);
      onWorkflowUpdated?.();
    } catch (err) {
      onAuthFailure?.(err);
      setDeleteRunError(
        err instanceof Error ? err.message : isAr ? "تعذّر حذف سير العمل." : "Failed to delete workflow run.",
      );
    } finally {
      setDeletingRun(false);
    }
  };

  const handleStartWorkflow = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await createWorkflowRun(
        projectId,
        {
          dataset_id: selectedDatasetId,
          execution_mode: execMode,
          business_context: bizContext,
          custom_context_label: bizContext === "custom" ? customCtxLabel.trim() || null : null,
          source_type: sourceType,
        },
        csrfToken,
      );
      setActiveRun(created);
      setRuns((prev) => [created, ...prev]);
      setSelectedStageNum(created.current_stage_number);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create workflow");
    } finally {
      setBusy(false);
    }
  };

  const handleRunAutonomous = async () => {
    if (!activeRun) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await runAutonomousWorkflow(activeRun.id, csrfToken);
      setActiveRun(updated);
      setSelectedStageNum(updated.current_stage_number);
      onWorkflowUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Autonomous execution failed");
    } finally {
      setBusy(false);
    }
  };

  const handleModeSwitch = async (nextMode: ExecutionMode, action: "switch" | "pause" | "resume") => {
    if (!activeRun) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await switchWorkflowMode(activeRun.id, nextMode, action, csrfToken);
      setActiveRun(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Mode switch failed");
    } finally {
      setBusy(false);
    }
  };

  const handleStageAction = async (
    action:
      | "execute_ai"
      | "show_recommendations"
      | "accept"
      | "reject"
      | "custom_instructions"
      | "execute_manual"
      | "skip"
      | "retry"
      | "return_to_previous",
  ) => {
    if (!activeRun) return;
    setBusy(true);
    setError(null);
    try {
      const idempotencyKey =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? `${activeRun.id}-${selectedStageNum}-${action}-${crypto.randomUUID()}`
          : `${activeRun.id}-${selectedStageNum}-${action}-${Date.now()}`;
      const updated = await actOnWorkflowStage(
        activeRun.id,
        selectedStageNum,
        {
          action,
          custom_instructions: null,
          idempotency_key: idempotencyKey,
        },
        csrfToken,
      );
      setActiveRun(updated);
      setSelectedStageNum(updated.current_stage_number);
      onWorkflowUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Stage action failed");
    } finally {
      setBusy(false);
    }
  };

  const handleIngestSource = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!connName.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await ingestDataSource(
        projectId,
        {
          name: connName.trim(),
          source_type: connType,
          json_payload: connType === "json" ? connJson : undefined,
          sql_query: connType === "sql" ? connSql : undefined,
          rest_api_url: connType === "rest_api" ? connUrl : undefined,
          business_context: bizContext,
        },
        csrfToken,
      );
      setPreview(res);
      setConnName("");
      onDatasetCreated?.(res.dataset_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Source ingestion failed");
    } finally {
      setBusy(false);
    }
  };

  const selectedStage: WorkflowStageItem | undefined = activeRun?.stages.find(
    (s) => s.stage_number === selectedStageNum,
  );

  return (
    <Card className="space-y-4 border-[var(--color-border-strong)] p-5" data-testid="workflow-pipeline-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-[var(--color-foreground-heading)]">
            {isAr ? "محرك سير العمل الذكي (12 مرحلة)" : "12-Stage AI Data Workflow Engine"}
          </h3>
          <p className="text-xs text-[var(--color-muted-foreground)]">
            {isAr
              ? "اختر وضع التنفيذ (تلقائي كامل، موجه بالذكاء الاصطناعي، أو تحكم يدوي) وتابع كل مرحلة."
              : "Choose Autonomous, Guided AI, or Manual mode, switch dynamically, and inspect every stage."}
          </p>
        </div>
        {canMutate && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => setShowConnector((v) => !v)}
            data-testid="toggle-source-connector"
          >
            <Database className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{isAr ? "مصادر JSON / SQL / REST" : "JSON / SQL / REST Connectors"}</span>
          </Button>
        )}
      </div>

      {error && (
        <div role="alert" className="rounded border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-2 text-xs text-[var(--color-destructive)]" data-testid="workflow-error">
          {error}
        </div>
      )}

      {/* Optional Multi-Source Connector & Pre-Processing Preview */}
      {showConnector && canMutate && (
        <form onSubmit={(e) => void handleIngestSource(e)} className="space-y-3 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3" data-testid="source-connector-form">
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input
              type="text"
              required
              value={connName}
              onChange={(e) => setConnName(e.target.value)}
              placeholder={isAr ? "اسم مجموعة البيانات" : "Dataset name"}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
              data-testid="connector-dataset-name"
            />
            <select
              value={connType}
              onChange={(e) => setConnType(e.target.value as "json" | "sql" | "rest_api")}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
              data-testid="connector-type-select"
            >
              <option value="json">JSON</option>
              <option value="sql">SQL (Read-Only SELECT)</option>
              <option value="rest_api">REST API (JSON Endpoint)</option>
            </select>
            <Button type="submit" size="sm" variant="primary" disabled={busy} data-testid="connector-ingest-submit">
              {isAr ? "استيعاب ومعاينة" : "Ingest & Preview"}
            </Button>
          </div>
          {connType === "json" && (
            <textarea
              rows={2}
              value={connJson}
              onChange={(e) => setConnJson(e.target.value)}
              className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2 font-mono text-xs"
              dir="ltr"
            />
          )}
          {connType === "sql" && (
            <input
              type="text"
              value={connSql}
              onChange={(e) => setConnSql(e.target.value)}
              className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 font-mono text-xs"
              dir="ltr"
            />
          )}
          {connType === "rest_api" && (
            <input
              type="url"
              value={connUrl}
              onChange={(e) => setConnUrl(e.target.value)}
              placeholder="https://api.example.com/sales.json"
              className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 font-mono text-xs"
              dir="ltr"
            />
          )}
          {preview && (
            <div className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2 text-xs" data-testid="connector-preview">
              <div className="font-semibold">
                {isAr ? "التصنيف التلقائي:" : "Auto-Classification:"} {preview.detected_classification} ({Math.round(preview.classification_confidence * 100)}%) — {preview.row_count} {isAr ? "صفوف" : "rows"}
              </div>
              <div className="mt-2">
                <StructuredOutputRenderer
                  isAr={isAr}
                  mode="output"
                  testId="connector-preview-table"
                  payload={{ preview_rows: preview.preview_rows.slice(0, 5) }}
                />
              </div>
            </div>
          )}
        </form>
      )}

      {/* Create / Configure Workflow Session */}
      {canMutate && (
        <div className="flex flex-wrap items-end gap-3 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
          <div className="space-y-1">
            <label htmlFor="wf-exec-mode" className="block text-xs font-medium">
              {isAr ? "وضع التنفيذ" : "Execution Mode"}
            </label>
            <select
              id="wf-exec-mode"
              value={execMode}
              onChange={(e) => setExecMode(e.target.value as ExecutionMode)}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
              data-testid="workflow-mode-select"
            >
              <option value="guided">{isAr ? "AI-GUIDED — إرشاد ذكي مع موافقتك" : "AI-GUIDED — Recommended"}</option>
              <option value="autonomous">{isAr ? "FULL AUTO — تنفيذ تلقائي كامل" : "FULL AUTO — Autonomous"}</option>
              <option value="manual">{isAr ? "MANUAL CONTROL — تحكم يدوي كامل" : "MANUAL CONTROL — Step-by-Step"}</option>
            </select>
          </div>
          {datasets.length > 0 && (
            <div className="space-y-1">
              <label htmlFor="wf-dataset-select" className="block text-xs font-medium">
                {isAr ? "مجموعة البيانات" : "Active Dataset"}
              </label>
              <select
                id="wf-dataset-select"
                value={selectedDatasetId ?? ""}
                onChange={(e) => onSelectDataset?.(e.target.value)}
                className="max-w-[220px] rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
                data-testid="workflow-dataset-select"
              >
                {datasets.map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name} ({ds.source_type})
                  </option>
                ))}
              </select>
            </div>
          )}
          <div className="space-y-1">
            <label htmlFor="wf-biz-ctx" className="block text-xs font-medium">
              {isAr ? "السياق التجاري" : "Business Context"}
            </label>
            <select
              id="wf-biz-ctx"
              value={bizContext}
              onChange={(e) => setBizContext(e.target.value as BusinessContext)}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
              data-testid="workflow-context-select"
            >
              <option value="sales">Sales</option>
              <option value="finance">Finance</option>
              <option value="customers">Customers</option>
              <option value="inventory">Inventory</option>
              <option value="hr">Human Resources</option>
              <option value="operations">Operations</option>
              <option value="marketing">Marketing</option>
              <option value="general">General</option>
              <option value="custom">Custom</option>
            </select>
          </div>
          {bizContext === "custom" && (
            <input
              type="text"
              value={customCtxLabel}
              onChange={(e) => setCustomCtxLabel(e.target.value)}
              placeholder={isAr ? "اسم السياق المخصص" : "Custom context label"}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
            />
          )}
          <div className="space-y-1">
            <label htmlFor="wf-source-type" className="block text-xs font-medium">
              {isAr ? "نوع المصدر" : "Source Type"}
            </label>
            <select
              id="wf-source-type"
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value as typeof sourceType)}
              className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs"
            >
              <option value="csv">CSV</option>
              <option value="xlsx">Excel (.xlsx)</option>
              <option value="json">JSON</option>
              <option value="sql">SQL</option>
              <option value="rest_api">REST API</option>
            </select>
          </div>
          <Button
            type="button"
            variant="primary"
            size="sm"
            disabled={busy}
            onClick={() => void handleStartWorkflow()}
            data-testid="start-workflow-btn"
          >
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{isAr ? "بدء جلسة سير العمل" : "Start Workflow Session"}</span>
          </Button>
        </div>
      )}

      {/* Active Workflow Controls & Progress */}
      {activeRun && (
        <div className="space-y-4">
          <div className="space-y-3 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={statusTone(activeRun.status)} data-testid="workflow-status-badge">
                    {activeRun.status}
                  </Badge>
                  <Badge tone="neutral" data-testid="workflow-mode-badge">
                    {activeRun.execution_mode.toUpperCase()}
                  </Badge>
                  <span>
                    {isAr ? "المرحلة الحالية:" : "Current Stage:"}{" "}
                    <strong>{activeRun.current_stage_number} / 12</strong>
                  </span>
                  <span>
                    {isAr ? "التقدم:" : "Progress:"} <strong>{activeRun.progress_percent}%</strong>
                  </span>
                </div>
                <div className="text-[var(--color-muted-foreground)]">
                  {projectName && (
                    <span>
                      {isAr ? "المشروع:" : "Project:"} <strong>{projectName}</strong> |{" "}
                    </span>
                  )}
                  {selectedDatasetName && (
                    <span>
                      {isAr ? "البيانات:" : "Dataset:"} <strong>{selectedDatasetName}</strong> |{" "}
                    </span>
                  )}
                  <span>
                    {isAr
                      ? MODE_DESCRIPTIONS[activeRun.execution_mode]?.ar ?? activeRun.execution_mode
                      : MODE_DESCRIPTIONS[activeRun.execution_mode]?.en ?? activeRun.execution_mode}
                  </span>
                </div>
              </div>

              {canMutate && (
                <div className="flex flex-wrap items-center gap-2">
                  {(activeRun.execution_mode === "autonomous" ||
                    (activeRun.execution_mode as string) === "auto") && (
                    <Button
                      type="button"
                      size="sm"
                      variant="primary"
                      disabled={busy || activeRun.status === "running"}
                      onClick={() => void handleRunAutonomous()}
                      data-testid="run-autonomous-btn"
                    >
                      <FastForward className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{isAr ? "تشغيل الوضع التلقائي (AUTO)" : "Run AUTO Pipeline"}</span>
                    </Button>
                  )}
                  <select
                    aria-label={isAr ? "تبديل الوضع" : "Switch mode"}
                    value={
                      activeRun.execution_mode === "autonomous" ||
                      (activeRun.execution_mode as string) === "auto"
                        ? "autonomous"
                        : activeRun.execution_mode === "manual"
                          ? "manual"
                          : "guided"
                    }
                    onChange={(e) => {
                      void handleModeSwitch(e.target.value as ExecutionMode, "switch");
                    }}
                    className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                    data-testid="switch-mode-select"
                  >
                    <option value="autonomous">FULL AUTO</option>
                    <option value="guided">AI-GUIDED</option>
                    <option value="manual">MANUAL CONTROL</option>
                  </select>
                  {datasets.length > 0 && (
                    <select
                      aria-label={isAr ? "مجموعة البيانات" : "Dataset"}
                      value={selectedDatasetId ?? ""}
                      onChange={(e) => onSelectDataset?.(e.target.value)}
                      className="max-w-[200px] rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                      data-testid="active-workflow-dataset-select"
                    >
                      {datasets.map((ds) => (
                        <option key={ds.id} value={ds.id}>
                          {ds.name}
                        </option>
                      ))}
                    </select>
                  )}
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={busy}
                    onClick={() =>
                      void handleModeSwitch(
                        activeRun.execution_mode,
                        activeRun.status === "paused" ? "resume" : "pause",
                      )
                    }
                    data-testid="pause-resume-btn"
                  >
                    <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{activeRun.status === "paused" ? (isAr ? "استئناف" : "Resume") : isAr ? "إيقاف مؤقت" : "Pause"}</span>
                  </Button>
                  {activeRun.detected_classification && (
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() =>
                        void overrideWorkflowClassification(
                          activeRun.id,
                          {
                            business_context: bizContext,
                            classification_override: bizContext,
                          },
                          csrfToken,
                        ).then(setActiveRun)
                      }
                    >
                      {isAr ? "تحديث التصنيف" : "Override Domain"}
                    </Button>
                  )}
                  <Button
                    type="button"
                    size="sm"
                    variant="danger"
                    disabled={busy || deletingRun}
                    onClick={() => {
                      setDeleteRunError(null);
                      setConfirmDeleteRun(true);
                    }}
                    data-testid="delete-workflow-run-btn"
                  >
                    <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{isAr ? "حذف سير العمل" : "Delete run"}</span>
                  </Button>
                </div>
              )}
              <ConfirmDialog
                open={confirmDeleteRun}
                isAr={isAr}
                testId="delete-workflow-run-dialog"
                title={isAr ? "حذف تشغيل سير العمل؟" : "Delete this workflow run?"}
                description={
                  isAr
                    ? "سيتم حذف هذا التشغيل ونتائج مراحله الاثنتي عشرة وسجل التتبع الخاص به. تبقى ملفات البيانات والتقارير المحفوظة. لا يمكن التراجع عن هذا الإجراء."
                    : "This run, the outputs of its 12 stages and its lineage trail are removed. Datasets and saved reports are kept. This cannot be undone."
                }
                confirmLabel={isAr ? "حذف سير العمل" : "Delete run"}
                busy={deletingRun}
                error={deleteRunError}
                onConfirm={() => void handleConfirmDeleteRun()}
                onCancel={() => {
                  setConfirmDeleteRun(false);
                  setDeleteRunError(null);
                }}
              />
            </div>

            <div className="h-1.5 w-full overflow-hidden rounded bg-[var(--color-surface-muted)]">
              <div
                className="h-full bg-[var(--color-brand)] transition-all"
                style={{ width: `${activeRun.progress_percent}%` }}
              />
            </div>

            {/* Workflow Overview Strip */}
            {(() => {
              const completedCount = activeRun.stages.filter(
                (s) => s.status === "completed" || s.status === "skipped",
              ).length;
              const awaitingCount = activeRun.stages.filter(
                (s) => s.status === "awaiting_approval",
              ).length;
              const failedCount = activeRun.stages.filter((s) => s.status === "failed").length;
              const blockedCount = activeRun.stages.filter(
                (s, idx) =>
                  s.status === "pending" &&
                  ((s.stage_number >= 2 && !selectedDatasetId) ||
                    (idx > 0 &&
                      activeRun.stages[idx - 1].status !== "completed" &&
                      activeRun.stages[idx - 1].status !== "skipped")),
              ).length;
              const pendingCount = Math.max(
                0,
                activeRun.stages.length - completedCount - awaitingCount - failedCount - blockedCount,
              );
              return (
                <div
                  data-testid="workflow-overview-strip"
                  className="grid grid-cols-2 gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-2.5 text-[11px] sm:grid-cols-5"
                >
                  <div>
                    <span className="text-[var(--color-muted-foreground)]">{isAr ? "مكتمل:" : "Completed:"}</span>{" "}
                    <strong className="tabular-figures text-[var(--color-foreground-heading)]">{completedCount}/12</strong>
                  </div>
                  <div>
                    <span className="text-[var(--color-muted-foreground)]">{isAr ? "قيد الانتظار:" : "Pending:"}</span>{" "}
                    <strong className="tabular-figures">{pendingCount}</strong>
                  </div>
                  <div>
                    <span className="text-[var(--color-muted-foreground)]">{isAr ? "بانتظار الموافقة:" : "Awaiting Approval:"}</span>{" "}
                    <strong className="tabular-figures text-amber-600 dark:text-amber-400">{awaitingCount}</strong>
                  </div>
                  <div>
                    <span className="text-[var(--color-muted-foreground)]">{isAr ? "محجوب:" : "Blocked:"}</span>{" "}
                    <strong className="tabular-figures">{blockedCount}</strong>
                  </div>
                  <div>
                    <span className="text-[var(--color-muted-foreground)]">{isAr ? "فاشل:" : "Failed:"}</span>{" "}
                    <strong className="tabular-figures text-[var(--color-destructive)]">{failedCount}</strong>
                  </div>
                </div>
              );
            })()}

            {/* 5-Phase Overview & Automated Safe Ingestion */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-semibold text-[var(--color-foreground-heading)]">
                {isAr ? "المراحل الخمس لسير العمل الذكي (12 مرحلة مترابطة):" : "5 Smart Workflow Phases (12 Canonical Stages):"}
              </span>
              {canMutate && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={busy}
                  onClick={async () => {
                    if (!activeRun) return;
                    setBusy(true);
                    setError(null);
                    try {
                      let latest = activeRun;
                      for (const stNum of [1, 2, 3, 4]) {
                        const st = latest.stages.find((s) => s.stage_number === stNum);
                        if (st && (st.status === "completed" || st.status === "skipped")) {
                          continue;
                        }
                        if (stNum >= 2 && !selectedDatasetId && !latest.dataset_id) {
                          break;
                        }
                        latest = await actOnWorkflowStage(
                          latest.id,
                          stNum,
                          { action: "execute_ai", custom_instructions: null, idempotency_key: `${latest.id}-auto-${stNum}` },
                          csrfToken,
                        );
                        setActiveRun(latest);
                        setSelectedStageNum(latest.current_stage_number);
                      }
                      onWorkflowUpdated?.();
                    } catch (err) {
                      setError(err instanceof Error ? err.message : "Automated ingestion halted.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                  data-testid="workflow-auto-ingest-prep-btn"
                >
                  <FastForward className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{isAr ? "تشغيل الاستيعاب والفحص التلقائي (1-4)" : "Auto-Run Safe Ingestion & Profile (1–4)"}</span>
                </Button>
              )}
            </div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5" data-testid="workflow-5-phases-overview">
              {STAGE_GROUPS.map((grp) => {
                const grpStages = activeRun.stages.filter(
                  (s) => s.stage_number >= grp.range[0] && s.stage_number <= grp.range[1],
                );
                const doneCount = grpStages.filter(
                  (s) => s.status === "completed" || s.status === "skipped",
                ).length;
                const isGroupActive =
                  selectedStageNum >= grp.range[0] && selectedStageNum <= grp.range[1];
                return (
                  <button
                    key={grp.id}
                    type="button"
                    onClick={() => setSelectedStageNum(grp.range[0])}
                    className={`rounded border p-2 text-start text-[11px] transition ${
                      isGroupActive
                        ? "border-[var(--color-brand)] bg-[var(--color-brand-soft)]/60 font-semibold"
                        : "border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 hover:border-[var(--color-border-strong)]"
                    }`}
                  >
                    <div className="truncate">{isAr ? grp.ar : grp.en}</div>
                    <div className="mt-0.5 text-[10px] text-[var(--color-muted-foreground)]">
                      {doneCount} / {grpStages.length} {isAr ? "مكتمل" : "done"}
                    </div>
                  </button>
                );
              })}
            </div>

            {(activeRun.execution_mode === "autonomous" ||
              (activeRun.execution_mode as string) === "auto") ? (
              <div
                data-testid="full-auto-safeguards-banner"
                className="rounded border border-[var(--color-brand)]/30 bg-[var(--color-brand-soft)]/30 p-2.5 text-[11px]"
              >
                <strong className="text-[var(--color-foreground-heading)]">
                  {isAr ? "وضع التنفيذ التلقائي الكامل (Full Auto):" : "Full Auto Execution Scope:"}
                </strong>{" "}
                {isAr
                  ? "ينفذ المراحل الـ 12 بالاعتماد على الحسابات الحتمية، مع الحفاظ التام على بوابات الموافقة البشرية وعدم تجاوز الاعتماديات الإلزامية."
                  : "Executes the 12-stage pipeline deterministically while preserving mandatory dependencies and pausing at any human approval gate."}
              </div>
            ) : (
              <div
                data-testid="guided-mode-banner"
                className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/50 p-2.5 text-[11px]"
              >
                <strong className="text-[var(--color-foreground-heading)]">
                  {isAr ? "الوضع التفاعلي الموجه (Interactive / AI-Guided):" : "Interactive / AI-Guided Mode:"}
                </strong>{" "}
                {isAr
                  ? "توصيات الوكلاء تُعرض للمراجعة أولاً؛ العمليات المعدّلة للبيانات لا تُنفذ إلا بعد موافقتك الصريحة وتُنتج نسخة جديدة غير قابلة للتعديل."
                  : "AI recommendations are clearly separated from deterministic results and executed operations; data mutations require your explicit approval."}
              </div>
            )}
          </div>

          {/* Hybrid Navigation: Adaptive 5-Main-Stage View in Auto Mode, 12-Stage Sidebar in Manual/Guided Mode */}
          {(() => {
            const isAutoMode =
              activeRun.execution_mode === "autonomous" ||
              (activeRun.execution_mode as string) === "auto";
            const showSidebar = !sidebarCollapsed && !isAutoMode;
            return (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      if (isAutoMode) {
                        void handleModeSwitch("manual", "switch");
                      } else {
                        setSidebarCollapsed((c) => !c);
                      }
                    }}
                    data-testid="toggle-workflow-sidebar"
                  >
                    {showSidebar ? (
                      <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
                    )}
                    <span>
                      {isAutoMode
                        ? isAr
                          ? "التبديل إلى الوضع اليدوي (12 مرحلة)"
                          : "Switch to Manual Mode (12 Stages)"
                        : sidebarCollapsed
                          ? isAr
                            ? "إظهار شريط المراحل (12)"
                            : "Show 12-Stage Sidebar"
                          : isAr
                            ? "طي شريط المراحل"
                            : "Collapse Sidebar"}
                    </span>
                  </Button>
                  <span className="text-[11px] text-[var(--color-muted-foreground)]">
                    {isAutoMode
                      ? isAr
                        ? `الوضع التلقائي (5 مراحل رئيسية) · المرحلة الفرعية الحالية: ${selectedStageNum}/12`
                        : `Automatic Mode (5 Main Stages) · Current sub-stage: ${selectedStageNum}/12`
                      : isAr
                        ? `المرحلة المعروضة: ${selectedStageNum} من 12`
                        : `Viewing Stage ${selectedStageNum} of 12`}
                  </span>
                </div>

                <div
                  className={`grid grid-cols-1 gap-4 ${
                    showSidebar ? "lg:grid-cols-[310px_1fr]" : ""
                  }`}
                >
                  {showSidebar && (
              <aside
                aria-label={isAr ? "مراحل سير العمل الـ 12" : "12 Workflow Stages"}
                data-testid="workflow-stages-sidebar"
                className="max-h-[540px] space-y-2.5 overflow-y-auto rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5"
              >
                <div className="space-y-2.5" data-testid="workflow-groups-grid">
                  {STAGE_GROUPS.map((group) => {
                    const groupStages = activeRun.stages.filter(
                      (s) => s.stage_number >= group.range[0] && s.stage_number <= group.range[1],
                    );
                    const isGroupCollapsed = Boolean(collapsedGroups[group.id]);
                    return (
                      <div
                        key={group.id}
                        data-testid={`workflow-group-${group.id}`}
                        className="space-y-1.5 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/50 p-2"
                      >
                        <button
                          type="button"
                          aria-expanded={!isGroupCollapsed}
                          onClick={() =>
                            setCollapsedGroups((prev) => ({
                              ...prev,
                              [group.id]: !prev[group.id],
                            }))
                          }
                          className="flex w-full items-center justify-between text-start text-[11px] font-semibold uppercase tracking-wide text-[var(--color-muted-foreground)] hover:text-[var(--color-foreground)]"
                        >
                          <span>{isAr ? group.ar : group.en}</span>
                          <span>{isGroupCollapsed ? "+" : "−"}</span>
                        </button>
                        {!isGroupCollapsed && (
                        <div className="space-y-1">
                          {groupStages.map((st) => {
                            const label = isAr
                              ? STAGE_LABELS[st.stage_number]?.ar
                              : STAGE_LABELS[st.stage_number]?.en;
                            const isSelected = st.stage_number === selectedStageNum;
                            const prevStage = activeRun.stages.find(
                              (p) => p.stage_number === st.stage_number - 1,
                            );
                            const isBlocked =
                              st.stage_number > 1 &&
                              st.status === "pending" &&
                              prevStage &&
                              prevStage.status !== "completed" &&
                              prevStage.status !== "skipped";
                            return (
                              <button
                                key={st.id}
                                type="button"
                                onClick={() => {
                                  setSelectedStageNum(st.stage_number);
                                  setConfirmSkipStage(null);
                                }}
                                data-testid={`workflow-stage-${st.stage_number}`}
                                className={`flex w-full items-center justify-between gap-2 rounded border px-2.5 py-2 text-start text-xs transition ${
                                  isSelected
                                    ? "border-[var(--color-brand)] bg-[var(--color-brand-soft)] font-semibold"
                                    : "border-[var(--color-border)] bg-[var(--color-surface)] hover:border-[var(--color-border-strong)]"
                                }`}
                              >
                                <span className="flex min-w-0 items-center gap-1.5 truncate">
                                  {st.status === "completed" ? (
                                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--color-success)]" />
                                  ) : isBlocked ? (
                                    <Lock className="h-3.5 w-3.5 shrink-0 text-[var(--color-muted-foreground)]" />
                                  ) : null}
                                  <span className="truncate">{label}</span>
                                </span>
                                <div className="flex shrink-0 items-center gap-1">
                                  {st.errors.length > 0 && (
                                    <Badge tone="danger">{st.errors.length}!</Badge>
                                  )}
                                  <Badge tone={statusTone(st.status)}>{st.status}</Badge>
                                </div>
                              </button>
                            );
                          })}
                        </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </aside>
            )}

            {/* Central Single-Stage Workspace */}
            <div>
          {/* Selected Stage Details Panel */}
          {selectedStage && (
            <WorkflowStageWorkspace
              isAr={isAr}
              projectId={projectId}
              activeRun={activeRun}
              selectedStage={selectedStage}
              stageGroup={STAGE_GROUPS.find(
                (g) =>
                  selectedStage.stage_number >= g.range[0] &&
                  selectedStage.stage_number <= g.range[1],
              )}
              stageLabel={
                (isAr
                  ? STAGE_LABELS[selectedStage.stage_number]?.ar
                  : STAGE_LABELS[selectedStage.stage_number]?.en) ??
                `Stage ${selectedStage.stage_number}`
              }
              stageObjective={
                (isAr
                  ? STAGE_OBJECTIVES[selectedStage.stage_number]?.ar
                  : STAGE_OBJECTIVES[selectedStage.stage_number]?.en) ?? ""
              }
              selectedDatasetId={selectedDatasetId}
              selectedDatasetName={selectedDatasetName}
              stage4Profile={stage4Profile}
              stage4Loading={stage4Loading}
              setStage4Profile={setStage4Profile}
              canMutate={canMutate}
              busy={busy}
              csrfToken={csrfToken}
              confirmSkipStage={confirmSkipStage}
              setConfirmSkipStage={setConfirmSkipStage}
              onStageAction={handleStageAction}
              onSelectStage={(stageNum) => setSelectedStageNum(stageNum)}
              onAuthFailure={onAuthFailure}
              onWorkflowUpdated={onWorkflowUpdated}
              statusTone={statusTone}
              isAutoPresentation={
                activeRun.execution_mode === "autonomous" ||
                (activeRun.execution_mode as string) === "auto"
              }
            />
          )}
            </div>
          </div>
              </>
            );
          })()}
        </div>
      )}
    </Card>
  );
}
