import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import acme from "../../public/data/acme.json";
import index from "../../public/data/repos/index.json";
import {
  acmeRoutesFromLive, acmeRoutesFromSite, describeFilter, filterRoutes, filterWarnings, fingerprint, mdCell, mdLink, NO_FILTER,
  rankRoutes, repoRoutesFromLive, repoRoutesFromScans, routesMarkdown, routeSources, SARIF_SCHEMA, warningsFrom, warningsMarkdown,
  warningsSarif, type RouteItem, type WarningItem,
} from "./queue";
import type { RepoIndexRow, RepoResult } from "./repos";
import type { SiteData } from "./types";

const site = acme as unknown as SiteData;
const repos = (index as { repos: RepoIndexRow[] }).repos.map(
  (r) => JSON.parse(readFileSync(new URL(`../../public/data/repos/${r.name}.json`, import.meta.url), "utf8")) as RepoResult,
);
const meta = { origin: "https://example.test", workspace: "Acme example", date: "2026-12-09", total: 2, filters: "none", source: "the committed scan" };

const route = (o: Partial<RouteItem> & { id: string }): RouteItem => ({
  verdict: "reachable", foothold: "Any GitHub user", jewel: "db", jewelKey: "db", hops: 4, jewelRoutes: 1, layers: [], techniques: [],
  fix: null, acceptedRisk: false, repo: null, kind: null, source: null, ...o,
});

describe("rankRoutes", () => {
  it("puts reachable first, then fewer hops, then crown jewels with more routes, then the ID", () => {
    const ranked = rankRoutes([
      route({ id: "F-9", verdict: "unknown", hops: 2, jewelRoutes: 9 }),
      route({ id: "F-5", hops: 5, jewelRoutes: 9 }),
      route({ id: "F-3", hops: 3, jewelRoutes: 1 }),
      route({ id: "F-4b", hops: 3, jewelRoutes: 4 }),
      route({ id: "F-10", hops: 3, jewelRoutes: 4 }),
      route({ id: "F-4a", hops: 3, jewelRoutes: 4 }),
    ]);
    expect(ranked.map((r) => r.id)).toEqual(["F-4a", "F-4b", "F-10", "F-3", "F-5", "F-9"]);
    expect(ranked.map((r) => r.rank)).toEqual([1, 2, 3, 4, 5, 6]);
  });

  it("ranks the committed Acme scan with its accepted fixes", () => {
    const ranked = rankRoutes(acmeRoutesFromSite(site));
    expect(ranked).toHaveLength(site.findings.length);
    expect(ranked.at(-1)!.verdict).toBe("unknown");
    const shortest = ranked[0];
    expect(shortest.hops).toBe(Math.min(...site.findings.map((f) => f.hops.length)));
    const withFix = ranked.filter((r) => r.fix);
    expect(withFix.length).toBeGreaterThan(0);
    for (const r of withFix) expect(r.fix!.closes).toBeGreaterThanOrEqual(1);
    for (const r of ranked) expect(r.jewelRoutes).toBe(site.findings.filter((f) => f.jewel.key === r.jewelKey).length);
  });
});

