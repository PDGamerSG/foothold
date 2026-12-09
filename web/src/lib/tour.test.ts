import { describe, expect, it } from "vitest";
import { layerTotals, STOPS, stepFromSearch, tourHref } from "./tour";

describe("tour", () => {
  it("reads ?step= as a 1-based stop and falls back to the first", () => {
    expect(stepFromSearch("?step=1")).toBe(0);
    expect(stepFromSearch("?step=6")).toBe(5);
    expect(stepFromSearch("?step=7")).toBe(0);
    expect(stepFromSearch("?step=0")).toBe(0);
    expect(stepFromSearch("?step=two")).toBe(0);
    expect(stepFromSearch("")).toBe(0);
  });

  it("clamps links to the tour's stops", () => {
    expect(tourHref(-1)).toBe("/tour?step=1");
    expect(tourHref(2)).toBe("/tour?step=3");
    expect(tourHref(STOPS.length + 3)).toBe(`/tour?step=${STOPS.length}`);
  });

  it("groups store labels into the four input layers and drops the rest", () => {
    const totals = layerTotals([["Identity", 7], ["Credential", 5], ["Job", 5], ["Workflow", 5], ["Principal", 13], ["Agent", 2], ["McpServer", 1], ["Evidence", 73], ["Finding", 13]]);
    expect(totals).toEqual([
      { layer: "people", count: 12 },
      { layer: "github", count: 10 },
      { layer: "aws", count: 13 },
      { layer: "agents", count: 3 },
    ]);
  });
});
