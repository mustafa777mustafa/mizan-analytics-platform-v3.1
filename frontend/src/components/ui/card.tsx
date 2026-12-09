import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils";

/**
 * Material 3 card. `outlined` (default, matches the previous bordered card), `filled`, or `elevated`.
 * Medium/large shape (12–16px). Pass `interactive` for a clickable card with a state layer.
 */
const cardVariants = cva("rounded-[var(--md-sys-shape-large)] text-[var(--md-sys-color-on-surface)]", {
  variants: {
    variant: {
      outlined: "border border-[var(--md-sys-color-outline-variant)] bg-[var(--md-sys-color-surface)]",
      filled: "bg-[var(--md-sys-color-surface-container-highest)]",
      elevated: "md-elevation-1 bg-[var(--md-sys-color-surface-container-low)]",
    },
    interactive: {
      true: "md-state-layer cursor-pointer transition-shadow duration-[var(--md-sys-motion-duration-short3)] hover:md-elevation-1",
      false: "",
    },
  },
  defaultVariants: { variant: "outlined", interactive: false },
});

export interface CardProps extends React.HTMLAttributes<HTMLDivElement>, VariantProps<typeof cardVariants> {}

export function Card({ className, variant, interactive, ...props }: CardProps) {
  return <div className={cn(cardVariants({ variant, interactive }), className)} {...props} />;
}

export function CardHeader({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-5 pt-5 pb-3", className)} {...props} />;
}

export function CardTitle({ className, ...props }: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h2
      className={cn("md-title-medium text-[var(--md-sys-color-on-surface)]", className)}
      {...props}
    />
  );
}

export function CardDescription({ className, ...props }: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("md-body-medium text-[var(--md-sys-color-on-surface-variant)]", className)} {...props} />;
}

export function CardContent({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-5 pb-5", className)} {...props} />;
}
