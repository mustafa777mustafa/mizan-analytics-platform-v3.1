/**
 * Single native chart spec used by AI-generated and manual charts, plus helpers to:
 * - normalize loose AI/agent/copilot chart specs into the native spec,
 * - detect chart specs / native chart envelopes inside structured outputs,
 * - validate field compatibility per chart type (mirrors backend `viz.validate_chart_spec`),
 * - switch chart type while preserving compatible field mappings,
 * - convert legacy Plotly figures into native chart data.
 */

export const NATIVE_CHART_TYPES = [
  "bar",
  "horizontal_bar",
  "line",
  "area",
  "pie",
  "donut",
  "scatter",
  "histogram",
  "stacked_bar",
  "grouped_bar",
] as const;

export type NativeChartType = (typeof NATIVE_CHART_TYPES)[number];
export type ChartAggregation = "sum" | "avg" | "count" | "min" | "max";
export type ChartSort = "none" | "x_asc" | "x_desc" | "y_asc" | "y_desc";
export type ColumnKind = "numeric" | "datetime" | "categorical";

export interface NativeChartSpec {
  chart_type: NativeChartType;
  title?: string | null;
  title_ar?: string | null;
  description?: string | null;
  x_field?: string | null;
  y_field?: string | null;
  series_field?: string | null;
  aggregation?: ChartAggregation;
  bins?: number;
  sort?: ChartSort;
  limit?: number;
  x_label?: string | null;
  y_label?: string | null;
  unit?: string | null;
  show_legend?: boolean;
  show_values?: boolean;
  filters?: Array<{ column: string; op: "eq" | "neq" | "contains" | "gt" | "gte" | "lt" | "lte"; value: string | number | null }>;
  version_number?: number | null;
}

export interface NativeChartSeries {
  name: string;
  values: Array<number | null>;
}

export interface NativeChartData {
  chart_type: NativeChartType;
  title: string;
  title_ar?: string | null;
  x_label: string;
  y_label: string;
  unit?: string | null;
  aggregation?: string;
  categories: string[];
  series: NativeChartSeries[];
  points: Array<{ x: number; y: number; series?: string | null }>;
  bins: Array<{ start: number; end: number; count: number }>;
  row_count?: number;
  truncated?: boolean;
  warnings?: string[];
}

export interface NativeChartEnvelope {
  mizan_chart: 1;
  source?: string;
  dataset_id?: string | null;
  version_number?: number | null;
  spec: NativeChartSpec;
  data: NativeChartData | null;
}

export interface ChartTypeMeta {
  type: NativeChartType;
  labelAr: string;
  labelEn: string;
  /** X must be numeric (scatter/histogram) or a category (pie/donut) */
  xKinds: ColumnKind[];
  /** Y requirement: "numeric" (unless aggregation=count), "numeric_required", or "none" */
  y: "numeric" | "numeric_required" | "none";
  series: "optional" | "required" | "none";
  usesAggregation: boolean;
  usesBins: boolean;
}

const ANY_KIND: ColumnKind[] = ["categorical", "datetime", "numeric"];

