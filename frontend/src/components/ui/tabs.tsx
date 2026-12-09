import * as React from "react";

import { cn } from "@/lib/utils";

export interface TabItem<T extends string> {
  value: T;
  label: React.ReactNode;
  icon?: React.ReactNode;
  /** Small count/status shown after the label. */
  badge?: React.ReactNode;
  disabled?: boolean;
  testId?: string;
}

export interface TabsProps<T extends string> {
  items: ReadonlyArray<TabItem<T>>;
  value: T;
  onChange: (value: T) => void;
  /** Accessible name for the tab list. */
  label: string;
  /** Prefix for tab/panel ids; pair with <TabPanel idBase=...>. */
  idBase: string;
  /** `primary`: icon over label + rounded indicator under the content. `secondary`: full-width thin indicator. */
  variant?: "primary" | "secondary";
  /** Stretch tabs to fill the row (fixed tabs) instead of scrolling. */
  fullWidth?: boolean;
  className?: string;
  testId?: string;
}

export const tabId = (idBase: string, value: string) => `${idBase}-tab-${value}`;
export const tabPanelId = (idBase: string, value: string) => `${idBase}-panel-${value}`;

function isRtl(el: HTMLElement | null): boolean {
  if (!el) return false;
  const computed = typeof window !== "undefined" ? window.getComputedStyle(el).direction : "";
  if (computed === "rtl" || computed === "ltr") return computed === "rtl";
  return el.closest("[dir]")?.getAttribute("dir") === "rtl";
}

/**
 * Material 3 tabs (WAI-ARIA tabs pattern, automatic activation).
 * Arrow keys move between tabs and follow reading direction (ArrowLeft = next in RTL); Home/End jump.
 * Only the selected tab is in the tab order (roving tabindex). Scrolls horizontally on narrow screens.
 */
export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  idBase,
  variant = "primary",
  fullWidth = false,
  className,
  testId,
}: TabsProps<T>) {
  const listRef = React.useRef<HTMLDivElement>(null);

  const focusTab = (next: T) => {
    onChange(next);
    const el = listRef.current?.querySelector<HTMLButtonElement>(`#${CSS.escape(tabId(idBase, next))}`);
    el?.focus();
  };

  const onKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const enabled = items.filter((item) => !item.disabled);
    if (enabled.length === 0) return;
    const current = Math.max(
      0,
      enabled.findIndex((item) => item.value === value),
    );
    const rtl = isRtl(listRef.current);
    let nextIndex: number | null = null;
    switch (event.key) {
      case "ArrowRight":
        nextIndex = rtl ? current - 1 : current + 1;
        break;
      case "ArrowLeft":
        nextIndex = rtl ? current + 1 : current - 1;
        break;
      case "Home":
        nextIndex = 0;
        break;
      case "End":
        nextIndex = enabled.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    const wrapped = (nextIndex + enabled.length) % enabled.length;
    focusTab(enabled[wrapped].value);
  };

  return (
    <div
      ref={listRef}
      role="tablist"
      aria-label={label}
      data-testid={testId}
      onKeyDown={onKeyDown}
      className={cn(
        "relative flex max-w-full overflow-x-auto border-b border-[var(--md-sys-color-surface-container-highest)] [scrollbar-width:none]",
        className,
      )}
    >
      {items.map((item) => {
        const selected = item.value === value;
        return (
          <button
            key={item.value}
            id={tabId(idBase, item.value)}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={tabPanelId(idBase, item.value)}
            tabIndex={selected ? 0 : -1}
            disabled={item.disabled}
            data-testid={item.testId}
            onClick={() => onChange(item.value)}
            className={cn(
              "md-state-layer relative inline-flex shrink-0 items-center justify-center px-4 text-sm font-medium whitespace-nowrap",
              "focus-visible:-outline-offset-3 focus-visible:outline-3 focus-visible:outline-[var(--md-sys-color-secondary)]",
              "disabled:pointer-events-none disabled:opacity-40 [&_svg]:size-5 [&_svg]:shrink-0",
              fullWidth && "flex-1",
              variant === "primary" && item.icon ? "h-16" : "h-12",
              selected
                ? variant === "primary"
                  ? "text-[var(--md-sys-color-primary)]"
                  : "text-[var(--md-sys-color-on-surface)]"
                : "text-[var(--md-sys-color-on-surface-variant)] hover:text-[var(--md-sys-color-on-surface)]",
            )}
          >
            <span className="relative inline-flex h-full flex-col items-center justify-center gap-1">
              {variant === "primary" ? item.icon : null}
              <span className="inline-flex items-center gap-2">
                {variant === "secondary" ? item.icon : null}
                {item.label}
                {item.badge}
              </span>
              {variant === "primary" && (
                <span
                  aria-hidden="true"
                  className={cn(
                    "absolute inset-x-0 bottom-0 mx-auto h-[3px] min-w-6 rounded-t-[3px] bg-[var(--md-sys-color-primary)] transition-opacity duration-[var(--md-sys-motion-duration-short4)] motion-reduce:transition-none",
                    selected ? "opacity-100" : "opacity-0",
                  )}
                />
              )}
            </span>
            {variant === "secondary" && (
              <span
                aria-hidden="true"
                className={cn(
                  "absolute inset-x-0 bottom-0 h-0.5 bg-[var(--md-sys-color-primary)] transition-opacity duration-[var(--md-sys-motion-duration-short4)] motion-reduce:transition-none",
                  selected ? "opacity-100" : "opacity-0",
                )}
              />
            )}
          </button>
        );
      })}
    </div>
  );
}

export interface TabPanelProps extends React.HTMLAttributes<HTMLDivElement> {
  idBase: string;
  value: string;
  /** The currently selected tab; the panel renders only when it matches. */
  selected: string;
}

export function TabPanel({ idBase, value, selected, className, children, ...props }: TabPanelProps) {
  if (value !== selected) return null;
  return (
    <div
      role="tabpanel"
      id={tabPanelId(idBase, value)}
      aria-labelledby={tabId(idBase, value)}
      tabIndex={0}
      className={cn("focus-visible:outline-offset-4", className)}
      {...props}
    >
      {children}
    </div>
  );
}
