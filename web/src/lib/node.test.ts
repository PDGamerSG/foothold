import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { Cell } from "./live";
import {
  decodeKey, displayName, graphPhrase, keyFromPath, evidenceFallback, groupsFallback, headerFallback, kindOf, labelsFallback, listFallback, NODE_KINDS,
  nodeHref, parseGroups, pickNeighbours, radialLabel, radialLayout, ringLabel, relMeaning, relPhrase, removalFallback, repoOfFile, routesFallback,
  shorten, splitProps, trimLine, type RelGroup,
} from "./node";
import type { SiteData } from "./types";

const data = JSON.parse(readFileSync(new URL("../../public/data/acme.json", import.meta.url), "utf8")) as SiteData;

const group = (type: string, out: boolean, n: number, total = n): RelGroup => ({
  type, out, total,
  neighbours: Array.from({ length: n }, (_, i) => ({ key: `${type}-${i}`, label: "Job", name: `${type} ${i}`, verdict: null })),
});

describe("keys in URLs", () => {
  const keys = [
    "arn:aws:iam::111122223333:role/prod-api-exec",
    "acme/web:.github/workflows/preview.yml#build",
    "maintainer:mcp:@example-mcp/aws-helper",
    "F-5b7793/scope-passrole:gha-preview",
    "100% sure? yes & no",
  ];
  it("puts the whole key in one path segment", () => {
    for (const k of keys) {
      const href = nodeHref(k, "repos");
      expect(href.startsWith("/node/")).toBe(true);
      const [path, query] = href.split("?");
      expect(path.split("/")).toHaveLength(3);
      expect(query).toBe("db=repos");
    }
    expect(nodeHref("a/b")).toBe("/node/a%2Fb");
  });
  it("round-trips through the router's partial decoding", () => {
    // wouter runs decodeURI on the path, which leaves %2F, %3A, %40 and %23 encoded.
    for (const k of keys) expect(decodeKey(decodeURI(encodeURIComponent(k)))).toBe(k);
    for (const k of keys) expect(decodeKey(encodeURIComponent(k))).toBe(k);
  });
  it("reads the key from the raw address exactly", () => {
    for (const k of keys) expect(keyFromPath(nodeHref(k))).toBe(k);
    expect(keyFromPath("/node")).toBeNull();
    expect(keyFromPath("/node/")).toBeNull();
    expect(keyFromPath("/nodes/x")).toBeNull();
  });
  it("keeps undecodable text and refuses an empty key", () => {
    expect(decodeKey("50%")).toBe("50%");
    expect(decodeKey("")).toBeNull();
    expect(decodeKey(undefined)).toBeNull();
    expect(decodeKey("%20")).toBeNull();
  });
});

describe("kinds of node", () => {
  it("explains every label in both stores in plain words", () => {
    for (const l of ["Identity", "Principal", "Credential", "Job", "Workflow", "Resource", "Agent", "McpServer", "Finding", "Fix",
      "IntendedFlow", "Evidence", "Repo", "Technique", "Policy", "Action", "SourceFile", "Scan", "Plan", "Exception"]) {
      const k = kindOf(l);
      expect(k.what.length, l).toBeGreaterThan(30);
      expect(k.what, l).not.toMatch(/\bAI\b|Claude|generated/);
      expect(NODE_KINDS[l], l).toBeDefined();
      expect(k.noun, l).toMatch(/^(a|an) [A-Za-z]/);
    }
  });
  it("names an unknown label by itself", () => {
    expect(kindOf("Mystery").title).toBe("Mystery");
    expect(kindOf("Mystery").noun).toBe("a Mystery");
    expect(graphPhrase("acme")).toBe("the Acme example");
    expect(graphPhrase("repos")).toBe("your repositories");
  });
});

