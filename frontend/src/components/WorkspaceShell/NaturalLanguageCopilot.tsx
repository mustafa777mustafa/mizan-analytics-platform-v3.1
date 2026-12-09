import { CheckCircle2, Play, Sparkles, XCircle } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StructuredOutputRenderer } from "@/components/WorkspaceShell/StructuredOutputRenderer";
import {
  type CopilotContextRef,
  type CopilotExecutionResponse,
  type CopilotPlanResponse,
  executeCopilotPlan,
  planCopilotInstruction,
} from "@/services/copilotClient";

interface NaturalLanguageCopilotProps {
  isAr: boolean;
  context: CopilotContextRef;
  csrfToken: string;
  canMutate: boolean;
  onExecuted?: (result: CopilotExecutionResponse) => Promise<void> | void;
}

export function NaturalLanguageCopilot({
  isAr,
  context,
  csrfToken,
  canMutate,
  onExecuted,
}: NaturalLanguageCopilotProps) {
  const [instruction, setInstruction] = useState("");
  const [clarification, setClarification] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [plan, setPlan] = useState<CopilotPlanResponse | null>(null);
  const [execution, setExecution] = useState<CopilotExecutionResponse | null>(null);

  const handlePlan = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!instruction.trim()) return;
    setBusy(true);
    setError(null);
    setExecution(null);
    try {
      const res = await planCopilotInstruction({
        instruction: instruction.trim(),
        language: isAr ? "ar" : "en",
        context,
        conversation_id: plan?.conversation_id ?? null,
        clarification_response: clarification.trim() || null,
        csrfToken,
      });
      setPlan(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to plan instruction.");
    } finally {
      setBusy(false);
    }
  };

  const handleExecute = async (approved: boolean) => {
    if (!plan) return;
    setBusy(true);
    setError(null);
    try {
      const needsPrivileged = Boolean(plan.preview.approval_requirements?.privileged_approval_required);
      const res = await executeCopilotPlan({
        plan_id: plan.plan_id,
        approved,
        privileged_approved: approved && needsPrivileged,
        idempotency_key: `exec-${plan.plan_id}`,
        csrfToken,
      });
      setExecution(res);
      if (approved) {
        await onExecuted?.(res);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to execute plan.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      data-testid="nl-data-copilot"
      className="space-y-3 rounded border border-[var(--color-brand)]/30 bg-[var(--color-surface)] p-3 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-[var(--color-foreground-heading)]">
          <Sparkles className="h-4 w-4 text-[var(--color-brand)]" aria-hidden="true" />
          <span>{isAr ? "مساعد البيانات باللغة الطبيعية" : "Natural Language Data Copilot"}</span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone="neutral">{context.section}</Badge>
          {context.stage_number && <Badge tone="neutral">Stage {context.stage_number}</Badge>}
        </div>
      </div>

      {canMutate && (
        <form onSubmit={(e) => void handlePlan(e)} className="flex flex-col gap-2 sm:flex-row">
          <input
            type="text"
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder={
              isAr
                ? "اكتب طلبك بالعربية أو الإنجليزية (مثال: أنشئ مؤشر إجمالي الإيرادات أو ارسم الإيرادات حسب الفئة)..."
                : "Describe what you want (e.g., 'Show monthly revenue by category' or 'Remove duplicates preserving original')..."
            }
            className="flex-1 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2.5 py-1.5 text-xs"
            data-testid="copilot-instruction-input"
          />
          <Button type="submit" size="sm" variant="primary" disabled={busy || !instruction.trim()} data-testid="copilot-plan-button">
            <span>{isAr ? "تحليل وبناء الخطة" : "Plan & Preview"}</span>
          </Button>
        </form>
      )}

      {error && (
        <div className="rounded border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-2 text-[var(--color-destructive)]">
          {error}
        </div>
      )}

      {plan && (
        <div data-testid="copilot-preview-panel" className="space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-[var(--color-foreground-heading)]">
              {isAr ? "معاينة الخطة قبل التنفيذ" : "Execution Preview"}
            </span>
            <Badge tone={plan.lifecycle_state === "NEEDS_CLARIFICATION" ? "warning" : "neutral"}>
              {plan.lifecycle_state}
            </Badge>
          </div>

          {plan.clarification_questions.length > 0 && (
            <div data-testid="copilot-clarification-box" className="space-y-2 rounded border border-amber-500/40 bg-amber-500/10 p-2">
              <div className="font-semibold text-amber-700 dark:text-amber-300">
                {isAr ? "توضيح مطلوب قبل التنفيذ:" : "Clarification Needed:"}
              </div>
              <ul className="list-disc ps-4">
                {plan.clarification_questions.map((q, idx) => (
                  <li key={idx}>{q}</li>
                ))}
              </ul>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={clarification}
                  onChange={(e) => setClarification(e.target.value)}
                  placeholder={isAr ? "أدخل التوضيح..." : "Provide clarification..."}
                  className="flex-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-xs"
                />
                <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={() => void handlePlan()}>
                  <span>{isAr ? "تحديث الخطة" : "Update Plan"}</span>
                </Button>
              </div>
            </div>
          )}

          <div className="grid gap-2 md:grid-cols-2">
            <div>
              <strong>{isAr ? "أ. ما فهمته:" : "A. What I understood:"}</strong>
              <p className="text-[var(--color-muted-foreground)]">{plan.preview.what_i_understood}</p>
            </div>
            <div>
              <strong>{isAr ? "ب. ما سأقوم به:" : "B. What I will do:"}</strong>
              <ul className="list-disc ps-4 text-[var(--color-muted-foreground)]">
                {plan.preview.what_i_will_do.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>{isAr ? "ج. البيانات المستخدمة:" : "C. Data I will use:"}</strong>
              <p className="text-[var(--color-muted-foreground)]">
                {String(plan.preview.data_i_will_use.dataset_name ?? "-")} (v
                {String(plan.preview.data_i_will_use.dataset_version ?? 1)})
              </p>
            </div>
            <div>
              <strong>{isAr ? "د/هـ. النتيجة والأثر المتوقع:" : "D/E. Expected Result & Impact:"}</strong>
              <p className="text-[var(--color-muted-foreground)]">
                {plan.preview.expected_result} ({String(plan.preview.expected_impact.mode ?? "read_only")})
              </p>
            </div>
          </div>

          {plan.compiled_code_preview && (
            <details>
              <summary className="cursor-pointer font-medium text-[var(--color-brand)]">
                {isAr ? "عرض المواصفة / الكود المعتمد" : `Inspect Validated ${plan.compiled_language} Spec`}
              </summary>
              <pre className="mt-1 max-h-40 overflow-auto rounded bg-[var(--color-surface)] p-2 text-[10px]" dir="ltr">
                {plan.compiled_code_preview}
              </pre>
            </details>
          )}

          {plan.lifecycle_state === "OBTAIN_REQUIRED_APPROVAL" && canMutate && (
            <div className="flex flex-wrap gap-2 pt-1">
              <Button
                type="button"
                size="sm"
                variant="primary"
                disabled={busy}
                onClick={() => void handleExecute(true)}
                data-testid="copilot-approve-execute"
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{isAr ? "موافقة وتنفيذ" : "Approve & Execute"}</span>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => void handleExecute(false)}
                data-testid="copilot-cancel-plan"
              >
                <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{isAr ? "إلغاء" : "Cancel"}</span>
              </Button>
            </div>
          )}
        </div>
      )}

      {execution && (
        <div
          data-testid="copilot-execution-result"
          className="space-y-1.5 rounded border border-emerald-500/30 bg-emerald-500/5 p-3"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-1 font-semibold text-emerald-700 dark:text-emerald-300">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              <span>{execution.what_was_executed}</span>
            </span>
            <Badge tone="positive">{execution.lifecycle_state}</Badge>
          </div>
          {execution.what_changed.length > 0 && (
            <ul className="list-disc ps-4 text-[var(--color-muted-foreground)]">
              {execution.what_changed.map((c, idx) => (
                <li key={idx}>{c}</li>
              ))}
            </ul>
          )}
          <div className="pt-1">
            <StructuredOutputRenderer
              isAr={isAr}
              mode="output"
              testId="copilot-structured-result"
              datasetId={context.dataset_id ?? null}
              csrfToken={csrfToken}
              payload={{
                ...execution.actual_result,
                provenance: execution.provenance,
              }}
            />
          </div>
          <details>
            <summary className="cursor-pointer font-medium text-[var(--color-muted-foreground)]">
              {isAr ? "تفاصيل تقنية للمطور (JSON)" : "Developer Debug Payload (JSON)"}
            </summary>
            <pre className="mt-1 max-h-48 overflow-auto rounded bg-[var(--color-surface)] p-2 text-[10px]" dir="ltr">
              {JSON.stringify(
                {
                  actual_result: execution.actual_result,
                  provenance: execution.provenance,
                },
                null,
                2,
              )}
            </pre>
          </details>
        </div>
      )}
    </div>
  );
}