describe("live answers", () => {
  it("read the Acme columns and drop a route seen twice", () => {
    const columns = ["id", "verdict", "foothold", "crown_jewel", "jewel_key", "hops", "layers", "techniques", "best_fix", "fix_closes", "routes_to_jewel", "accepted_risk"];
    const a = ["F-1", "reachable", "Sam", "db-password", "arn:db", 5, ["identity", "ci"], ["lambda:UpdateFunctionCode"], "Pin it", 4, 6, false];
    const b = ["F-2", "reachable", "Lena", "bucket", "arn:s3", 3, ["identity"], [], null, 0, 7, true];
    const out = acmeRoutesFromLive(columns, [a, a, b]);
    expect(out.map((r) => r.id)).toEqual(["F-1", "F-2"]);
    expect(out[0]).toMatchObject({ hops: 5, jewelRoutes: 6, layers: ["identity", "ci"], fix: { title: "Pin it", closes: 4 }, acceptedRisk: false });
    expect(out[1]).toMatchObject({ fix: null, acceptedRisk: true });
  });

  it("give repository routes the workflow line from the saved scans", () => {
    const f = repos.find((r) => r.findings.length)!;
    const first = f.findings[0];
    const columns = ["id", "repo", "foothold", "foothold_key", "crown_jewel", "jewel_key", "kind", "verdict", "hops", "routes_to_jewel"];
    const [r] = repoRoutesFromLive(columns, [["R-001", f.repo, first.foothold, first.foothold_key, first.jewel, first.jewel_key, first.kind, first.verdict, first.hops, 2]], routeSources(repos));
    expect(r.source?.url).toContain(`https://github.com/${f.repo}/blob/`);
    expect(r).toMatchObject({ repo: f.repo, kind: first.kind, jewelRoutes: 2 });
  });

  it("match the saved scans route for route", () => {
    const saved = repoRoutesFromScans(repos);
    expect(saved).toHaveLength(repos.reduce((n, r) => n + r.findings.length, 0));
    expect(new Set(saved.map((r) => r.id)).size).toBe(saved.length);
  });
});

describe("filters", () => {
  const items = [
    route({ id: "F-1", layers: ["identity", "agent"], techniques: ["lambda:UpdateFunctionCode"] }),
    route({ id: "F-2", verdict: "unknown", layers: ["identity", "ci"] }),
    route({ id: "R-3", repo: "o/a", kind: "secret", foothold: "Maintainer of x/y" }),
  ];
  it("match verdict, kind, repository and search text", () => {
    expect(filterRoutes(items, { ...NO_FILTER, level: "unknown" }).map((r) => r.id)).toEqual(["F-2"]);
    expect(filterRoutes(items, { ...NO_FILTER, kind: "agent" }).map((r) => r.id)).toEqual(["F-1"]);
    expect(filterRoutes(items, { ...NO_FILTER, kind: "secret" }).map((r) => r.id)).toEqual(["R-3"]);
    expect(filterRoutes(items, { ...NO_FILTER, repo: "o/a" }).map((r) => r.id)).toEqual(["R-3"]);
    expect(filterRoutes(items, { ...NO_FILTER, q: "  UPDATEFUNCTION " }).map((r) => r.id)).toEqual(["F-1"]);
    expect(filterRoutes(items, { ...NO_FILTER, q: "nothing like this" })).toEqual([]);
  });
  it("match warnings by severity and check ID", () => {
    const ws = warningsFrom(repos);
    expect(ws.length).toBeGreaterThan(0);
    expect(ws.map((w) => w.severity).indexOf("medium")).toBeGreaterThan(ws.map((w) => w.severity).lastIndexOf("high"));
    for (const w of filterWarnings(ws, { ...NO_FILTER, level: "high" })) expect(w.severity).toBe("high");
    for (const w of filterWarnings(ws, { ...NO_FILTER, kind: "unpinned-action" })) expect(w.id).toBe("unpinned-action");
  });
  it("say which filters are on", () => {
    const names = { level: "verdict", kind: "layer" };
    expect(describeFilter(NO_FILTER, names)).toBe("none");
    expect(describeFilter({ ...NO_FILTER, level: "reachable", q: " pass " }, names)).toBe('verdict reachable, search "pass"');
  });
});