export const CHART_TYPE_META: Record<NativeChartType, ChartTypeMeta> = {
  bar: { type: "bar", labelAr: "أعمدة", labelEn: "Bar", xKinds: ANY_KIND, y: "numeric", series: "optional", usesAggregation: true, usesBins: false },
  horizontal_bar: { type: "horizontal_bar", labelAr: "أعمدة أفقية", labelEn: "Horizontal bar", xKinds: ANY_KIND, y: "numeric", series: "optional", usesAggregation: true, usesBins: false },
  line: { type: "line", labelAr: "خطي", labelEn: "Line", xKinds: ANY_KIND, y: "numeric", series: "optional", usesAggregation: true, usesBins: false },
  area: { type: "area", labelAr: "مساحي", labelEn: "Area", xKinds: ANY_KIND, y: "numeric", series: "optional", usesAggregation: true, usesBins: false },
  pie: { type: "pie", labelAr: "دائري", labelEn: "Pie", xKinds: ["categorical", "datetime"], y: "numeric", series: "none", usesAggregation: true, usesBins: false },
  donut: { type: "donut", labelAr: "حلقي", labelEn: "Donut", xKinds: ["categorical", "datetime"], y: "numeric", series: "none", usesAggregation: true, usesBins: false },
  scatter: { type: "scatter", labelAr: "تشتت", labelEn: "Scatter", xKinds: ["numeric"], y: "numeric_required", series: "optional", usesAggregation: false, usesBins: false },
  histogram: { type: "histogram", labelAr: "مدرج تكراري", labelEn: "Histogram", xKinds: ["numeric"], y: "none", series: "none", usesAggregation: false, usesBins: true },
  stacked_bar: { type: "stacked_bar", labelAr: "أعمدة مكدسة", labelEn: "Stacked bar", xKinds: ANY_KIND, y: "numeric", series: "required", usesAggregation: true, usesBins: false },
  grouped_bar: { type: "grouped_bar", labelAr: "أعمدة مجمعة", labelEn: "Grouped bar", xKinds: ANY_KIND, y: "numeric", series: "required", usesAggregation: true, usesBins: false },
};

const TYPE_ALIASES: Record<string, NativeChartType> = {
  bar: "bar", column: "bar", bar_chart: "bar", vertical_bar: "bar",
  horizontal_bar: "horizontal_bar", barh: "horizontal_bar", hbar: "horizontal_bar", horizontal: "horizontal_bar",
  line: "line", line_chart: "line", time_series: "line", timeseries: "line", trend: "line",
  area: "area", area_chart: "area",
  pie: "pie", pie_chart: "pie",
  donut: "donut", doughnut: "donut", ring: "donut",
  scatter: "scatter", scatter_plot: "scatter", scatterplot: "scatter", bubble: "scatter",
  histogram: "histogram", hist: "histogram", distribution: "histogram",
  stacked_bar: "stacked_bar", stacked: "stacked_bar", stacked_column: "stacked_bar",
  grouped_bar: "grouped_bar", grouped: "grouped_bar", clustered_bar: "grouped_bar", clustered_column: "grouped_bar", multi_bar: "grouped_bar",
};

const AGG_ALIASES: Record<string, ChartAggregation> = {
  sum: "sum", total: "sum", avg: "avg", mean: "avg", average: "avg", count: "count", n: "count", size: "count",
  min: "min", minimum: "min", max: "max", maximum: "max",
};

const SORT_ALIASES: Record<string, ChartSort> = {
  asc: "x_asc", desc: "y_desc", none: "none", x_asc: "x_asc", x_desc: "x_desc", y_asc: "y_asc", y_desc: "y_desc",
};

export function normalizeChartType(value: unknown): NativeChartType | null {
  if (typeof value !== "string") return null;
  const key = value.trim().toLowerCase().replace(/[-\s]+/g, "_");
  return TYPE_ALIASES[key] ?? null;
}

function pick(raw: Record<string, unknown>, keys: string[]): string | null {
  for (const k of keys) {
    const v = raw[k];
    if (v === null || v === undefined) continue;
    if (typeof v === "string") {
      if (v.trim()) return v;
      continue;
    }
    if (typeof v === "number") return String(v);
    if (Array.isArray(v)) {
      if (typeof v[0] === "string") return v[0];
      continue;
    }
    if (typeof v === "object") {
      const o = v as Record<string, unknown>;
      const inner = o.field ?? o.column ?? o.name;
      if (typeof inner === "string" && inner) return inner;
    }
  }
  return null;
}

