import { describe, expect, it } from "vitest";
import raw from "../../../public/data/acme.json";
import type { SiteData } from "@/lib/types";
import { EXAMPLE_ROUTE, example, fixOutcomes, inputGroups, layerCounts, prVerdict, VERB_MEANING, verbCounts } from "./explain";
import { leadOf } from "./StepPanels";

const data = raw as unknown as SiteData;

describe("inputGroups", () => {
  it("puts every evidence file in exactly one group, with fact counts that add up", () => {
    const groups = inputGroups(data);
    const files = groups.flatMap((g) => g.files.map((f) => f.file));
    expect(new Set(files).size).toBe(files.length);
    expect(new Set(files)).toEqual(new Set(Object.values(data.evidence).map((e) => e.file)));
    expect(groups.flatMap((g) => g.files).reduce((s, f) => s + f.facts, 0)).toBe(Object.keys(data.evidence).length);
  });
  it("groups the Acme workflows together", () => {
    const wf = inputGroups(data).find((g) => g.kind === "workflows")!;
    expect(wf.files.every((f) => f.file.includes(".github/workflows/"))).toBe(true);
  });
});

describe("graph counts", () => {
  it("count every node once, by layer", () => {
    expect(layerCounts(data).reduce((s, l) => s + l.count, 0)).toBe(data.stats.nodes);
  });
  it("count every edge once and explain every relationship kind", () => {
    const verbs = verbCounts(data);
    expect(verbs.reduce((s, v) => s + v.count, 0)).toBe(data.stats.edges);
    for (const v of verbs) expect(VERB_MEANING[v.verb], v.verb).toBeDefined();
  });
});

describe("example route", () => {
  it("follows the pull-request route and its best fix", () => {
    const ex = example(data)!;
    expect(ex.finding.id).toBe(EXAMPLE_ROUTE);
    expect(ex.best?.best).toBe(true);
  });
  it("sorts every candidate fix into one outcome, best first", () => {
    const f = example(data)!.finding;
    const g = fixOutcomes(f);
    expect(g.accepted.length + g.breaks.length + g["no-effect"].length + g.other.length).toBe(f.fixes.length);
    expect(g.accepted[0].best).toBe(true);
    expect(g.breaks.every((x) => (x.broken_flows?.length ?? 0) > 0)).toBe(true);
  });
});

describe("pull request example", () => {
  it("fails the check when a route opens", () => {
    const pr = prVerdict(data)!;
    expect(pr.opened).toBeGreaterThan(0);
    expect(pr.fails).toBe(true);
  });
});

describe("leadOf", () => {
  it("states the scan's own figures", () => {
    const f = example(data)!.finding;
    expect(leadOf("routes", data, f).what).toContain(`${data.stats.routes} attack paths`);
    expect(leadOf("routes", data, f).what).toContain(`${data.stats.all_routes} routes in all`);
    expect(leadOf("fixes", data, f).what).toContain(`${f.fixes.length} candidate fixes`);
  });
});
