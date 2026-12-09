import { beforeEach, describe, expect, it } from "vitest";

import { readWorkspaceUrlState, writeWorkspaceUrlState } from "@/lib/urlState";

describe("URL State Synchronization", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/");
  });

  it("ignores invalid tab, malformed UUIDs, and out-of-range stages", () => {
    window.history.replaceState(
      null,
      "",
      "/?tab=invalid&ws=not-a-uuid&project=1234&dataset=bad&stage=99",
    );
    expect(readWorkspaceUrlState()).toEqual({});
  });

  it("persists and reads valid tab, UUIDs, and stage 1..12", () => {
    const ws = "11111111-1111-1111-1111-111111111111";
    const project = "22222222-2222-2222-2222-222222222222";
    const dataset = "33333333-3333-3333-3333-333333333333";

    writeWorkspaceUrlState({ tab: "workflow", ws, project, dataset, stage: 4 });
    expect(readWorkspaceUrlState()).toEqual({
      tab: "workflow",
      ws,
      project,
      dataset,
      stage: 4,
    });
  });
});
