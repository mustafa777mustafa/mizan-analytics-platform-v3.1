import { type ReactElement, useId, useMemo, useState } from "react";

import { CHART_TYPE_META, type NativeChartData } from "@/components/charts/chartSpec";
import { seriesColor } from "@/components/charts/palette";

export interface ChartRendererProps {
  data: NativeChartData;
  isAr: boolean;
  /** Overrides the data title (e.g. localized title) */
  title?: string;
  showLegend?: boolean;
  /** Draw value labels on marks (defaults to on when there are few marks) */
  showValues?: boolean;
  height?: number;
  testId?: string;
}

const W = 640;

function makeFormatter(isAr: boolean) {
  const nf = new Intl.NumberFormat(isAr ? "ar-SA-u-nu-latn" : "en-US", { maximumFractionDigits: 2 });
  const compact = new Intl.NumberFormat(isAr ? "ar-SA-u-nu-latn" : "en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  });
  return (v: number | null | undefined, short = false): string => {
    if (v === null || v === undefined || !Number.isFinite(v)) return "—";
    return short && Math.abs(v) >= 10_000 ? compact.format(v) : nf.format(v);
  };
}

function niceTicks(min: number, max: number, count = 5): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0];
  if (min === max) {
    const pad = min === 0 ? 1 : Math.abs(min) * 0.1;
    min -= pad;
    max += pad;
  }
  const span = max - min;
  const step0 = span / Math.max(1, count);
  const mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const err = step0 / mag;
  const step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag;
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = start; v <= end + step / 2; v += step) ticks.push(Math.round(v / step) * step);
  return ticks;
}

function truncate(label: string, max = 14): string {
  return label.length > max ? `${label.slice(0, max - 1)}…` : label;
}

interface MarkTooltip {
  x: number;
  y: number;
  text: string;
}

