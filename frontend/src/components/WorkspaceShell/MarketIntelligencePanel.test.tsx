import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarketIntelligencePanel } from "@/components/WorkspaceShell/MarketIntelligencePanel";

describe("MarketIntelligencePanel", () => {
  it("renders geographic inputs, market intelligence trigger, and interactive BI assistant", () => {
    render(
      <MarketIntelligencePanel
        projectId="proj-1"
        datasetId="ds-1"
        defaultIndustry="retail"
        isAr={false}
        csrfToken="csrf-1"
        canMutate={true}
      />,
    );

    expect(screen.getByTestId("market-intelligence-panel")).toBeInTheDocument();
    expect(screen.getByTestId("geo-country-input")).toBeInTheDocument();
    expect(screen.getByTestId("run-market-intelligence-btn")).toBeInTheDocument();
    expect(screen.getByTestId("bi-assistant-panel")).toBeInTheDocument();
    expect(screen.getByTestId("bi-assistant-ask-btn")).toBeInTheDocument();
  });
});
