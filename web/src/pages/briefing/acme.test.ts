import { describe, expect, it } from "vitest";
import raw from "../../../public/data/acme.json";
import type { SiteData } from "@/lib/types";
import { asObjects, type Fallback } from "@/pages/dashboard/panels";
import {
  CHOKE_CYPHER, chokeFallback, chokeFrom, chokeItems, diffFiles, EXPOSURE_CYPHER, exposureFallback, exposureFrom, exposureItems,
  FIXES_CYPHER, fixesFallback, fixesFrom, fixItems, FLOWS_CYPHER, flowItems, flowOutcome, flowsFallback, flowsFrom, footholdOutcome,
  HEADLINE_CYPHER, headlineFallback, headlineFollow, headlineFrom, headlineSentence, JEWELS_CYPHER, jewelsFallback, jewelsFrom,
  jewelItems, pathNames, readNextItems, routeLine, TOP_ROUTE_CYPHER, topRouteFallback, topRouteFrom,
} from "./acme";

const data = raw as unknown as SiteData;
const rows = (f: Fallback) => asObjects(f.columns, f.rows);

describe("each fallback answers in the live query's columns", () => {
  const pairs: [string, string, Fallback][] = [
    ["headline", HEADLINE_CYPHER, headlineFallback(data)], ["jewels", JEWELS_CYPHER, jewelsFallback(data)],
    ["exposure", EXPOSURE_CYPHER, exposureFallback(data)], ["fixes", FIXES_CYPHER, fixesFallback(data)],
    ["choke", CHOKE_CYPHER, chokeFallback(data)], ["flows", FLOWS_CYPHER, flowsFallback(data)], ["top", TOP_ROUTE_CYPHER, topRouteFallback(data)],
  ];
  it.each(pairs)("%s", (_, cypher, fb) => {
    const ret = cypher.slice(Math.max(...[...cypher.matchAll(/^RETURN/gm)].map((m) => m.index)));
    for (const c of fb.columns) expect(ret, c).toMatch(new RegExp(`(AS ${c}\\b|[\\s,]${c}(,|\\s|$))`));
    for (const r of fb.rows) expect(r).toHaveLength(fb.columns.length);
  });
});

describe("the committed scan's answers", () => {
  it("headline counts match the scan's stats", () => {
    const h = headlineFrom(rows(headlineFallback(data)))!;
    expect(h).toMatchObject({ routes: data.stats.routes, reachable: data.stats.reachable, unknown: data.stats.unknown, closed: data.stats.closed_by_plan, planFixes: data.stats.plan_patches });
    expect(h.footholds).toBe(7);
    expect(h.jewels).toBe(2);
    expect(h.accepted).toBe(1);
  });

  it("every route is counted once per crown jewel and once per foothold", () => {
    const sum = (xs: { routes: number }[]) => xs.reduce((n, x) => n + x.routes, 0);
    expect(sum(jewelsFrom(rows(jewelsFallback(data))))).toBe(data.findings.length);
    expect(sum(exposureFrom(rows(exposureFallback(data))))).toBe(data.findings.length);
  });

  it("the footholds that reach both crown jewels come first", () => {
    const e = exposureFrom(rows(exposureFallback(data)));
    expect(e[0].name).toBe("Any GitHub user");
    expect(e.at(-1)!.jewels).toHaveLength(1);
  });

  it("the plan's fixes, in order, close what the plan closes and break nothing", () => {
    const x = fixesFrom(rows(fixesFallback(data)));
    expect(x.map((f) => f.step)).toEqual([1, 2, 3, 4, 5]);
    expect(x.reduce((n, f) => n + f.closed, 0)).toBe(data.plan!.closed.length);
    expect(x.every((f) => f.broken === 0)).toBe(true);
    expect(x[0].files).toEqual(["aws/authz.json"]);
  });

  it("the busiest choke point is the production Lambda's role", () => {
    const c = chokeFrom(rows(chokeFallback(data)));
    expect(c[0]).toMatchObject({ name: "prod-api-exec", routes: 8, total: data.findings.length });
    expect(c.length).toBeLessThanOrEqual(6);
  });

  it("every intended flow is listed once, none broken by the plan, with its evidence", () => {
    const f = flowsFrom(rows(flowsFallback(data)));
    expect(f.map((x) => x.id).sort()).toEqual(data.flows.map((x) => x.id).sort());
    expect(f.every((x) => x.brokenByPlan === 0)).toBe(true);
    expect(f.every((x) => x.evidence[0]?.text.startsWith("foothold.yml:"))).toBe(true);
  });

  it("the first route to read is the shortest reachable one from the widest foothold, not the accepted risk", () => {
    const t = topRouteFrom(rows(topRouteFallback(data)))!;
    expect(t.id).toBe("F-5b7793");
    expect(t.path[0]).toBe("Any GitHub user");
    expect(t.path.at(-1)).toBe("acme-prod-customer-data");
    expect(t.path).toHaveLength(t.hops + 1);
    expect(t.evidence.length).toBeGreaterThan(0);
    expect(readNextItems(t)[0].href).toBe("/explore?route=F-5b7793");
  });
});

