import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

/**
 * Small M3 status pill (label-medium, full shape). Tones: neutral | positive | warning | danger | info.
 * For an interactive filter/assist chip use <Chip> from this file.
 */
const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-[var(--md-sys-shape-full)] px-2.5 py-0.5 text-xs leading-4 font-medium [&_svg]:size-3.5 [&_svg]:shrink-0",
  {
    variants: {
      tone: {
        neutral: "bg-[var(--md-sys-color-surface-container-highest)] text-[var(--md-sys-color-on-surface-variant)]",
        positive: "bg-[var(--md-sys-color-success-container)] text-[var(--md-sys-color-on-success-container)]",
        warning: "bg-[var(--md-sys-color-warning-container)] text-[var(--md-sys-color-on-warning-container)]",
        danger: "bg-[var(--md-sys-color-error-container)] text-[var(--md-sys-color-on-error-container)]",
        info: "bg-[var(--md-sys-color-primary-container)] text-[var(--md-sys-color-on-primary-container)]",
      },
    },
    defaultVariants: {
      tone: "neutral",
    },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}

export interface ChipProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  /** Filter chip when defined (toggle, aria-pressed); assist chip otherwise. */
  selected?: boolean;
  icon?: React.ReactNode;
}

/** M3 assist / filter chip: 32px, small shape, outlined until selected. */
export const Chip = React.forwardRef<HTMLButtonElement, ChipProps>(
  ({ className, selected, icon, children, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      aria-pressed={selected === undefined ? undefined : selected}
      className={cn(
        "md-state-layer inline-flex h-8 items-center gap-2 rounded-[var(--md-sys-shape-small)] px-4 text-sm font-medium [&_svg]:size-[18px]",
        "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-[var(--md-sys-color-secondary)]",
        "disabled:pointer-events-none disabled:opacity-40",
        icon ? "ps-2" : "",
        selected
          ? "bg-[var(--md-sys-color-secondary-container)] text-[var(--md-sys-color-on-secondary-container)]"
          : "border border-[var(--md-sys-color-outline)] text-[var(--md-sys-color-on-surface-variant)]",
        className,
      )}
      {...props}
    >
      {icon}
      {children}
    </button>
  ),
);
Chip.displayName = "Chip";
