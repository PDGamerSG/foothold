import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { warningsByType } from "@/lib/briefing";
import { CHECK_LABEL } from "@/lib/queue";
import type { RepoIndexRow, RepoResult } from "@/lib/repos";
import { asObjects, type Fallback } from "@/pages/dashboard/panels";
import {
  oidcEvidence, R_FOOTHOLDS_CYPHER, R_HEADLINE_CYPHER, R_JEWELS_CYPHER, R_OIDC_CYPHER, R_REPOS_CYPHER, rFootholdItems,
  rFootholdsFallback, rFootholdsFrom, rHeadlineFallback, rHeadlineFrom, rJewelItems, rJewelsFallback, rJewelsFrom, rOidcFallback,
  rOidcFrom, rOidcItems, rReadNextItems, rRepoItems, rReposFallback, rReposFrom, WARNING_WHY, warningItems,
} from "./repos";

const dir = path.resolve(__dirname, "../../../public/data/repos");
const index = JSON.parse(readFileSync(path.join(dir, "index.json"), "utf8")) as { repos: RepoIndexRow[] };
const repos = readdirSync(dir).filter((f) => f.endsWith(".json") && f !== "index.json")
  .map((f) => JSON.parse(readFileSync(path.join(dir, f), "utf8")) as RepoResult);
const rows = (f: Fallback) => asObjects(f.columns, f.rows);
const sha = (repo: string) => index.repos.find((r) => r.repo === repo)?.sha ?? "";

describe("each fallback answers in the live query's columns", () => {
  const pairs: [string, string, Fallback][] = [
    ["headline", R_HEADLINE_CYPHER, rHeadlineFallback(repos)], ["repos", R_REPOS_CYPHER, rReposFallback(repos)],
    ["footholds", R_FOOTHOLDS_CYPHER, rFootholdsFallback(repos)], ["jewels", R_JEWELS_CYPHER, rJewelsFallback(repos)],
    ["oidc", R_OIDC_CYPHER, rOidcFallback(repos)],
  ];
  it.each(pairs)("%s", (_, cypher, fb) => {
    const ret = cypher.slice(Math.max(...[...cypher.matchAll(/^RETURN/gm)].map((m) => m.index)));
    for (const c of fb.columns) expect(ret, c).toMatch(new RegExp(`(AS ${c}\\b|[\\s,]${c}(,|\\s|$))`));
    for (const r of fb.rows) expect(r).toHaveLength(fb.columns.length);
  });
});

describe("the saved scans' answers", () => {
  it("count the same routes as the repository list", () => {
    const h = rHeadlineFrom(rows(rHeadlineFallback(repos)))!;
    expect(h.routes).toBe(index.repos.reduce((n, r) => n + r.summary.routes, 0));
    expect(h.repos).toBe(index.repos.filter((r) => r.summary.routes > 0).length);
    expect(h.reachable + h.unknown).toBe(h.routes);
  });

  it("rank repositories by routes and link each one", () => {
    const r = rReposFrom(rows(rReposFallback(repos)));
    expect(r.length).toBeLessThanOrEqual(8);
    expect(r.map((x) => x.routes)).toEqual([...r.map((x) => x.routes)].sort((a, b) => b - a));
    expect(rRepoItems(r)[0].href).toBe(`/repos/${r[0].repo.split("/")[1]}`);
    expect(rReadNextItems(r[0])[0].href).toBe(rRepoItems(r)[0].href);
  });

  it("put the foothold in the most repositories first", () => {
    const f = rFootholdsFrom(rows(rFootholdsFallback(repos)));
    expect(f[0].repos).toBeGreaterThanOrEqual(f[1].repos);
    expect(f[0].some.length).toBeLessThanOrEqual(6);
    expect(rFootholdItems(f)[0].detail).toMatch(/^\d+ repositories, \d+ routes: /);
  });

  it("name what each crown jewel is", () => {
    const j = rJewelItems(rJewelsFrom(rows(rJewelsFallback(repos))));
    expect(j[0].detail).toMatch(/^(secret|write token|cloud role|self-hosted runner) in /);
  });

  it("find the jobs that take a cloud role, with the line that says so", () => {
    const o = rOidcFrom(rows(rOidcFallback(repos)));
    expect(o.length).toBeGreaterThan(0);
    for (const x of o) {
      expect(x.role).toMatch(/role/i);
      expect(x.footholds).toBeGreaterThan(0);
      expect(x.evidence.length).toBeGreaterThan(0);
    }
    const ev = oidcEvidence(o[0], sha)[0];
    expect(ev.href).toMatch(new RegExp(`^https://github.com/${o[0].repo}/blob/[0-9a-f]{40}/\\.github/workflows/.+#L\\d+$`));
    expect(rOidcItems(o, sha)[0].detail).toContain("can run code in the job");
  });

  it("group every warning, with a plain reason for each kind", () => {
    const w = warningsByType(repos);
    const total = repos.reduce((n, r) => n + r.checks.length, 0);
    expect(w.reduce((n, x) => n + x.count, 0)).toBe(total);
    for (const x of w) expect(WARNING_WHY[x.id], x.id).toBeTruthy();
    const items = warningItems(w);
    expect(items[0].text).toMatch(/\(high\)$/);
    expect(items[0].evidence?.[0].href).toMatch(/^https:\/\/github.com\//);
  });
});

describe("warning text", () => {
  it("explains every check the queue labels", () => {
    expect(Object.keys(WARNING_WHY).sort()).toEqual(Object.keys(CHECK_LABEL).sort());
  });
});
