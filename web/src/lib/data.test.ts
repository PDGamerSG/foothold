import { describe, expect, it } from "vitest";
import raw from "../../public/data/acme.json";
import type { SiteData } from "./types";
import { bestFix, closesCount, cutOf, findingById, groupByJewel, routeKeys } from "./data";

const data = raw as unknown as SiteData;

describe("data selectors", () => {
  it("groups the 13 routes by crown jewel, largest group first", () => {
    const groups = groupByJewel(data.findings);
    expect(groups.map((g) => [g.jewel.name, g.findings.length])).toEqual([
      ["acme-prod-customer-data", 7],
      ["db-password", 6],
    ]);
    expect(groups[0].findings[0].verdict).toBe("reachable");
  });

  it("finds the best tested fix and how many routes it closes", () => {
    const f = findingById(data, "F-5b7793")!;
    const fix = bestFix(f)!;
    expect(fix.title).toMatch(/^Let gha-preview pass only lambda-preview-exec/);
    expect(closesCount(fix)).toBe(4);
  });

  it("lists a route's node keys from foothold to crown jewel", () => {
    const f = findingById(data, "F-5b7793")!;
    const keys = routeKeys(f);
    expect(keys[0]).toBe("github:anyone");
    expect(keys.at(-1)).toBe("arn:aws:s3:::acme-prod-customer-data");
    expect(keys).toHaveLength(f.hops.length + 1);
  });

  it("finds the pitch the best tested fix cuts", () => {
    const cut = cutOf(findingById(data, "F-5b7793")!)!;
    expect(cut.index).toBe(2);
    expect(cut.edge).toBe("can_escalate_to:4c8d30ee3f2983e5");
    // A combined fix names two hops; the cut falls on the one on this route.
    const combined = findingById(data, "F-1a552d")!;
    const c = cutOf(combined)!;
    expect(c.edge).toBe("can_escalate_to:2638a8d9e972dcec");
    expect(c.index).toBe(2);
    // An accepted risk has no fix to cut.
    expect(cutOf(findingById(data, "F-1df10a")!)).toBeNull();
  });
});
