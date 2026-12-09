import { describe, expect, it } from "vitest";
import raw from "../../public/data/evaluation.json";
import {
  benchStats, disagreements, factTotal, formatSeconds, greedyCover, median, percent, rehearsalSummary, repoComparison, routeFacts,
  runBenchmark, shortRepo, statusWords, type EvaluationData, type Rehearsal,
} from "./evaluation";

const data = raw as unknown as EvaluationData;

describe("median and percent", () => {
  it("takes the middle value, or the mean of the two middle values", () => {
    expect(median([])).toBeNull();
    expect(median([5])).toBe(5);
    expect(median([9, 1, 5])).toBe(5);
    expect(median([4, 1, 3, 2])).toBe(2.5);
  });
  it("rounds a share to a whole percent and survives a zero whole", () => {
    expect(percent(12, 23)).toBe(52);
    expect(percent(1, 0)).toBe(0);
  });
});

describe("greedyCover", () => {
  it("picks the edge on the most routes first and touches every route", () => {
    const routes = [["a", "b"], ["a", "c"], ["d"], ["a", "d"]];
    const picked = greedyCover(routes);
    expect(picked).toEqual(["a", "d"]);
    expect(routes.every((r) => r.some((e) => picked.includes(e)))).toBe(true);
  });
  it("breaks ties by id and ignores empty routes", () => {
    expect(greedyCover([["y"], ["x"], []])).toEqual(["x", "y"]);
    expect(greedyCover([])).toEqual([]);
  });
});

describe("routeFacts", () => {
  const answer = {
    columns: ["foothold", "jewel", "edges", "types", "names"],
    rows: [
      ["s1", "j1", ["e1", "e2"], ["HOLDS", "ALLOWED"], ["S1", "M", "J1"]],
      ["s1", "j1", ["e3", "e2"], ["HOLDS", "ALLOWED"], ["S1", "N", "J1"]],
      ["s2", "j1", ["e4", "e2"], ["CAN_RUN_CODE_IN", "ALLOWED"], ["S2", "M", "J1"]],
    ],
  };
  it("counts routes, foothold and crown jewel pairs, and distinct facts on a route", () => {
    const f = routeFacts(answer);
    expect([f.routes, f.pairs, f.factsOnRoutes]).toEqual([3, 2, 4]);
  });
  it("ranks edges by the routes they carry, with their ends named", () => {
    const f = routeFacts(answer);
    expect(f.edges[0]).toEqual({ id: "e2", type: "ALLOWED", src: "M", dst: "J1", routes: 3 });
    expect(f.cover.map((e) => e.id)).toEqual(["e2"]);
  });
  it("matches the committed Acme answer: every route counted, and the cover touches each one", () => {
    const f = routeFacts(data.flat.acme.routes);
    expect(f.routes).toBe(data.oracle.foothold_routes);
    expect(f.factsOnRoutes).toBeLessThanOrEqual(factTotal(data.flat.acme.facts));
    const ids = new Set(f.cover.map((e) => e.id));
    const idx = data.flat.acme.routes.columns.indexOf("edges");
    expect(data.flat.acme.routes.rows.every((r) => (r[idx] as string[]).some((e) => ids.has(e)))).toBe(true);
  });
});

describe("repoComparison", () => {
  it("joins warnings and routes per repository and totals them", () => {
    const c = repoComparison(
      [{ repo: "o/a", warnings: 10 }, { repo: "o/b", warnings: 0 }, { repo: "o/c", warnings: 2 }],
      { columns: ["repo", "routes", "from_anyone"], rows: [["o/c", 3, 1], ["o/d", 1, 0]] },
    );
    expect(c.rows.map((r) => r.repo)).toEqual(["o/a", "o/c", "o/d"]);
    expect([c.warnings, c.reposWithWarnings, c.routes, c.reposWithRoutes, c.fromAnyone, c.reposFromAnyone]).toEqual([12, 2, 4, 2, 1, 1]);
  });
  it("keeps every committed warning and route", () => {
    const r = data.flat.repos;
    const c = repoComparison(r.per_repo, r.routes);
    expect(c.warnings).toBe(Object.values(r.by_check).reduce((a, b) => a + b, 0));
    expect(c.routes).toBe(r.routes.rows.reduce((n, row) => n + Number(row[1]), 0));
  });
  it("drops the owner from a repository name", () => expect(shortRepo("owner/name")).toBe("name"));
});

