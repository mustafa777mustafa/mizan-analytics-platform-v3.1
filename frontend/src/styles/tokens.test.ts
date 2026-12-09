// @ts-expect-error -- @types/node is not installed; vitest runs in Node so the module exists.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Read from disk (vitest runs from the frontend root): `?raw` CSS imports come back empty under vitest.
const tokensCss: string = readFileSync("src/styles/tokens.css", "utf8");

/** WCAG 2.x relative luminance / contrast ratio. */
function luminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** Collect every `selector { --md-sys-color-*: #hex }` block of the token file. */
function colourBlocks(css: string): Map<string, Record<string, string>> {
  const blocks = new Map<string, Record<string, string>>();
  const blockRe = /([^{}]+)\{([^{}]*)\}/g;
  let match: RegExpExecArray | null;
  while ((match = blockRe.exec(css))) {
    const selector = match[1].replace(/\/\*[\s\S]*?\*\//g, "").trim();
    const roles: Record<string, string> = {};
    for (const decl of match[2].matchAll(/--md-sys-color-([a-z-]+):\s*(#[0-9a-f]{6})/gi)) {
      roles[decl[1]] = decl[2].toLowerCase();
    }
    if (Object.keys(roles).length > 0) blocks.set(selector, roles);
  }
  return blocks;
}

const TEXT_PAIRS: Array<[string, string]> = [
  ["on-surface", "surface"],
  ["on-surface", "surface-container-low"],
  ["on-surface", "surface-container-highest"],
  ["on-surface-variant", "surface"],
  ["on-surface-variant", "surface-container-low"],
  ["on-surface-variant", "surface-container-high"],
  ["on-surface-variant", "surface-container-highest"],
  ["primary", "surface"],
  ["primary", "surface-container-low"],
  ["primary", "surface-container-high"],
  ["on-primary", "primary"],
  ["on-primary-container", "primary-container"],
  ["primary", "primary-container"],
  ["on-secondary-container", "secondary-container"],
  ["on-tertiary-container", "tertiary-container"],
  ["tertiary", "tertiary-container"],
  ["error", "surface-container-low"],
  ["error", "error-container"],
  ["on-error", "error"],
  ["on-error-container", "error-container"],
  ["success", "surface-container-low"],
  ["success", "success-container"],
  ["warning", "surface-container-low"],
  ["warning", "warning-container"],
  ["inverse-on-surface", "inverse-surface"],
];

describe("Material 3 colour tokens", () => {
  const blocks = colourBlocks(tokensCss);

  it("defines light, dark and alternate-seed schemes", () => {
    const selectors = [...blocks.keys()];
    expect(selectors).toContain(":root");
    expect(selectors).toContain(".dark");
    expect(selectors.some((s) => s.includes('data-seed="brass"'))).toBe(true);
  });

  it("keeps every text role at or above WCAG AA (4.5:1) in every scheme", () => {
    const failures: string[] = [];
    for (const [selector, roles] of blocks) {
      for (const [fg, bg] of TEXT_PAIRS) {
        expect(roles[fg], `${selector} missing ${fg}`).toBeDefined();
        expect(roles[bg], `${selector} missing ${bg}`).toBeDefined();
        const ratio = contrast(roles[fg], roles[bg]);
        if (ratio < 4.5) failures.push(`${selector}: ${fg} on ${bg} = ${ratio.toFixed(2)}`);
      }
    }
    expect(failures).toEqual([]);
  });

  it("keeps legacy variable names mapped onto M3 roles", () => {
    for (const legacy of [
      "--color-background",
      "--color-surface",
      "--color-surface-muted",
      "--color-foreground",
      "--color-muted-foreground",
      "--color-primary",
      "--color-brand-soft",
      "--color-border",
      "--color-destructive-soft",
      "--radius-control",
      "--radius-pill",
    ]) {
      expect(tokensCss).toMatch(new RegExp(`${legacy}:\\s*var\\(--md-sys-`));
    }
  });
});
