import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChartRenderer } from "@/components/charts/ChartRenderer";
import {
  type ColumnKind,
  NATIVE_CHART_TYPES,
  type NativeChartData,
  type NativeChartSpec,
  normalizeChartSpec,
  plotlyFigureToNative,
  specForRequest,
  switchChartType,
  validateChartFields,
} from "@/components/charts/chartSpec";
import { CHART_PALETTE, contrastRatio } from "@/components/charts/palette";
import { DatasetWorkbenchPanel } from "@/components/WorkspaceShell/DatasetWorkbenchPanel";
import { StructuredOutputRenderer } from "@/components/WorkspaceShell/StructuredOutputRenderer";
import i18n from "@/i18n";

const cats = ["Riyadh", "Jeddah", "Dammam"];

function dataFor(chart_type: NativeChartData["chart_type"]): NativeChartData {
  const base = { title: `T ${chart_type}`, x_label: "region", y_label: "revenue", points: [], bins: [], categories: cats };
  switch (chart_type) {
    case "scatter":
      return {
        ...base,
        chart_type,
        categories: [],
        series: [{ name: "Online", values: [] }, { name: "Store", values: [] }],
        points: [
          { x: 1, y: 100, series: "Online" },
          { x: 4, y: 200, series: "Store" },
          { x: 2, y: 50, series: "Store" },
          { x: 3, y: 70, series: "Online" },
        ],
      };
    case "histogram":
      return {
        ...base,
        chart_type,
        categories: ["0–10", "10–20", "20–30", "30–40"],
        series: [{ name: "Count", values: [1, 3, 2, 0] }],
        bins: [
          { start: 0, end: 10, count: 1 },
          { start: 10, end: 20, count: 3 },
          { start: 20, end: 30, count: 2 },
          { start: 30, end: 40, count: 0 },
        ],
      };
    case "stacked_bar":
    case "grouped_bar":
      return {
        ...base,
        chart_type,
        series: [
          { name: "Online", values: [125, 30, 70] },
          { name: "Store", values: [50, 200, 0] },
        ],
      };
    default:
      return { ...base, chart_type, series: [{ name: "revenue", values: [175, 230, 70] }] };
  }
}

const marks = (container: HTMLElement, mark: string) => container.querySelectorAll(`svg [data-mark="${mark}"]`);

describe("Native chart renderer — one real implementation per chart type", () => {
  it.each([
    ["bar", "bar", 3],
    ["horizontal_bar", "bar", 3],
    ["stacked_bar", "bar", 6],
    ["grouped_bar", "bar", 6],
    ["line", "line", 1],
    ["area", "area", 1],
    ["pie", "slice", 3],
    ["donut", "slice", 3],
    ["scatter", "point", 4],
    ["histogram", "bin", 4],
  ] as const)("%s renders an SVG with %s marks", (type, mark, count) => {
    const { container } = render(<ChartRenderer data={dataFor(type)} isAr={false} />);
    const svg = screen.getByTestId("native-chart-svg");
    expect(svg.tagName.toLowerCase()).toBe("svg");
    expect(svg).toHaveAttribute("role", "img");
    expect(marks(container, mark)).toHaveLength(count);
    expect(screen.getByTestId("native-chart")).toHaveAttribute("data-chart-type", type);
    // accessible title + table alternative
    expect(screen.getAllByText(`T ${type}`).length).toBeGreaterThan(0);
    expect(screen.getByTestId("native-chart-table")).toBeInTheDocument();
  });

  it("covers all 10 native chart types", () => {
    expect(NATIVE_CHART_TYPES).toHaveLength(10);
  });

  it("draws line points, axis titles, and multi-series legend", () => {
    const { container } = render(<ChartRenderer data={dataFor("grouped_bar")} isAr={false} />);
    const legend = screen.getByTestId("native-chart-legend");
    expect(within(legend).getByText("Online")).toBeInTheDocument();
    expect(within(legend).getByText("Store")).toBeInTheDocument();
    expect(container.querySelector("svg")?.textContent).toContain("region");
    const line = render(<ChartRenderer data={dataFor("line")} isAr={false} testId="line-chart" />);
    expect(line.container.querySelectorAll('[data-mark="point"]')).toHaveLength(3);
  });

  it("stacked bars stack while grouped bars sit side by side", () => {
    const stacked = render(<ChartRenderer data={dataFor("stacked_bar")} isAr={false} testId="s" />);
    const s = Array.from(stacked.container.querySelectorAll('[data-mark="bar"]')) as SVGRectElement[];
    // same category, two series -> same x for stacked
    expect(s[0].getAttribute("x")).toBe(s[3].getAttribute("x"));
    const grouped = render(<ChartRenderer data={dataFor("grouped_bar")} isAr={false} testId="g" />);
    const g = Array.from(grouped.container.querySelectorAll('[data-mark="bar"]')) as SVGRectElement[];
    expect(g[0].getAttribute("x")).not.toBe(g[3].getAttribute("x"));
  });

  it("mirrors the category axis in RTL (first category on the right)", () => {
    const ltr = render(<ChartRenderer data={dataFor("bar")} isAr={false} testId="ltr" />);
    const rtl = render(<ChartRenderer data={dataFor("bar")} isAr={true} testId="rtl" />);
    const lx = Number(ltr.container.querySelector('[data-mark="bar"]')?.getAttribute("x"));
    const rx = Number(rtl.container.querySelector('[data-mark="bar"]')?.getAttribute("x"));
    expect(rx).toBeGreaterThan(lx);
    expect(screen.getByTestId("rtl")).toHaveAttribute("dir", "rtl");
  });

  it("shows an empty state instead of a broken chart", () => {
    render(<ChartRenderer data={{ ...dataFor("bar"), categories: [], series: [] }} isAr={true} />);
    expect(screen.getByTestId("native-chart-empty")).toBeInTheDocument();
  });

  it("palette keeps >= 3:1 contrast on light and dark surfaces", () => {
    for (const color of CHART_PALETTE) {
      for (const surface of ["#ffffff", "#f6faf8", "#121318", "#1e1f25"]) {
        expect(contrastRatio(color, surface)).toBeGreaterThanOrEqual(3);
      }
    }
  });
});

