import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { findingsThrough } from "@/lib/data";
import { layerName } from "@/lib/words";
import type { Finding, GraphNode, SiteData } from "@/lib/types";
import { rowOf, type Layout } from "@/scene/layout";

type Pt = { x: number; y: number };
const W = 1200, H = 640, TOP = 80, BOTTOM = 600;
const colX = (ledge: number) => 120 + 240 * ledge;
const short = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

function edgePath(a: Pt, b: Pt): { d: string; mid: Pt } {
  if (a.x === b.x) {
    // Same ledge: bow out to the right of the column.
    const c1 = { x: a.x + 70, y: a.y }, c2 = { x: b.x + 70, y: b.y };
    return { d: `M${a.x} ${a.y}C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${b.x} ${b.y}`, mid: { x: (a.x + 3 * c1.x + 3 * c2.x + b.x) / 8, y: (a.y + 3 * c1.y + 3 * c2.y + b.y) / 8 } };
  }
  const mx = (a.x + b.x) / 2;
  return { d: `M${a.x} ${a.y}C${mx} ${a.y} ${mx} ${b.y} ${b.x} ${b.y}`, mid: { x: mx, y: (a.y + b.y) / 2 } };
}

/** Same shapes as the 3D holds, drawn flat. */
function Glyph({ n, color }: { n: GraphNode; color: string }) {
  if (n.crown_jewel) {
    return (
      <>
        <circle r={13} fill="none" stroke={color} strokeOpacity={0.25} />
        <path d="M0 -8 8 0 0 8 -8 0Z" fill={color} />
      </>
    );
  }
  if (n.foothold) return <circle r={6} fill="var(--color-canvas)" stroke={color} strokeWidth={2} />;
  switch (n.label) {
    case "Credential": return <path d="M0 -5 5 0 0 5 -5 0Z" fill={color} />;
    case "Agent":
    case "McpServer": return <path d="M6 0 3 5.2-3 5.2-6 0-3-5.2 3-5.2Z" fill={color} />;
    case "Job": return <rect x={-4.5} y={-4.5} width={9} height={9} fill={color} />;
    default: return <circle r={4.5} fill={color} />;
  }
}