export function isNativeChartEnvelope(value: unknown): value is NativeChartEnvelope {
  if (!value || typeof value !== "object") return false;
  const v = value as Record<string, unknown>;
  return v.mizan_chart === 1 && !!v.spec && typeof v.spec === "object" && normalizeChartType((v.spec as Record<string, unknown>).chart_type) !== null;
}

/** Convert any recognisable chart spec (AI, agent, copilot, workflow, native) into the native spec. */
export function normalizeChartSpec(raw: unknown): NativeChartSpec | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  let obj = raw as Record<string, unknown>;
  if (isNativeChartEnvelope(obj)) obj = obj.spec as unknown as Record<string, unknown>;
  const encoding = obj.encoding && typeof obj.encoding === "object" ? (obj.encoding as Record<string, unknown>) : {};
  const merged: Record<string, unknown> = { ...encoding, ...obj };
  const chartType = normalizeChartType(pick(merged, ["chart_type", "type", "kind", "chartType", "mark"]));
  if (!chartType) return null;
  let x = pick(merged, ["x_field", "x_column", "x", "xAxis", "x_axis", "category", "category_column", "dimension", "label_column"]);
  let y = pick(merged, ["y_field", "y_column", "y", "yAxis", "y_axis", "value", "value_column", "metric", "measure"]);
  let series = pick(merged, ["series_field", "series_column", "series", "group_field", "group_by", "grouping", "color", "hue", "stack_by"]);
  if (chartType === "histogram" && !x && y) {
    x = y;
    y = null;
  }
  if (!x) return null;
  if (series && (series === x || series === y)) series = null;
  if (CHART_TYPE_META[chartType].series === "none") series = null;
  const aggRaw = pick(merged, ["aggregation", "agg", "aggregate"]);
  let aggregation: ChartAggregation = aggRaw ? AGG_ALIASES[aggRaw.trim().toLowerCase()] ?? "sum" : "sum";
  if (!y && chartType !== "histogram" && chartType !== "scatter") aggregation = "count";
  const sortRaw = pick(merged, ["sort", "sorting"]);
  const binsRaw = Number(pick(merged, ["bins", "nbins", "bin_count"]) ?? 10);
  return {
    chart_type: chartType,
    title: pick(merged, ["title", "title_en", "name", "label"]),
    title_ar: pick(merged, ["title_ar"]),
    description: typeof merged.description === "string" ? merged.description : null,
    x_field: x,
    y_field: chartType === "histogram" ? null : y,
    series_field: series,
    aggregation,
    bins: Number.isFinite(binsRaw) ? Math.min(Math.max(Math.round(binsRaw), 2), 100) : 10,
    sort: sortRaw ? SORT_ALIASES[sortRaw.trim().toLowerCase()] ?? "none" : "none",
    x_label: typeof merged.x_label === "string" ? merged.x_label : null,
    y_label: typeof merged.y_label === "string" ? merged.y_label : null,
    unit: typeof merged.unit === "string" ? merged.unit : null,
  };
}

/** True when `value` is a native envelope or a loose spec that normalizes to a valid chart. */
export function isChartSpecLike(value: unknown): boolean {
  return isNativeChartEnvelope(value) || normalizeChartSpec(value) !== null;
}

export interface FieldIssue {
  field: "x_field" | "y_field" | "series_field";
  messageAr: string;
  messageEn: string;
}

const KIND_AR: Record<ColumnKind, string> = { numeric: "رقمي", datetime: "تاريخ", categorical: "فئوي" };

