import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PreprocessingCenterPanel } from "@/components/WorkspaceShell/PreprocessingCenterPanel";
import i18n from "@/i18n";
import type {
  PreprocessingAnalysisResponse,
  PreprocessingOperationSpec,
  PrepTabPayloads,
} from "@/services/preprocessingClient";

import { DataGrid } from "./DataGrid";
import { PrepPreviewTabs } from "./PrepPreviewTabs";

const CATALOG: PreprocessingOperationSpec[] = [
  {
    key: "missing_median",
    category: "missing_values",
    title_en: "Fill Missing with Median",
    title_ar: "تعويض القيم المفقودة بالوسيط",
    description_en: "Impute missing numeric cells with the column median.",
    description_ar: "تعويض القيم المفقودة بالوسيط.",
    risk_level: "low",
    is_destructive: false,
    requires_columns: true,
    supports_numeric_only: true,
    reversible: true,
    parameters: [],
  },
  {
    key: "missing_mode",
    category: "missing_values",
    title_en: "Fill Missing with Mode",
    title_ar: "تعويض القيم المفقودة بالمنوال",
    description_en: "Impute with the most frequent value.",
    description_ar: "تعويض بالقيمة الأكثر تكراراً.",
    risk_level: "low",
    is_destructive: false,
    requires_columns: true,
    supports_numeric_only: false,
    reversible: true,
    parameters: [],
  },
  {
    key: "dup_full_row",
    category: "duplicate_handling",
    title_en: "Deduplicate Full Rows",
    title_ar: "إزالة التكرار الكامل للصفوف",
    description_en: "Remove exact duplicates.",
    description_ar: "إزالة الصفوف المتطابقة.",
    risk_level: "medium",
    is_destructive: true,
    requires_columns: false,
    supports_numeric_only: false,
    reversible: true,
    parameters: [],
  },
];

const ANALYSIS: PreprocessingAnalysisResponse = {
  dataset_id: "ds-1",
  version_number: 1,
  analyzed_rows: 4,
  sampled: false,
  source: {
    name: "Sales",
    source_type: "csv",
    original_filename: "sales.csv",
    byte_size: 2048,
    status: "ready",
    current_version_number: 1,
    version_count: 1,
  },
  profile: {
    row_count: 4,
    column_count: 2,
    duplicate_row_count: 1,
    missing_cells: 1,
    missing_ratio: 0.125,
    quality_score: 91.2,
    mixed_type_columns: [],
    columns: [
      {
        name: "revenue",
        dtype: "float64",
        kind: "numeric",
        non_null_count: 3,
        missing_count: 1,
        missing_ratio: 0.25,
        unique_count: 3,
        mean: 10,
        std: 1,
        min: 9,
        max: 11,
        median: 10,
        q25: 9.5,
        q75: 10.5,
        outlier_count: 0,
        invalid_count: 0,
        top_values: [],
      },
      {
        name: "region",
        dtype: "str",
        kind: "categorical",
        non_null_count: 4,
        missing_count: 0,
        missing_ratio: 0,
        unique_count: 2,
        mean: null,
        std: null,
        min: null,
        max: null,
        median: null,
        q25: null,
        q75: null,
        outlier_count: 0,
        invalid_count: 0,
        top_values: [{ value: "Riyadh", count: 3 }],
      },
    ],
    sample: {
      columns: ["revenue", "region"],
      rows: [
        { revenue: 9, region: "Riyadh" },
        { revenue: null, region: "Jeddah" },
      ],
    },
    quality_indicators: [
      { key: "completeness", label_ar: "اكتمال البيانات", label_en: "Completeness", value: 87.5, status: "warning" },
    ],
  },
  operations: [
    {
      operation_key: "missing_median",
      category: "missing_values",
      recommended: true,
      reason_ar: "قيمة مفقودة واحدة في revenue",
      reason_en: "1 missing value in revenue",
      detected_columns: ["revenue"],
      detection_reliable: true,
      affected_row_count: 1,
      affected_cells_count: 1,
      per_column_counts: { revenue: 1 },
      sample: {},
    },
    {
      operation_key: "missing_mode",
      category: "missing_values",
      recommended: false,
      reason_ar: "",
      reason_en: "",
      detected_columns: [],
      detection_reliable: true,
      affected_row_count: 0,
      affected_cells_count: 0,
      per_column_counts: {},
      sample: {},
    },
  ],
};

