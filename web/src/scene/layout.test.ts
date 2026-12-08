import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import raw from "../../public/data/acme.json";
import type { SiteData } from "@/lib/types";
import { decodeHeights, Massif, type MassifMeta } from "./massif";
import { CLEAR, computeLayout, MAX_SPAN, pointAt, rowOf } from "./layout";

const data = raw as unknown as SiteData;
const dir = path.resolve(__dirname, "../../public/models");
const meta = JSON.parse(readFileSync(path.join(dir, "massif.json"), "utf8")) as MassifMeta;
const b = readFileSync(path.join(dir, "massif-height.bin"));
const massif = new Massif(meta, decodeHeights(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength), meta));
const layout = computeLayout(data.graph, massif);

describe("computeLayout", () => {
  it("places every node and draws every edge", () => {
    expect(layout.nodes.size).toBe(data.graph.nodes.length);
    expect(layout.ropes.size).toBe(data.graph.edges.length);
  });

  it("puts each node on its own ledge, inside the ring radii", () => {
    for (const n of data.graph.nodes) {
      const p = layout.nodes.get(n.key)!;
      expect(p.ledge).toBe(rowOf(n).ledge);
      const outer = massif.ring(p.ledge, p.angle);
      const inner = p.ledge + 1 < 5 ? massif.ring(p.ledge + 1, p.angle) : 0;
      expect(p.radius).toBeLessThan(outer);
      expect(p.radius).toBeGreaterThan(inner);
      expect(Math.abs(p.angle)).toBeLessThanOrEqual(MAX_SPAN / 2 + 1e-9);
    }
  });

  it("keeps footholds on the outer rim of the base ledge and jewels on the summit", () => {
    for (const n of data.graph.nodes) {
      const r = rowOf(n);
      if (n.foothold) expect(r).toEqual({ ledge: 0, row: "outer" });
      if (n.crown_jewel) expect(r).toEqual({ ledge: 4, row: "summit" });
    }
  });

  it("spaces nodes in the same row apart", () => {
    const rows = new Map<string, number[]>();
    for (const p of layout.nodes.values()) rows.set(`${p.ledge}:${p.row}`, [...(rows.get(`${p.ledge}:${p.row}`) ?? []), p.angle]);
    for (const angles of rows.values()) {
      angles.sort((a, c) => a - c);
      for (let i = 1; i < angles.length; i++) expect(angles[i] - angles[i - 1]).toBeGreaterThan(0.05);
    }
  });

  it("is deterministic", () => {
    const again = computeLayout(data.graph, massif);
    for (const [k, p] of layout.nodes) expect(again.nodes.get(k)!.position).toEqual(p.position);
  });

  it("drapes ropes over the rock between their two holds", () => {
    for (const rope of layout.ropes.values()) {
      expect(rope.points[0]).toEqual(layout.nodes.get(rope.src)!.position);
      expect(rope.points.at(-1)).toEqual(layout.nodes.get(rope.dst)!.position);
      for (const [x, y, z] of rope.points) expect(y).toBeGreaterThanOrEqual(massif.height(x, z) + CLEAR - 1e-6);
      expect(rope.length).toBeGreaterThan(0);
    }
  });

  it("finds points along a rope by arc length", () => {
    const rope = [...layout.ropes.values()][0];
    expect(pointAt(rope, 0)).toEqual(rope.points[0]);
    expect(pointAt(rope, 1)).toEqual(rope.points.at(-1));
  });
});