describe("Chart spec normalization, validation and type switching", () => {
  const kinds: Record<string, ColumnKind> = {
    region: "categorical",
    channel: "categorical",
    revenue: "numeric",
    units: "numeric",
    order_date: "datetime",
  };

  it("normalizes AI/agent/copilot spec shapes into the native spec", () => {
    expect(normalizeChartSpec({ chart_type: "bar", title_en: "Rev", x_column: "region", y_column: "revenue" })).toMatchObject({
      chart_type: "bar",
      x_field: "region",
      y_field: "revenue",
      title: "Rev",
    });
    expect(normalizeChartSpec({ type: "doughnut", encoding: { x: { field: "channel" }, y: { field: "units" } } })).toMatchObject({
      chart_type: "donut",
      x_field: "channel",
      y_field: "units",
    });
    expect(normalizeChartSpec({ chart_type: "hist", y_column: "revenue" })).toMatchObject({ chart_type: "histogram", x_field: "revenue", y_field: null });
    expect(normalizeChartSpec({ chart_type: "bar" })).toBeNull();
    expect(normalizeChartSpec({ chart_type: "sankey", x: "a" })).toBeNull();
    expect(normalizeChartSpec({ mizan_chart: 1, spec: { chart_type: "line", x_field: "order_date", y_field: "units" }, data: null })).toMatchObject({ chart_type: "line" });
  });

  it("validates field compatibility per chart type", () => {
    const issues = validateChartFields({ chart_type: "scatter", x_field: "region", y_field: "revenue" }, kinds);
    expect(issues.map((i) => i.field)).toEqual(["x_field"]);
    expect(issues[0].messageAr).toMatch(/[؀-ۿ]/);
    expect(validateChartFields({ chart_type: "stacked_bar", x_field: "region", y_field: "revenue" }, kinds)[0].field).toBe("series_field");
    expect(validateChartFields({ chart_type: "histogram", x_field: "region" }, kinds)[0].field).toBe("x_field");
    expect(validateChartFields({ chart_type: "bar", x_field: "region", y_field: "revenue" }, kinds)).toEqual([]);
  });

  it("switching type preserves compatible mappings and restores them on switch back", () => {
    const bar: NativeChartSpec = { chart_type: "bar", x_field: "region", y_field: "revenue", series_field: null, aggregation: "avg", title: "Rev" };
    const stacked = switchChartType(bar, "stacked_bar", kinds);
    expect(stacked).toMatchObject({ x_field: "region", y_field: "revenue", series_field: "channel", aggregation: "avg", title: "Rev" });
    const pie = switchChartType(stacked, "pie", kinds);
    expect(pie).toMatchObject({ x_field: "region", y_field: "revenue", aggregation: "avg" });
    expect(specForRequest(pie).series_field).toBeNull(); // not sent for pie
    const hist = switchChartType(pie, "histogram", kinds);
    expect(hist.x_field).toBe("revenue"); // categorical X replaced by the numeric measure
    expect(validateChartFields(hist, kinds)).toEqual([]);
    const scatter = switchChartType(bar, "scatter", kinds);
    expect(scatter.x_field).toBe("revenue");
    expect(scatter.y_field).toBe("units");
    expect(validateChartFields(scatter, kinds)).toEqual([]);
    const backToBar = switchChartType(stacked, "grouped_bar", kinds);
    expect(backToBar).toMatchObject({ x_field: "region", y_field: "revenue", series_field: "channel" });
  });

  it("converts legacy Plotly figures into native data", () => {
    const native = plotlyFigureToNative({ data: [{ type: "bar", x: ["A", "B"], y: [1, 2] }], layout: { title: { text: "Legacy" } } });
    expect(native).toMatchObject({ chart_type: "bar", categories: ["A", "B"], title: "Legacy" });
    expect(native?.series[0].values).toEqual([1, 2]);
  });
});