/** Client-side mirror of backend validation, used to guide the builder before calling the API. */
export function validateChartFields(spec: NativeChartSpec, kinds: Record<string, ColumnKind>): FieldIssue[] {
  const meta = CHART_TYPE_META[spec.chart_type];
  const issues: FieldIssue[] = [];
  const typeEn = meta.labelEn;
  const typeAr = meta.labelAr;
  const x = spec.x_field || "";
  const y = spec.y_field || "";
  const s = spec.series_field || "";
  if (!x) {
    issues.push({ field: "x_field", messageEn: `${typeEn} chart needs an X field.`, messageAr: `الرسم (${typeAr}) يحتاج إلى حقل للمحور X.` });
  } else if (kinds[x] && !meta.xKinds.includes(kinds[x])) {
    const needNumeric = meta.xKinds.length === 1 && meta.xKinds[0] === "numeric";
    issues.push({
      field: "x_field",
      messageEn: `'${x}' is ${kinds[x]}; ${typeEn} needs a ${needNumeric ? "numeric" : "category"} X field.`,
      messageAr: `العمود '${x}' من نوع ${KIND_AR[kinds[x]]}؛ الرسم (${typeAr}) يتطلب محور X ${needNumeric ? "رقميًا" : "فئويًا"}.`,
    });
  }
  const yNeeded = meta.y === "numeric_required" || (meta.y === "numeric" && spec.aggregation !== "count");
  if (yNeeded && !y) {
    issues.push({ field: "y_field", messageEn: `${typeEn} chart needs a numeric Y field.`, messageAr: `الرسم (${typeAr}) يحتاج إلى حقل رقمي للمحور Y.` });
  } else if (yNeeded && y && kinds[y] && kinds[y] !== "numeric") {
    issues.push({
      field: "y_field",
      messageEn: `'${y}' is ${kinds[y]}; Y must be numeric (or use aggregation "count").`,
      messageAr: `العمود '${y}' من نوع ${KIND_AR[kinds[y]]}؛ يجب أن يكون Y رقميًا (أو استخدم التجميع "عدد").`,
    });
  }
  if (meta.series === "required" && !s) {
    issues.push({ field: "series_field", messageEn: `${typeEn} chart needs a group/series field.`, messageAr: `الرسم (${typeAr}) يحتاج إلى حقل تجميع/سلسلة.` });
  }
  if (s && s === x) {
    issues.push({ field: "series_field", messageEn: "Group/series must differ from X.", messageAr: "يجب أن يختلف حقل التجميع عن المحور X." });
  }
  if (s && kinds[s] === "numeric" && meta.series !== "none") {
    issues.push({ field: "series_field", messageEn: `Group/series '${s}' should be a category.`, messageAr: `حقل التجميع '${s}' يجب أن يكون فئويًا.` });
  }
  return issues;
}

/** Columns that are valid for a given role of a chart type. */
export function compatibleColumns(
  chartType: NativeChartType,
  role: "x_field" | "y_field" | "series_field",
  kinds: Record<string, ColumnKind>,
): string[] {
  const meta = CHART_TYPE_META[chartType];
  const cols = Object.keys(kinds);
  if (role === "x_field") return cols.filter((c) => meta.xKinds.includes(kinds[c]));
  if (role === "y_field") return meta.y === "none" ? [] : cols.filter((c) => kinds[c] === "numeric");
  return meta.series === "none" ? [] : cols.filter((c) => kinds[c] !== "numeric");
}

/**
 * Switch chart type while keeping data and every field mapping still compatible with the new
 * type. Incompatible mappings are reassigned (e.g. scatter needs numeric X) or dropped.
 */