describe("relationships", () => {
  it("reuses the How it works wording for attack relationships", () => {
    expect(relMeaning("HOLDS")).toEqual({ verb: "holds", meaning: "a person or machine holds a credential", attack: true });
    expect(relMeaning("CONNECTS_TO").attack).toBe(true);
    expect(relMeaning("EVIDENCED_BY").attack).toBe(false);
  });
  it("words unknown types and both directions", () => {
    expect(relMeaning("WEIRD_LINK").verb).toBe("weird link");
    expect(relPhrase("HOLDS", true)).toBe("This node holds …");
    expect(relPhrase("HOLDS", false)).toBe("… holds this node");
  });
  it("parses grouped rows, biggest group first", () => {
    const rows: Cell[][] = [
      ["HOLDS", true, 1, [["c1", "Credential", "Key one", "reachable"]]],
      ["STEP", false, 3, [["F-1", "Finding", "F-1", null], ["F-2", "Finding", null, null], "junk"]],
    ];
    const g = parseGroups(["type", "out", "total", "neighbours"], rows);
    expect(g.map((x) => x.type)).toEqual(["STEP", "HOLDS"]);
    expect(g[0].neighbours).toHaveLength(2);
    expect(g[0].neighbours[1].name).toBe("F-2");
    expect(g[1].neighbours[0]).toEqual({ key: "c1", label: "Credential", name: "Key one", verdict: "reachable" });
  });
});

describe("neighbourhood layout", () => {
  const box = { width: 600, height: 400, radius: 150, max: 24 };
  it("takes neighbours in turns so every type shows", () => {
    const picked = pickNeighbours([group("A", true, 30), group("B", false, 2), group("C", true, 1)], 10);
    expect(picked.map((g) => g.neighbours.length)).toEqual([7, 2, 1]);
    expect(pickNeighbours([group("A", true, 3)], 0)).toEqual([]);
  });
  it("puts every neighbour on the ring and counts the rest", () => {
    const l = radialLayout([group("A", true, 30, 40), group("B", false, 5)], box);
    expect(l.nodes).toHaveLength(24);
    expect(l.hidden).toBe(45 - 24);
    for (const n of l.nodes) expect(Math.hypot(n.x - l.cx, n.y - l.cy)).toBeCloseTo(150, 6);
    expect(l.groups).toHaveLength(2);
    // A group's neighbours are side by side: angles rise within a group and never interleave.
    const a = l.nodes.filter((n) => n.group === 0).map((n) => n.angle);
    const b = l.nodes.filter((n) => n.group === 1).map((n) => n.angle);
    expect(Math.max(...a)).toBeLessThan(Math.min(...b));
  });
  it("starts at the top and draws one neighbour straight up", () => {
    const l = radialLayout([group("A", true, 1)], box);
    expect(l.nodes[0].x).toBeCloseTo(300, 6);
    expect(l.nodes[0].y).toBeCloseTo(50, 6);
    expect(l.hidden).toBe(0);
  });
  it("draws nothing for a node with no relationships", () => {
    const l = radialLayout([], box);
    expect(l.nodes).toEqual([]);
    expect(l.hidden).toBe(0);
  });
  it("runs names outwards and never upside down", () => {
    const right = radialLabel(0, 100, 0, 10);
    expect(right).toMatchObject({ x: 110, anchor: "start", rotate: 0 });
    expect(right.y).toBeCloseTo(0, 9);
    const left = radialLabel(Math.PI, -100, 0, 10);
    expect(left).toMatchObject({ anchor: "end", rotate: 360 });
    expect(left.x).toBeCloseTo(-110, 9);
    expect(radialLabel(-Math.PI / 2, 0, -100, 10)).toMatchObject({ anchor: "start", rotate: -90 });
  });
  it("trims lines so arrowheads clear the dots", () => {
    const t = trimLine(0, 0, 100, 0, 10, 5);
    expect(t).toEqual({ x1: 10, y1: 0, x2: 95, y2: 0 });
  });
  it("draws routes by ID and files by their own name", () => {
    expect(ringLabel({ key: "F-1", label: "Finding", name: "Any GitHub user → bucket" })).toBe("F-1");
    expect(ringLabel({ key: "ev:1", label: "Evidence", name: "PDGamerSG/x/.github/workflows/ci.yml:34" })).toBe("ci.yml:34");
    expect(ringLabel({ key: "a/b.json", label: "SourceFile", name: "a/b.json" })).toBe("b.json");
    expect(ringLabel({ key: "k", label: "Job", name: "build" })).toBe("build");
  });
  it("shortens long names with an ellipsis", () => {
    expect(shorten("abcdef", 4)).toBe("abc…");
    expect(shorten("abc", 4)).toBe("abc");
  });
});

