import * as React from "react";

import { cn } from "@/lib/utils";

type NativeInputProps = Omit<React.InputHTMLAttributes<HTMLInputElement>, "size" | "placeholder">;

export interface TextFieldProps extends NativeInputProps {
  /** Floating label (required for accessibility). */
  label: string;
  /** Helper text under the field; replaced by `error` when set. */
  supportingText?: React.ReactNode;
  /** Error message: turns the field red and sets aria-invalid. */
  error?: React.ReactNode;
  leadingIcon?: React.ReactNode;
  /** Icon button or suffix text at the end edge. */
  trailing?: React.ReactNode;
  /** Render a <textarea> instead of <input>. */
  multiline?: boolean;
  rows?: number;
  /** Placeholder shown only once the label has floated. */
  placeholder?: string;
  /** Classes for the outer wrapper (width, margins). */
  containerClassName?: string;
}

/**
 * Material 3 outlined text field with a floating label, supporting text and error state.
 * The label notch is cut with the field's container colour: set `--md-text-field-container`
 * on an ancestor when the field sits on something other than the default surface.
 */
export const TextField = React.forwardRef<HTMLInputElement | HTMLTextAreaElement, TextFieldProps>(
  (
    {
      label,
      supportingText,
      error,
      leadingIcon,
      trailing,
      multiline = false,
      rows = 3,
      id,
      className,
      containerClassName,
      disabled,
      placeholder,
      required,
      ...props
    },
    ref,
  ) => {
    const autoId = React.useId();
    const fieldId = id ?? autoId;
    const helpId = `${fieldId}-help`;
    const hasHelp = Boolean(error || supportingText);
    const invalid = Boolean(error);

    const fieldClass = cn(
      "peer block w-full min-w-0 rounded-[var(--md-sys-shape-extra-small)] border bg-transparent text-base text-[var(--md-sys-color-on-surface)] sm:text-sm",
      "border-[var(--md-sys-color-outline)] hover:border-[var(--md-sys-color-on-surface)]",
      "focus:border-[var(--md-sys-color-primary)] focus:shadow-[inset_0_0_0_1px_var(--md-sys-color-primary)] focus:outline-none",
      "placeholder:text-transparent focus:placeholder:text-[var(--md-sys-color-on-surface-variant)]",
      "disabled:cursor-not-allowed disabled:border-[var(--md-sys-color-on-surface)]/12 disabled:text-[var(--md-sys-color-on-surface)]/38",
      invalid &&
        "border-[var(--md-sys-color-error)] hover:border-[var(--md-sys-color-on-error-container)] focus:border-[var(--md-sys-color-error)] focus:shadow-[inset_0_0_0_1px_var(--md-sys-color-error)]",
      leadingIcon ? "ps-12" : "ps-4",
      trailing ? "pe-12" : "pe-4",
      multiline ? "min-h-14 resize-y py-4" : "h-14 py-0",
      className,
    );

    const shared = {
      id: fieldId,
      disabled,
      required,
      placeholder: placeholder ?? " ",
      "aria-invalid": invalid || undefined,
      "aria-describedby": hasHelp ? helpId : undefined,
    };

    return (
      <div
        className={cn("w-full min-w-0", containerClassName)}
      >
        <div className="relative">
          {leadingIcon && (
            <span className="pointer-events-none absolute start-3 top-4 flex text-[var(--md-sys-color-on-surface-variant)] [&_svg]:size-6">
              {leadingIcon}
            </span>
          )}
          {multiline ? (
            <textarea
              ref={ref as React.Ref<HTMLTextAreaElement>}
              rows={rows}
              className={fieldClass}
              {...shared}
              {...(props as React.TextareaHTMLAttributes<HTMLTextAreaElement>)}
            />
          ) : (
            <input ref={ref as React.Ref<HTMLInputElement>} className={fieldClass} {...shared} {...props} />
          )}
          <label
            htmlFor={fieldId}
            className={cn(
              "pointer-events-none absolute top-0 max-w-[calc(100%-2rem)] origin-[0] -translate-y-1/2 truncate rounded-[2px] bg-[var(--md-text-field-container,var(--md-sys-color-surface))] px-1 text-xs text-[var(--md-sys-color-on-surface-variant)] rtl:origin-[100%]",
              "transition-all duration-[var(--md-sys-motion-duration-short4)] ease-[var(--md-sys-motion-easing-standard)] motion-reduce:transition-none",
              leadingIcon ? "start-11" : "start-3",
              // Resting state: label sits inside the empty field.
              multiline
                ? "peer-placeholder-shown:top-7 peer-placeholder-shown:text-base peer-placeholder-shown:sm:text-sm"
                : "peer-placeholder-shown:top-1/2 peer-placeholder-shown:text-base peer-placeholder-shown:sm:text-sm",
              leadingIcon && "peer-placeholder-shown:start-12",
              "peer-focus:top-0 peer-focus:start-3 peer-focus:text-xs peer-focus:text-[var(--md-sys-color-primary)]",
              invalid && "text-[var(--md-sys-color-error)] peer-focus:text-[var(--md-sys-color-error)]",
              disabled && "text-[var(--md-sys-color-on-surface)]/38",
            )}
          >
            {label}
          </label>
          {trailing && (
            <span className="absolute end-1 top-2 flex items-center text-[var(--md-sys-color-on-surface-variant)]">
              {trailing}
            </span>
          )}
        </div>
        {hasHelp && (
          <p
            id={helpId}
            role={invalid ? "alert" : undefined}
            className={cn(
              "mt-1 px-4 text-xs",
              invalid ? "text-[var(--md-sys-color-error)]" : "text-[var(--md-sys-color-on-surface-variant)]",
            )}
          >
            {error || supportingText}
          </p>
        )}
      </div>
    );
  },
);
TextField.displayName = "TextField";
