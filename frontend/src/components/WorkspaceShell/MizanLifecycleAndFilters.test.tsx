import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PublishChartModal } from "@/components/charts/PublishChartModal";
import { ClientTestExplanations } from "@/components/WorkspaceShell/ClientTestExplanations";
import { detectUploadFileDescriptor } from "@/services/datasetClient";

describe("File signature detection, client explanations, and chart publishing", () => {
  it("detects actual file format from content signatures even when extension is wrong", async () => {
    const csvInXlsx = new File(["order_date,revenue\n2026-01-01,120\n"], "sales.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    const res = await detectUploadFileDescriptor(csvInXlsx);
    expect(res.sourceType).toBe("csv");
    expect(res.extensionType).toBe("xlsx");
    expect(res.extensionMismatch).toBe(true);
    expect(res.corruptedReason).toBeNull();

    const parquetFile = new File([new Uint8Array([0x50, 0x41, 0x52, 0x31, 0x00, 0x01])], "metrics.bin");
    const pqRes = await detectUploadFileDescriptor(parquetFile);
    expect(pqRes.sourceType).toBe("parquet");

    const htmlFile = new File(["<!DOCTYPE html><html><body>hi</body></html>"], "bad.csv");
    const htmlRes = await detectUploadFileDescriptor(htmlFile);
    expect(htmlRes.sourceType).toBeNull();
    expect(htmlRes.corruptedReason).toBeTruthy();
  });

  it("renders client-friendly test explanations with business impact and next actions", () => {
    render(
      <ClientTestExplanations
        stageKey="profiling_quality"
        isAr={false}
        out={{
          row_count: 100,
          column_count: 6,
          duplicate_row_count: 3,
          quality_warnings: [{ code: "high_null_ratio", message: "nulls in revenue" }],
        }}
      />,
    );
    expect(screen.getByTestId("client-friendly-test-explanations")).toBeInTheDocument();
    expect(screen.getByText("Missing Value Detection")).toBeInTheDocument();
    expect(screen.getByText("Duplicate Record Check")).toBeInTheDocument();
    expect(screen.getAllByText(/Business impact:/i).length).toBeGreaterThan(0);
  });

  it("renders PublishChartModal with destination options and explicit approval button", () => {
    render(
      <PublishChartModal
        open={true}
        onClose={vi.fn()}
        datasetId="ds-1"
        csrfToken="csrf-1"
        isAr={false}
        chartTitle="Revenue by Region"
        chartSpec={{ mizan_chart: 1, spec: { chart_type: "bar", x_field: "region", y_field: "revenue" } }}
        existingDashboards={[
          {
            id: "dash-1",
            tenant_id: "t-1",
            project_id: "p-1",
            dataset_id: "ds-1",
            title: "Executive Overview",
            description: null,
            widgets: [],
            created_at: "2026-12-09T00:00:00Z",
          },
        ]}
      />,
    );
    expect(screen.getByTestId("publish-chart-modal")).toBeInTheDocument();
    expect(screen.getByTestId("confirm-publish-chart-btn")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Revenue by Region")).toBeInTheDocument();
  });
});
