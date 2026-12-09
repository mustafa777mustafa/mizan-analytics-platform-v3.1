import { useId, useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import type { PrepTabPayloads } from "@/services/preprocessingClient";

import { DataGrid, type DataGridRow } from "./DataGrid";

export type PrepTabKey = "affected" | "results" | "output";

interface PrepPreviewTabsProps extends PrepTabPayloads {
  isAr: boolean;
  /** "preview" (nothing saved yet) or "executed" (a new version was created). */
  mode: "preview" | "executed";
  title?: string;
  initialTab?: PrepTabKey;
}

function Stat({ label, value, tone }: { label: string; value: string | number; tone?: "warning" | "danger" | "positive" }) {
  const color =
    tone === "danger"
      ? "text-[var(--color-destructive)]"
      : tone === "warning"
        ? "text-[var(--color-warning)]"
        : tone === "positive"
          ? "text-[var(--color-positive)]"
          : "text-[var(--color-foreground)]";
  return (
    <div className="min-w-0 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2">
      <div className="truncate text-[11px] text-[var(--color-muted-foreground)]">{label}</div>
      <div className={`text-base font-semibold ${color}`}>{value}</div>
    </div>
  );
}

/** Three-tab data preview workspace: affected data, processing results, output sample. */
export function PrepPreviewTabs({
  isAr,
  mode,
  title,
  initialTab = "affected",
  affected_data,
  processing_results,
  output_sample,
  column_detection,
}: PrepPreviewTabsProps) {
  const [tab, setTab] = useState<PrepTabKey>(initialTab);
  const idBase = useId();

  const affectedRows: DataGridRow[] = useMemo(
    () =>
      (affected_data?.rows ?? []).map((r, i) => ({
        key: `a-${r.row_index}-${i}`,
        rowLabel: typeof r.row_index === "number" ? r.row_index + 1 : r.row_index,
        values: r.values ?? {},
        highlighted: r.affected_columns ?? [],
        issues: r.issue_columns ?? [],
      })),
    [affected_data],
  );

  const failedRows: DataGridRow[] = useMemo(
    () =>
      (processing_results?.failed_rows?.rows ?? []).map((r, i) => ({
        key: `f-${r.row_index}-${i}`,
        rowLabel: typeof r.row_index === "number" ? r.row_index + 1 : r.row_index,
        values: r.values ?? {},
        issues: r.failed_columns ?? [],
      })),
    [processing_results],
  );

  const outputRows: DataGridRow[] = useMemo(
    () =>
      (output_sample?.rows ?? []).map((r, i) => ({
        key: `o-${r.row_index}-${i}`,
        rowLabel: typeof r.row_index === "number" ? r.row_index + 1 : r.row_index,
        values: r.values ?? {},
        changed: r.changed_columns ?? [],
        original: r.original ?? {},
        added: r.added_columns ?? [],
      })),
    [output_sample],
  );

  const removedRows: DataGridRow[] = useMemo(
    () =>
      (output_sample?.removed_rows_sample ?? []).map((r, i) => ({
        key: `r-${r.row_index}-${i}`,
        rowLabel: typeof r.row_index === "number" ? r.row_index + 1 : r.row_index,
        values: r.values ?? {},
        issues: Object.keys(r.values ?? {}),
      })),
    [output_sample],
  );

  const tabs: Array<{ key: PrepTabKey; label: string; count?: number }> = [
    {
      key: "affected",
      label: isAr ? "البيانات المتأثرة" : "Affected data",
      count: affected_data?.total_affected_rows,
    },
    {
      key: "results",
      label: isAr ? "نتائج المعالجة" : "Processing results",
      count: processing_results?.processed_rows,
    },
    {
      key: "output",
      label: isAr ? "عينة المخرجات" : "Output sample",
      count: output_sample?.changed_rows_count,
    },
  ];

  const pr = processing_results ?? {};
  const statusTone =
    pr.status === "validation_failed" ? "danger" : pr.status === "completed_with_failures" ? "warning" : "positive";

  return (
    <section
      className="min-w-0 space-y-3 rounded-[var(--radius-panel)] border border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3"
      data-testid="prep-preview-tabs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold text-[var(--color-foreground)]">
          {title ?? (isAr ? "مساحة معاينة البيانات" : "Data preview workspace")}
        </h4>
        <Badge tone={mode === "executed" ? "positive" : "neutral"}>
          {mode === "executed"
            ? isAr
              ? "تم التنفيذ وحُفظ إصدار جديد"
              : "Executed — new version saved"
            : isAr
              ? "معاينة فقط — لم يتم الحفظ"
              : "Preview only — nothing saved"}
        </Badge>
      </div>

      {column_detection && (column_detection.reason_ar || column_detection.reason_en) && (
        <p className="text-xs text-[var(--color-muted-foreground)]" data-testid="prep-detection-reason">
          {column_detection.auto_detected
            ? isAr
              ? "تم اكتشاف الأعمدة تلقائياً: "
              : "Columns detected automatically: "
            : ""}
          {isAr ? column_detection.reason_ar : column_detection.reason_en}
        </p>
      )}

      <div role="tablist" aria-label={isAr ? "تبويبات المعاينة" : "Preview tabs"} className="flex gap-1 overflow-x-auto border-b border-[var(--color-border)]">
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            id={`${idBase}-tab-${t.key}`}
            aria-selected={tab === t.key}
            aria-controls={`${idBase}-panel-${t.key}`}
            tabIndex={tab === t.key ? 0 : -1}
            onClick={() => setTab(t.key)}
            data-testid={`prep-tab-${t.key}`}
            className={`-mb-px shrink-0 border-b-2 px-3 py-2 text-xs font-medium whitespace-nowrap transition ${
              tab === t.key
                ? "border-[var(--color-primary)] text-[var(--color-primary)]"
                : "border-transparent text-[var(--color-muted-foreground)] hover:text-[var(--color-foreground)]"
            }`}
          >
            {t.label}
            {typeof t.count === "number" && (
              <span className="ms-1.5 rounded-[var(--radius-pill)] bg-[var(--color-surface)] px-1.5 py-0.5 text-[10px]">
                {t.count}
              </span>
            )}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`${idBase}-panel-${tab}`} aria-labelledby={`${idBase}-tab-${tab}`} className="min-w-0">
        {tab === "affected" && (
          <div className="space-y-2" data-testid="prep-tabpanel-affected">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              <Stat label={isAr ? "صفوف متأثرة" : "Affected rows"} value={affected_data?.total_affected_rows ?? 0} tone="warning" />
              <Stat label={isAr ? "خلايا متأثرة" : "Affected cells"} value={affected_data?.affected_cells_count ?? 0} />
              <Stat
                label={isAr ? "أعمدة متأثرة" : "Affected columns"}
                value={Object.keys(affected_data?.per_column_counts ?? {}).length}
              />
            </div>
            {Object.keys(affected_data?.per_column_counts ?? {}).length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(affected_data?.per_column_counts ?? {}).map(([col, n]) => (
                  <Badge key={col} tone="warning">
                    {col}: {n}
                  </Badge>
                ))}
              </div>
            )}
            <DataGrid
              isAr={isAr}
              testId="prep-grid-affected"
              columns={affected_data?.columns ?? []}
              rows={affectedRows}
              totalCount={affected_data?.total_affected_rows}
              caption={isAr ? "القيم الأصلية — الخلايا المظللة هي المتأثرة" : "Original values — shaded cells are affected"}
              emptyTitle={isAr ? "لا توجد بيانات متأثرة" : "No affected data"}
              emptyHint={
                isAr
                  ? "لم تجد العملية أي صفوف أو خلايا تحتاج معالجة في الأعمدة المحددة."
                  : "The operation found no rows or cells to act on in the selected columns."
              }
            />
          </div>
        )}

        {tab === "results" && (
          <div className="space-y-2" data-testid="prep-tabpanel-results">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Stat label={isAr ? "صفوف معالجة" : "Processed rows"} value={pr.processed_rows ?? 0} />
              <Stat label={isAr ? "خلايا تغيرت" : "Changed cells"} value={pr.changed_cells ?? 0} tone="positive" />
              <Stat label={isAr ? "صفوف محذوفة" : "Removed rows"} value={pr.removed_rows ?? 0} />
              <Stat
                label={isAr ? "صفوف فاشلة" : "Failed rows"}
                value={pr.failed_rows_count ?? 0}
                tone={(pr.failed_rows_count ?? 0) > 0 ? "danger" : undefined}
              />
              <Stat label={isAr ? "الصفوف قبل/بعد" : "Rows before/after"} value={`${pr.rows_before ?? 0} → ${pr.rows_after ?? 0}`} />
              <Stat label={isAr ? "الأعمدة قبل/بعد" : "Columns before/after"} value={`${pr.cols_before ?? 0} → ${pr.cols_after ?? 0}`} />
            </div>
            {pr.status && (
              <Badge tone={statusTone}>
                {pr.status === "validation_failed"
                  ? isAr
                    ? "فشل التحقق: توجد مخالفات"
                    : "Validation failed: violations found"
                  : pr.status === "completed_with_failures"
                    ? isAr
                      ? "اكتمل مع وجود قيم تعذرت معالجتها"
                      : "Completed with values that could not be processed"
                    : isAr
                      ? "اكتمل بنجاح"
                      : "Completed successfully"}
              </Badge>
            )}
            {(pr.added_columns?.length ?? 0) > 0 && (
              <p className="text-xs text-[var(--color-muted-foreground)]">
                {isAr ? "أعمدة مضافة: " : "Added columns: "}
                {pr.added_columns?.join(", ")}
              </p>
            )}
            {(pr.removed_columns?.length ?? 0) > 0 && (
              <p className="text-xs text-[var(--color-muted-foreground)]">
                {isAr ? "أعمدة محذوفة: " : "Removed columns: "}
                {pr.removed_columns?.join(", ")}
              </p>
            )}
            {(pr.warnings?.length ?? 0) > 0 && (
              <ul className="list-inside list-disc text-xs text-[var(--color-warning)]">
                {pr.warnings?.map((w) => <li key={w}>{w}</li>)}
              </ul>
            )}
            {(pr.per_column?.length ?? 0) > 0 && (
              <div className="max-w-full overflow-x-auto rounded-[var(--radius-control)] border border-[var(--color-border)]">
                <table className="min-w-full text-xs" data-testid="prep-results-per-column">
                  <thead className="bg-[var(--color-surface)]">
                    <tr>
                      <th className="px-2 py-1.5 text-start">{isAr ? "العمود" : "Column"}</th>
                      <th className="px-2 py-1.5 text-start">{isAr ? "متأثرة" : "Affected"}</th>
                      <th className="px-2 py-1.5 text-start">{isAr ? "تغيرت" : "Changed"}</th>
                      <th className="px-2 py-1.5 text-start">{isAr ? "فشلت" : "Failed"}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pr.per_column?.map((c) => (
                      <tr key={c.column} className="border-t border-[var(--color-border)]">
                        <td className="px-2 py-1 font-medium">{c.column}</td>
                        <td className="px-2 py-1">{c.affected_cells}</td>
                        <td className="px-2 py-1">{c.changed_cells}</td>
                        <td className="px-2 py-1">{c.failed_cells}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <h5 className="pt-1 text-xs font-semibold text-[var(--color-foreground)]">
              {isAr ? "الصفوف الفاشلة / المخالفة" : "Failed / violating rows"}
            </h5>
            <DataGrid
              isAr={isAr}
              testId="prep-grid-failed"
              columns={pr.failed_rows?.columns ?? []}
              rows={failedRows}
              totalCount={pr.failed_rows_count}
              emptyTitle={isAr ? "لا توجد صفوف فاشلة" : "No failed rows"}
              emptyHint={isAr ? "تمت معالجة جميع القيم المستهدفة بنجاح." : "Every targeted value was processed successfully."}
            />
          </div>
        )}

        {tab === "output" && (
          <div className="space-y-2" data-testid="prep-tabpanel-output">
            <div className="flex flex-wrap gap-2 text-xs text-[var(--color-muted-foreground)]">
              <span className="inline-flex items-center gap-1">
                <span className="inline-block h-3 w-3 rounded-sm bg-[var(--color-positive-soft)]" aria-hidden="true" />
                {isAr ? "قيمة جديدة (والأصلية مشطوبة تحتها)" : "New value (original struck through below)"}
              </span>
              <span>
                {isAr
                  ? `${output_sample?.changed_cells_count ?? 0} خلية تغيرت في ${output_sample?.changed_rows_count ?? 0} صف`
                  : `${output_sample?.changed_cells_count ?? 0} cell(s) changed in ${output_sample?.changed_rows_count ?? 0} row(s)`}
              </span>
            </div>
            <DataGrid
              isAr={isAr}
              testId="prep-grid-output"
              columns={output_sample?.columns ?? []}
              rows={outputRows}
              emptyTitle={isAr ? "لا توجد عينة مخرجات" : "No output sample"}
              emptyHint={isAr ? "لا تحتوي النتيجة على صفوف." : "The result has no rows."}
            />
            {removedRows.length > 0 && (
              <>
                <h5 className="pt-1 text-xs font-semibold text-[var(--color-foreground)]">
                  {isAr
                    ? `صفوف ستُحذف (${output_sample?.removed_rows_count ?? removedRows.length})`
                    : `Rows removed (${output_sample?.removed_rows_count ?? removedRows.length})`}
                </h5>
                <DataGrid
                  isAr={isAr}
                  testId="prep-grid-removed"
                  columns={output_sample?.removed_rows_columns ?? []}
                  rows={removedRows}
                  totalCount={output_sample?.removed_rows_count}
                  maxHeightClass="max-h-[14rem]"
                />
              </>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