export function switchChartType(
  spec: NativeChartSpec,
  next: NativeChartType,
  kinds: Record<string, ColumnKind>,
  /** Earlier specs of this chart (most recent last): lets a round trip restore mappings. */
  history: NativeChartSpec[] = [],
): NativeChartSpec {
  const meta = CHART_TYPE_META[next];
  const out: NativeChartSpec = { ...spec, chart_type: next };
  const ok = (col: string | null | undefined, role: "x_field" | "y_field" | "series_field") =>
    !!col && (kinds[col] === undefined || compatibleColumns(next, role, kinds).includes(col));
  const recall = (role: "x_field" | "y_field" | "series_field", accept: (c: string) => boolean): string | null => {
    for (let i = history.length - 1; i >= 0; i -= 1) {
      const c = history[i][role];
      if (c && ok(c, role) && accept(c)) return c;
    }
    return null;
  };

  // Category-axis types prefer a remembered categorical/time X over a numeric one
  // (e.g. bar -> histogram -> bar restores the original category axis).
  if (meta.xKinds.length > 1 && spec.x_field && kinds[spec.x_field] === "numeric") {
    const remembered = recall("x_field", (c) => kinds[c] !== "numeric");
    if (remembered) out.x_field = remembered;
  }

  // X
  if (!ok(out.x_field, "x_field")) {
    // histogram/scatter can reuse the numeric Y as X
    if (ok(spec.y_field, "x_field")) out.x_field = spec.y_field;
    else out.x_field = compatibleColumns(next, "x_field", kinds)[0] ?? spec.x_field ?? null;
  }
  // Y
  if (meta.y === "none") {
    out.y_field = spec.y_field ?? null; // kept so switching back restores it (ignored by histogram)
  } else if (!ok(spec.y_field, "y_field") || spec.y_field === out.x_field) {
    out.y_field =
      recall("y_field", (c) => c !== out.x_field) ??
      compatibleColumns(next, "y_field", kinds).find((c) => c !== out.x_field) ??
      spec.y_field ??
      null;
  }
  // Series
  if (meta.series === "none") {
    out.series_field = spec.series_field ?? null; // retained, not sent for pie/donut/histogram
  } else if (!ok(spec.series_field, "series_field") || spec.series_field === out.x_field) {
    out.series_field =
      meta.series === "required"
        ? recall("series_field", (c) => c !== out.x_field) ??
          compatibleColumns(next, "series_field", kinds).find((c) => c !== out.x_field) ??
          null
        : null;
  }
  if (!meta.usesAggregation) out.aggregation = spec.aggregation ?? "sum";
  if (meta.y === "numeric_required" && out.aggregation === "count") out.aggregation = "sum";
  return out;
}

/** Spec that is actually sent to the backend: drops roles a chart type does not use. */
export function specForRequest(spec: NativeChartSpec): NativeChartSpec {
  const meta = CHART_TYPE_META[spec.chart_type];
  const out: NativeChartSpec = { ...spec };
  if (meta.y === "none") out.y_field = null;
  if (meta.series === "none") out.series_field = null;
  if (!meta.usesAggregation) out.aggregation = "sum";
  if (!out.y_field && meta.y === "numeric") out.aggregation = "count";
  return out;
}

/** Best-effort column kind inference from sample rows (grid preview). */
export function inferColumnKinds(columns: string[], rows: Array<Record<string, unknown>>): Record<string, ColumnKind> {
  const kinds: Record<string, ColumnKind> = {};
  for (const col of columns) {
    const vals = rows.map((r) => r[col]).filter((v) => v !== null && v !== undefined && String(v).trim() !== "").slice(0, 200);
    if (vals.length === 0) {
      kinds[col] = "categorical";
      continue;
    }
    const numeric = vals.filter((v) => typeof v === "number" || (typeof v === "string" && v.trim() !== "" && !Number.isNaN(Number(v.replace(/,/g, ""))))).length;
    if (numeric / vals.length >= 0.9) {
      kinds[col] = "numeric";
      continue;
    }
    const dateish = vals.filter((v) => typeof v === "string" && /\d{1,4}[-/.]\d{1,2}/.test(v) && !Number.isNaN(Date.parse(v))).length;
    kinds[col] = dateish / vals.length >= 0.9 ? "datetime" : "categorical";
  }
  return kinds;
}

interface PlotlyTraceLike {
  type?: string;
  mode?: string;
  name?: string;
  x?: Array<string | number | null>;
  y?: Array<string | number | null>;
  labels?: Array<string | number | null>;
  values?: Array<number | null>;
  fill?: string;
  orientation?: string;
  hole?: number;
}