describe("AI chart specs inside structured outputs render as charts, not text", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders agent recommended_charts by computing data on the server", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      expect(url).toContain("/api/v1/datasets/ds-9/charts/data");
      const spec = JSON.parse(String(init?.body)) as NativeChartSpec;
      expect(spec).toMatchObject({ chart_type: "bar", x_field: "region", y_field: "revenue" });
      return new Response(
        JSON.stringify({
          mizan_chart: 1,
          dataset_id: "ds-9",
          version_number: 1,
          spec,
          data: { ...dataFor("bar"), title: "Revenue by region" },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    const { container } = render(
      <StructuredOutputRenderer
        isAr={false}
        datasetId="ds-9"
        payload={{
          summary_en: "Revenue is concentrated in Jeddah.",
          recommended_charts: [
            { chart_type: "bar", title_ar: "الإيراد حسب المنطقة", title_en: "Revenue by region", x_column: "region", y_column: "revenue", data: [9, 9, 9] },
          ],
        }}
      />,
    );

    await waitFor(() => {
      expect(container.querySelectorAll('svg [data-mark="bar"]').length).toBe(3);
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    // The spec is not dumped as a table/text row
    expect(screen.queryByText("recommended charts", { exact: false })).not.toBeInTheDocument();
    expect(screen.queryByText("x_column", { exact: false })).not.toBeInTheDocument();
    expect(screen.getByText("Revenue is concentrated in Jeddah.")).toBeInTheDocument();
  });

  it("renders native chart envelopes from workflow/copilot outputs without refetching", () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const envelope = {
      mizan_chart: 1,
      dataset_id: "ds-1",
      spec: { chart_type: "donut", x_field: "region", y_field: "revenue" },
      data: dataFor("donut"),
    };
    const { container } = render(
      <StructuredOutputRenderer
        isAr={true}
        payload={{ charts_generated: 1, charts: [envelope], chart_spec: { chart_type: "donut", x_column: "region" }, native_chart: envelope }}
      />,
    );
    expect(container.querySelectorAll('svg [data-mark="slice"]').length).toBe(6); // charts[0] + native_chart
    expect(fetchMock).not.toHaveBeenCalled();
    expect(screen.queryByText("chart spec", { exact: false })).not.toBeInTheDocument();
  });

  it("shows the localized 422 message when the server rejects incompatible fields", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({ detail: { code: "incompatible_field", field: "x_field", message_en: "needs numeric", message_ar: "يتطلب عمودًا رقميًا" } }),
          { status: 422, headers: { "Content-Type": "application/json" } },
        ),
      ),
    );
    render(<StructuredOutputRenderer isAr={true} datasetId="ds-1" payload={{ recommended_charts: [{ chart_type: "scatter", x_column: "region", y_column: "revenue" }] }} />);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("يتطلب عمودًا رقميًا"));
  });
});

