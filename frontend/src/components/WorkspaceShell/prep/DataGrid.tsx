import { ChevronLeft, ChevronRight, TableProperties } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/button";

export interface DataGridRow {
  key: string;
  /** Original dataset row number shown in the sticky first column. */
  rowLabel?: number | string;
  values: Record<string, unknown>;
  /** Cells the operation detects / touches (highlighted). */
  highlighted?: string[];
  /** Cells with a problem (unparsable / failed / violating). */
  issues?: string[];
  /** Cells whose value changed: show new value plus the original. */
  changed?: string[];
  /** Original values keyed by column (used for changed cells). */
  original?: Record<string, unknown>;
  /** Columns created by the operation. */
  added?: string[];
}

export interface DataGridProps {
  columns: string[];
  rows: DataGridRow[];
  isAr: boolean;
  /** Total matching rows in the dataset (may exceed the sampled rows). */
  totalCount?: number;
  pageSize?: number;
  emptyTitle?: string;
  emptyHint?: string;
  caption?: string;
  testId?: string;
  /** Tailwind max-height class for the scroll box. */
  maxHeightClass?: string;
  activeColumn?: string | null;
  onColumnClick?: (column: string) => void;
}

export function formatCellValue(value: unknown, isAr: boolean): string {
  if (value === null || value === undefined) return isAr ? "فارغ" : "null";
  if (typeof value === "number") {
    return Number.isInteger(value) ? String(value) : String(Math.round(value * 10000) / 10000);
  }
  if (typeof value === "boolean") return value ? (isAr ? "صحيح" : "true") : isAr ? "خطأ" : "false";
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map((v) => formatCellValue(v, isAr)).join(", ");
  return String(value);
}

function isNullish(value: unknown): boolean {
  return value === null || value === undefined;
}

/**
 * Reusable bounded data grid for the Data Preparation Center.
 * Sticky header + sticky row-number column, independent horizontal & vertical scrolling inside its
 * own box, pagination, highlighted / changed / issue cells, and a clear empty state.
 */
