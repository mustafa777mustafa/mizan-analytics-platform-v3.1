/**
 * Categorical series palette for native charts.
 *
 * Every color keeps >= 3:1 contrast (WCAG 1.4.11 non-text contrast) against both the light
 * surfaces (#ffffff / #f6faf8) and the dark surfaces (#121318 / #1e1f25), so the same series
 * colors work in light and dark themes. Verified in `charts.test.tsx`.
 */
export const CHART_PALETTE: readonly string[] = [
  "#2f6fdb", // blue
  "#d0532a", // vermilion
  "#1a8a6a", // green
  "#9b51c4", // purple
  "#b07a00", // ochre
  "#d1366f", // magenta
  "#0f8aa6", // teal
  "#6f7d1c", // olive
];

export function seriesColor(index: number): string {
  return CHART_PALETTE[((index % CHART_PALETTE.length) + CHART_PALETTE.length) % CHART_PALETTE.length];
}

function channel(v: number): number {
  const s = v / 255;
  return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
}

export function relativeLuminance(hex: string): number {
  const h = hex.replace("#", "");
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
