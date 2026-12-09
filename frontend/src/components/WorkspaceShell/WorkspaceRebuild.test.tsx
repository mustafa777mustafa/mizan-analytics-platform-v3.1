import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DatasetUploadWizard } from "@/components/WorkspaceShell/DatasetUploadWizard";
import { DatasetWorkbenchPanel } from "@/components/WorkspaceShell/DatasetWorkbenchPanel";
import { KpiManagerPanel } from "@/components/WorkspaceShell/KpiManagerPanel";
import { PreprocessingCenterPanel } from "@/components/WorkspaceShell/PreprocessingCenterPanel";
import { StructuredOutputRenderer } from "@/components/WorkspaceShell/StructuredOutputRenderer";
import i18n from "@/i18n";

describe("Workspace Rebuild Interactive Workflows", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("en");
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    sessionStorage.clear();
  });

  it("renders StructuredOutputRenderer using data tables without exposing raw JSON by default", () => {
    render(
      <StructuredOutputRenderer
        mode="output"
        isAr={false}
        testId="structured-output-renderer"
        payload={{
          row_count: 250,
          dataset_name: "sales_q4.csv",
          quality_checks: [
            { column: "revenue", null_count: 0, status: "pass" },
            { column: "region", null_count: 2, status: "warn" },
          ],
        }}
      />,
    );

    expect(screen.getByTestId("structured-output-renderer")).toBeInTheDocument();
    expect(screen.getByText("sales_q4.csv")).toBeInTheDocument();
    expect(screen.getByText("revenue")).toBeInTheDocument();
    expect(screen.getByText("region")).toBeInTheDocument();
    // Raw developer JSON payload is not rendered unless user explicitly expands optional disclosure
    expect(screen.queryByText(/"quality_checks":/i)).not.toBeInTheDocument();
  });

  it("enforces strict sequential 7-stage navigation inside PreprocessingCenterPanel", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/preprocessing/catalog")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/preprocessing/recommendations") || url.includes("/preprocessing/history")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );

    render(
      <PreprocessingCenterPanel
        datasetId="ds-seq-1"
        datasetName="orders.csv"
        columns={["order_id", "amount", "region"]}
        canMutate={true}
        csrfToken="csrf-1"
        onDatasetVersionCreated={async () => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("prep-step-btn-1")).toBeInTheDocument();
    });

    // Step 5 is prerequisite-locked initially; Stage 1 content is visible while Stage 5 panel is hidden
    expect(screen.getByTestId("prep-step-btn-5")).toBeDisabled();
    expect(screen.queryByTestId("prep-stage-5-merge-panel")).not.toBeInTheDocument();

    // Advance sequentially via Complete & Next -> unlocks and activates Stage 2
    fireEvent.click(screen.getByTestId("prep-next-stage-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("prep-step-btn-2")).not.toBeDisabled();
    });
    expect(sessionStorage.getItem("mizan_prep_stage_ds-seq-1")).toBe("2");

    // Advance through Stage 5 sequentially
    fireEvent.click(screen.getByTestId("prep-next-stage-btn"));
    fireEvent.click(screen.getByTestId("prep-next-stage-btn"));
    fireEvent.click(screen.getByTestId("prep-next-stage-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("prep-stage-5-merge-panel")).toBeInTheDocument();
    });
  });

  it("detects CSV saved with .xlsx extension, previews rows, and uploads as CSV upon user confirmation", async () => {
    const uploadedPayloads: Array<Record<string, unknown>> = [];
    class MockXhr {
      upload: { onprogress?: (e: ProgressEvent) => void } = {};
      onload: (() => void) | null = null;
      onerror: (() => void) | null = null;
      status = 200;
      responseText = '{"status":"uploaded"}';
      withCredentials = true;
      open() {}
      setRequestHeader() {}
      send() {
        this.onload?.();
      }
    }
    vi.stubGlobal("XMLHttpRequest", MockXhr as unknown as typeof XMLHttpRequest);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.includes("/uploads/init")) {
          uploadedPayloads.push(JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>);
          return new Response(
            JSON.stringify({
              dataset_id: "ds-csv-recovered",
              upload_id: "up-1",
              storage_key: "tenants/t/projects/p/sales.csv",
              upload_url: "/api/v1/uploads/up-1",
              required_headers: {},
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/uploads/up-1/complete")) {
          return new Response(
            JSON.stringify({
              id: "ds-csv-recovered",
              project_id: "proj-1",
              name: "fake_excel",
              source_type: "csv",
              status: "ready",
              current_version_number: 1,
              versions: [{ id: "v1", version_number: 1, metadata_snapshot: {} }],
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );

    render(
      <DatasetUploadWizard
        projectId="proj-1"
        csrfToken="csrf-1"
        existingDatasets={[]}
        onCompleted={async () => {}}
        onAuthFailure={() => {}}
      />,
    );

    const fakeXlsx = new File(["city;revenue\nRiyadh;1500\nJeddah;900\n"], "fake_excel.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });

    fireEvent.change(screen.getByTestId("wizard-file-input"), {
      target: { files: [fakeXlsx] },
    });

    await waitFor(() => {
      expect(screen.getByTestId("csv-in-xlsx-confirm-banner")).toBeInTheDocument();
    });
    expect(screen.getByTestId("csv-in-xlsx-preview-table")).toHaveTextContent("Riyadh");

    fireEvent.click(screen.getByTestId("confirm-import-as-csv-btn"));

    await waitFor(() => {
      expect(uploadedPayloads.length).toBeGreaterThan(0);
    });
    expect(uploadedPayloads[0].source_type).toBe("csv");
    expect(String(uploadedPayloads[0].original_filename)).toBe("fake_excel.csv");
  });

  it("shows AI vs User source badges, adds KPIs and Charts to Dashboard, and prevents duplicate additions", async () => {
    let dashboardState = {
      id: "dash-1",
      tenant_id: "t-1",
      project_id: "proj-1",
      dataset_id: "ds-1",
      title: "Executive Overview",
      description: null,
      widgets: [] as Array<Record<string, unknown>>,
      created_at: "2026-12-04T00:00:00Z",
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? "GET").toUpperCase();

        if (url.includes("/datasets/ds-1/kpis") && method === "GET") {
          return new Response(
            JSON.stringify([
              {
                id: "kpi-ai-1",
                project_id: "proj-1",
                dataset_id: "ds-1",
                name: "Total Revenue",
                label_ar: "إجمالي الإيرادات",
                label_en: "Total Revenue",
                formula: "SUM(revenue)",
                aggregation: "sum",
                value_column: "revenue",
                secondary_column: null,
                unit: "SAR",
                number_format: "0,0",
                business_value: "Core revenue metric",
                required_columns: ["revenue"],
                computed_value: 2400,
                is_valid: true,
                validation_message: null,
                is_ai_generated: true,
              },
            ]),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/projects/proj-1/dashboards") && method === "GET") {
          return new Response(JSON.stringify([dashboardState]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/dashboards/dash-1") && method === "PATCH") {
          const patch = JSON.parse(String(init?.body ?? "{}")) as {
            widgets?: Array<Record<string, unknown>>;
          };
          dashboardState = {
            ...dashboardState,
            widgets: patch.widgets ?? dashboardState.widgets,
          };
          return new Response(JSON.stringify(dashboardState), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/datasets/ds-1/grid")) {
          return new Response(
            JSON.stringify({
              dataset_id: "ds-1",
              version_number: 1,
              columns: ["city", "revenue"],
              rows: [
                { city: "Riyadh", revenue: 1500 },
                { city: "Jeddah", revenue: 900 },
              ],
              total_rows: 2,
              pii_masked: false,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        if (url.includes("/business-memory")) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url.includes("/datasets/ds-1/saved-charts")) {
          if (method === "POST") {
            const body = JSON.parse(String(init?.body ?? "{}")) as { spec: Record<string, unknown> };
            return new Response(
              JSON.stringify({ id: "saved-1", dataset_id: "ds-1", spec: body.spec, source: "user_created", size: "md" }),
              { status: 201, headers: { "Content-Type": "application/json" } },
            );
          }
          return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
        }
        if (url.includes("/datasets/ds-1/charts/data")) {
          const spec = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
          return new Response(
            JSON.stringify({
              mizan_chart: 1,
              dataset_id: "ds-1",
              version_number: 1,
              spec,
              data: {
                chart_type: spec.chart_type ?? "bar",
                title: "Revenue by City",
                x_label: "city",
                y_label: "sum(revenue)",
                categories: ["Riyadh", "Jeddah"],
                series: [{ name: "revenue", values: [1500, 900] }],
                points: [],
                bins: [],
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );

    render(
      <div>
        <KpiManagerPanel
          datasetId="ds-1"
          projectId="proj-1"
          columns={["city", "revenue"]}
          csrfToken="csrf-1"
          canMutate={true}
        />
        <DatasetWorkbenchPanel
          projectId="proj-1"
          datasetId="ds-1"
          datasetName="Sales"
          canMutate={true}
          csrfToken="csrf-1"
          onAuthFailure={() => {}}
          onDatasetVersionCreated={async () => {}}
        />
      </div>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("kpi-source-kpi-ai-1")).toHaveTextContent("AI Generated");
    });

    const addKpiBtn = screen.getByTestId("add-kpi-to-dashboard-kpi-ai-1");
    expect(addKpiBtn).not.toBeDisabled();
    fireEvent.click(addKpiBtn);

    await waitFor(() => {
      expect(screen.getByTestId("add-kpi-to-dashboard-kpi-ai-1")).toBeDisabled();
    });
    expect(screen.getByTestId("add-kpi-to-dashboard-kpi-ai-1")).toHaveTextContent("In Dashboard");
    expect(dashboardState.widgets).toHaveLength(1);

    // Build a chart manually and add it to the dashboard once (duplicate button becomes disabled)
    fireEvent.click(screen.getByTestId("build-chart-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("add-preview-chart-to-dashboard-btn")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId("add-preview-chart-to-dashboard-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("saved-charts-grid")).toBeInTheDocument();
      expect(screen.getByTestId("add-preview-chart-to-dashboard-btn")).toBeDisabled();
    });
    expect(dashboardState.widgets).toHaveLength(2);
  });
});
