import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { StructuredOutputRenderer } from "@/components/WorkspaceShell/StructuredOutputRenderer";

const analysisPayload = {
  mode: "crewai_crew_groq",
  summary_en: "Total revenue is 289159 across 120 rows.",
  agents_consulted: ["data_quality", "report_generation"],
  agent_stages: [
    {
      stage: "data_quality",
      agent_role: "Data Quality & PII Auditor",
      output: { findings: ["3 duplicate rows"], risks: ["4 outliers"] },
      guardrail_retries: 0,
    },
    {
      stage: "report_generation",
      agent_role: "Executive Reporting Compiler",
      output: {
        summary_ar: "إجمالي الإيرادات 289159.",
        summary_en: "Total revenue is 289159.",
        warnings: [],
      },
      guardrail_retries: 1,
    },
  ],
};

describe("AgentCrewTimeline inside StructuredOutputRenderer", () => {
  it("renders each crew stage in order with grounding status (English)", () => {
    render(<StructuredOutputRenderer isAr={false} payload={analysisPayload} />);

    const timeline = screen.getByTestId("agent-crew-timeline");
    const items = within(timeline).getAllByRole("listitem").filter((li) => li.closest("ol"));
    expect(within(timeline).getByText("Data Quality Agent")).toBeInTheDocument();
    expect(within(timeline).getByText("Report Generation Agent")).toBeInTheDocument();
    expect(items.length).toBeGreaterThanOrEqual(2);
    expect(within(timeline).getByText("3 duplicate rows")).toBeInTheDocument();
    expect(within(timeline).getByText("Grounded")).toBeInTheDocument();
    expect(within(timeline).getByText(/Corrected after 1 grounding/)).toBeInTheDocument();
    expect(within(timeline).getByText("Total revenue is 289159.")).toBeInTheDocument();
  });

  it("uses Arabic labels and the Arabic summary in RTL mode", () => {
    render(<StructuredOutputRenderer isAr payload={analysisPayload} />);
    const timeline = screen.getByTestId("agent-crew-timeline");
    expect(within(timeline).getByText("وكيل جودة البيانات")).toBeInTheDocument();
    expect(within(timeline).getByText("إجمالي الإيرادات 289159.")).toBeInTheDocument();
  });

  it("does not duplicate agent stages in the generic tables", () => {
    render(<StructuredOutputRenderer isAr={false} payload={analysisPayload} />);
    expect(screen.queryByText(/^agent stages/i)).not.toBeInTheDocument();
  });

  it("skips the timeline when no crew stages are present", () => {
    render(<StructuredOutputRenderer isAr={false} payload={{ mode: "rule_narrator" }} />);
    expect(screen.queryByTestId("agent-crew-timeline")).not.toBeInTheDocument();
  });
});