describe("Manual chart builder in the workbench", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
    sessionStorage.clear();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function stubWorkbench(extra?: (url: string, method: string, init?: RequestInit) => Response | null) {
    const calls: Array<{ url: string; method: string; body?: string }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? "GET").toUpperCase();
        calls.push({ url, method, body: init?.body ? String(init.body) : undefined });
        const custom = extra?.(url, method, init);
        if (custom) return custom;
        const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
        if (url.includes("/grid")) {
          return json({
            dataset_id: "ds-1",
            version_number: 1,
            columns: ["region", "channel", "revenue"],
            rows: [
              { region: "Riyadh", channel: "Online", revenue: 100 },
              { region: "Jeddah", channel: "Store", revenue: 200 },
            ],
            total_rows: 2,
            pii_masked: true,
          });
        }
        if (url.includes("/saved-charts") && method === "GET") {
          return json([{ id: "sc-1", dataset_id: "ds-1", spec: { chart_type: "bar", x_field: "region", y_field: "revenue", title: "Saved rev" }, source: "user_created", size: "md" }]);
        }
        if (url.includes("/charts/data")) {
          const spec = JSON.parse(String(init?.body));
          return json({ mizan_chart: 1, dataset_id: "ds-1", version_number: 1, spec, data: dataFor(spec.chart_type) });
        }
        if (url.includes("/saved-charts/sc-1") && method === "DELETE") return new Response(null, { status: 204 });
        return json([]);
      }),
    );
    return calls;
  }

  it("switching chart type keeps the X/Y mapping and adds a series for stacked bars", async () => {
    stubWorkbench();
    render(
      <DatasetWorkbenchPanel projectId="p-1" datasetId="ds-1" datasetName="Sales" canMutate={true} csrfToken="c" onAuthFailure={() => {}} onDatasetVersionCreated={async () => {}} />,
    );
    await waitFor(() => {
      expect((document.getElementById("chart-x-select") as HTMLSelectElement).value).toBe("region");
      expect((document.getElementById("chart-y-select") as HTMLSelectElement).value).toBe("revenue");
    });

    fireEvent.click(screen.getByTestId("chart-type-stacked_bar"));
    expect((document.getElementById("chart-x-select") as HTMLSelectElement).value).toBe("region");
    expect((document.getElementById("chart-y-select") as HTMLSelectElement).value).toBe("revenue");
    expect((document.getElementById("chart-series-select") as HTMLSelectElement).value).toBe("channel");

    fireEvent.click(screen.getByTestId("chart-type-histogram"));
    expect(document.getElementById("chart-y-select")).toBeNull(); // histogram uses one numeric field + bins
    expect(document.getElementById("chart-bins-input")).not.toBeNull();
    expect((document.getElementById("chart-x-select") as HTMLSelectElement).value).toBe("revenue");

    fireEvent.click(screen.getByTestId("chart-type-bar"));
    // round trip restores the original category axis and measure
    expect((document.getElementById("chart-x-select") as HTMLSelectElement).value).toBe("region");
    expect((document.getElementById("chart-y-select") as HTMLSelectElement).value).toBe("revenue");

    fireEvent.click(screen.getByTestId("build-chart-btn"));
    await waitFor(() => expect(screen.getByTestId("builder-chart-svg")).toBeInTheDocument());
  });

  it("deletes a saved chart only after confirmation and server success", async () => {
    const calls = stubWorkbench();
    render(
      <DatasetWorkbenchPanel projectId="p-1" datasetId="ds-1" datasetName="Sales" canMutate={true} csrfToken="c" onAuthFailure={() => {}} onDatasetVersionCreated={async () => {}} />,
    );
    await waitFor(() => expect(screen.getByTestId("saved-chart-card-sc-1")).toBeInTheDocument());
    fireEvent.click(screen.getByTestId("delete-chart-asset-sc-1"));
    expect(screen.getByTestId("workbench-delete-dialog")).toBeInTheDocument();
    expect(screen.getByTestId("saved-chart-card-sc-1")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("workbench-delete-dialog-confirm"));
    await waitFor(() => expect(screen.queryByTestId("saved-chart-card-sc-1")).not.toBeInTheDocument());
    expect(calls.some((c) => c.method === "DELETE" && c.url.includes("/saved-charts/sc-1"))).toBe(true);
  });

  it("keeps the item and shows the error when the server refuses the deletion", async () => {
    stubWorkbench((url, method) =>
      url.includes("/saved-charts/sc-1") && method === "DELETE"
        ? new Response(JSON.stringify({ detail: "Insufficient workspace permissions." }), { status: 403, headers: { "Content-Type": "application/json" } })
        : null,
    );
    render(
      <DatasetWorkbenchPanel projectId="p-1" datasetId="ds-1" datasetName="Sales" canMutate={true} csrfToken="c" onAuthFailure={() => {}} onDatasetVersionCreated={async () => {}} />,
    );
    await waitFor(() => expect(screen.getByTestId("saved-chart-card-sc-1")).toBeInTheDocument());
    fireEvent.click(screen.getByTestId("delete-chart-asset-sc-1"));
    fireEvent.click(screen.getByTestId("workbench-delete-dialog-confirm"));
    await waitFor(() => expect(screen.getByTestId("workbench-delete-dialog")).toHaveTextContent("Insufficient workspace permissions."));
    expect(screen.getByTestId("saved-chart-card-sc-1")).toBeInTheDocument();
  });
});