const TAB_PAYLOAD: PrepTabPayloads = {
  affected_data: {
    columns: ["revenue", "region"],
    rows: [{ row_index: 1, values: { revenue: null, region: "Jeddah" }, affected_columns: ["revenue"], issue_columns: [] }],
    total_affected_rows: 1,
    affected_cells_count: 1,
    per_column_counts: { revenue: 1 },
    sample_size: 1,
    truncated: false,
  },
  processing_results: {
    rows_before: 4,
    rows_after: 4,
    cols_before: 2,
    cols_after: 2,
    processed_rows: 1,
    changed_rows: 1,
    changed_cells: 1,
    removed_rows: 0,
    added_columns: [],
    removed_columns: [],
    failed_rows_count: 1,
    failed_rows: {
      columns: ["revenue", "region"],
      rows: [{ row_index: 3, values: { revenue: "abc", region: "Dammam" }, failed_columns: ["revenue"] }],
    },
    per_column: [{ column: "revenue", changed_cells: 1, failed_cells: 1, affected_cells: 1 }],
    warnings: [],
    validation_passed: true,
    violations: [],
    status: "completed_with_failures",
  },
  output_sample: {
    columns: ["revenue", "region"],
    rows: [
      {
        row_index: 1,
        values: { revenue: 10, region: "Jeddah" },
        original: { revenue: null },
        changed_columns: ["revenue"],
        added_columns: [],
      },
    ],
    changed_rows_count: 1,
    changed_cells_count: 1,
    changed_cells_per_column: { revenue: 1 },
    removed_rows_count: 0,
    removed_rows_sample: [],
    removed_rows_columns: [],
    added_columns: [],
    removed_columns: [],
    sample_size: 1,
    truncated: false,
  },
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function stubFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/preprocessing/catalog")) return json(CATALOG);
      if (url.includes("/preprocessing/analysis")) return json(ANALYSIS);
      if (url.includes("/preprocessing/recommendations") || url.includes("/preprocessing/history")) return json([]);
      return json({});
    }),
  );
}

function renderPanel() {
  return render(
    <PreprocessingCenterPanel
      datasetId="ds-1"
      datasetName="sales.csv"
      columns={["revenue", "region"]}
      canMutate={true}
      csrfToken="csrf"
      onDatasetVersionCreated={async () => {}}
    />,
  );
}