export function DataGrid({
  columns,
  rows,
  isAr,
  totalCount,
  pageSize = 25,
  emptyTitle,
  emptyHint,
  caption,
  testId = "prep-data-grid",
  maxHeightClass = "max-h-[22rem]",
  activeColumn = null,
  onColumnClick,
}: DataGridProps) {
  const [page, setPage] = useState(0);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));

  useEffect(() => {
    setPage(0);
  }, [rows, pageSize]);

  const pageRows = useMemo(
    () => rows.slice(page * pageSize, page * pageSize + pageSize),
    [rows, page, pageSize],
  );

  if (rows.length === 0 || columns.length === 0) {
    return (
      <div
        data-testid={`${testId}-empty`}
        className="flex flex-col items-center justify-center gap-1.5 rounded-[var(--radius-panel)] border border-dashed border-[var(--color-border)] bg-[var(--color-surface-muted)] px-4 py-8 text-center"
      >
        <TableProperties className="h-6 w-6 text-[var(--color-muted-foreground)]" aria-hidden="true" />
        <p className="text-sm font-medium text-[var(--color-foreground)]">
          {emptyTitle ?? (isAr ? "لا توجد صفوف لعرضها" : "No rows to display")}
        </p>
        {emptyHint && <p className="max-w-md text-xs text-[var(--color-muted-foreground)]">{emptyHint}</p>}
      </div>
    );
  }

  const first = page * pageSize + 1;
  const last = Math.min(rows.length, (page + 1) * pageSize);
  const total = totalCount ?? rows.length;

  return (
    <div className="min-w-0 space-y-2" data-testid={testId}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--color-muted-foreground)]">
        <span data-testid={`${testId}-count`}>
          {isAr
            ? `عرض ${first}–${last} من ${rows.length} صف${total > rows.length ? ` (الإجمالي ${total})` : ""}`
            : `Showing ${first}–${last} of ${rows.length} row(s)${total > rows.length ? ` (total ${total})` : ""}`}
        </span>
        {caption && <span>{caption}</span>}
      </div>
      <div
        role="region"
        aria-label={caption ?? (isAr ? "جدول البيانات" : "Data table")}
        tabIndex={0}
        className={`relative w-full max-w-full overflow-auto rounded-[var(--radius-control)] border border-[var(--color-border)] bg-[var(--color-surface)] ${maxHeightClass}`}
      >
        <table className="min-w-full border-separate border-spacing-0 text-xs">
          <thead>
            <tr>
              <th
                scope="col"
                className="sticky top-0 start-0 z-20 border-b border-e border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1.5 text-start font-semibold text-[var(--color-muted-foreground)]"
              >
                #
              </th>
              {columns.map((col) => (
                <th
                  key={col}
                  scope="col"
                  className={`sticky top-0 z-10 border-b border-[var(--color-border)] px-2 py-1.5 text-start font-semibold whitespace-nowrap ${
                    activeColumn === col
                      ? "bg-[var(--color-warning-soft)] text-[var(--color-foreground)]"
                      : "bg-[var(--color-surface-muted)] text-[var(--color-foreground)]"
                  }`}
                >
                  {onColumnClick ? (
                    <button
                      type="button"
                      className="underline-offset-2 hover:underline"
                      onClick={() => onColumnClick(col)}
                    >
                      {col}
                    </button>
                  ) : (
                    col
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pageRows.map((row) => (
              <tr key={row.key} data-testid="prep-grid-row">
                <th
                  scope="row"
                  className="sticky start-0 z-[5] border-b border-e border-[var(--color-border)] bg-[var(--color-surface-muted)] px-2 py-1 text-start font-mono font-normal text-[var(--color-muted-foreground)]"
                >
                  {row.rowLabel ?? ""}
                </th>
                {columns.map((col) => {
                  const value = row.values[col];
                  const isChanged = row.changed?.includes(col) ?? false;
                  const isIssue = row.issues?.includes(col) ?? false;
                  const isHighlighted = row.highlighted?.includes(col) ?? false;
                  const isAdded = row.added?.includes(col) ?? false;
                  const tone = isIssue
                    ? "bg-[var(--color-destructive-soft)]"
                    : isChanged || isAdded
                      ? "bg-[var(--color-positive-soft)]"
                      : isHighlighted
                        ? "bg-[var(--color-warning-soft)]"
                        : "";
                  const marker = isIssue
                    ? "issue"
                    : isChanged
                      ? "changed"
                      : isAdded
                        ? "added"
                        : isHighlighted
                          ? "affected"
                          : undefined;
                  const text = formatCellValue(value, isAr);
                  return (
                    <td
                      key={col}
                      data-cell-state={marker}
                      className={`border-b border-[var(--color-border)] px-2 py-1 align-top ${tone}`}
                    >
                      <div className="max-w-[16rem] truncate" title={text}>
                        {isChanged ? (
                          <span className="flex flex-col gap-0.5">
                            <span className="font-semibold text-[var(--color-foreground)]">{text}</span>
                            <span className="text-[10px] text-[var(--color-muted-foreground)] line-through">
                              {formatCellValue(row.original?.[col], isAr)}
                            </span>
                          </span>
                        ) : (
                          <span
                            className={
                              isNullish(value)
                                ? "italic text-[var(--color-muted-foreground)]"
                                : "text-[var(--color-foreground)]"
                            }
                          >
                            {text}
                          </span>
                        )}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pageCount > 1 && (
        <div className="flex items-center justify-end gap-2 text-xs">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={page === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            aria-label={isAr ? "الصفحة السابقة" : "Previous page"}
            data-testid={`${testId}-prev`}
          >
            {isAr ? <ChevronRight /> : <ChevronLeft />}
          </Button>
          <span>
            {isAr ? `صفحة ${page + 1} من ${pageCount}` : `Page ${page + 1} of ${pageCount}`}
          </span>
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={page >= pageCount - 1}
            onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
            aria-label={isAr ? "الصفحة التالية" : "Next page"}
            data-testid={`${testId}-next`}
          >
            {isAr ? <ChevronLeft /> : <ChevronRight />}
          </Button>
        </div>
      )}
    </div>
  );
}