describe("Markdown", () => {
  it("escapes pipes, backslashes and newlines in a table cell", () => {
    expect(mdCell("a | b")).toBe("a \\| b");
    expect(mdCell("C:\\x")).toBe("C:\\\\x");
    expect(mdCell("one\n two")).toBe("one two");
  });
  it("keeps link text and addresses from breaking the table", () => {
    expect(mdLink("[x] | y", "https://h/a b|(c)")).toBe("[\\[x\\] \\| y](https://h/a%20b%7C%28c%29)");
  });
  it("writes one row per visible route, linked to the explorer and the plan", () => {
    const md = routesMarkdown(rankRoutes([
      route({ id: "F-1", foothold: "Sam | laptop", fix: { title: "Pin a|b", closes: 3 } }),
      route({ id: "F-2", acceptedRisk: true }),
    ]), meta);
    const lines = md.split("\n").filter((l) => l.startsWith("| "));
    expect(lines).toHaveLength(4);
    expect(md).toContain("[F-1](https://example.test/explore?route=F-1)");
    expect(md).toContain("Sam \\| laptop");
    expect(md).toContain("[Pin a\\|b](https://example.test/plan) (closes 3 routes)");
    expect(md).toContain("Accepted risk");
    // Every table row has the same number of unescaped cell separators as the header.
    const cells = (l: string) => l.replace(/\\\|/g, "").split("|").length;
    for (const l of lines) expect(cells(l)).toBe(cells(lines[0]));
  });
  it("links each warning to its line on GitHub", () => {
    const ws = warningsFrom(repos).slice(0, 3);
    const md = warningsMarkdown(ws, { ...meta, total: 3, workspace: "Your repositories" });
    for (const w of ws) expect(md).toContain(`(${w.url})`);
    expect(warningsMarkdown([], meta)).toContain("No warnings match");
  });
});

describe("SARIF", () => {
  const w = (o: Partial<WarningItem>): WarningItem => ({
    repo: "o/a", sha: "abc123", id: "unpinned-action", severity: "medium", title: "Third-party action used by tag", job: "ci.yml#build",
    file: ".github/workflows/ci.yml", line: 12, detail: "x/y@v1: whoever controls the tag runs code here", url: "https://github.com/o/a", ...o,
  });

  it("is a valid 2.1.0 log with one result per warning", () => {
    const rows = [w({}), w({ id: "no-permissions", severity: "low", line: null }), w({ repo: "o/b", id: "outsider-runs-code", severity: "high" })];
    const log = JSON.parse(warningsSarif(rows));
    expect(log.$schema).toBe(SARIF_SCHEMA);
    expect(log.version).toBe("2.1.0");
    expect(log.runs).toHaveLength(2);
    const results = log.runs.flatMap((r: { results: unknown[] }) => r.results);
    expect(results).toHaveLength(rows.length);
    for (const run of log.runs) {
      expect(run.tool.driver.name).toBe("Foothold");
      expect(run.versionControlProvenance[0].repositoryUri).toMatch(/^https:\/\/github\.com\/o\/[ab]$/);
      const ids = run.tool.driver.rules.map((r: { id: string }) => r.id);
      expect(new Set(ids).size).toBe(ids.length);
      for (const res of run.results) {
        expect(ids[res.ruleIndex]).toBe(res.ruleId);
        expect(["error", "warning", "note"]).toContain(res.level);
        expect(res.message.text.length).toBeGreaterThan(0);
        const loc = res.locations[0].physicalLocation;
        expect(loc.artifactLocation.uri).toBe(".github/workflows/ci.yml");
        expect(Number.isInteger(loc.region.startLine) && loc.region.startLine >= 1).toBe(true);
      }
      for (const rule of run.tool.driver.rules) {
        expect(rule.shortDescription.text).toBeTruthy();
        expect(["error", "warning", "note"]).toContain(rule.defaultConfiguration.level);
        expect(Number(rule.properties["security-severity"])).toBeGreaterThan(0);
      }
    }
    const [a, low] = log.runs[0].results;
    expect(a).toMatchObject({ ruleId: "unpinned-action", level: "warning", message: { text: "Third-party action used by tag: x/y@v1: whoever controls the tag runs code here" } });
    expect(low).toMatchObject({ ruleId: "no-permissions", level: "note" });
    expect(low.locations[0].physicalLocation.region.startLine).toBe(1);
    expect(log.runs[1].results[0].level).toBe("error");
  });

  it("covers every saved warning and fingerprints them stably", () => {
    const ws = warningsFrom(repos);
    const log = JSON.parse(warningsSarif(ws));
    expect(log.runs.reduce((n: number, r: { results: unknown[] }) => n + r.results.length, 0)).toBe(ws.length);
    expect(fingerprint("abc")).toBe(fingerprint("abc"));
    expect(fingerprint("abc")).not.toBe(fingerprint("abd"));
    expect(fingerprint("abc")).toMatch(/^[0-9a-f]{8}$/);
  });
});
