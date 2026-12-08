import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import index from "../../public/data/repos/index.json";
import { lineUrl, parseRepo, riskScore, type RepoIndexRow, type RepoResult } from "./repos";

const rows = (index as { owner: string; repos: RepoIndexRow[] }).repos;
const load = (name: string) => JSON.parse(readFileSync(new URL(`../../public/data/repos/${name}.json`, import.meta.url), "utf8")) as RepoResult;

describe("parseRepo", () => {
  it("accepts owner/name and GitHub URLs", () => {
    expect(parseRepo("PDGamerSG/foothold")).toBe("PDGamerSG/foothold");
    expect(parseRepo("https://github.com/PDGamerSG/foothold.git")).toBe("PDGamerSG/foothold");
    expect(parseRepo("github.com/a-b/c.d_e/tree/main")).toBe("a-b/c.d_e");
  });
  it("refuses anything else", () => {
    for (const bad of ["", "foothold", "a b/c", "https://gitlab.com/x/y z"]) expect(parseRepo(bad), bad).toBeNull();
  });
});

describe("saved repository scans", () => {
  it("have one file per indexed repository, with matching summaries", () => {
    expect(rows.length).toBeGreaterThan(10);
    for (const r of rows) {
      const full = load(r.name);
      expect(full.repo).toBe(r.repo);
      expect(full.summary).toEqual(r.summary);
      expect(full.findings.length).toBe(r.summary.routes);
    }
  });
  it("put evidence on every route and link lines at the scanned commit", () => {
    const r = load(rows.find((x) => x.summary.routes > 0)!.name);
    for (const f of r.findings) expect(f.evidence.some(Boolean), f.id).toBe(true);
    const ev = r.findings[0].evidence.find(Boolean)!;
    expect(lineUrl(r.repo, r.sha, ev.file, ev.line)).toMatch(new RegExp(`^https://github.com/${r.repo}/blob/[0-9a-f]{40}/\\.github/workflows/.+#L\\d+$`));
  });
  it("rank high checks above routes from anyone above medium checks", () => {
    expect(riskScore({ routes: 0, reachable: 0, from_anyone: 0, high: 1, medium: 0, low: 0 }))
      .toBeGreaterThan(riskScore({ routes: 9, reachable: 9, from_anyone: 9, high: 0, medium: 9, low: 0 }));
  });
});