describe("properties", () => {
  it("folds JSON, long text and multi-line text away, and drops key and name", () => {
    const { short, long } = splitProps({
      key: "F-1", name: "x", verdict: "reachable", foothold: true, layers: ["ci", "cloud"],
      path_json: '{"hops": [1, 2]}', diff: "--- a\n+++ b", rationale: "r".repeat(200), empty: null,
    });
    expect(short.map((p) => p.name)).toEqual(["foothold", "layers", "verdict"]);
    expect(short.find((p) => p.name === "foothold")?.text).toBe("yes");
    expect(short.find((p) => p.name === "layers")?.text).toBe("ci, cloud");
    expect(long.map((p) => p.name)).toEqual(["diff", "path_json", "rationale"]);
    expect(long.find((p) => p.name === "path_json")).toMatchObject({ json: true, text: '{\n  "hops": [\n    1,\n    2\n  ]\n}' });
  });
  it("names a node by name, title, file:line, then key", () => {
    expect(displayName({ name: "Priya" }, "k")).toBe("Priya");
    expect(displayName({ title: "Remove it" }, "k")).toBe("Remove it");
    expect(displayName({ file: "a.yml", line: 3 }, "k")).toBe("a.yml:3");
    expect(displayName({}, "k")).toBe("k");
  });
});

describe("evidence files", () => {
  it("splits a repositories-store path into the repository and the path inside it", () => {
    expect(repoOfFile("PDGamerSG/hindsight/.github/workflows/test.yml", ["PDGamerSG/hind", "PDGamerSG/hindsight"]))
      .toEqual({ repo: "PDGamerSG/hindsight", path: ".github/workflows/test.yml" });
    expect(repoOfFile("repos/acme-web/preview.yml", ["PDGamerSG/hindsight"])).toBeNull();
  });
});

describe("committed-scan fallbacks", () => {
  const anyone = "github:anyone";
  it("list the graph's nodes, busiest first, filtered like the live query", () => {
    const all = listFallback(data, "", "");
    expect(all.rows.length).toBe(data.graph.nodes.length);
    const rels = all.rows.map((r) => r[3] as number);
    expect([...rels].sort((a, b) => b - a)).toEqual(rels);
    expect(listFallback(data, "Identity", "").rows.every((r) => r[0] === "Identity")).toBe(true);
    expect(listFallback(data, "", "PRIYA").rows.length).toBeGreaterThan(0);
    expect(labelsFallback(data).rows.reduce((n, r) => n + (r[1] as number), 0)).toBe(data.graph.nodes.length);
  });
  it("find a node, a route and a piece of evidence, and nothing else", () => {
    expect(headerFallback(data, anyone)?.rows[0][0]).toEqual(["Identity"]);
    expect(headerFallback(data, data.findings[0].id)?.rows[0][0]).toEqual(["Finding"]);
    expect(headerFallback(data, Object.keys(data.evidence)[0])?.rows[0][0]).toEqual(["Evidence"]);
    expect(headerFallback(data, "no-such-key")).toBeNull();
  });
  it("agree with each other on the routes through a node", () => {
    const routes = routesFallback(data, anyone).rows;
    const [total, through, certain] = removalFallback(data, anyone).rows[0] as number[];
    expect(total).toBe(data.findings.length);
    expect(through).toBe(routes.length);
    expect(certain).toBe(through); // every route starting at a foothold dies with it
    expect(groupsFallback(data, anyone).rows.length).toBeGreaterThan(0);
    expect(evidenceFallback(data, anyone).rows.length).toBeGreaterThan(0);
  });
});
