import { useEffect, useMemo } from "react";
import * as THREE from "three";
import type { GraphNode } from "@/lib/types";
import type { Layout } from "./layout";
import { C } from "./palette";

type Glyph = "foothold" | "credential" | "agent" | "job" | "principal" | "jewel";
const glyphOf = (n: GraphNode): Glyph =>
  n.crown_jewel ? "jewel" : n.foothold ? "foothold" : n.label === "Credential" ? "credential"
  : n.label === "Agent" || n.label === "McpServer" ? "agent" : n.label === "Job" ? "job" : "principal";

const GEOMETRY: Record<Glyph, THREE.BufferGeometry> = {
  foothold: new THREE.TorusGeometry(0.15, 0.035, 8, 28).rotateX(-Math.PI / 2),
  credential: new THREE.OctahedronGeometry(0.1),
  agent: new THREE.CylinderGeometry(0.13, 0.13, 0.1, 6),
  job: new THREE.BoxGeometry(0.17, 0.17, 0.17),
  principal: new THREE.SphereGeometry(0.1, 16, 12),
  jewel: new THREE.OctahedronGeometry(0.22),
};

export interface HoldsProps {
  nodes: GraphNode[];
  layout: Layout;
  route: Set<string> | null;
  cutAfter: Set<string> | null; // route holds beyond the cut, shown as no longer reached
  hovered: string | null;
  onHover?: (key: string | null) => void;
  onSelect?: (key: string) => void;
}

/** Invisible, larger spheres that catch the pointer: the glyphs themselves are about 0.1 units. */
const HIT = new THREE.SphereGeometry(0.3, 12, 8);
const HIT_JEWEL = new THREE.SphereGeometry(0.38, 12, 8);
const RING = new THREE.RingGeometry(0.3, 0.42, 40);

type Look = { hex: string; boost: number; toneMapped: boolean; opacity: number };
const lookKey = (l: Look) => `${l.hex}|${l.boost}|${l.toneMapped}|${l.opacity}`;

export function Holds({ nodes, layout, route, cutAfter, hovered, onHover, onSelect }: HoldsProps) {
  // One material per look (a handful in all), shared by every hold in that state.
  const materials = useMemo(() => new Map<string, THREE.Material>(), []);
  const hit = useMemo(() => new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }), []);
  const halo = useMemo(() => ({
    lit: new THREE.MeshBasicMaterial({ color: C.snow, transparent: true, opacity: 0.16, depthWrite: false }),
    dim: new THREE.MeshBasicMaterial({ color: C.snow, transparent: true, opacity: 0.06, depthWrite: false }),
  }), []);
  useEffect(() => () => {
    for (const m of materials.values()) m.dispose();
    materials.clear();
    hit.dispose(); halo.lit.dispose(); halo.dim.dispose();
  }, [materials, hit, halo]);
  const material = (l: Look) => {
    const k = lookKey(l);
    let m = materials.get(k);
    if (!m) {
      m = new THREE.MeshBasicMaterial({
        color: new THREE.Color(l.hex).multiplyScalar(l.boost), toneMapped: l.toneMapped, transparent: true, opacity: l.opacity,
      });
      materials.set(k, m);
    }
    return m;
  };
  return (
    <group>
      {nodes.map((n) => {
        const p = layout.nodes.get(n.key);
        if (!p) return null;
        const glyph = glyphOf(n);
        const onRoute = route?.has(n.key) ?? false;
        const beyondCut = cutAfter?.has(n.key) ?? false;
        const dim = route !== null && !onRoute;
        const lit = onRoute && !beyondCut;
        const look = material({ hex: lit && glyph !== "jewel" ? C.rope : C.snow, boost: lit ? 2.2 : 1, toneMapped: !lit, opacity: dim ? C.dim : 1 });
        const scale = onRoute || hovered === n.key ? 1.35 : 1;
        return (
          <group key={n.key} position={p.position}>
            <mesh geometry={GEOMETRY[glyph]} material={look} scale={scale} dispose={null} />
            <mesh
              geometry={glyph === "jewel" ? HIT_JEWEL : HIT}
              material={hit}
              dispose={null}
              onPointerOver={(e) => { e.stopPropagation(); onHover?.(n.key); }}
              onPointerOut={() => onHover?.(null)}
              onClick={(e) => { e.stopPropagation(); onSelect?.(n.key); }}
            />
            {glyph === "jewel" && (
              <mesh geometry={RING} material={dim ? halo.dim : halo.lit} rotation-x={-Math.PI / 2} position-y={-0.08} dispose={null} />
            )}
          </group>
        );
      })}
    </group>
  );
}
