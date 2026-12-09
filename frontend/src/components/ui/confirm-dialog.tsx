import { AlertTriangle, Loader2 } from "lucide-react";
import { useEffect, useId, useRef } from "react";

import { Button } from "@/components/ui/button";

export interface ConfirmDialogProps {
  open: boolean;
  isAr: boolean;
  /** What will happen, e.g. "حذف المشروع «Retail Demo»؟" */
  title: string;
  /** Consequences in plain words: what is removed and whether it can be undone. */
  description?: string;
  /** Verb that names the action, e.g. "حذف المشروع". Defaults to Delete. */
  confirmLabel?: string;
  cancelLabel?: string;
  /** Red confirm button; default true because this dialog mostly guards deletions. */
  destructive?: boolean;
  /** Disables both buttons and shows a spinner while the request runs. */
  busy?: boolean;
  /** Server error to show inside the dialog after a failed attempt. */
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
  testId?: string;
}

/**
 * Accessible confirmation dialog (Material 3 basic dialog) used before every destructive action.
 * Escape and the backdrop cancel; focus starts on Cancel so Enter never deletes by accident.
 */
export function ConfirmDialog({
  open,
  isAr,
  title,
  description,
  confirmLabel,
  cancelLabel,
  destructive = true,
  busy = false,
  error = null,
  onConfirm,
  onCancel,
  testId = "confirm-dialog",
}: ConfirmDialogProps) {
  const titleId = useId();
  const descId = useId();
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    cancelRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--md-sys-color-scrim)]/32 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onCancel();
      }}
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        data-testid={testId}
        dir={isAr ? "rtl" : "ltr"}
        className="md-enter md-elevation-3 flex w-full max-w-[560px] min-w-0 flex-col gap-4 rounded-[var(--md-sys-shape-extra-large)] bg-[var(--md-sys-color-surface-container-high)] p-6 text-[var(--md-sys-color-on-surface-variant)] sm:min-w-[280px]"
      >
        {destructive && (
          <span className="mx-auto inline-flex text-[var(--md-sys-color-secondary)]">
            <AlertTriangle className="h-6 w-6" aria-hidden="true" />
          </span>
        )}
        <div className={destructive ? "space-y-4 text-center" : "space-y-4"}>
          <h2 id={titleId} className="md-headline-small text-[var(--md-sys-color-on-surface)]">
            {title}
          </h2>
          {description && (
            <p id={descId} className="md-body-medium text-start text-[var(--md-sys-color-on-surface-variant)]">
              {description}
            </p>
          )}
        </div>

        {error && (
          <p
            role="alert"
            className="rounded-[var(--md-sys-shape-small)] bg-[var(--md-sys-color-error-container)] px-3 py-2 text-sm text-[var(--md-sys-color-on-error-container)]"
          >
            {error}
          </p>
        )}

        {/* M3 dialog actions: text buttons aligned to the end edge (right in LTR, left in RTL). */}
        <div className="flex flex-wrap justify-end gap-2 pt-2">
          <Button ref={cancelRef} variant="text" onClick={onCancel} disabled={busy} data-testid={`${testId}-cancel`}>
            {cancelLabel ?? (isAr ? "إلغاء" : "Cancel")}
          </Button>
          <Button
            variant="text"
            onClick={onConfirm}
            disabled={busy}
            className={destructive ? "text-[var(--md-sys-color-error)]" : undefined}
            data-testid={`${testId}-confirm`}
          >
            {busy && <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden="true" />}
            {confirmLabel ?? (isAr ? "حذف" : "Delete")}
          </Button>
        </div>
      </div>
    </div>
  );
}
