import { afterEach, describe, expect, it, vi } from "vitest";
import raw from "../../../public/data/acme.json";
import { formatMs, LiveError, runCypher } from "@/lib/live";
import type { SiteData } from "@/lib/types";
import { asObjects, flowsFallback, matrixFallback, named, overviewFallback, pickers } from "./panels";

const data = raw as unknown as SiteData;

describe("fallbacks from the committed scan", () => {
  it("overview counts match the scan's stats", () => {
    const o = asObjects(overviewFallback(data).columns, overviewFallback(data).rows)[0];
    expect(o.routes).toBe(data.stats.routes);
    expect(o.reachable).toBe(data.stats.reachable);
    expect(o.flows).toBe(data.stats.flows);
  });
  it("the route matrix has one row per finding", () => {
    const m = matrixFallback(data);
    expect(m.rows).toHaveLength(data.findings.length);
    expect(new Set(m.rows.map((r) => r[3])).size).toBe(data.findings.length);
  });
  it("intended flows list every flow once", () => {
    expect(flowsFallback(data).rows.map((r) => r[0]).sort()).toEqual(data.flows.map((f) => f.id).sort());
  });
  it("every panel's named query is in the catalog", () => {
    for (const n of ["choke-points", "choke-edges", "fix-coverage", "fixes-that-break", "blast-radius", "who-can-reach",
      "technique-exposure", "evidence-hotspots", "undecided-hops", "exposure"]) {
      expect(named(data, n), n).not.toBeNull();
    }
  });
  it("pickers list each foothold and crown jewel once, including the catalog's own parameters", () => {
    const { footholds, jewels } = pickers(data);
    expect(new Set(footholds.map((f) => f.key)).size).toBe(footholds.length);
    expect(footholds.map((f) => f.key)).toContain(named(data, "blast-radius")!.params.key);
    expect(jewels.map((j) => j.key)).toContain(named(data, "who-can-reach")!.params.jewel);
  });
});

describe("runCypher", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("returns columns, rows and the server's time", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({
      data: { fields: ["n"], values: [[13]] }, timings: { elapsed_ms: 0.5 },
    }), { status: 200 })));
    await expect(runCypher("RETURN 13 AS n", {}, { url: "http://x" })).resolves.toEqual({ columns: ["n"], rows: [[13]], ms: 0.5 });
  });
  it("raises the server's Cypher error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({
      errors: [{ code: "42N00", message: "write not allowed" }],
    }), { status: 400 })));
    const err = await runCypher("CREATE (n)", {}, { url: "http://x" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(LiveError);
    expect((err as LiveError).message).toBe("write not allowed");
    expect((err as LiveError).code).toBe("42N00");
  });
  it("asks for a retry when the server restarts (502)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("bad gateway", { status: 502 })));
    const err = await runCypher("MATCH (a)-[*1..4]-(b) RETURN count(*)", {}, { url: "http://x" }).catch((e: unknown) => e);
    expect((err as LiveError).message).toMatch(/Run it again/);
    expect((err as LiveError).code).toBe("502");
  });
  it("raises when the endpoint is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(runCypher("RETURN 1", {}, { url: "http://x" })).rejects.toThrow("not reachable");
  });
});

describe("formatMs", () => {
  it("keeps two decimals under a millisecond and rounds above ten", () => {
    expect(formatMs(0.356)).toBe("0.36 ms");
    expect(formatMs(4.24)).toBe("4.2 ms");
    expect(formatMs(17.6)).toBe("18 ms");
    expect(formatMs(1300)).toBe("1.3 s");
  });
});
