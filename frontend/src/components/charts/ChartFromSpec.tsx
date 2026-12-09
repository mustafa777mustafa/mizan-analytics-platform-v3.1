import { useEffect, useMemo, useState } from "react";

import { ChartRenderer } from "@/components/charts/ChartRenderer";
import {
  type NativeChartData,
  type NativeChartSpec,
  isChartSpecLike,
  isNativeChartEnvelope,
  normalizeChartSpec,
  plotlyFigureToNative,
  specForRequest,
} from "@/components/charts/chartSpec";
import { ChartApiError, fetchNativeChartData } from "@/services/analyticsClient";

export interface ChartFromSpecProps {
  /** Native envelope, loose AI chart spec, or legacy `{figure|plotly_figure}` widget */
  raw: unknown;
  isAr: boolean;
  /** Dataset used to compute data when the spec carries none (the AI never supplies numbers) */
  datasetId?: string | null;
  testId?: string;
  height?: number;
}

type PlotlyFigure = Parameters<typeof plotlyFigureToNative>[0];

function legacyFigure(raw: unknown): PlotlyFigure | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const fig = (o.plotly_figure ?? o.figure) as PlotlyFigure | undefined;
  if (fig && typeof fig === "object" && Array.isArray((fig as { data?: unknown }).data)) return fig;
  if (Array.isArray(o.data) && o.layout && typeof o.layout === "object") return o as PlotlyFigure;
  return null;
}

/** Resolve whatever chart-ish payload we got into renderable native data (fetching if needed). */
export function ChartFromSpec({ raw, isAr, datasetId, testId = "ai-native-chart", height }: ChartFromSpecProps) {
  const resolved = useMemo(() => {
    const obj = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
    const nested = obj.native ?? obj.native_chart;
    if (isNativeChartEnvelope(nested)) return { envelope: nested, spec: nested.spec };
    if (isNativeChartEnvelope(raw)) return { envelope: raw, spec: raw.spec };
    const spec = normalizeChartSpec(raw) ?? normalizeChartSpec(obj.spec ?? obj.chart_spec);
    return { envelope: null, spec };
  }, [raw]);

  const inlineData: NativeChartData | null = resolved.envelope?.data ?? null;
  const effectiveDatasetId = datasetId ?? resolved.envelope?.dataset_id ?? null;
  const legacy = useMemo(() => {
    const fig = legacyFigure(raw);
    if (!fig) return null;
    const title = (raw as { title?: unknown }).title;
    return plotlyFigureToNative(fig, typeof title === "string" ? title : "");
  }, [raw]);

  const [fetched, setFetched] = useState<NativeChartData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const specKey = resolved.spec ? JSON.stringify(specForRequest(resolved.spec)) : "";

  useEffect(() => {
    if (inlineData || !resolved.spec || !effectiveDatasetId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchNativeChartData(effectiveDatasetId, JSON.parse(specKey) as NativeChartSpec)
      .then((res) => {
        if (!cancelled) setFetched(res.data);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ChartApiError) setError(err.localized(isAr));
        else setError(isAr ? "تعذر حساب بيانات الرسم." : "Could not compute chart data.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [specKey, effectiveDatasetId, inlineData, isAr]);

  // Server-computed data only: native envelope, fresh aggregation, or a legacy server Plotly figure.
  const data = inlineData ?? fetched ?? legacy;
  const title = resolved.spec ? (isAr ? resolved.spec.title_ar || resolved.spec.title : resolved.spec.title) : undefined;

  if (data) {
    return (
      <ChartRenderer
        data={data}
        isAr={isAr}
        title={title ?? undefined}
        showLegend={resolved.spec?.show_legend ?? true}
        showValues={resolved.spec?.show_values || undefined}
        height={height}
        testId={testId}
      />
    );
  }

  const specSummary = resolved.spec
    ? `${resolved.spec.chart_type} · ${[resolved.spec.x_field, resolved.spec.y_field, resolved.spec.series_field].filter(Boolean).join(" / ")}`
    : "";
  return (
    <figure
      data-testid={`${testId}-pending`}
      className="rounded-[var(--radius-control,8px)] border border-dashed border-[var(--color-border)] bg-[var(--color-surface-muted)] p-3 text-xs"
    >
      <figcaption className="font-semibold text-[var(--color-foreground)]">
        {title || (isAr ? "رسم بياني مقترح" : "Suggested chart")}{" "}
        <span className="font-normal text-[var(--color-muted-foreground)]">({specSummary})</span>
      </figcaption>
      {loading && (
        <div role="status" className="mt-2 h-24 animate-pulse rounded bg-[var(--color-surface)]" aria-label={isAr ? "جارٍ حساب بيانات الرسم" : "Computing chart data"} />
      )}
      {error && (
        <p role="alert" className="mt-2 text-[var(--color-destructive)]">
          {error}
        </p>
      )}
      {!loading && !error && !effectiveDatasetId && (
        <p className="mt-2 text-[var(--color-muted-foreground)]">
          {isAr ? "اختر مجموعة بيانات لحساب أرقام هذا الرسم." : "Select a dataset to compute this chart's data."}
        </p>
      )}
    </figure>
  );
}

const PLOTLY_KEYS = new Set(["figure", "plotly_figure"]);

/**
 * Split a structured AI/workflow payload into chart entries (rendered visually) and the
 * remaining fields (rendered as tables/scalars). Valid chart specs never fall through to text.
 */
export function extractChartEntries(payload: Record<string, unknown>): {
  charts: Array<{ key: string; raw: unknown }>;
  rest: Record<string, unknown>;
} {
  const charts: Array<{ key: string; raw: unknown }> = [];
  const rest: Record<string, unknown> = {};
  const hasNative = isNativeChartEnvelope(payload.native_chart);
  for (const [key, val] of Object.entries(payload || {})) {
    if (key === "agent_stages") {
      rest[key] = val;
      continue;
    }
    if (isNativeChartEnvelope(val)) {
      charts.push({ key, raw: val });
      continue;
    }
    if (val === null && key === "native_chart") continue;
    if (key === "chart_spec" && isChartSpecLike(val)) {
      if (!hasNative) charts.push({ key, raw: { ...(val as object), figure: payload.figure } });
      continue;
    }
    if (PLOTLY_KEYS.has(key) && legacyFigure({ [key]: val })) {
      if (!hasNative && !isChartSpecLike(payload.chart_spec)) charts.push({ key, raw: { [key]: val, title: payload.title } });
      continue;
    }
    if (Array.isArray(val) && val.length > 0 && val.every((v) => isChartSpecLike(v) || isNativeChartEnvelope((v as { native?: unknown })?.native))) {
      val.forEach((v, i) => charts.push({ key: `${key}.${i}`, raw: v }));
      continue;
    }
    rest[key] = val;
  }
  return { charts, rest };
}

export { isChartSpecLike };
