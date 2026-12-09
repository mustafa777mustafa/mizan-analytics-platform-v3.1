import { History, Trash2 } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  deletePreprocessingHistoryEntry,
  type PreprocessingOperationLogItem,
  type PreprocessingOperationSpec,
} from "@/services/preprocessingClient";

interface PrepHistoryListProps {
  isAr: boolean;
  history: PreprocessingOperationLogItem[];
  catalog: PreprocessingOperationSpec[];
  canMutate: boolean;
  csrfToken: string;
  selectedId: string | null;
  onSelect: (item: PreprocessingOperationLogItem) => void;
  onDeleted: (id: string) => Promise<void> | void;
  limit?: number;
}

/** Auditable preprocessing history with select (before/after) and delete-with-confirmation. */
export function PrepHistoryList({
  isAr,
  history,
  catalog,
  canMutate,
  csrfToken,
  selectedId,
  onSelect,
  onDeleted,
  limit = 10,
}: PrepHistoryListProps) {
  const [pending, setPending] = useState<PreprocessingOperationLogItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const titleFor = (key: string) => {
    const spec = catalog.find((c) => c.key === key);
    return spec ? (isAr ? spec.title_ar : spec.title_en) : key;
  };

  const confirmDelete = async () => {
    if (!pending) return;
    setBusy(true);
    setError(null);
    try {
      await deletePreprocessingHistoryEntry(pending.id, csrfToken);
      const id = pending.id;
      setPending(null);
      await onDeleted(id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (history.length === 0) {
    return (
      <p className="text-xs text-[var(--color-muted-foreground)]" data-testid="preproc-history-empty">
        {isAr ? "لا توجد عمليات تجهيز منفذة بعد." : "No preparation operations have been executed yet."}
      </p>
    );
  }

  return (
    <div className="space-y-1.5" data-testid="preproc-history-list">
      <h4 className="flex items-center gap-1.5 text-xs font-semibold text-[var(--color-foreground)]">
        <History className="h-3.5 w-3.5" aria-hidden="true" />
        {isAr ? "سجل عمليات التجهيز" : "Preprocessing execution history"}
      </h4>
      <ul className="space-y-1">
        {history.slice(0, limit).map((item) => (
          <li
            key={item.id}
            className={`flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-control)] border px-3 py-1.5 text-xs ${
              selectedId === item.id
                ? "border-[var(--color-primary)] bg-[var(--color-surface)]"
                : "border-[var(--color-border)] bg-[var(--color-surface-muted)]"
            }`}
          >
            <button
              type="button"
              className="min-w-0 flex-1 text-start"
              onClick={() => onSelect(item)}
              data-testid={`preproc-history-item-${item.id}`}
            >
              <span className="font-medium text-[var(--color-foreground)]">{titleFor(item.operation_key)}</span>
              <span className="ms-2 font-mono text-[var(--color-muted-foreground)]">
                v{item.source_version_number} → v{item.target_version_number}
              </span>
              <span className="ms-2 text-[var(--color-muted-foreground)]">
                {item.affected_rows} {isAr ? "صف" : "rows"} • {item.affected_columns.join(", ") || "*"}
              </span>
            </button>
            {canMutate && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label={isAr ? "حذف السجل" : "Delete entry"}
                onClick={() => {
                  setError(null);
                  setPending(item);
                }}
                data-testid={`preproc-history-delete-${item.id}`}
              >
                <Trash2 />
              </Button>
            )}
          </li>
        ))}
      </ul>
      <ConfirmDialog
        open={pending !== null}
        isAr={isAr}
        title={
          isAr
            ? `حذف سجل «${pending ? titleFor(pending.operation_key) : ""}»؟`
            : `Delete the "${pending ? titleFor(pending.operation_key) : ""}" entry?`
        }
        description={
          isAr
            ? "سيُحذف سجل نتيجة التجهيز هذا نهائياً من السجل. إصدارات البيانات نفسها لا تُحذف وتبقى قابلة للاستخدام، وتُسجَّل عملية الحذف في سجل التدقيق."
            : "This preparation result entry is permanently removed from the history. The dataset versions themselves are not deleted, and the deletion is recorded in the audit log."
        }
        confirmLabel={isAr ? "حذف السجل" : "Delete entry"}
        busy={busy}
        error={error}
        onConfirm={() => void confirmDelete()}
        onCancel={() => setPending(null)}
        testId="preproc-history-delete-confirm"
      />
    </div>
  );
}
