import { describe, expect, it } from "vitest";
import raw from "../../public/data/scenarios.json";
import { fromApi, headline, type CheckResult, type Scenario } from "./check";

const scenarios = (raw as unknown as { scenarios: Scenario[] }).scenarios;
const byId = (id: string) => scenarios.find((s) => s.id === id)!;

describe("recorded scenarios", () => {
  it("each has a unified diff with a/ and b/ prefixes for its file", () => {
    for (const s of scenarios) {
      expect(s.patch, s.id).toContain(`--- a/${s.file}`);
      expect(s.patch, s.id).toContain(`+++ b/${s.file}`);
    }
  });
  it("block exactly the changes that open a route or break a flow", () => {
    for (const s of scenarios) {
      const r = s.result;
      expect(r.blocked, s.id).toBe(r.regressions.length > 0 || r.broken_flows.length > 0);
    }
    expect(byId("best-fix").result.blocked).toBe(false);
    expect(byId("drop-passrole").result.broken_flows).toContain("preview-exec-role");
    expect(byId("triage-reads-customers").result.opened.length).toBeGreaterThan(0);
  });
  it("draw every route from its foothold", () => {
    for (const s of scenarios) for (const c of [...s.result.opened, ...s.result.closed]) expect(c.route.length, c.id).toBeGreaterThan(1);
  });
});

describe("fromApi", () => {
  it("splits the API's route text and flattens broken flows", () => {
    const r = fromApi({
      decision: "deny", reason: "opens 1", regressions: ["F-1"], unchanged: 12, accepted: ["F-9"],
      opened: [{ id: "F-1", kind: "opened", verdict: "reachable", before: null, after: "reachable", route: "Any GitHub user → build → gha-preview" }],
      changed: [], closed: [], broken_flows: [{ id: "deploy-api" }],
    });
    expect(r.blocked).toBe(true);
    expect(r.opened[0].route).toEqual(["Any GitHub user", "build", "gha-preview"]);
    expect(r.broken_flows).toEqual(["deploy-api"]);
  });
  it("passes a change the API allows", () => {
    const r = fromApi({ decision: "none", regressions: [], unchanged: 11, opened: [], changed: [], broken_flows: [],
      closed: [{ id: "F-2", kind: "closed", verdict: "reachable", before: "reachable", after: null, route: ["a", "b"] }] });
    expect(r.blocked).toBe(false);
    expect(headline(r)).toBe("Passes: closes 1 route and breaks no intended flow.");
  });
});

describe("headline", () => {
  const base: CheckResult = { blocked: true, opened: [], changed: [], closed: [], regressions: [], unchanged: 0, broken_flows: [], accepted: [] };
  it("names what blocks the change", () => {
    expect(headline({ ...base, broken_flows: ["a", "b"] })).toBe("Blocked: this change breaks 2 intended flows.");
    expect(headline(byId("triage-reads-customers").result)).toBe("Blocked: this change opens 1 route to production data.");
  });
});