describe("Advanced Data Preparation Center", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    sessionStorage.clear();
  });

  it("stage 1 shows source, ingestion, and profiling sections", async () => {
    stubFetch();
    renderPanel();
    expect(screen.getByTestId("prep-stage1-section-source")).toBeInTheDocument();
    expect(screen.getByTestId("prep-stage1-section-ingestion")).toBeInTheDocument();
    expect(screen.getByTestId("prep-stage1-section-profiling")).toBeInTheDocument();
    expect(screen.getByTestId("prep-active-stage-title")).toHaveTextContent(
      "Stage 1 — Automatic Data Ingestion & Understanding",
    );
    await waitFor(() => expect(screen.getByTestId("prep-profile-columns")).toBeInTheDocument());
    expect(screen.getByText("sales.csv", { selector: "div" })).toBeInTheDocument();
    expect(within(screen.getByTestId("prep-profile-sample")).getAllByTestId("prep-grid-row")).toHaveLength(2);
    expect(screen.getByTestId("prep-ingestion-status")).toHaveTextContent("Complete");
  });

  it("shows recommended labels and auto-selects detected columns that stay editable", async () => {
    sessionStorage.setItem("mizan_prep_stage_ds-1", "3");
    sessionStorage.setItem("mizan_prep_done_ds-1", JSON.stringify([1, 2]));
    stubFetch();
    renderPanel();

    await waitFor(() => expect(screen.getByTestId("prep-op-recommended-missing_median")).toBeInTheDocument());
    expect(screen.getByTestId("prep-op-recommended-missing_median")).toHaveTextContent("Recommended");
    expect(screen.queryByTestId("prep-op-recommended-missing_mode")).not.toBeInTheDocument();
    // Every operation of the stage is listed, not only recommended ones
    expect(screen.getByTestId("prep-op-missing_mode")).toBeInTheDocument();
    expect(screen.getByTestId("prep-op-dup_full_row")).toBeInTheDocument();
    // No separate "generate recommendations" button any more
    expect(screen.queryByTestId("preproc-generate-recs-btn")).not.toBeInTheDocument();

    const chip = await screen.findByTestId("prep-col-chip-revenue");
    await waitFor(() => expect(chip).toHaveAttribute("aria-checked", "true"));
    expect(screen.getByTestId("prep-col-chip-region")).toHaveAttribute("aria-checked", "false");
    expect(screen.getByTestId("prep-columns-auto")).toBeInTheDocument();
    expect(screen.getByTestId("prep-affected-count")).toHaveTextContent("Affected rows before execution: 1");

    fireEvent.click(chip);
    expect(chip).toHaveAttribute("aria-checked", "false");
    fireEvent.click(screen.getByTestId("prep-col-chip-region"));
    expect(screen.getByTestId("prep-col-chip-region")).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByTestId("prep-columns-reset"));
    expect(screen.getByTestId("prep-col-chip-revenue")).toHaveAttribute("aria-checked", "true");
    expect(screen.getByTestId("prep-col-chip-region")).toHaveAttribute("aria-checked", "false");
  });

  it("shows the backend validation message when a preview is rejected", async () => {
    sessionStorage.setItem("mizan_prep_stage_ds-1", "3");
    sessionStorage.setItem("mizan_prep_done_ds-1", JSON.stringify([1, 2]));
    const message = "لم يتم اكتشاف أعمدة مؤهلة — No eligible columns were detected";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/preprocessing/catalog")) return json(CATALOG);
        if (url.includes("/preprocessing/analysis")) return json(ANALYSIS);
        if (url.includes("/preprocessing/preview")) return json({ detail: message }, 422);
        if (url.includes("/preprocessing/")) return json([]);
        return json({});
      }),
    );
    renderPanel();
    await screen.findByTestId("prep-op-missing_median");
    fireEvent.click(screen.getByTestId("preproc-preview-btn"));
    await waitFor(() => expect(screen.getByTestId("prep-op-error")).toHaveTextContent(message));
  });

  it("renders the three preview tabs with rows from a mocked response", () => {
    render(<PrepPreviewTabs isAr={false} mode="preview" {...TAB_PAYLOAD} />);

    const affected = screen.getByTestId("prep-tabpanel-affected");
    const affectedRows = within(affected).getAllByTestId("prep-grid-row");
    expect(affectedRows).toHaveLength(1);
    expect(affected.querySelector('[data-cell-state="affected"]')).not.toBeNull();

    fireEvent.click(screen.getByTestId("prep-tab-results"));
    const results = screen.getByTestId("prep-tabpanel-results");
    expect(within(results).getByText("Failed rows")).toBeInTheDocument();
    expect(within(results).getAllByTestId("prep-grid-row")).toHaveLength(1);
    expect(results.querySelector('[data-cell-state="issue"]')).not.toBeNull();

    fireEvent.click(screen.getByTestId("prep-tab-output"));
    const output = screen.getByTestId("prep-tabpanel-output");
    expect(within(output).getAllByTestId("prep-grid-row")).toHaveLength(1);
    const changed = output.querySelector('[data-cell-state="changed"]');
    expect(changed).not.toBeNull();
    expect(changed).toHaveTextContent("10");
    expect(changed).toHaveTextContent("null");
  });

  it("data grid shows a clear empty state and paginates", () => {
    const { rerender } = render(
      <DataGrid isAr={false} columns={["a"]} rows={[]} emptyTitle="Nothing here" />,
    );
    expect(screen.getByTestId("prep-data-grid-empty")).toHaveTextContent("Nothing here");

    const rows = Array.from({ length: 30 }, (_, i) => ({ key: String(i), rowLabel: i + 1, values: { a: i } }));
    rerender(<DataGrid isAr={false} columns={["a"]} rows={rows} pageSize={10} />);
    expect(screen.getAllByTestId("prep-grid-row")).toHaveLength(10);
    expect(screen.getByTestId("prep-data-grid-count")).toHaveTextContent("Showing 1–10 of 30");
    fireEvent.click(screen.getByTestId("prep-data-grid-next"));
    expect(screen.getByTestId("prep-data-grid-count")).toHaveTextContent("Showing 11–20 of 30");
  });
});