export function ChartRenderer({
  data,
  isAr,
  title,
  showLegend = true,
  showValues,
  height = 300,
  testId = "native-chart",
}: ChartRendererProps) {
  const uid = useId().replace(/:/g, "");
  const fmt = useMemo(() => makeFormatter(isAr), [isAr]);
  const [hover, setHover] = useState<MarkTooltip | null>(null);
  const H = height;
  const rtl = isAr;
  const mx = (x: number) => (rtl ? W - x : x);
  const ctype = data.chart_type;
  const meta = CHART_TYPE_META[ctype];
  const heading = title || (isAr ? data.title_ar || data.title : data.title) || (isAr ? "رسم بياني" : "Chart");
  const typeLabel = isAr ? meta.labelAr : meta.labelEn;
  const series = data.series ?? [];
  const categories = data.categories ?? [];
  const isEmpty =
    ctype === "scatter" ? !data.points?.length : ctype === "histogram" ? !data.bins?.length : !categories.length || !series.length;

  const ariaLabel = isAr
    ? `${heading} — رسم ${typeLabel}، ${ctype === "scatter" ? `${data.points.length} نقطة` : `${categories.length} فئة`}${series.length > 1 ? `، ${series.length} سلاسل` : ""}`
    : `${heading} — ${typeLabel} chart, ${ctype === "scatter" ? `${data.points.length} points` : `${categories.length} categories`}${series.length > 1 ? `, ${series.length} series` : ""}`;

  const multiSeries = series.length > 1 || ctype === "stacked_bar" || ctype === "grouped_bar";
  const legendItems: Array<{ name: string; color: string }> =
    ctype === "pie" || ctype === "donut"
      ? categories.map((c, i) => ({ name: c, color: seriesColor(i) }))
      : ctype === "scatter"
        ? series.map((s, i) => ({ name: s.name, color: seriesColor(i) }))
        : multiSeries
          ? series.map((s, i) => ({ name: s.name, color: seriesColor(i) }))
          : [];

  const valueLabels = showValues ?? (categories.length > 0 && categories.length * Math.max(1, series.length) <= 12);
  const marks: ReactElement[] = [];
  const axes: ReactElement[] = [];
  const tip = (x: number, y: number, text: string) => ({
    onMouseEnter: () => setHover({ x, y, text }),
    onMouseLeave: () => setHover(null),
    onFocus: () => setHover({ x, y, text }),
    onBlur: () => setHover(null),
  });

  // ------------------------------------------------------------------ pie / donut
  if (!isEmpty && (ctype === "pie" || ctype === "donut")) {
    const vals = series[0].values.map((v) => (v && v > 0 ? v : 0));
    const total = vals.reduce((a, b) => a + b, 0) || 1;
    const cx = W / 2;
    const cy = H / 2;
    const r = Math.min(H / 2 - 12, 140);
    const inner = ctype === "donut" ? r * 0.58 : 0;
    let angle = -Math.PI / 2;
    vals.forEach((v, i) => {
      const frac = v / total;
      const a0 = angle;
      const a1 = angle + frac * Math.PI * 2;
      angle = a1;
      if (frac <= 0) return;
      const dir = rtl ? -1 : 1;
      const p = (rad: number, rr: number) => [cx + dir * rr * Math.cos(rad), cy + rr * Math.sin(rad)];
      const large = a1 - a0 > Math.PI ? 1 : 0;
      const sweep = rtl ? 0 : 1;
      const [x0, y0] = p(a0, r);
      const [x1, y1] = p(a1 - (frac >= 1 ? 1e-4 : 0), r);
      let d = `M ${x0} ${y0} A ${r} ${r} 0 ${large} ${sweep} ${x1} ${y1}`;
      if (inner > 0) {
        const [x2, y2] = p(a1 - (frac >= 1 ? 1e-4 : 0), inner);
        const [x3, y3] = p(a0, inner);
        d += ` L ${x2} ${y2} A ${inner} ${inner} 0 ${large} ${sweep ^ 1} ${x3} ${y3} Z`;
      } else {
        d += ` L ${cx} ${cy} Z`;
      }
      const mid = (a0 + a1) / 2;
      const [lx, ly] = p(mid, inner > 0 ? (r + inner) / 2 : r * 0.62);
      const label = `${categories[i]}: ${fmt(series[0].values[i])} (${(frac * 100).toFixed(1)}%)`;
      marks.push(
        <path
          key={`s${i}`}
          d={d}
          data-mark="slice"
          fill={seriesColor(i)}
          stroke="var(--color-surface)"
          strokeWidth={1.5}
          tabIndex={0}
          aria-label={label}
          {...tip(lx, ly, label)}
        >
          <title>{label}</title>
        </path>,
      );
      if (frac >= 0.06) {
        marks.push(
          <text key={`l${i}`} x={lx} y={ly} textAnchor="middle" dominantBaseline="middle" fontSize={11} fill="#fff" pointerEvents="none" fontWeight={600}>
            {`${Math.round(frac * 100)}%`}
          </text>,
        );
      }
    });
    if (inner > 0) {
      marks.push(
        <text key="total" x={cx} y={cy} textAnchor="middle" dominantBaseline="middle" fontSize={14} fontWeight={700} fill="var(--color-foreground)">
          {fmt(series[0].values.reduce<number>((a, b) => a + (b ?? 0), 0), true)}
        </text>,
      );
    }
  }

  // ------------------------------------------------------------------ cartesian helpers
  // Horizontal bars carry category names on the value-axis side, so they need a wider gutter.
  const left = ctype === "horizontal_bar" ? 104 : 60;
  const right = 16;
  const top = 14;
  const bottom = 52;
  const plotW = W - left - right;
  const plotH = H - top - bottom;

  const drawValueAxis = (min: number, max: number, horizontal: boolean) => {
    const ticks = niceTicks(min, max);
    const lo = ticks[0];
    const hi = ticks[ticks.length - 1];
    const scale = horizontal
      ? (v: number) => left + ((v - lo) / (hi - lo || 1)) * plotW
      : (v: number) => top + plotH - ((v - lo) / (hi - lo || 1)) * plotH;
    ticks.forEach((t, i) => {
      if (horizontal) {
        const x = scale(t);
        axes.push(
          <g key={`vt${i}`}>
            <line x1={mx(x)} x2={mx(x)} y1={top} y2={top + plotH} stroke="var(--color-border)" strokeDasharray="3 3" />
            <text x={mx(x)} y={top + plotH + 14} textAnchor="middle" fontSize={10} fill="var(--color-muted-foreground)">
              {fmt(t, true)}
            </text>
          </g>,
        );
      } else {
        const y = scale(t);
        axes.push(
          <g key={`vt${i}`}>
            <line x1={mx(left)} x2={mx(left + plotW)} y1={y} y2={y} stroke="var(--color-border)" strokeDasharray="3 3" />
            <text x={mx(left - 6)} y={y} textAnchor={rtl ? "start" : "end"} dominantBaseline="middle" fontSize={10} fill="var(--color-muted-foreground)">
              {fmt(t, true)}
            </text>
          </g>,
        );
      }
    });
    return { scale, lo, hi };
  };

  const axisTitles = (xTitle: string, yTitle: string) => {
    axes.push(
      <text key="xt" x={W / 2} y={H - 6} textAnchor="middle" fontSize={11} fontWeight={600} fill="var(--color-foreground)">
        {xTitle}
      </text>,
      <text
        key="yt"
        x={0}
        y={0}
        transform={`translate(${mx(14)} ${top + plotH / 2}) rotate(${rtl ? 90 : -90})`}
        textAnchor="middle"
        fontSize={11}
        fontWeight={600}
        fill="var(--color-foreground)"
      >
        {yTitle}
      </text>,
    );
  };

  const yTitle = `${data.y_label}${data.unit ? ` (${data.unit})` : ""}`;

  // ------------------------------------------------------------------ category charts
  if (!isEmpty && ["bar", "horizontal_bar", "line", "area", "stacked_bar", "grouped_bar"].includes(ctype)) {
    const horizontal = ctype === "horizontal_bar";
    const stacked = ctype === "stacked_bar";
    let vmin = 0;
    let vmax = 0;
    categories.forEach((_, ci) => {
      if (stacked) {
        let pos = 0;
        let neg = 0;
        series.forEach((s) => {
          const v = s.values[ci] ?? 0;
          if (v >= 0) pos += v;
          else neg += v;
        });
        vmax = Math.max(vmax, pos);
        vmin = Math.min(vmin, neg);
      } else {
        series.forEach((s) => {
          const v = s.values[ci];
          if (v !== null && v !== undefined) {
            vmax = Math.max(vmax, v);
            vmin = Math.min(vmin, v);
          }
        });
      }
    });
    const { scale } = drawValueAxis(vmin, vmax, horizontal);
    const n = categories.length;
    const band = (horizontal ? plotH : plotW) / n;
    const catPos = (i: number) => (horizontal ? top : left) + band * i;
    const zero = scale(0);

    // category axis labels
    categories.forEach((c, i) => {
      const center = catPos(i) + band / 2;
      const showEvery = Math.ceil(n / (horizontal ? 14 : 12));
      if (i % showEvery !== 0) return;
      axes.push(
        horizontal ? (
          <text key={`ct${i}`} x={mx(left - 6)} y={center} textAnchor={rtl ? "start" : "end"} dominantBaseline="middle" fontSize={10} fill="var(--color-muted-foreground)">
            <title>{c}</title>
            {truncate(c, 14)}
          </text>
        ) : (
          <text key={`ct${i}`} x={mx(center)} y={top + plotH + 14} textAnchor="middle" fontSize={10} fill="var(--color-muted-foreground)">
            <title>{c}</title>
            {truncate(c, Math.max(4, Math.floor(band / 6)))}
          </text>
        ),
      );
    });
    axes.push(
      horizontal ? (
        <line key="base" x1={mx(zero)} x2={mx(zero)} y1={top} y2={top + plotH} stroke="var(--color-muted-foreground)" />
      ) : (
        <line key="base" x1={mx(left)} x2={mx(left + plotW)} y1={zero} y2={zero} stroke="var(--color-muted-foreground)" />
      ),
    );
    axisTitles(horizontal ? yTitle : data.x_label, horizontal ? data.x_label : yTitle);

    if (ctype === "line" || ctype === "area") {
      series.forEach((s, si) => {
        const color = seriesColor(si);
        const pts = s.values.map((v, ci) => (v === null || v === undefined ? null : ([catPos(ci) + band / 2, scale(v)] as [number, number])));
        const segments: Array<Array<[number, number]>> = [];
        let cur: Array<[number, number]> = [];
        pts.forEach((p) => {
          if (p) cur.push(p);
          else if (cur.length) {
            segments.push(cur);
            cur = [];
          }
        });
        if (cur.length) segments.push(cur);
        segments.forEach((seg, gi) => {
          const d = seg.map(([x, y], k) => `${k === 0 ? "M" : "L"} ${mx(x)} ${y}`).join(" ");
          if (ctype === "area") {
            const area = `${d} L ${mx(seg[seg.length - 1][0])} ${zero} L ${mx(seg[0][0])} ${zero} Z`;
            marks.push(<path key={`a${si}-${gi}`} d={area} data-mark="area" fill={color} fillOpacity={series.length > 1 ? 0.22 : 0.3} stroke="none" />);
          }
          marks.push(<path key={`l${si}-${gi}`} d={d} data-mark="line" fill="none" stroke={color} strokeWidth={2.25} strokeLinejoin="round" />);
        });
        pts.forEach((p, ci) => {
          if (!p) return;
          const label = `${categories[ci]} · ${s.name}: ${fmt(s.values[ci])}`;
          marks.push(
            <circle key={`p${si}-${ci}`} cx={mx(p[0])} cy={p[1]} r={n > 40 ? 2 : 3.5} data-mark="point" fill={color} stroke="var(--color-surface)" strokeWidth={1} tabIndex={0} aria-label={label} {...tip(mx(p[0]), p[1], label)}>
              <title>{label}</title>
            </circle>,
          );
          if (valueLabels && series.length === 1) {
            marks.push(
              <text key={`v${si}-${ci}`} x={mx(p[0])} y={p[1] - 8} textAnchor="middle" fontSize={10} fill="var(--color-foreground)" pointerEvents="none">
                {fmt(s.values[ci], true)}
              </text>,
            );
          }
        });
      });
    } else {
      const grouped = !stacked && series.length > 1;
      const pad = band * 0.18;
      const inner = band - pad * 2;
      const stackPos = categories.map(() => 0);
      const stackNeg = categories.map(() => 0);
      series.forEach((s, si) => {
        const color = seriesColor(si);
        s.values.forEach((raw, ci) => {
          const v = raw ?? 0;
          let a: number;
          let b: number;
          let off: number;
          let thick: number;
          if (stacked) {
            const baseVal = v >= 0 ? stackPos[ci] : stackNeg[ci];
            a = scale(baseVal);
            b = scale(baseVal + v);
            if (v >= 0) stackPos[ci] += v;
            else stackNeg[ci] += v;
            off = pad;
            thick = inner;
          } else if (grouped) {
            thick = inner / series.length;
            off = pad + thick * si;
            a = zero;
            b = scale(v);
          } else {
            a = zero;
            b = scale(v);
            off = pad;
            thick = inner;
          }
          const label = `${categories[ci]}${series.length > 1 ? ` · ${s.name}` : ""}: ${fmt(raw)}`;
          let rx: number;
          let ry: number;
          let rw: number;
          let rh: number;
          if (horizontal) {
            const x0 = Math.min(a, b);
            rw = Math.abs(b - a);
            rh = thick;
            ry = catPos(ci) + off;
            rx = rtl ? W - x0 - rw : x0;
          } else {
            const x0 = catPos(ci) + off;
            rw = thick;
            rh = Math.abs(b - a);
            ry = Math.min(a, b);
            rx = rtl ? W - x0 - rw : x0;
          }
          marks.push(
            <rect key={`b${si}-${ci}`} x={rx} y={ry} width={Math.max(0, rw)} height={Math.max(0, rh)} rx={2} data-mark="bar" fill={color} tabIndex={0} aria-label={label} {...tip(rx + rw / 2, ry, label)}>
              <title>{label}</title>
            </rect>,
          );
          if (valueLabels && !stacked && raw !== null) {
            marks.push(
              horizontal ? (
                <text key={`v${si}-${ci}`} x={rtl ? rx - 4 : rx + rw + 4} y={ry + rh / 2} textAnchor={rtl ? "end" : "start"} dominantBaseline="middle" fontSize={10} fill="var(--color-foreground)" pointerEvents="none">
                  {fmt(raw, true)}
                </text>
              ) : (
                <text key={`v${si}-${ci}`} x={rx + rw / 2} y={v >= 0 ? ry - 4 : ry + rh + 11} textAnchor="middle" fontSize={10} fill="var(--color-foreground)" pointerEvents="none">
                  {fmt(raw, true)}
                </text>
              ),
            );
          }
        });
      });
    }
  }

  // ------------------------------------------------------------------ histogram
  if (!isEmpty && ctype === "histogram") {
    const bins = data.bins;
    const maxCount = Math.max(...bins.map((b) => b.count), 1);
    const { scale } = drawValueAxis(0, maxCount, false);
    const xmin = bins[0].start;
    const xmax = bins[bins.length - 1].end;
    const xs = (v: number) => left + ((v - xmin) / (xmax - xmin || 1)) * plotW;
    niceTicks(xmin, xmax, 6)
      .filter((t) => t >= xmin && t <= xmax)
      .forEach((t, i) =>
        axes.push(
          <text key={`ht${i}`} x={mx(xs(t))} y={top + plotH + 14} textAnchor="middle" fontSize={10} fill="var(--color-muted-foreground)">
            {fmt(t, true)}
          </text>,
        ),
      );
    axes.push(<line key="base" x1={mx(left)} x2={mx(left + plotW)} y1={scale(0)} y2={scale(0)} stroke="var(--color-muted-foreground)" />);
    axisTitles(data.x_label, data.y_label);
    bins.forEach((b, i) => {
      const x0 = xs(b.start);
      const w = Math.max(0, xs(b.end) - x0 - 1);
      const y = scale(b.count);
      const h = scale(0) - y;
      const rx = rtl ? W - x0 - w : x0;
      const label = `${fmt(b.start)} – ${fmt(b.end)}: ${b.count}`;
      marks.push(
        <rect key={`h${i}`} x={rx} y={y} width={w} height={Math.max(0, h)} data-mark="bin" fill={seriesColor(0)} tabIndex={0} aria-label={label} {...tip(rx + w / 2, y, label)}>
          <title>{label}</title>
        </rect>,
      );
      if (bins.length <= 12 && b.count > 0) {
        marks.push(
          <text key={`hv${i}`} x={rx + w / 2} y={y - 4} textAnchor="middle" fontSize={10} fill="var(--color-foreground)" pointerEvents="none">
            {b.count}
          </text>,
        );
      }
    });
  }

  // ------------------------------------------------------------------ scatter
  if (!isEmpty && ctype === "scatter") {
    const pts = data.points;
    const xsVals = pts.map((p) => p.x);
    const ysVals = pts.map((p) => p.y);
    const { scale: ys } = drawValueAxis(Math.min(...ysVals), Math.max(...ysVals), false);
    const xt = niceTicks(Math.min(...xsVals), Math.max(...xsVals), 6);
    const xlo = xt[0];
    const xhi = xt[xt.length - 1];
    const xs = (v: number) => left + ((v - xlo) / (xhi - xlo || 1)) * plotW;
    xt.forEach((t, i) =>
      axes.push(
        <text key={`st${i}`} x={mx(xs(t))} y={top + plotH + 14} textAnchor="middle" fontSize={10} fill="var(--color-muted-foreground)">
          {fmt(t, true)}
        </text>,
      ),
    );
    axisTitles(data.x_label, yTitle);
    const names = series.map((s) => s.name);
    pts.forEach((p, i) => {
      const si = p.series ? Math.max(0, names.indexOf(p.series)) : 0;
      const cx = mx(xs(p.x));
      const cy = ys(p.y);
      const label = `${p.series ? `${p.series} · ` : ""}${data.x_label}: ${fmt(p.x)}, ${data.y_label}: ${fmt(p.y)}`;
      marks.push(
        <circle key={`sc${i}`} cx={cx} cy={cy} r={pts.length > 500 ? 2.5 : 4} data-mark="point" fill={seriesColor(si)} fillOpacity={0.75} stroke="var(--color-surface)" strokeWidth={0.75} {...tip(cx, cy, label)}>
          <title>{label}</title>
        </circle>,
      );
    });
  }

  const tableRows: Array<Array<string>> = useMemo(() => {
    if (ctype === "scatter") return data.points.slice(0, 200).map((p) => [p.series ?? "", fmt(p.x), fmt(p.y)]);
    if (ctype === "histogram") return data.bins.map((b) => [`${fmt(b.start)} – ${fmt(b.end)}`, String(b.count)]);
    return categories.map((c, ci) => [c, ...series.map((s) => fmt(s.values[ci]))]);
  }, [ctype, data, categories, series, fmt]);
  const tableHead =
    ctype === "scatter"
      ? [isAr ? "السلسلة" : "Series", data.x_label, data.y_label]
      : ctype === "histogram"
        ? [isAr ? "الفئة" : "Bin", isAr ? "العدد" : "Count"]
        : [data.x_label, ...series.map((s) => s.name)];

  return (
    <figure
      data-testid={testId}
      data-chart-type={ctype}
      className="space-y-2 rounded-[var(--radius-control,8px)] border border-[var(--color-border)] bg-[var(--color-surface)] p-3"
      dir={isAr ? "rtl" : "ltr"}
    >
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <span id={`${uid}-title`} className="text-sm font-semibold text-[var(--color-foreground)]">
          {heading}
        </span>
        <span className="rounded-full bg-[var(--color-surface-muted)] px-2 py-0.5 text-[10px] text-[var(--color-muted-foreground)]">
          {typeLabel}
          {data.aggregation && data.aggregation !== "none" && ctype !== "scatter" && ctype !== "histogram" ? ` · ${data.aggregation}` : ""}
        </span>
      </figcaption>

      {isEmpty ? (
        <p className="py-8 text-center text-xs text-[var(--color-muted-foreground)]" data-testid={`${testId}-empty`}>
          {isAr ? "لا توجد بيانات كافية لرسم هذا المخطط." : "Not enough data to draw this chart."}
        </p>
      ) : (
        <div className="relative w-full">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            role="img"
            aria-labelledby={`${uid}-title ${uid}-desc`}
            className="h-auto w-full"
            // Geometry is mirrored manually via mx() for Arabic, so text anchors must be read
            // left-to-right; inheriting the page's rtl direction would flip them a second time.
            direction="ltr"
            style={{ maxHeight: H + 40, direction: "ltr" }}
            data-testid={`${testId}-svg`}
          >
            <desc id={`${uid}-desc`}>{ariaLabel}</desc>
            <g>{axes}</g>
            <g>{marks}</g>
          </svg>
          {hover && (
            <div
              role="status"
              className="pointer-events-none absolute z-10 max-w-[220px] -translate-x-1/2 -translate-y-full rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-2 py-1 text-[11px] text-[var(--color-foreground)] shadow"
              style={{ left: `${(hover.x / W) * 100}%`, top: `${(hover.y / H) * 100}%` }}
            >
              {hover.text}
            </div>
          )}
        </div>
      )}

      {showLegend && legendItems.length > 0 && !isEmpty && (
        <ul className="flex flex-wrap gap-x-3 gap-y-1 text-[11px]" aria-label={isAr ? "مفتاح الرسم" : "Legend"} data-testid={`${testId}-legend`}>
          {legendItems.map((it, i) => (
            <li key={`${it.name}-${i}`} className="flex items-center gap-1 text-[var(--color-foreground)]">
              <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: it.color }} />
              <span>{it.name}</span>
            </li>
          ))}
        </ul>
      )}

      {(data.truncated || (data.warnings?.length ?? 0) > 0) && (
        <p className="text-[10px] text-[var(--color-warning,inherit)]">{(data.warnings ?? []).join(" · ")}</p>
      )}

      {!isEmpty && (
        <details className="text-[11px]">
          <summary className="cursor-pointer text-[var(--color-muted-foreground)]">
            {isAr ? "عرض البيانات كجدول" : "Show data table"}
          </summary>
          <div className="mt-1 max-h-48 overflow-auto rounded border border-[var(--color-border)]">
            <table className="w-full border-collapse text-start" data-testid={`${testId}-table`}>
              <caption className="sr-only">{heading}</caption>
              <thead className="bg-[var(--color-surface-muted)]">
                <tr>
                  {tableHead.map((h, i) => (
                    <th key={i} scope="col" className="px-2 py-1 text-start font-semibold">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {tableRows.map((row, ri) => (
                  <tr key={ri} className="border-t border-[var(--color-border)]">
                    {row.map((cell, ci) => (
                      <td key={ci} className="px-2 py-0.5 whitespace-nowrap">
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </figure>
  );
}
