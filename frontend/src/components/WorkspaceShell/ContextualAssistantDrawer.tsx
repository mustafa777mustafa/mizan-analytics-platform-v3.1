import {
  Activity,
  Bot,
  CheckCircle2,
  ChevronRight,
  Clock,
  HelpCircle,
  MessageSquareText,
  Server,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { AuditRecordItem } from "@/services/authClient";
import type { ReadinessPayload } from "@/services/healthClient";
import type { WorkflowRecoveryResponse, WorkflowRunItem } from "@/services/workflowClient";

interface ContextualAssistantDrawerProps {
  workspaceName: string;
  activeRole: string | null;
  isPlatformAdmin: boolean;
  recovery: WorkflowRecoveryResponse | null;
  workflowRun: WorkflowRunItem | null;
  auditRecords: AuditRecordItem[];
  readiness: ReadinessPayload | null;
}

type DrawerTab = "explain" | "backend" | "agents";

const STAGE_AGENT_MAP: Record<number, { agentEn: string; agentAr: string; roleEn: string; roleAr: string }> = {
  1: { agentEn: "Orchestrator Agent", agentAr: "وكيل التنسيق", roleEn: "Validates data source & business objective", roleAr: "يتحقق من مصدر البيانات والهدف التجاري" },
  2: { agentEn: "Ingestion Verifier", agentAr: "مدقق الاستيعاب", roleEn: "Verifies upload integrity & SHA-256 checksum", roleAr: "يتحقق من سلامة الملف وبصمة SHA-256" },
  3: { agentEn: "Data Understanding Agent", agentAr: "وكيل فهم البيانات", roleEn: "Profiles schema, column types & domain", roleAr: "يحلل المخطط وأنواع الأعمدة والمجال" },
  4: { agentEn: "Data Quality Agent", agentAr: "وكيل جودة البيانات", roleEn: "Detects nulls, duplicates, outliers & PII", roleAr: "يكتشف القيم المفقودة والتكرار والشذوذ و PII" },
  5: { agentEn: "Data Cleaning Agent", agentAr: "وكيل تنظيف البيانات", roleEn: "Prepares safe preprocessing operations", roleAr: "يجهز عمليات التنظيف والتجهيز الآمنة" },
  6: { agentEn: "Feature Engineering Agent", agentAr: "وكيل هندسة الميزات", roleEn: "Computes derived analytical columns", roleAr: "ينشئ الأعمدة التحليلية المشتقة" },
  7: { agentEn: "EDA Analyst Agent", agentAr: "وكيل التحليل الاستكشافي", roleEn: "Computes correlations & statistical distributions", roleAr: "يحسب الارتباطات والتوزيعات الإحصائية" },
  8: { agentEn: "Insights Synthesizer", agentAr: "وكيل الرؤى التجارية", roleEn: "Generates grounded insights (5% guardrail)", roleAr: "يولد الرؤى الموثقة ضمن هامش 5%" },
  9: { agentEn: "KPI Metrics Agent", agentAr: "وكيل مؤشرات الأداء", roleEn: "Discovers & computes deterministic KPIs", roleAr: "يكتشف ويحسب مؤشرات الأداء حتمياً" },
  10: { agentEn: "Visualization Agent", agentAr: "وكيل التصورات", roleEn: "Builds interactive Plotly chart specs", roleAr: "يبني مواصفات الرسوم البيانية التفاعلية" },
  11: { agentEn: "Dashboard Architect", agentAr: "مصمم لوحات المؤشرات", roleEn: "Assembles KPI cards & charts", roleAr: "يجمع بطاقات المؤشرات والرسوم في لوحة" },
  12: { agentEn: "Executive Reporting Agent", agentAr: "وكيل التقارير التنفيذية", roleEn: "Compiles PDF/Excel/CSV/HTML exports", roleAr: "يعد التقارير النهائية للتصدير" },
};

function translateAuditEvent(
  action: string,
  isAr: boolean,
): { title: string; summary: string } {
  const map: Record<string, { enTitle: string; arTitle: string; enSummary: string; arSummary: string }> = {
    "dataset.profiled": {
      enTitle: "Data Profiling Completed",
      arTitle: "اكتمل توصيف البيانات",
      enSummary: "The system examined the dataset structure, calculated statistical summaries, and checked data quality. No dataset modifications were performed.",
      arSummary: "فحص النظام بنية البيانات وحسب الإحصائيات واكتشف مشكلات الجودة المحتملة. لم يتم إجراء أي تعديل على البيانات.",
    },
    "dataset.upload_completed": {
      enTitle: "Dataset Upload Verified",
      arTitle: "تم التحقق من رفع البيانات",
      enSummary: "The uploaded file passed magic-byte inspection and SHA-256 verification and is stored immutably.",
      arSummary: "اجتاز الملف المرفوع فحص النوع وبصمة SHA-256 وتم حفظه كإصدار غير قابل للتغيير.",
    },
    "dataset.preprocessing_executed": {
      enTitle: "Preprocessing Applied (New Version)",
      arTitle: "تم تنفيذ التجهيز (إصدار جديد)",
      enSummary: "A deterministic Pandas operation created a new immutable dataset version while preserving source data.",
      arSummary: "نفذ النظام عملية حتمية وأنشأ إصداراً جديداً غير مدمر مع الحفاظ على البيانات الأصلية.",
    },
    "workflow.awaiting_approval": {
      enTitle: "Approval Required",
      arTitle: "بانتظار موافقتك",
      enSummary: "The analysis prepared a proposed modification. It has not been applied yet and requires explicit approval.",
      arSummary: "أعدّ النظام مقترح تعديل لم يُطبّق بعد، ويتطلب موافقتك الصريحة قبل التنفيذ.",
    },
    "project.created": {
      enTitle: "Project Created",
      arTitle: "تم إنشاء مشروع جديد",
      enSummary: "A tenant-isolated analytics project workspace was initialized.",
      arSummary: "تم إنشاء مساحة عمل مشروع معزولة للمستأجر بنجاح.",
    },
    "auth.login_succeeded": {
      enTitle: "Authenticated Session Started",
      arTitle: "بدء جلسة دخول موثقة",
      enSummary: "PostgreSQL-backed session with short-lived access token and rotating refresh token was created.",
      arSummary: "تم إنشاء جلسة دخول موثقة في PostgreSQL مع تجديد تلقائي آمن.",
    },
  };
  const found = map[action];
  if (found) {
    return {
      title: isAr ? found.arTitle : found.enTitle,
      summary: isAr ? found.arSummary : found.enSummary,
    };
  }
  return {
    title: action,
    summary: isAr
      ? `تم تسجيل الحدث التشغيلي (${action}) في سجل التدقيق غير القابل للتعديل.`
      : `Operational event (${action}) recorded in the immutable tenant audit log.`,
  };
}

export function ContextualAssistantDrawer({
  workspaceName,
  activeRole,
  isPlatformAdmin,
  recovery,
  workflowRun,
  auditRecords,
  readiness,
}: ContextualAssistantDrawerProps) {
  const { i18n } = useTranslation("common");
  const isAr = i18n.language !== "en";

  const [isOpen, setIsOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<DrawerTab>("explain");
  const [selectedQuestion, setSelectedQuestion] = useState<string>("status");
  const [showTechDetails, setShowTechDetails] = useState(false);

  const recommendedNextAction = useMemo(() => {
    if (!recovery?.has_active_recovery) {
      return isAr
        ? "أنشئ مشروعاً أو ارفع ملف بيانات (CSV/XLSX/Parquet/JSON) لبدء التحليل."
        : "Create a project or upload a dataset (CSV/XLSX/Parquet/JSON) to begin analysis.";
    }
    if ((recovery.pending_approvals_count ?? 0) > 0) {
      return isAr
        ? `لديك ${recovery.pending_approvals_count} طلب موافقة معلق. راجع التوصيات في سير العمل أو مركز التجهيز واعتمدها قبل التنفيذ.`
        : `You have ${recovery.pending_approvals_count} pending approval(s). Review and approve or reject them in the Workflow or Preprocessing Center.`;
    }
    const stageNum = workflowRun?.current_stage_number ?? recovery.workflow_run?.current_stage_number ?? 1;
    return isAr
      ? `تابع تنفيذ المرحلة ${stageNum} من 12 في سير العمل الذكي.`
      : `Continue executing Stage ${stageNum} of 12 in the Intelligent Workflow.`;
  }, [recovery, workflowRun, isAr]);

  const activeRun = workflowRun ?? recovery?.workflow_run ?? null;

  const answerText = useMemo(() => {
    if (selectedQuestion === "next") {
      return recommendedNextAction;
    }
    if (selectedQuestion === "what_does_this_do") {
      return isAr
        ? "تقوم المنصة برفع بياناتك بأمان ثم فحص جودتها في بيئة Python معزولة، وتقترح تنظيفات ومؤشرات أداء ورسوماً بيانية دون أي تعديل على ملفك الأصلي إلا بعد موافقتك."
        : "Mizan safely ingests your dataset, profiles quality in an isolated Python sandbox, and proposes cleanings, KPIs, and dashboards—never mutating source data without explicit approval.";
    }
    if (selectedQuestion === "errors") {
      const stageErrors = activeRun?.stages.flatMap((s) => s.errors) ?? [];
      if (stageErrors.length > 0) {
        return isAr
          ? `تم رصد ${stageErrors.length} خطأ في المراحل: ${stageErrors[0]}`
          : `Detected ${stageErrors.length} stage error(s): ${stageErrors[0]}`;
      }
      if (readiness && readiness.status !== "ok") {
        return isAr
          ? `حالة الخدمات الخلفية: ${readiness.status}. تحقق من تفاصيل الفحص.`
          : `Backend readiness status is ${readiness.status}. Check Backend Activity for details.`;
      }
      return isAr
        ? "لا توجد أخطاء تنفيذية حالية في الجلسة أو الخدمات الخلفية."
        : "No active execution errors detected in the current workflow or backend services.";
    }
    // Default: "status"
    if (activeRun) {
      return isAr
        ? `أنت تعمل في مساحة "${workspaceName}" بصلاحية (${activeRole ?? "عضو"}). سير العمل في المرحلة ${activeRun.current_stage_number}/12 (${activeRun.progress_percent}% مكتمل) بوضع (${activeRun.execution_mode}).`
        : `You are in "${workspaceName}" as (${activeRole ?? "member"}). Workflow is at Stage ${activeRun.current_stage_number}/12 (${activeRun.progress_percent}% complete) in (${activeRun.execution_mode}) mode.`;
    }
    return isAr
      ? `أنت في مساحة العمل "${workspaceName}" بصلاحية (${activeRole ?? "عضو"}). لا يوجد مسار عمل نشط حالياً.`
      : `You are in "${workspaceName}" as (${activeRole ?? "member"}). No workflow run is currently active.`;
  }, [selectedQuestion, recommendedNextAction, activeRun, workspaceName, activeRole, readiness, isAr]);

  return (
    <>
      <div className="fixed bottom-5 end-5 z-40">
        <Button
          type="button"
          variant="primary"
          size="sm"
          onClick={() => setIsOpen(true)}
          data-testid="contextual-assistant-trigger"
          className="shadow-lg"
        >
          <Sparkles className="h-4 w-4" aria-hidden="true" />
          <span>{isAr ? "اشرح لي ما يحدث" : "Explain What's Happening"}</span>
        </Button>
      </div>

      {isOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/40"
          role="dialog"
          aria-modal="true"
          aria-label={isAr ? "المساعد السياقي الذكي" : "Contextual AI Assistant"}
          data-testid="contextual-assistant-drawer"
        >
          <div className="flex h-full w-full max-w-md flex-col border-s border-[var(--color-border)] bg-[var(--color-surface)] shadow-2xl">
            <div className="flex items-center justify-between border-b border-[var(--color-border)] px-4 py-3">
              <div className="flex items-center gap-2">
                <Bot className="h-5 w-5 text-[var(--color-brand)]" />
                <div>
                  <h3 className="text-sm font-semibold text-[var(--color-foreground-heading)]">
                    {isAr ? "المساعد السياقي الذكي" : "Contextual AI Assistant"}
                  </h3>
                  <p className="text-[11px] text-[var(--color-muted-foreground)]">
                    {isAr ? "شرح تشغيلي ومراقبة حقيقية (للقراءة فقط)" : "Read-only operational explanation & live trace"}
                  </p>
                </div>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setIsOpen(false)}
                data-testid="close-contextual-assistant"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>

            <div className="flex gap-1 border-b border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2">
              <Button
                type="button"
                size="sm"
                variant={activeTab === "explain" ? "primary" : "ghost"}
                onClick={() => setActiveTab("explain")}
                data-testid="assistant-tab-explain"
              >
                <MessageSquareText className="h-3.5 w-3.5" />
                <span>{isAr ? "الشرح والخطوة التالية" : "Explain"}</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant={activeTab === "backend" ? "primary" : "ghost"}
                onClick={() => setActiveTab("backend")}
                data-testid="assistant-tab-backend"
              >
                <Server className="h-3.5 w-3.5" />
                <span>{isAr ? "النظام الخلفي" : "Backend"}</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant={activeTab === "agents" ? "primary" : "ghost"}
                onClick={() => setActiveTab("agents")}
                data-testid="assistant-tab-agents"
              >
                <Activity className="h-3.5 w-3.5" />
                <span>{isAr ? "وكلاء الذكاء" : "AI Agents"}</span>
              </Button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto p-4 text-xs">
              {activeTab === "explain" && (
                <div className="space-y-3" data-testid="assistant-explain-view">
                  <div className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">{isAr ? "السياق الحالي" : "Current Context"}</span>
                      <Badge tone="neutral">{isPlatformAdmin ? "Platform Admin" : activeRole ?? "Member"}</Badge>
                    </div>
                    <p className="text-[var(--color-muted-foreground)]">
                      {isAr ? `مساحة العمل: ${workspaceName}` : `Workspace: ${workspaceName}`}
                      {recovery?.project_id ? ` • Project: ${recovery.project_id.slice(0, 8)}…` : ""}
                      {recovery?.dataset_version_number ? ` • v${recovery.dataset_version_number}` : ""}
                    </p>
                  </div>

                  <div className="rounded-[var(--radius-control)] border border-[var(--color-brand)]/30 bg-[var(--color-brand-soft)] p-3 space-y-1">
                    <div className="flex items-center gap-1.5 font-semibold text-[var(--color-brand)]">
                      <ChevronRight className="h-3.5 w-3.5" />
                      <span>{isAr ? "الإجراء الموصى به تالياً" : "Recommended Next Action"}</span>
                    </div>
                    <p className="text-[var(--color-foreground)]">{recommendedNextAction}</p>
                  </div>

                  <div className="space-y-1.5">
                    <span className="font-semibold text-[var(--color-foreground)]">
                      {isAr ? "أسئلة سريعة" : "Ask About Current State"}
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      {[
                        { id: "status", en: "What is happening?", ar: "ماذا يحدث الآن؟" },
                        { id: "next", en: "What should I do next?", ar: "ما الخطوة التالية؟" },
                        { id: "errors", en: "Any errors?", ar: "هل توجد أخطاء؟" },
                        { id: "what_does_this_do", en: "What does this do?", ar: "ماذا تفعل هذه المنصة؟" },
                      ].map((q) => (
                        <Button
                          key={q.id}
                          type="button"
                          size="sm"
                          variant={selectedQuestion === q.id ? "secondary" : "ghost"}
                          onClick={() => setSelectedQuestion(q.id)}
                        >
                          <HelpCircle className="h-3 w-3" />
                          <span>{isAr ? q.ar : q.en}</span>
                        </Button>
                      ))}
                    </div>
                  </div>

                  <div
                    data-testid="assistant-answer-box"
                    className="rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 leading-relaxed"
                  >
                    {answerText}
                  </div>
                </div>
              )}

              {activeTab === "backend" && (
                <div className="space-y-3" data-testid="assistant-backend-view">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">
                      {isAr ? "الأحداث التشغيلية الحقيقية" : "Actual Backend Operational Events"}
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowTechDetails((v) => !v)}
                      className="text-[11px] text-[var(--color-brand)] underline"
                    >
                      {showTechDetails
                        ? isAr
                          ? "إخفاء التفاصيل التقنية"
                          : "Hide technical"
                        : isAr
                          ? "عرض التفاصيل التقنية"
                          : "Technical details"}
                    </button>
                  </div>
                  {readiness && (
                    <div className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-2.5">
                      <div className="flex items-center justify-between">
                        <span className="font-medium">{isAr ? "حالة الخدمات الخلفية" : "Backend Service Health"}</span>
                        <Badge tone={readiness.status === "ok" ? "positive" : "warning"}>
                          {readiness.status}
                        </Badge>
                      </div>
                    </div>
                  )}
                  {auditRecords.length === 0 ? (
                    <p className="text-[var(--color-muted-foreground)]">
                      {isAr ? "لا توجد أحداث تدقيق مسجلة بعد." : "No audit events recorded yet."}
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {auditRecords.slice(0, 12).map((rec) => {
                        const explained = translateAuditEvent(rec.action, isAr);
                        return (
                          <div
                            key={rec.id}
                            className="space-y-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold">{explained.title}</span>
                              <span className="text-[10px] text-[var(--color-muted-foreground)]">
                                {new Date(rec.created_at).toLocaleTimeString()}
                              </span>
                            </div>
                            <p className="text-[var(--color-muted-foreground)]">{explained.summary}</p>
                            {showTechDetails && (
                              <div className="rounded bg-[var(--color-surface-muted)] p-1.5 font-mono text-[10px]" dir="ltr">
                                {rec.action} • {rec.resource_type} • corr:{rec.correlation_id.slice(0, 8)}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              {activeTab === "agents" && (
                <div className="space-y-3" data-testid="assistant-agents-view">
                  <p className="text-[11px] text-[var(--color-muted-foreground)]">
                    {isAr
                      ? "يعرض هذا الخط الزمني نشاط الوكلاء الفعلي المسجل من مراحل سير العمل."
                      : "Timeline reflects actual agent executions recorded in workflow stages (never fabricated)."}
                  </p>
                  {!activeRun ? (
                    <p className="text-[var(--color-muted-foreground)]">
                      {isAr
                        ? "ابدأ سير عمل في المشروع لعرض نشاط الوكلاء."
                        : "Start a workflow run inside a project to inspect live agent activity."}
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {activeRun.stages.map((st) => {
                        const meta = STAGE_AGENT_MAP[st.stage_number];
                        return (
                          <div
                            key={st.id}
                            className="space-y-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="flex items-center gap-1.5 font-semibold">
                                {st.status === "completed" ? (
                                  <CheckCircle2 className="h-3.5 w-3.5 text-[var(--color-positive)]" />
                                ) : st.status === "failed" ? (
                                  <ShieldAlert className="h-3.5 w-3.5 text-[var(--color-destructive)]" />
                                ) : (
                                  <Clock className="h-3.5 w-3.5 text-[var(--color-muted-foreground)]" />
                                )}
                                <span>
                                  {st.stage_number}. {isAr ? meta?.agentAr : meta?.agentEn}
                                </span>
                              </span>
                              <Badge
                                tone={
                                  st.status === "completed"
                                    ? "positive"
                                    : st.status === "failed"
                                      ? "danger"
                                      : st.status === "awaiting_approval" || st.status === "in_progress"
                                        ? "warning"
                                        : "neutral"
                                }
                              >
                                {st.status}
                              </Badge>
                            </div>
                            <p className="text-[11px] text-[var(--color-muted-foreground)]">
                              {isAr ? meta?.roleAr : meta?.roleEn}
                            </p>
                            {st.errors.length > 0 && (
                              <p className="text-[11px] text-[var(--color-destructive)]">
                                {st.errors[0]}
                              </p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