describe("words", () => {
  it("the headline sentence", () => {
    expect(headlineSentence({ routes: 13, footholds: 7, jewels: 2, reachable: 12, unknown: 1 }))
      .toBe("13 routes from 7 footholds reach 2 crown jewels; 12 are reachable now, 1 unknown.");
    expect(headlineSentence({ routes: 1, footholds: 1, jewels: 1, reachable: 1, unknown: 0 }))
      .toBe("1 route from 1 foothold reaches 1 crown jewel; 1 is reachable now, 0 unknown.");
    expect(headlineSentence({ routes: 0, footholds: 0, jewels: 0, reachable: 0, unknown: 0 })).toBe("No route from a foothold reaches a crown jewel.");
  });
  it("what the plan does", () => {
    const h = { routes: 13, footholds: 7, jewels: 2, reachable: 12, unknown: 1, closed: 12, planFixes: 5, accepted: 1 };
    expect(headlineFollow(h)).toBe("The fix plan closes 12 of them with 5 changes. 1 route is accepted as a known risk, with a written reason and an expiry date.");
    expect(headlineFollow({ ...h, planFixes: 0, accepted: 0 })).toBe("There is no fix plan in this graph yet.");
  });
  it("one foothold's outcome", () => {
    const f = { name: "x", key: "x", routes: 3, reachable: 3, shortest: 4, jewels: ["a"], closed: 3, accepted: 0 };
    expect(footholdOutcome(f)).toBe("The fix plan closes all of them.");
    expect(footholdOutcome({ ...f, routes: 1, closed: 1 })).toBe("The fix plan closes it.");
    expect(footholdOutcome({ ...f, routes: 1, closed: 0, accepted: 1 })).toBe("The fix plan does not close any. 1 is accepted as a known risk.");
    expect(footholdOutcome({ ...f, closed: 1 })).toBe("The fix plan closes 1. 2 still open.");
  });
  it("one flow's outcome", () => {
    const f = { id: "deploy-api", description: "", verdict: "reachable", brokenByPlan: 0, breakers: 4, evidence: [] };
    expect(flowOutcome(f)).toBe("Still works after the fix plan. 4 tested fixes were rejected because they break it.");
    expect(flowOutcome({ ...f, breakers: 1 })).toBe("Still works after the fix plan. 1 tested fix was rejected because it breaks it.");
    expect(flowOutcome({ ...f, brokenByPlan: 1, breakers: 0 })).toBe("The fix plan breaks it.");
  });
  it("briefing lines carry the node link and the numbers", () => {
    const j = jewelItems(jewelsFrom(rows(jewelsFallback(data))))[0];
    expect(j.href).toBe("/node/arn%3Aaws%3As3%3A%3A%3Aacme-prod-customer-data");
    expect(j.detail).toMatch(/^7 routes \(7 reachable now\), the shortest 3 hops\. Reached from 7 footholds: /);
    expect(exposureItems(exposureFrom(rows(exposureFallback(data))))[0].detail).toContain("3 routes to 2 crown jewels");
    expect(fixItems(fixesFrom(rows(fixesFallback(data))))[0]).toMatchObject({ detail: "closes 6 routes, breaks 0 intended flows, 19 lines changed.", evidenceLabel: "Edits" });
    expect(flowItems(flowsFrom(rows(flowsFallback(data)))).every((i) => !i.text.endsWith("."))).toBe(true);
    expect(chokeItems(chokeFrom(rows(chokeFallback(data))))[0].detail).toBe("a cloud identity; 8 of 13 routes pass through it.");
  });
});

describe("parsing", () => {
  it("names along a stored path", () => {
    const p = JSON.stringify([{ src: { name: "a" }, dst: { name: "b" } }, { src: { name: "b" }, dst: { name: "c" } }]);
    expect(pathNames(p)).toEqual(["a", "b", "c"]);
    expect(pathNames("not json")).toEqual([]);
    expect(pathNames("[]")).toEqual([]);
    expect(routeLine({ id: "F", foothold: "a", jewel: "z", verdict: "reachable", hops: 2, path: [], evidence: [] })).toBe("a → … → z");
  });
  it("files a diff changes", () => {
    expect(diffFiles("--- a/x.json\n+++ b/x.json\n@@\n--- a/y.yml\n+++ b/y.yml\n")).toEqual(["x.json", "y.yml"]);
    expect(diffFiles(null)).toEqual([]);
  });
});
