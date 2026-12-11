import { beforeEach, describe, expect, it, vi } from "vitest";
import type { RepoResult } from "./repos";

function result(repo: string, high = 0): RepoResult {
  return {
    repo, sha: "abc", workflows: 2, jobs: 3, graph: { nodes: 5, relationships: 4 }, footholds: [], findings: [], checks: [], queries: {},
    summary: { routes: 1, reachable: 1, from_anyone: 0, high, medium: 0, low: 0 },
  };
}

beforeEach(() => {
  vi.resetModules();
  const store = new Map<string, string>();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
  });
  vi.stubGlobal("window", new EventTarget());
});

describe("your repositories", () => {
  it("keeps a scan, newest first, and opens it again", async () => {
    const m = await import("./myRepos");
    m.saveMyRepo(result("a/one"));
    m.saveMyRepo(result("b/two", 2));
    expect(m.isMine("A/ONE")).toBe(true);
    expect(m.savedScan("b/two")?.summary.high).toBe(2);
    m.saveMyRepo(result("a/one"));
    expect((await import("./myRepos")).isMine("b/two")).toBe(true);
  });

  it("forgets a removed repository and its scan", async () => {
    const m = await import("./myRepos");
    m.saveMyRepo(result("a/one"));
    m.removeMyRepo("a/one");
    expect(m.isMine("a/one")).toBe(false);
    expect(m.savedScan("a/one")).toBeNull();
  });

  it("keeps at most MAX_REPOS, dropping the oldest", async () => {
    const m = await import("./myRepos");
    for (let i = 0; i <= m.MAX_REPOS; i++) m.saveMyRepo(result(`o/r${i}`));
    expect(m.isMine("o/r0")).toBe(false);
    expect(m.savedScan("o/r0")).toBeNull();
    expect(m.isMine(`o/r${m.MAX_REPOS}`)).toBe(true);
  });

  it("says how long ago", async () => {
    const { ago } = await import("./myRepos");
    expect(ago(0, 30_000)).toBe("just now");
    expect(ago(0, 60_000)).toBe("1 minute ago");
    expect(ago(0, 3 * 3600_000)).toBe("3 hours ago");
    expect(ago(0, 2 * 86400_000)).toBe("2 days ago");
  });
});
