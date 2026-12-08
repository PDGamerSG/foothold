import { describe, expect, it } from "vitest";
import raw from "../../../public/data/acme.json";
import { bestFix } from "@/lib/data";
import type { SiteData } from "@/lib/types";
import { breaksLabel, diffBody, diffFile, HERO_ROUTE, holdCallouts, ledgeLegend, rejectedFixes } from "./copy";

const data = raw as unknown as SiteData;
const hero = data.findings.find((f) => f.id === HERO_ROUTE)!;

describe("ledgeLegend", () => {
  it("lists the ledges summit first, with counts that add up to the graph", () => {
    const rows = ledgeLegend(data);
    expect(rows.map((r) => r.level)).toEqual(["L4", "L3", "L2", "L1", "L0"]);
    expect(rows.map((r) => r.name)).toEqual(["Data", "Cloud", "CI", "Agents", "Identity"]);
    expect(rows.reduce((s, r) => s + r.count, 0)).toBe(data.stats.nodes);
  });
  it("describes each ledge from the nodes and edges on it", () => {
    const detail = Object.fromEntries(ledgeLegend(data).map((r) => [r.level, r.detail]));
    expect(detail.L0).toBe("7 footholds, 5 credentials they hold");
    expect(detail.L1).toBe("1 coding agent in CI, 1 MCP server");
    expect(detail.L2).toBe("3 GitHub Actions jobs that get cloud tokens");
    expect(detail.L3).toBe("5 IAM roles and 4 users, with 6 escalations");
    expect(detail.L4).toBe("2 crown jewels: acme-prod-customer-data, db-password");
  });
});

describe("holdCallouts", () => {
  it("names the role of every hold on the hero route, foothold to crown jewel", () => {
    const c = holdCallouts(hero);
    expect(c.map((x) => x.role)).toEqual(["foothold", "preview.yml", "OIDC role", "escalation", "crown jewel"]);
    expect(c.map((x) => x.name)).toEqual(["Any GitHub user", "build", "gha-preview", "prod-api-exec", "acme-prod-customer-data"]);
    expect(c.map((x) => x.layer)).toEqual(["identity", "ci", "cloud", "cloud", "data"]);
  });
});

describe("diff helpers", () => {
  const diff = bestFix(hero)!.diff!;
  it("keeps only the hunk lines", () => {
    const body = diffBody(diff);
    expect(body).not.toMatch(/^(--- a\/|\+\+\+ b\/|@@ )/m);
    expect(body.split("\n")[0]).toContain('"Effect": "Allow"');
    expect(body).toContain('-                  "iam:PassRole"');
    expect(body.endsWith("\n")).toBe(false);
  });
  it("names the changed file", () => {
    expect(diffFile(diff)).toBe("authz.json");
    expect(diffFile("no header")).toBeNull();
  });
});

describe("rejected fixes", () => {
  it("takes the first two candidates that break an intended flow", () => {
    const r = rejectedFixes(hero);
    expect(r.map((f) => f.candidate)).toEqual(["drop-id-token:acme/web:preview.yml#build", "remove-action:lambda:CreateFunction@gha-preview"]);
    expect(r.map(breaksLabel)).toEqual(["Breaks 4 flows", "Breaks preview-functions"]);
  });
});
