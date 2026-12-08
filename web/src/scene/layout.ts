import type { GraphEdge, GraphNode } from "@/lib/types";
import type { Massif } from "./massif";

export type Row = "outer" | "inner" | "mid" | "summit";
export type Vec3 = [number, number, number];
export interface Placed { key: string; ledge: number; row: Row; angle: number; radius: number; position: Vec3 }
export interface Rope { id: string; src: string; dst: string; points: Vec3[]; length: number }
export interface Layout { nodes: Map<string, Placed>; ropes: Map<string, Rope> }

export const CLEAR = 0.1;
export const MAX_SPAN = 2.2;
const RIM = 0.45;
const ROPE_SAMPLES = 72;
const SEQ: [number, Row][] = [[0, "outer"], [0, "inner"], [1, "mid"], [2, "mid"], [3, "outer"], [3, "inner"], [4, "summit"]];
const GAP: Record<string, number> = { "0:outer": 1.1, "0:inner": 1.1, "1:mid": 1.6, "2:mid": 1.5, "3:outer": 1.2, "3:inner": 1.05, "4:summit": 1.3 };

export function rowOf(n: GraphNode): { ledge: number; row: Row } {
  switch (n.layer) {
    case "identity": return { ledge: 0, row: n.foothold ? "outer" : "inner" };
    case "agent": return { ledge: 1, row: "mid" };
    case "ci": return { ledge: 2, row: "mid" };
    case "cloud": return { ledge: 3, row: n.key.includes(":user/") || n.key.startsWith("admin:") ? "outer" : "inner" };
    default: return { ledge: 4, row: "summit" };
  }
}

function rowRadius(m: Massif, ledge: number, row: Row, phi: number): number {
  if (row === "outer") return m.ring(ledge, phi) - RIM;
  if (row === "inner") return m.ring(ledge + 1, phi) + RIM;
  if (row === "summit") return 1.0;
  return m.ledgeMid(ledge, phi);
}

const mean = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length;
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));

export function computeLayout(graph: { nodes: GraphNode[]; edges: GraphEdge[] }, m: Massif): Layout {
  const nbrs = new Map<string, Set<string>>(graph.nodes.map((n) => [n.key, new Set()]));
  for (const e of graph.edges) { nbrs.get(e.src)?.add(e.dst); nbrs.get(e.dst)?.add(e.src); }
  const rows = new Map<string, string[]>();
  const rowInfo = new Map<string, { ledge: number; row: Row }>();
  for (const n of graph.nodes) {
    const r = rowOf(n);
    rowInfo.set(n.key, r);
    const id = `${r.ledge}:${r.row}`;
    rows.set(id, [...(rows.get(id) ?? []), n.key]);
  }
  const angle = new Map<string, number>();

  const place = ([ledge, row]: [number, Row], initial = false) => {
    const id = `${ledge}:${row}`;
    const keys = rows.get(id) ?? [];
    if (!keys.length) return;
    const inRow = new Set(keys);
    const want = (k: string) => {
      const placed = [...(nbrs.get(k) ?? [])].filter((n) => angle.has(n) && !inRow.has(n)).map((n) => angle.get(n)!);
      return placed.length ? mean(placed) : angle.get(k) ?? 0;
    };
    const sorted = [...keys].sort();
    const desired = new Map(initial ? sorted.map((k, i) => [k, i] as const) : keys.map((k) => [k, want(k)] as const));
    let centre = initial ? 0 : mean([...desired.values()]);
    const order = [...keys].sort((a, b) => desired.get(a)! - desired.get(b)! || (a < b ? -1 : a > b ? 1 : 0));
    let step = GAP[id] / rowRadius(m, ledge, row, 0);
    if (step * (order.length - 1) > MAX_SPAN) step = MAX_SPAN / (order.length - 1);
    const half = (step * (order.length - 1)) / 2;
    centre = clamp(centre, -0.55, 0.55);
    centre = clamp(centre, -MAX_SPAN / 2 + half, MAX_SPAN / 2 - half);
    order.forEach((k, i) => angle.set(k, centre - half + i * step));
  };

  place(SEQ[0], true);
  for (const rk of SEQ.slice(1)) place(rk);
  for (let pass = 0; pass < 2; pass++) {
    for (const rk of SEQ.slice(0, -1).reverse()) place(rk);
    for (const rk of SEQ.slice(1)) place(rk);
  }

  const nodes = new Map<string, Placed>();
  for (const n of graph.nodes) {
    const { ledge, row } = rowInfo.get(n.key)!;
    const phi = angle.get(n.key)!;
    const radius = rowRadius(m, ledge, row, phi);
    const x = radius * Math.sin(phi);
    const z = radius * Math.cos(phi);
    nodes.set(n.key, { key: n.key, ledge, row, angle: phi, radius, position: [x, m.height(x, z) + CLEAR, z] });
  }

  const ropes = new Map<string, Rope>();
  for (const e of graph.edges) {
    const a = nodes.get(e.src)!, b = nodes.get(e.dst)!;
    const lift = a.ledge === b.ledge ? 0.32 : 0.14;
    const points: Vec3[] = [];
    for (let i = 0; i <= ROPE_SAMPLES; i++) {
      const t = i / ROPE_SAMPLES;
      const r = a.radius + (b.radius - a.radius) * t;
      const p = a.angle + (b.angle - a.angle) * t;
      const x = r * Math.sin(p), z = r * Math.cos(p);
      points.push([x, m.height(x, z) + CLEAR + lift * Math.sin(Math.PI * t), z]);
    }
    points[0] = a.position;
    points[ROPE_SAMPLES] = b.position;
    let length = 0;
    for (let i = 1; i < points.length; i++) length += Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1], points[i][2] - points[i - 1][2]);
    ropes.set(e.id, { id: e.id, src: e.src, dst: e.dst, points, length });
  }
  return { nodes, ropes };
}

export function pointAt(rope: Rope, t: number): Vec3 {
  if (t <= 0) return rope.points[0];
  if (t >= 1) return rope.points[rope.points.length - 1];
  const target = rope.length * t;
  let walked = 0;
  for (let i = 1; i < rope.points.length; i++) {
    const a = rope.points[i - 1], b = rope.points[i];
    const seg = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]);
    if (walked + seg >= target) {
      const u = (target - walked) / seg;
      return [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u];
    }
    walked += seg;
  }
  return rope.points[rope.points.length - 1];
}
