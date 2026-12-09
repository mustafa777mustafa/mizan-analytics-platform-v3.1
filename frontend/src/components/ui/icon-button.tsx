import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

/**
 * Material 3 icon button (40px target, 24px icon). Always pass `aria-label`.
 * `selected` turns it into a toggle (sets aria-pressed) and switches to the selected colours.
 */
const iconButtonVariants = cva(
  [
    "md-state-layer inline-flex shrink-0 items-center justify-center rounded-[var(--md-sys-shape-full)]",
    "transition-colors duration-[var(--md-sys-motion-duration-short3)] ease-[var(--md-sys-motion-easing-standard)]",
    "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-[var(--md-sys-color-secondary)]",
    "disabled:pointer-events-none disabled:text-[var(--md-sys-color-on-surface)]/38",
    "[&_svg]:shrink-0",
  ],
  {
    variants: {
      variant: {
        standard: "text-[var(--md-sys-color-on-surface-variant)]",
        filled: "bg-[var(--md-sys-color-primary)] text-[var(--md-sys-color-on-primary)]",
        tonal: "bg-[var(--md-sys-color-secondary-container)] text-[var(--md-sys-color-on-secondary-container)]",
        outlined: "border border-[var(--md-sys-color-outline)] text-[var(--md-sys-color-on-surface-variant)]",
      },
      size: {
        sm: "h-8 w-8 [&_svg]:size-[18px]",
        md: "h-10 w-10 [&_svg]:size-6",
      },
      selected: {
        true: "",
        false: "",
      },
    },
    compoundVariants: [
      { variant: "standard", selected: true, class: "text-[var(--md-sys-color-primary)]" },
      { variant: "outlined", selected: true, class: "border-transparent bg-[var(--md-sys-color-inverse-surface)] text-[var(--md-sys-color-inverse-on-surface)]" },
      { variant: "tonal", selected: false, class: "bg-[var(--md-sys-color-surface-container-highest)] text-[var(--md-sys-color-on-surface-variant)]" },
    ],
    defaultVariants: { variant: "standard", size: "md" },
  },
);

export interface IconButtonProps
  extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "aria-label">,
    Omit<VariantProps<typeof iconButtonVariants>, "selected"> {
  "aria-label": string;
  /** When defined the button is a toggle: aria-pressed mirrors it. */
  selected?: boolean;
}

export const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(
  ({ className, variant, size, selected, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      aria-pressed={selected === undefined ? undefined : selected}
      className={cn(
        iconButtonVariants({ variant, size, selected: selected === undefined ? undefined : selected }),
        className,
      )}
      {...props}
    />
  ),
);
IconButton.displayName = "IconButton";