export function FlatView({ graph, findings, layout, route, routeEdges, chalk, chalkRoute, pitch, cutEdge, onSelectNode, label }: {
  graph: SiteData["graph"]; findings: Finding[]; layout: Layout | null; route: string[] | null; routeEdges: string[] | null;
  /** Route hops in chalk (unknown verdict), and whether the route's holds are chalk too. */
  chalk: Set<string> | null; chalkRoute: boolean;
  pitch: number; cutEdge: string | null; onSelectNode: (key: string) => void; label: string;
}) {
  // The drawing scales to fit; text and glyphs keep their on-screen size (12 px names) whatever the scale.
  const svg = useRef<SVGSVGElement>(null);
  const [k, setK] = useState(1);
  useLayoutEffect(() => {
    const el = svg.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => {
      const { width, height } = e.contentRect;
      if (width && height) setK(Math.min(width / W, height / H));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const u = 1 / Math.max(k, 0.3); // one screen pixel in viewBox units
  const chars = Math.max(10, Math.min(34, Math.floor((240 * k - 24) / 6.8))); // what fits before the next column

  const { pos, columns } = useMemo(() => {
    const cols = new Map<number, GraphNode[]>();
    for (const n of graph.nodes) {
      const l = rowOf(n).ledge;
      cols.set(l, [...(cols.get(l) ?? []), n]);
    }
    const pos = new Map<string, Pt>();
    for (const [ledge, ns] of cols) {
      const angle = (n: GraphNode) => layout?.nodes.get(n.key)?.angle ?? 0;
      ns.sort((a, b) => angle(a) - angle(b) || a.name.localeCompare(b.name));
      ns.forEach((n, i) => pos.set(n.key, { x: colX(ledge), y: ns.length === 1 ? (TOP + BOTTOM) / 2 : TOP + (i * (BOTTOM - TOP)) / (ns.length - 1) }));
    }
    return { pos, columns: [...cols.entries()].sort((a, b) => a[0] - b[0]) };
  }, [graph.nodes, layout]);

  const through = useMemo(() => new Map(graph.nodes.map((n) => [n.key, findingsThrough(findings, n.key).length] as const)), [graph.nodes, findings]);
  const onRoute = new Set(route ?? []);
  const edgeIndex = new Map((routeEdges ?? []).map((id, i) => [id, i] as const));
  const cutIndex = cutEdge ? edgeIndex.get(cutEdge) ?? -1 : -1;
  const beyond = new Set(cutIndex >= 0 && route ? route.slice(cutIndex + 1) : []);
  const edges = graph.edges.map((e) => ({ e, ...edgePath(pos.get(e.src)!, pos.get(e.dst)!) }));
  // Route ropes last so they draw on top.
  edges.sort((a, b) => Number(edgeIndex.has(a.e.id)) - Number(edgeIndex.has(b.e.id)));

  return (
    <svg ref={svg} viewBox={`0 0 ${W} ${H}`} role="group" aria-label={label} className="size-full" preserveAspectRatio="xMidYMid meet">
      {columns.map(([ledge, ns]) => (
        <text key={ledge} x={colX(ledge)} y={24} textAnchor="middle" fontSize={12 * u} fontWeight={520} className="fill-ink-3 font-sans">
          L{ledge} <tspan className="fill-ink-2">{layerName(graph.layers[ledge])}</tspan> {ns.length}
        </text>
      ))}
      <g fill="none">
        {edges.map(({ e, d }) => {
          const i = edgeIndex.get(e.id);
          if (i === undefined) return <path key={e.id} d={d} vectorEffect="non-scaling-stroke" stroke="var(--color-ink-4)" strokeWidth={1} strokeOpacity={route ? 0.45 : 0.9} />;
          const grey = cutIndex >= 0 && i > cutIndex;
          return (
            <path
              key={e.id} d={d} vectorEffect="non-scaling-stroke"
              stroke={grey ? "var(--color-ink-3)" : chalk?.has(e.id) ? "var(--color-chalk)" : "var(--color-rope)"}
              strokeWidth={i === pitch ? 3.5 : 2.5}
              strokeDasharray={grey || i === cutIndex ? "6 5" : undefined}
            />
          );
        })}
      </g>
      {cutIndex >= 0 && (() => {
        const m = edges.find((x) => x.e.id === cutEdge)!.mid;
        return (
          <g transform={`translate(${m.x} ${m.y}) scale(${u})`} aria-hidden>
            <circle r={11} fill="var(--color-canvas)" stroke="var(--color-rope)" strokeWidth={1.5} />
            <path d="M-4 -4 4 4M4 -4-4 4" stroke="var(--color-rope)" strokeWidth={1.5} />
          </g>
        );
      })()}
      {graph.nodes.map((n) => {
        const p = pos.get(n.key)!;
        const lit = onRoute.has(n.key) && !beyond.has(n.key);
        const dim = route !== null && !onRoute.has(n.key);
        const color = !lit ? "var(--color-ink-2)" : chalkRoute ? "var(--color-chalk)" : "var(--color-rope)";
        const select = () => onSelectNode(n.key);
        return (
          <g
            key={n.key}
            transform={`translate(${p.x} ${p.y})`}
            role="button"
            tabIndex={0}
            aria-label={`${n.name}: ${through.get(n.key)} of ${findings.length} routes pass here. Show the routes through it.`}
            onClick={select}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(); } }}
            className="cursor-pointer rounded-sm"
            opacity={dim ? 0.4 : 1}
          >
            <title>{n.name}</title>
            <g transform={`scale(${Math.min(u, 2)})`}>
              <circle r={14} fill="transparent" />
              <Glyph n={n} color={color} />
            </g>
            {/* The last column has no room on its right: summit labels sit above the glyph and end at it. */}
            <text
              x={n.crown_jewel ? 10 * u : 14 * u}
              y={n.crown_jewel ? -17 * u : 4 * u}
              textAnchor={n.crown_jewel ? "end" : "start"}
              fontSize={12 * u} className={`font-sans ${lit ? "fill-snow" : "fill-ink-2"}`}
            >
              {short(n.name, n.crown_jewel ? 28 : chars)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
