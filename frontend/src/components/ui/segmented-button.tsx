import * as React from "react";
import { Check } from "lucide-react";

import { cn } from "@/lib/utils";

export interface SegmentedOption<T extends string> {
  value: T;
  label: React.ReactNode;
  icon?: React.ReactNode;
  /** Hide the text label below the `lg` breakpoint (icon-only on phones/tablets). Needs `ariaLabel`. */
  compact?: boolean;
  ariaLabel?: string;
  testId?: string;
  disabled?: boolean;
}

export interface SegmentedButtonProps<T extends string> {
  options: ReadonlyArray<SegmentedOption<T>>;
  value: T;
  onChange: (value: T) => void;
  /** Accessible name of the group. */
  label: string;
  size?: "sm" | "md";
  className?: string;
  testId?: string;
}

/**
 * Material 3 single-select segmented button. Renders a group of toggle buttons (aria-pressed);
 * the selected segment gets secondary-container colour and a check mark when it has no icon.
 */
export function SegmentedButton<T extends string>({
  options,
  value,
  onChange,
  label,
  size = "md",
  className,
  testId,
}: SegmentedButtonProps<T>) {
  return (
    <div
      role="group"
      aria-label={label}
      data-testid={testId}
      className={cn(
        "inline-flex items-stretch overflow-hidden rounded-[var(--md-sys-shape-full)] border border-[var(--md-sys-color-outline)]",
        size === "sm" ? "h-8" : "h-10",
        className,
      )}
    >
      {options.map((option, index) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={active}
            aria-label={option.ariaLabel}
            disabled={option.disabled}
            data-testid={option.testId}
            onClick={() => onChange(option.value)}
            className={cn(
              "md-state-layer inline-flex min-w-0 items-center justify-center gap-1.5 font-medium whitespace-nowrap",
              "focus-visible:-outline-offset-3 focus-visible:outline-3 focus-visible:outline-[var(--md-sys-color-secondary)]",
              "disabled:pointer-events-none disabled:text-[var(--md-sys-color-on-surface)]/38 [&_svg]:size-[18px] [&_svg]:shrink-0",
              size === "sm" ? "px-2.5 text-xs" : "px-4 text-sm",
              index > 0 && "border-s border-[var(--md-sys-color-outline)]",
              active
                ? "bg-[var(--md-sys-color-secondary-container)] text-[var(--md-sys-color-on-secondary-container)]"
                : "text-[var(--md-sys-color-on-surface)]",
            )}
          >
            {active && !option.icon ? <Check aria-hidden="true" /> : option.icon}
            <span className={option.compact ? "hidden lg:inline" : undefined}>{option.label}</span>
          </button>
        );
      })}
    </div>
  );
}