/** Convert a legacy Plotly figure (stored in older dashboards) into native chart data. */
export function plotlyFigureToNative(
  figure: { data?: PlotlyTraceLike[]; layout?: Record<string, unknown> } | null | undefined,
  fallbackTitle = "",
): NativeChartData | null {
  const traces = figure?.data ?? [];
  if (!traces.length) return null;
  const layout = (figure?.layout ?? {}) as Record<string, unknown>;
  const titleRaw = layout.title as unknown;
  const title =
    typeof titleRaw === "string"
      ? titleRaw
      : titleRaw && typeof titleRaw === "object" && typeof (titleRaw as { text?: unknown }).text === "string"
        ? String((titleRaw as { text: string }).text)
        : fallbackTitle;
  const axisTitle = (key: string): string => {
    const ax = layout[key] as { title?: unknown } | undefined;
    const t = ax?.title as unknown;
    if (typeof t === "string") return t;
    if (t && typeof t === "object" && typeof (t as { text?: unknown }).text === "string") return String((t as { text: string }).text);
    return "";
  };
  const num = (v: unknown): number | null => {
    const n = typeof v === "number" ? v : Number(v);
    return Number.isFinite(n) ? n : null;
  };
  const first = traces[0];
  const base = {
    title: title || fallbackTitle,
    x_label: axisTitle("xaxis"),
    y_label: axisTitle("yaxis"),
    points: [] as NativeChartData["points"],
    bins: [] as NativeChartData["bins"],
  };
  if (first.type === "pie") {
    return {
      ...base,
      chart_type: first.hole ? "donut" : "pie",
      categories: (first.labels ?? []).map((l) => String(l ?? "")),
      series: [{ name: first.name || title, values: (first.values ?? []).map(num) }],
    };
  }
  if (first.type === "histogram") {
    const vals = (first.x ?? []).map(num).filter((v): v is number => v !== null);
    if (!vals.length) return null;
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    const n = 10;
    const width = (max - min) / n || 1;
    const bins = Array.from({ length: n }, (_, i) => ({ start: min + i * width, end: min + (i + 1) * width, count: 0 }));
    vals.forEach((v) => {
      const idx = Math.min(n - 1, Math.floor((v - min) / width));
      bins[idx].count += 1;
    });
    return {
      ...base,
      chart_type: "histogram",
      bins,
      categories: bins.map((b) => `${+b.start.toFixed(2)}–${+b.end.toFixed(2)}`),
      series: [{ name: "Count", values: bins.map((b) => b.count) }],
    };
  }
  if (first.type === "scatter" && first.mode === "markers") {
    return {
      ...base,
      chart_type: "scatter",
      categories: [],
      series: traces.map((t) => ({ name: t.name || "", values: [] })),
      points: traces.flatMap((t) =>
        (t.x ?? []).map((xv, i) => ({ x: num(xv) ?? 0, y: num(t.y?.[i]) ?? 0, series: traces.length > 1 ? t.name ?? null : null })),
      ),
    };
  }
  const categories: string[] = [];
  traces.forEach((t) => (t.x ?? []).forEach((xv) => {
    const k = String(xv ?? "");
    if (!categories.includes(k)) categories.push(k);
  }));
  const series = traces.map((t) => {
    const map = new Map<string, number | null>();
    (t.x ?? []).forEach((xv, i) => map.set(String(xv ?? ""), num(t.y?.[i])));
    return { name: t.name || base.y_label || title, values: categories.map((c) => map.get(c) ?? null) };
  });
  let chartType: NativeChartType = "bar";
  if (first.type === "scatter") chartType = first.fill ? "area" : "line";
  else if (first.orientation === "h") chartType = "horizontal_bar";
  else if (traces.length > 1) chartType = (layout.barmode as string) === "stack" ? "stacked_bar" : "grouped_bar";
  return { ...base, chart_type: chartType, categories, series };
}