describe("rehearsal", () => {
  const fix = (over: Partial<Rehearsal>): Rehearsal => ({
    candidate: "c", title: "t", status: "accepted", cut_names: [], routes_before: 5, routes_after: 4,
    graph_closed: [], rescan_closed: [], rolled_back: true, agrees: true, overclaims: false, ...over,
  });
  const fixes = [
    fix({ candidate: "same", graph_closed: ["F1"], rescan_closed: ["F1"] }),
    fix({ candidate: "more", title: "b", agrees: false, graph_closed: [], rescan_closed: ["F1", "F2"] }),
    fix({ candidate: "over", title: "a", agrees: false, overclaims: true, status: "no-effect", graph_closed: ["F3"], rescan_closed: [] }),
  ];
  it("counts agreement, over-claims and edits that do more", () => {
    expect(rehearsalSummary(fixes)).toEqual({ total: 3, agree: 1, disagree: 2, overclaim: 1, editDoesMore: 1, rolledBack: 3 });
  });
  it("lists disagreements with over-claims first and the differing findings", () => {
    const d = disagreements(fixes);
    expect(d.map((x) => x.candidate)).toEqual(["over", "more"]);
    expect(d[0].graphOnly).toEqual(["F3"]);
    expect(d[1].rescanOnly).toEqual(["F1", "F2"]);
  });
  it("agrees with the committed flags", () => {
    const s = rehearsalSummary(data.rehearsal.fixes);
    expect(s.overclaim).toBe(data.rehearsal.fixes.filter((f) => f.overclaims).length);
    expect(s.agree + s.disagree).toBe(s.total);
    expect(disagreements(data.rehearsal.fixes)).toHaveLength(s.disagree);
  });
  it("words every status the export uses", () => {
    for (const f of data.rehearsal.fixes) expect(statusWords(f.status)).not.toBe(f.status);
  });
});

describe("formatSeconds", () => {
  it("picks a unit a reader can take in", () => {
    expect(formatSeconds(2.1)).toBe("2.1 s");
    expect(formatSeconds(73.9)).toBe("74 s");
    expect(formatSeconds(2005.1)).toBe("33 min");
    expect(formatSeconds(7200)).toBe("2.0 h");
  });
});

describe("runBenchmark", () => {
  const queries = [
    { name: "a", question: "A?", cypher: "RETURN 1", params: {} },
    { name: "b", question: "B?", cypher: "RETURN 2", params: {} },
  ];
  it("runs each query in turn and takes medians of server and round-trip time", async () => {
    let t = 0;
    const server = [3, 1, 2, 10, 30, 20];
    const seen: string[] = [];
    const rows = await runBenchmark(queries, 3, async (q) => { seen.push(q.name); t += 5; return { ms: server.shift()! }; }, { now: () => t });
    expect(seen).toEqual(["a", "a", "a", "b", "b", "b"]);
    const s = benchStats(rows);
    expect(s.map((x) => [x.name, x.runs, x.server, x.roundTrip])).toEqual([["a", 3, 2, 5], ["b", 3, 20, 5]]);
  });
  it("keeps a failed query's error and goes on with the next", async () => {
    const rows = await runBenchmark(queries, 2, async (q) => {
      if (q.name === "a") throw new Error("down");
      return { ms: 4 };
    });
    expect(rows[0].error).toBe("down");
    expect(benchStats(rows)[1].server).toBe(4);
  });
  it("stops when cancelled", async () => {
    const ctl = new AbortController();
    const rows = await runBenchmark(queries, 5, async () => { ctl.abort(); return { ms: 1 }; }, { signal: ctl.signal });
    expect(rows[0].server).toEqual([1]);
    expect(rows[1].server).toEqual([]);
  });
});
