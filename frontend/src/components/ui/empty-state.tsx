import * as React from "react";

import { cn } from "@/lib/utils";

export interface EmptyStateProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "title"> {
  icon?: React.ReactNode;
  title: React.ReactNode;
  description?: React.ReactNode;
  /** Buttons (e.g. a filled primary action and a text secondary action). */
  actions?: React.ReactNode;
  /** `compact` for inside cards/tables; `default` for whole panels. */
  size?: "compact" | "default";
  /** Use role="alert" styling for error states. */
  tone?: "neutral" | "error";
}

/** Material 3 empty / zero / error state: tonal icon disc, headline, supporting text, actions. */
export function EmptyState({
  icon,
  title,
  description,
  actions,
  size = "default",
  tone = "neutral",
  className,
  ...props
}: EmptyStateProps) {
  return (
    <div
      role={tone === "error" ? "alert" : undefined}
      className={cn(
        "flex flex-col items-center text-center",
        size === "compact" ? "gap-2 px-4 py-6" : "gap-3 px-6 py-12",
        className,
      )}
      {...props}
    >
      {icon && (
        <span
          aria-hidden="true"
          className={cn(
            "inline-flex items-center justify-center rounded-[var(--md-sys-shape-full)] [&_svg]:shrink-0",
            size === "compact" ? "h-10 w-10 [&_svg]:size-5" : "mb-1 h-14 w-14 [&_svg]:size-7",
            tone === "error"
              ? "bg-[var(--md-sys-color-error-container)] text-[var(--md-sys-color-on-error-container)]"
              : "bg-[var(--md-sys-color-secondary-container)] text-[var(--md-sys-color-on-secondary-container)]",
          )}
        >
          {icon}
        </span>
      )}
      <p
        className={cn(
          "text-[var(--md-sys-color-on-surface)]",
          size === "compact" ? "md-title-small" : "md-title-medium",
        )}
      >
        {title}
      </p>
      {description && (
        <p className="md-body-medium max-w-prose text-[var(--md-sys-color-on-surface-variant)]">{description}</p>
      )}
      {actions && <div className="mt-2 flex flex-wrap items-center justify-center gap-2">{actions}</div>}
    </div>
  );
}
