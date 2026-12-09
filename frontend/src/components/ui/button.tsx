import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

/**
 * Material 3 common button. Pill shape, 40px tall (32px for `sm`), state layer + pressed bloom.
 * Variants: filled | tonal | outlined | text | elevated | danger.
 * Legacy names still work: primary = filled, secondary = outlined, ghost = text.
 */
export const buttonVariants = cva(
  [
    "md-state-layer inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap",
    "rounded-[var(--md-sys-shape-full)] font-medium tracking-[0.1px] select-none",
    "transition-[box-shadow,background-color,color,border-color] duration-[var(--md-sys-motion-duration-short3)] ease-[var(--md-sys-motion-easing-standard)]",
    "focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-[var(--md-sys-color-secondary)]",
    "disabled:pointer-events-none disabled:shadow-none aria-disabled:pointer-events-none",
    "[&_svg]:size-[18px] [&_svg]:shrink-0",
  ],
  {
    variants: {
      variant: {
        filled:
          "bg-[var(--md-sys-color-primary)] text-[var(--md-sys-color-on-primary)] hover:md-elevation-1 disabled:bg-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
        tonal:
          "bg-[var(--md-sys-color-secondary-container)] text-[var(--md-sys-color-on-secondary-container)] hover:md-elevation-1 disabled:bg-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
        outlined:
          "border border-[var(--md-sys-color-outline)] bg-transparent text-[var(--md-sys-color-primary)] focus-visible:border-[var(--md-sys-color-primary)] disabled:border-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
        text: "bg-transparent text-[var(--md-sys-color-primary)] disabled:text-[var(--md-sys-color-on-surface)]/38",
        elevated:
          "md-elevation-1 bg-[var(--md-sys-color-surface-container-low)] text-[var(--md-sys-color-primary)] hover:md-elevation-2 disabled:bg-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
        danger:
          "bg-[var(--md-sys-color-error)] text-[var(--md-sys-color-on-error)] hover:md-elevation-1 disabled:bg-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
        // Legacy aliases
        primary:
          "bg-[var(--md-sys-color-primary)] text-[var(--md-sys-color-on-primary)] hover:md-elevation-1 disabled:bg-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
        secondary:
          "border border-[var(--md-sys-color-outline)] bg-transparent text-[var(--md-sys-color-primary)] disabled:border-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
        ghost: "bg-transparent text-[var(--md-sys-color-primary)] disabled:text-[var(--md-sys-color-on-surface)]/38",
      },
      size: {
        sm: "h-8 px-3 text-xs [&_svg]:size-4",
        md: "h-10 px-6 text-sm has-[>svg]:ps-4",
        lg: "h-12 px-7 text-base",
      },
    },
    compoundVariants: [
      { variant: ["text", "ghost"], size: "md", class: "px-3 has-[>svg]:ps-3" },
      { variant: ["text", "ghost"], size: "sm", class: "px-2" },
    ],
    defaultVariants: {
      variant: "filled",
      size: "md",
    },
  },
);

export type ButtonVariant = NonNullable<VariantProps<typeof buttonVariants>["variant"]>;

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  ),
);
Button.displayName = "Button";
