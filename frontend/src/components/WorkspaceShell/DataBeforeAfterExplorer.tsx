import { ArrowUpDown, Columns, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StructuredOutputRenderer } from "@/components/WorkspaceShell/StructuredOutputRenderer";

export type ExplorerTab = "original" | "processed" | "changed" | "details" | "summary";

export interface BeforeAfterComparisonData {
  operation_key: string;
  category: string;
  source_version_number: number;
  target_version_number?: number;
  rows_before: number;
  rows_after: number;
  affected_rows: number;
  affected_columns: string[];
  before_preview: Array<Record<string, unknown>>;
  after_preview: Array<Record<string, unknown>>;
  validation_passed?: boolean;
  validation_report?: Record<string, unknown>;
  warnings?: string[];
  parameters?: Record<string, unknown>;
  rollback_metadata?: Record<string, unknown>;
}

interface DataBeforeAfterExplorerProps {
  isAr: boolean;
  data: BeforeAfterComparisonData;
  isLoading?: boolean;
  error?: string | null;
}

export function DataBeforeAfterExplorer({
  isAr,
  data,
  isLoading = false,
  error = null,
}: DataBeforeAfterExplorerProps) {
  const [activeTab, setActiveTab] = useState<ExplorerTab>("changed");
  const [search, setSearch] = useState("");
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortAsc, setSortAsc] = useState(true);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [hiddenCols, setHiddenCols] = useState<Set<string>>(new Set());
  const [selectedRowIdx, setSelectedRowIdx] = useState<number | null>(null);
  const [showColMenu, setShowColMenu] = useState(false);

  const allColumns = useMemo(() => {
    const keys = new Set<string>();
    for (const r of data.before_preview) Object.keys(r).forEach((k) => keys.add(k));
    for (const r of data.after_preview) Object.keys(r).forEach((k) => keys.add(k));
    return Array.from(keys);
  }, [data.before_preview, data.after_preview]);

  const visibleColumns = useMemo(
    () => allColumns.filter((c) => !hiddenCols.has(c)),
    [allColumns, hiddenCols],
  );

  const changedRecords = useMemo(() => {
    const maxLen = Math.max(data.before_preview.length, data.after_preview.length);
    const diffs: Array<{
      index: number;
      changeType: "modified" | "added" | "removed";
      beforeRow: Record<string, unknown> | null;
      afterRow: Record<string, unknown> | null;
      changedFields: string[];
    }> = [];
    for (let i = 0; i < maxLen; i += 1) {
      const b = data.before_preview[i] ?? null;
      const a = data.after_preview[i] ?? null;
      if (b && !a) {
        diffs.push({ index: i, changeType: "removed", beforeRow: b, afterRow: null, changedFields: Object.keys(b) });
      } else if (!b && a) {
        diffs.push({ index: i, changeType: "added", beforeRow: null, afterRow: a, changedFields: Object.keys(a) });
      } else if (b && a) {
        const changedFields = allColumns.filter((col) => JSON.stringify(b[col]) !== JSON.stringify(a[col]));
        if (changedFields.length > 0) {
          diffs.push({ index: i, changeType: "modified", beforeRow: b, afterRow: a, changedFields });
        }
      }
    }
    return diffs;
  }, [data.before_preview, data.after_preview, allColumns]);

  const activeRows = useMemo<Array<Record<string, unknown>>>(() => {
    if (activeTab === "original") return data.before_preview;
    if (activeTab === "processed") return data.after_preview;
    if (activeTab === "changed") {
      return changedRecords.map((d) => ({
        __changeType: d.changeType,
        __changedFields: d.changedFields,
        ...(d.afterRow ?? d.beforeRow ?? {}),
      }));
    }
    return [];
  }, [activeTab, data.before_preview, data.after_preview, changedRecords]);

  const filteredAndSortedRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    let rows = activeRows;
    if (q) {
      rows = rows.filter((r) =>
        visibleColumns.some((c) => String(r[c] ?? "").toLowerCase().includes(q)),
      );
    }
    if (sortCol) {
      rows = [...rows].sort((a, b) => {
        const av = String(a[sortCol] ?? "");
        const bv = String(b[sortCol] ?? "");
        return sortAsc ? av.localeCompare(bv) : bv.localeCompare(av);
      });
    }
    return rows;
  }, [activeRows, search, visibleColumns, sortCol, sortAsc]);

  const totalPages = Math.max(1, Math.ceil(filteredAndSortedRows.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pagedRows = filteredAndSortedRows.slice((safePage - 1) * pageSize, safePage * pageSize);

  const toggleColumn = (col: string) => {
    setHiddenCols((prev) => {
      const next = new Set(prev);
      if (next.has(col)) next.delete(col);
      else next.add(col);
      return next;
    });
  };

  if (isLoading) {
    return (
      <div className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-muted-foreground)]">
        {isAr ? "جارٍ تحميل مقارنة البيانات..." : "Loading Before/After comparison..."}
      </div>
    );
  }

  if (error) {
    return (
      <div role="alert" className="rounded border border-[var(--color-destructive)]/30 bg-[var(--color-destructive-soft)] p-3 text-xs text-[var(--color-destructive)]">
        {error}
      </div>
    );
  }

  return (
    <div
      data-testid="data-before-after-explorer"
      className="space-y-3 rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-[var(--color-foreground-heading)]">
            {isAr ? "مستكشف مقارنة البيانات (قبل وبعد)" : "Data Before & After Explorer"}
          </span>
          <Badge tone="neutral">
            v{data.source_version_number}
            {data.target_version_number ? ` → v${data.target_version_number}` : ""}
          </Badge>
          <Badge tone="positive">
            {data.rows_before} → {data.rows_after} {isAr ? "صف" : "rows"}
          </Badge>
        </div>
        <span className="text-[11px] text-[var(--color-muted-foreground)]">
          {changedRecords.length} {isAr ? "سجل متغير في المعاينة" : "changed record(s) in preview"}
        </span>
      </div>

      {/* 5 Required Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-[var(--color-border)] pb-2" role="tablist">
        {(
          [
            { id: "original", ar: "البيانات الأصلية", en: "Original Data" },
            { id: "processed", ar: "البيانات المعالجة", en: "Processed Data" },
            { id: "changed", ar: `السجلات المتغيرة (${changedRecords.length})`, en: `Changed Records (${changedRecords.length})` },
            { id: "details", ar: "تفاصيل العملية", en: "Operation Details" },
            { id: "summary", ar: "ملخص التنفيذ", en: "Execution Summary" },
          ] as Array<{ id: ExplorerTab; ar: string; en: string }>
        ).map((tab) => (
          <Button
            key={tab.id}
            type="button"
            size="sm"
            variant={activeTab === tab.id ? "primary" : "ghost"}
            onClick={() => {
              setActiveTab(tab.id);
              setPage(1);
              setSelectedRowIdx(null);
            }}
            data-testid={`explorer-tab-${tab.id}`}
          >
            {isAr ? tab.ar : tab.en}
          </Button>
        ))}
      </div>

      {(activeTab === "original" || activeTab === "processed" || activeTab === "changed") && (
        <div className="space-y-2">
          {/* Search + Column Visibility */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="relative flex-1 min-w-[180px]">
              <Search className="pointer-events-none absolute start-2.5 top-2 h-3.5 w-3.5 text-[var(--color-muted-foreground)]" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder={isAr ? "بحث في الصفوف..." : "Search rows..."}
                className="w-full rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)] py-1 ps-8 pe-2 text-xs"
                data-testid="explorer-search-input"
              />
            </div>
            <div className="relative">
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setShowColMenu((v) => !v)}
              >
                <Columns className="h-3.5 w-3.5" />
                <span>{isAr ? "الأعمدة" : "Columns"}</span>
              </Button>
              {showColMenu && (
                <div className="absolute end-0 z-20 mt-1 max-h-48 w-48 overflow-auto rounded border border-[var(--color-border)] bg-[var(--color-surface)] p-2 shadow-md">
                  {allColumns.map((col) => (
                    <label key={col} className="flex cursor-pointer items-center gap-1.5 py-0.5 text-[11px]">
                      <input
                        type="checkbox"
                        checked={!hiddenCols.has(col)}
                        onChange={() => toggleColumn(col)}
                      />
                      <span className="truncate">{col}</span>
                    </label>
                  ))}
                </div>
              )}
            </div>
          </div>

          {pagedRows.length === 0 ? (
            <div className="rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/50 p-4 text-center text-[var(--color-muted-foreground)]">
              {isAr ? "لا توجد سجلات مطابقة في المعاينة الحالية." : "No matching records in this preview."}
            </div>
          ) : (
            <div className="max-h-72 overflow-auto rounded border border-[var(--color-border)]">
              <table className="w-full border-collapse text-start text-[11px]">
                <thead className="sticky top-0 z-10 bg-[var(--color-surface-muted)] text-[var(--color-foreground-heading)]">
                  <tr>
                    {activeTab === "changed" && (
                      <th className="border-b border-[var(--color-border)] px-2 py-1.5 text-start font-semibold">
                        {isAr ? "الحالة" : "Change"}
                      </th>
                    )}
                    {visibleColumns.map((col) => (
                      <th
                        key={col}
                        className="border-b border-[var(--color-border)] px-2 py-1.5 text-start font-semibold whitespace-nowrap"
                      >
                        <button
                          type="button"
                          className="inline-flex items-center gap-1 hover:text-[var(--color-brand)]"
                          onClick={() => {
                            if (sortCol === col) setSortAsc((a) => !a);
                            else {
                              setSortCol(col);
                              setSortAsc(true);
                            }
                          }}
                        >
                          <span>{col}</span>
                          <ArrowUpDown className="h-3 w-3 opacity-60" />
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {pagedRows.map((row, idx) => {
                    const rowChange = row.__changeType as "modified" | "added" | "removed" | undefined;
                    const changedFields = (row.__changedFields as string[] | undefined) ?? [];
                    const isSelected = selectedRowIdx === idx;
                    return (
                      <tr
                        key={idx}
                        onClick={() => setSelectedRowIdx(isSelected ? null : idx)}
                        className={`cursor-pointer border-b border-[var(--color-border)]/60 ${
                          isSelected ? "bg-[var(--color-brand-soft)]/30" : "hover:bg-[var(--color-surface-muted)]/40"
                        }`}
                      >
                        {activeTab === "changed" && (
                          <td className="px-2 py-1 whitespace-nowrap">
                            <Badge
                              tone={
                                rowChange === "removed"
                                  ? "danger"
                                  : rowChange === "added"
                                    ? "positive"
                                    : "warning"
                              }
                            >
                              {rowChange ?? "modified"}
                            </Badge>
                          </td>
                        )}
                        {visibleColumns.map((col) => {
                          const isCellChanged = changedFields.includes(col);
                          return (
                            <td
                              key={col}
                              className={`px-2 py-1 whitespace-nowrap ${
                                isCellChanged
                                  ? "bg-amber-500/15 font-medium text-amber-800 dark:text-amber-200"
                                  : ""
                              }`}
                            >
                              {row[col] === null || row[col] === undefined ? "—" : String(row[col])}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* Pagination */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--color-muted-foreground)]">
            <span>
              {isAr
                ? `صفحة ${safePage} من ${totalPages} (${filteredAndSortedRows.length} سجل)`
                : `Page ${safePage} of ${totalPages} (${filteredAndSortedRows.length} rows)`}
            </span>
            <div className="flex items-center gap-1.5">
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-1.5 py-0.5 text-[11px]"
              >
                <option value={5}>5</option>
                <option value={10}>10</option>
                <option value={25}>25</option>
              </select>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                {isAr ? "السابق" : "Prev"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              >
                {isAr ? "التالي" : "Next"}
              </Button>
            </div>
          </div>
        </div>
      )}

      {activeTab === "details" && (
        <div className="space-y-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-3 text-[11px]">
          <div>
            <strong>{isAr ? "العملية:" : "Operation:"}</strong> {data.operation_key} ({data.category})
          </div>
          <div>
            <strong>{isAr ? "الأعمدة المتأثرة:" : "Affected Columns:"}</strong>{" "}
            {data.affected_columns.join(", ") || "*"}
          </div>
          {data.parameters && Object.keys(data.parameters).length > 0 && (
            <StructuredOutputRenderer
              isAr={isAr}
              mode="input"
              testId="before-after-params-table"
              payload={data.parameters}
            />
          )}
          {data.warnings && data.warnings.length > 0 && (
            <div className="text-amber-700 dark:text-amber-300">
              {data.warnings.join(" • ")}
            </div>
          )}
        </div>
      )}

      {activeTab === "summary" && (
        <div className="grid gap-2 rounded border border-[var(--color-border)] bg-[var(--color-surface-muted)]/40 p-3 text-[11px] sm:grid-cols-2">
          <div>
            <strong>{isAr ? "الإصدار المصدر:" : "Source Version:"}</strong> v{data.source_version_number}
          </div>
          <div>
            <strong>{isAr ? "الإصدار الناتج:" : "Target Version:"}</strong>{" "}
            {data.target_version_number ? `v${data.target_version_number}` : isAr ? "معاينة (غير محفوظ)" : "Preview (uncommitted)"}
          </div>
          <div>
            <strong>{isAr ? "الصفوف قبل / بعد:" : "Rows Before / After:"}</strong> {data.rows_before} → {data.rows_after}
          </div>
          <div>
            <strong>{isAr ? "الصفوف المتأثرة:" : "Affected Rows:"}</strong> {data.affected_rows}
          </div>
        </div>
      )}
    </div>
  );
}
