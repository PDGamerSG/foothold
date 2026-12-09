import { Line } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import type { Line2 } from "three-stdlib";
import { useReducedMotion } from "@/lib/motion";
import type { GraphEdge } from "@/lib/types";
import type { Layout, Rope, Vec3 } from "./layout";
import type { ScenePalette } from "./palette";

type Cut = { edge: string; progress: { current: number } } | null;

export interface RopesProps {
  edges: GraphEdge[];
  layout: Layout;
  routeEdges: string[] | null;
  /** Route hops whose verdict is unknown: drawn in chalk, never rope orange. */
  chalkEdges: Set<string> | null;
  draw: { current: number };
  cut: Cut;
  pal: ScenePalette;
}

/** HDR colour (components above 1) so the route rope passes the bloom threshold. */
const ropeColor = (hex: string, k: number) => new THREE.Color(hex).multiplyScalar(k);

function split(r: Rope): { lower: Vec3[]; upper: Vec3[] } {
  const mid = Math.floor(r.points.length / 2);
  return { lower: r.points.slice(0, mid + 1), upper: r.points.slice(mid) };
}

/** A route rope: drawn in with a dash (length L, gap L, offset L·(1 − p)), then a slow flowing dash. */
function RouteRope({ rope, index, count, draw, cutState, hex, pal }: {
  rope: Rope; index: number; count: number; draw: { current: number }; cutState: "none" | "cut" | "beyond"; hex: string; pal: ScenePalette;
}) {
  const ref = useRef<Line2>(null);
  const reduced = useReducedMotion();
  const L = rope.length;
  const phase = useRef(0);
  const flow = useRef(0); // 0..1 ramp of the flowing pattern after draw-in
  useFrame((_, delta) => {
    const m = ref.current?.material;
    if (!m) return;
    // Each hop draws during its share of the route's draw-in.
    const p = Math.min(1, Math.max(0, draw.current * count - index));
    if (p < 1 || reduced) {
      flow.current = 0;
      m.dashSize = L;
      m.gapSize = L;
      m.dashOffset = L * (1 - p);
      return;
    }
    // Drawn in: switch to a slow flowing dash; the gap opens over ~0.3 s so there is no pop.
    flow.current = Math.min(1, flow.current + delta / 0.3);
    phase.current -= delta * 0.35;
    m.dashSize = 0.22;
    m.gapSize = 0.1 * flow.current;
    m.dashOffset = phase.current;
  });
  if (cutState === "beyond") {
    return <Line points={rope.points} color={pal.ink} lineWidth={1.6} transparent opacity={0.3} dashed dashSize={0.12} gapSize={0.12} />;
  }
  return <Line ref={ref} points={rope.points} color={ropeColor(hex, pal.glow.rope)} lineWidth={2.6} toneMapped={false} dashed dashSize={L} gapSize={L} dashOffset={0} />;
}

/** The cut hop: the lower half drains back to its source, the upper half goes grey. */
function CutRope({ rope, progress, hex, pal }: { rope: Rope; progress: { current: number }; hex: string; pal: ScenePalette }) {
  const { lower, upper } = useMemo(() => split(rope), [rope]);
  const lowerRef = useRef<Line2>(null);
  const lowerLen = rope.length / 2;
  useFrame(() => {
    const m = lowerRef.current?.material;
    if (!m) return;
    const keep = 1 - Math.min(1, progress.current);
    m.dashSize = lowerLen; m.gapSize = lowerLen; m.dashOffset = lowerLen * (1 - keep);
  });
  return (
    <group>
      <Line ref={lowerRef} points={lower} color={ropeColor(hex, pal.glow.rope)} lineWidth={2.6} toneMapped={false} dashed dashSize={lowerLen} gapSize={lowerLen} />
      <Line points={upper} color={pal.ink} lineWidth={1.6} transparent opacity={0.3} dashed dashSize={0.12} gapSize={0.12} />
    </group>
  );
}

export function Ropes({ edges, layout, routeEdges, chalkEdges, draw, cut, pal }: RopesProps) {
  const onRoute = new Set(routeEdges ?? []);
  const cutIndex = cut && routeEdges ? routeEdges.indexOf(cut.edge) : -1;
  return (
    <group>
      {edges.map((e) => {
        if (onRoute.has(e.id)) return null;
        const rope = layout.ropes.get(e.id);
        if (!rope) return null;
        return <Line key={e.id} points={rope.points} color={pal.ink} lineWidth={1} transparent opacity={routeEdges ? pal.idleRope[1] : pal.idleRope[0]} />;
      })}
      {routeEdges?.map((id, i) => {
        const rope = layout.ropes.get(id)!;
        const hex = chalkEdges?.has(id) ? pal.chalkLit : pal.ropeLit;
        if (cut && id === cut.edge) return <CutRope key={id} rope={rope} progress={cut.progress} hex={hex} pal={pal} />;
        const state = cutIndex >= 0 && i > cutIndex ? "beyond" : "none";
        return <RouteRope key={id} rope={rope} index={i} count={routeEdges.length} draw={draw} cutState={state} hex={hex} pal={pal} />;
      })}
    </group>
  );
}
