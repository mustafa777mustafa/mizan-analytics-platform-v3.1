import { Eye, Loader2, Play, RotateCcw, Sparkles } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  executePreprocessing,
  type PrepOperationDetection,
  type PrepTabPayloads,
  type PreprocessingCategory,
  type PreprocessingOperationSpec,
  previewPreprocessing,
} from "@/services/preprocessingClient";

import { CATEGORY_LABELS } from "./prepStages";
import { PrepPreviewTabs } from "./PrepPreviewTabs";

interface OperationWorkbenchProps {
  isAr: boolean;
  stage: number;
  categories: PreprocessingCategory[];
  catalog: PreprocessingOperationSpec[];
  detections: Record<string, PrepOperationDetection>;
  columns: string[];
  datasetId: string;
  csrfToken: string;
  canMutate: boolean;
  onExecuted: (message: string) => Promise<void>;
}

interface ResultState extends PrepTabPayloads {
  mode: "preview" | "executed";
  affected_rows?: number;
  affected_columns?: string[];
}

function sameSet(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const s = new Set(a);
  return b.every((x) => s.has(x));
}

/** All operations of a stage, recommended labels, auto-detected columns, preview/execute and tabs. */
export function OperationWorkbench({
  isAr,
  stage,
  categories,
  catalog,
  detections,
  columns,
  datasetId,
  csrfToken,
  canMutate,
  onExecuted,
}: OperationWorkbenchProps) {
  const ops = useMemo(() => {
    const inStage = catalog.filter((op) => categories.includes(op.category));
    // Keep category grouping; recommended operations first inside each category
    return categories.flatMap((cat) =>
      inStage
        .filter((op) => op.category === cat)
        .map((op, idx) => ({ op, idx }))
        .sort((a, b) => {
          const ra = detections[a.op.key]?.recommended ? 0 : 1;
          const rb = detections[b.op.key]?.recommended ? 0 : 1;
          return ra - rb || a.idx - b.idx;
        })
        .map((x) => x.op),
    );
  }, [catalog, categories, detections]);

  const [selectedKey, setSelectedKey] = useState<string>("");
  const [selectedColumns, setSelectedColumns] = useState<string[]>([]);
  const [paramValues, setParamValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<ResultState | null>(null);
  const [busy, setBusy] = useState<"preview" | "execute" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const spec = useMemo(
    () => ops.find((o) => o.key === selectedKey) ?? ops.find((o) => detections[o.key]?.recommended) ?? ops[0] ?? null,
    [ops, selectedKey, detections],
  );
  const detection = spec ? detections[spec.key] : undefined;
  const detectedColumns = useMemo(
    () => (detection?.detected_columns ?? []).filter((c) => columns.includes(c)),
    [detection, columns],
  );
  const autoReliable = Boolean(detection?.detection_reliable && detectedColumns.length > 0);

  const specKey = spec?.key ?? "";
  const detectedKey = autoReliable ? detectedColumns.join("\u0001") : "";

  // Switching operation clears parameters and the previous preview/result
  useEffect(() => {
    setParamValues({});
    setResult(null);
    setError(null);
    setSuccess(null);
  }, [specKey]);

  // Auto-select detected columns (stays editable) when the operation or its detection changes
  useEffect(() => {
    setSelectedColumns(detectedKey ? detectedKey.split("\u0001") : []);
  }, [specKey, detectedKey]);

  const buildParameters = useCallback((): Record<string, unknown> => {
    if (!spec) return {};
    const out: Record<string, unknown> = {};
    for (const p of spec.parameters) {
      const raw = paramValues[p.name];
      if (raw === undefined || raw === "") {
        if (p.default !== undefined && p.default !== null) out[p.name] = p.default;
        continue;
      }
      if (p.param_type === "number") out[p.name] = Number(raw);
      else if (p.param_type === "integer") out[p.name] = parseInt(raw, 10);
      else if (p.param_type === "boolean") out[p.name] = raw === "true";
      else if (p.param_type === "list_str")
        out[p.name] = raw
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean);
      else out[p.name] = raw;
    }
    return out;
  }, [spec, paramValues]);

  const toggleColumn = (col: string) =>
    setSelectedColumns((prev) => (prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col]));

  const handlePreview = async () => {
    if (!spec) return;
    setSelectedKey(spec.key);
    setBusy("preview");
    setError(null);
    setSuccess(null);
    try {
      const res = await previewPreprocessing(
        datasetId,
        { operation_key: spec.key, columns: selectedColumns, parameters: buildParameters() },
        csrfToken,
      );
      setResult({ ...res, mode: "preview" });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const runExecute = async () => {
    if (!spec || !canMutate) return;
    setSelectedKey(spec.key);
    setBusy("execute");
    setError(null);
    setSuccess(null);
    try {
      const log = await executePreprocessing(
        datasetId,
        {
          operation_key: spec.key,
          columns: selectedColumns,
          parameters: buildParameters(),
          explicit_approval: true,
        },
        csrfToken,
      );
      setConfirmOpen(false);
      setResult({ ...log, mode: "executed" });
      const msg = isAr
        ? `تم تنفيذ «${spec.title_ar}» وإنشاء الإصدار v${log.target_version_number} (${log.affected_rows} صف متأثر).`
        : `Executed "${spec.title_en}" → created v${log.target_version_number} (${log.affected_rows} row(s) affected).`;
      setSuccess(msg);
      await onExecuted(msg);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setConfirmOpen(false);
    } finally {
      setBusy(null);
    }
  };

  if (ops.length === 0 || !spec) {
    return (
      <p className="text-xs text-[var(--color-muted-foreground)]" data-testid={`prep-stage-${stage}-no-ops`}>
        {isAr ? "جارٍ تحميل عمليات هذه المرحلة..." : "Loading this stage's operations..."}
      </p>
    );
  }

  const usingDetected = autoReliable && sameSet(selectedColumns, detectedColumns);
  const affectedBefore = result?.affected_data?.total_affected_rows;

  return (
    <div className="min-w-0 space-y-3" data-testid={`prep-stage-${stage}-workbench`}>
      <div className="grid min-w-0 gap-3 lg:grid-cols-[minmax(0,18rem)_minmax(0,1fr)]">
        {/* Operation list */}
        <div className="min-w-0 space-y-2" data-testid="prep-operation-list">
          {categories.map((cat) => {
            const catOps = ops.filter((o) => o.category === cat);
            if (catOps.length === 0) return null;
            return (
              <div key={cat} className="space-y-1">
                <div className="text-[11px] font-semibold text-[var(--color-muted-foreground)]">
                  {isAr ? CATEGORY_LABELS[cat].ar : CATEGORY_LABELS[cat].en}
                </div>
                <ul className="space-y-1">
                  {catOps.map((op) => {
                    const det = detections[op.key];
                    const active = op.key === spec.key;
                    return (
                      <li key={op.key}>
                        <button
                          type="button"
                          onClick={() => setSelectedKey(op.key)}
                          aria-pressed={active}
                          data-testid={`prep-op-${op.key}`}
                          className={`w-full rounded-[var(--radius-control)] border px-2.5 py-2 text-start text-xs transition ${
                            active
                              ? "border-[var(--color-primary)] bg-[var(--color-surface)]"
                              : "border-[var(--color-border)] bg-[var(--color-surface-muted)] hover:border-[var(--color-primary)]"
                          }`}
                        >
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="min-w-0 font-medium text-[var(--color-foreground)]">
                              {isAr ? op.title_ar : op.title_en}
                            </span>
                            {det?.recommended && (
                              <Badge tone="positive" data-testid={`prep-op-recommended-${op.key}`}>
                                <Sparkles />
                                {isAr ? "موصى به" : "Recommended"}
                              </Badge>
                            )}
                          </div>
                          {det && (det.recommended || det.affected_row_count > 0) && (
                            <div className="mt-0.5 line-clamp-2 text-[11px] text-[var(--color-muted-foreground)]">
                              {isAr ? det.reason_ar : det.reason_en}
                            </div>
                          )}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </div>

        {/* Configurator */}
        <div className="min-w-0 space-y-3 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h4 className="text-sm font-semibold text-[var(--color-foreground)]" data-testid="prep-selected-op-title">
                {isAr ? spec.title_ar : spec.title_en}
              </h4>
              <p className="text-xs text-[var(--color-muted-foreground)]">
                {isAr ? spec.description_ar : spec.description_en}
              </p>
            </div>
            <div className="flex flex-wrap gap-1">
              {detection?.recommended && (
                <Badge tone="positive">
                  <Sparkles />
                  {isAr ? "موصى به" : "Recommended"}
                </Badge>
              )}
              <Badge tone={spec.is_destructive ? "warning" : "neutral"}>
                {spec.is_destructive ? (isAr ? "يحذف بيانات" : "Destructive") : isAr ? "آمن" : "Non-destructive"}
              </Badge>
              <Badge tone={spec.risk_level === "high" ? "danger" : spec.risk_level === "medium" ? "warning" : "neutral"}>
                {isAr
                  ? spec.risk_level === "high"
                    ? "خطورة عالية"
                    : spec.risk_level === "medium"
                      ? "خطورة متوسطة"
                      : "خطورة منخفضة"
                  : `${spec.risk_level} risk`}
              </Badge>
            </div>
          </div>

          {detection && (
            <p
              className="rounded-[var(--radius-control)] bg-[var(--color-surface)] px-2.5 py-1.5 text-xs text-[var(--color-foreground)]"
              data-testid="prep-op-reason"
            >
              {isAr ? detection.reason_ar : detection.reason_en}
            </p>
          )}

          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[var(--color-foreground)]">
                {isAr ? "الأعمدة المستهدفة" : "Target columns"}
                {usingDetected && (
                  <span className="ms-1.5 text-[11px] font-normal text-[var(--color-positive)]" data-testid="prep-columns-auto">
                    {isAr ? "(محددة تلقائياً)" : "(auto-selected)"}
                  </span>
                )}
              </span>
              {autoReliable && !usingDetected && (
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setSelectedColumns(detectedColumns)}
                  data-testid="prep-columns-reset"
                >
                  <RotateCcw />
                  {isAr ? "استعادة الأعمدة المكتشفة" : "Restore detected columns"}
                </Button>
              )}
            </div>
            <div
              className="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-2"
              role="group"
              aria-label={isAr ? "اختيار الأعمدة" : "Column selection"}
            >
              {columns.length === 0 ? (
                <span className="text-xs text-[var(--color-muted-foreground)]">
                  {isAr ? "لا توجد أعمدة" : "No columns"}
                </span>
              ) : (
                columns.map((col) => {
                  const checked = selectedColumns.includes(col);
                  const detected = detectedColumns.includes(col);
                  const count = detection?.per_column_counts?.[col];
                  return (
                    <button
                      key={col}
                      type="button"
                      role="checkbox"
                      aria-checked={checked}
                      onClick={() => toggleColumn(col)}
                      data-testid={`prep-col-chip-${col}`}
                      className={`inline-flex items-center gap-1 rounded-[var(--radius-pill)] border px-2.5 py-1 text-xs transition ${
                        checked
                          ? "border-[var(--color-primary)] bg-[var(--color-primary)] text-[var(--color-surface)]"
                          : "border-[var(--color-border)] bg-[var(--color-surface-muted)] text-[var(--color-foreground)]"
                      }`}
                    >
                      {checked ? "✓ " : ""}
                      {col}
                      {detected && typeof count === "number" && count > 0 && (
                        <span className="rounded-[var(--radius-pill)] bg-[var(--color-warning-soft)] px-1 text-[10px] text-[var(--color-foreground)]">
                          {count}
                        </span>
                      )}
                    </button>
                  );
                })
              )}
            </div>
            <p className="text-xs text-[var(--color-muted-foreground)]" data-testid="prep-affected-count">
              {typeof affectedBefore === "number"
                ? isAr
                  ? `عدد الصفوف المتأثرة حسب المعاينة: ${affectedBefore}`
                  : `Affected rows (from preview): ${affectedBefore}`
                : usingDetected && detection
                  ? isAr
                    ? `عدد الصفوف المتأثرة قبل التنفيذ: ${detection.affected_row_count}`
                    : `Affected rows before execution: ${detection.affected_row_count}`
                  : selectedColumns.length === 0
                    ? isAr
                      ? "لم تحدد أعمدة: سيكتشف الخادم الأعمدة المؤهلة تلقائياً."
                      : "No columns selected: the server will auto-detect eligible columns."
                    : isAr
                      ? "اضغط «معاينة» لحساب عدد الصفوف المتأثرة بالأعمدة المختارة."
                      : "Press Preview to count affected rows for the chosen columns."}
            </p>
          </div>

          {spec.parameters.length > 0 && (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {spec.parameters.map((p) => (
                <label key={p.name} className="space-y-1 text-xs">
                  <span className="block font-medium">
                    {p.name}
                    {p.required ? " *" : ""}
                  </span>
                  {p.choices ? (
                    <select
                      value={paramValues[p.name] ?? String(p.default ?? "")}
                      onChange={(e) => setParamValues((prev) => ({ ...prev, [p.name]: e.target.value }))}
                      className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5"
                    >
                      {p.choices.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type={p.param_type === "number" || p.param_type === "integer" ? "number" : "text"}
                      value={paramValues[p.name] ?? (p.default === null || p.default === undefined ? "" : String(p.default))}
                      onChange={(e) => setParamValues((prev) => ({ ...prev, [p.name]: e.target.value }))}
                      className="w-full rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1.5"
                    />
                  )}
                </label>
              ))}
            </div>
          )}

          {error && (
            <div
              role="alert"
              data-testid="prep-op-error"
              className="rounded-[var(--radius-control)] border border-[var(--color-destructive)] bg-[var(--color-destructive-soft)] p-2 text-xs text-[var(--color-destructive)]"
            >
              {error}
            </div>
          )}
          {success && (
            <div
              role="status"
              className="rounded-[var(--radius-control)] border border-[var(--color-positive)] bg-[var(--color-positive-soft)] p-2 text-xs text-[var(--color-positive)]"
            >
              {success}
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void handlePreview()}
              disabled={busy !== null}
              data-testid="preproc-preview-btn"
            >
              {busy === "preview" ? <Loader2 className="animate-spin" /> : <Eye />}
              {isAr ? "معاينة" : "Preview"}
            </Button>
            {canMutate && (
              <Button
                type="button"
                variant="primary"
                size="sm"
                onClick={() => (spec.is_destructive ? setConfirmOpen(true) : void runExecute())}
                disabled={busy !== null}
                data-testid="preproc-execute-btn"
              >
                {busy === "execute" ? <Loader2 className="animate-spin" /> : <Play />}
                {busy === "execute"
                  ? isAr
                    ? "جارٍ التنفيذ..."
                    : "Executing..."
                  : isAr
                    ? "تنفيذ وإنشاء إصدار جديد"
                    : "Execute (new version)"}
              </Button>
            )}
          </div>
        </div>
      </div>

      {result && (
        <PrepPreviewTabs
          key={`${result.mode}-${spec.key}`}
          isAr={isAr}
          mode={result.mode}
          affected_data={result.affected_data}
          processing_results={result.processing_results}
          output_sample={result.output_sample}
          column_detection={result.column_detection}
        />
      )}

      <ConfirmDialog
        open={confirmOpen}
        isAr={isAr}
        title={isAr ? `تنفيذ «${spec.title_ar}»؟` : `Run "${spec.title_en}"?`}
        description={
          isAr
            ? "هذه العملية تحذف صفوفاً أو أعمدة من النسخة الجديدة. يبقى الإصدار الحالي محفوظاً ويمكن الرجوع إليه."
            : "This operation removes rows or columns in the new version. The current version stays saved and can be restored."
        }
        confirmLabel={isAr ? "تنفيذ" : "Execute"}
        busy={busy === "execute"}
        error={confirmOpen ? error : null}
        onConfirm={() => void runExecute()}
        onCancel={() => setConfirmOpen(false)}
        testId="prep-execute-confirm"
      />
    </div>
  );
}
