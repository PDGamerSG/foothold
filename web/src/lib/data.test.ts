import { describe, expect, it } from "vitest";
import raw from "../../public/data/acme.json";
import type { SiteData } from "./types";
import { bestFix, chalkHops, chokeRanks, closesCount, cutOf, findingById, findingsThrough, groupByJewel, isChalk, routeKeys } from "./data";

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

  it("counts the routes through a hold from each route's own holds", () => {
    const through = findingsThrough(data.findings, "arn:aws:iam::111122223333:role/gha-preview");
    expect(through.map((f) => f.id).sort()).toEqual(["F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"]);
    expect(findingsThrough(data.findings, "github:anyone")).toHaveLength(3);
    expect(findingsThrough(data.findings, "lambda-admin-exec-not-a-hold")).toEqual([]);
  });

  it("ranks choke points by that count, interior holds only", () => {
    const ranks = chokeRanks(data.findings);
    expect(ranks.get("arn:aws:iam::111122223333:role/prod-api-exec")).toBe(1); // 8 routes
    expect(ranks.get("arn:aws:iam::111122223333:role/gha-preview")).toBe(2); // 4, tied with build
    expect(ranks.get("acme/web:.github/workflows/preview.yml#build")).toBe(2);
    expect(ranks.get("arn:aws:iam::111122223333:user/lena")).toBe(4); // 2, after 8, 4, 4
    // Footholds and crown jewels start and end routes; they are not choke points.
    expect(ranks.has("github:anyone")).toBe(false);
    expect(ranks.has("arn:aws:s3:::acme-prod-customer-data")).toBe(false);
    // A hold no route passes through has no rank.
    expect(ranks.has("arn:aws:iam::111122223333:role/lambda-admin-exec")).toBe(false);
  });
});

describe("chalk hops", () => {
  it("draws every hop of an unknown route in chalk", () => {
    const f = findingById(data, "F-c1234e")!;
    expect(isChalk(f)).toBe(true);
    expect([...chalkHops(f)]).toEqual(f.hops.map((h) => h.id));
  });
  it("draws only the unknown hops of a reachable route in chalk", () => {
    const f = findingById(data, "F-5b7793")!;
    expect(isChalk(f)).toBe(false);
    expect(chalkHops(f).size).toBe(0);
    const mixed = { ...f, hops: f.hops.map((h, i) => (i === 1 ? { ...h, verdict: "unknown" as const } : h)) };
    expect([...chalkHops(mixed)]).toEqual([f.hops[1].id]);
  });
});
