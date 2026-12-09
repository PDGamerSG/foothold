import * as THREE from "three";
import type { GraphNode } from "@/lib/types";
import type { Layout } from "./layout";
import { SCENE, type ScenePalette } from "./palette";
import type { Theme } from "@/lib/theme";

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
  /** The route's verdict is unknown: its holds light in chalk, not rope orange. */
  chalk: boolean;
  cutAfter: Set<string> | null; // route holds beyond the cut, shown as no longer reached
  hovered: string | null;
  onHover?: (key: string | null) => void;
  onSelect?: (key: string) => void;
  pal: ScenePalette;
}

/** Invisible, larger spheres that catch the pointer: the glyphs themselves are about 0.1 units. */
const HIT = new THREE.SphereGeometry(0.3, 12, 8);
const HIT_JEWEL = new THREE.SphereGeometry(0.38, 12, 8);
const RING = new THREE.RingGeometry(0.3, 0.42, 40);

/**
 * Every material a hold can wear, made once for the app's lifetime like the geometries above. Nothing is created,
 * cached or disposed during render, so StrictMode's double effects never dispose a material still in use.
 */
function looks(pal: ScenePalette) {
  // Dark: HDR, so a lit hold passes the bloom threshold. Light: the colour itself.
  const glow = (hex: string) => new THREE.MeshBasicMaterial({ color: new THREE.Color(hex).multiplyScalar(pal.glow.hold), toneMapped: false, transparent: true });
  return {
    look: {
      rope: glow(pal.ropeLit), // lit on a reachable route
      chalk: glow(pal.chalkLit), // lit on an unknown route
      snowLit: glow(pal.ink), // a lit crown jewel
      plain: new THREE.MeshBasicMaterial({ color: pal.ink, transparent: true }),
      dim: new THREE.MeshBasicMaterial({ color: pal.ink, transparent: true, opacity: pal.dim }),
    },
    halo: {
      lit: new THREE.MeshBasicMaterial({ color: pal.ink, transparent: true, opacity: 0.16, depthWrite: false }),
      dim: new THREE.MeshBasicMaterial({ color: pal.ink, transparent: true, opacity: 0.06, depthWrite: false }),
    },
  };
}
const LOOKS: Record<Theme, ReturnType<typeof looks>> = { dark: looks(SCENE.dark), light: looks(SCENE.light) };
const HIT_MATERIAL = new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false });

export function Holds({ nodes, layout, route, chalk, cutAfter, hovered, onHover, onSelect, pal }: HoldsProps) {
  const { look: LOOK, halo: HALO } = LOOKS[pal.theme];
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
        const look = !lit ? (dim ? LOOK.dim : LOOK.plain) : glyph === "jewel" ? LOOK.snowLit : chalk ? LOOK.chalk : LOOK.rope;
        const scale = onRoute || hovered === n.key ? 1.35 : 1;
        return (
          <group key={n.key} position={p.position}>
            <mesh geometry={GEOMETRY[glyph]} material={look} scale={scale} dispose={null} />
            <mesh
              geometry={glyph === "jewel" ? HIT_JEWEL : HIT}
              material={HIT_MATERIAL}
              dispose={null}
              onPointerOver={(e) => { e.stopPropagation(); onHover?.(n.key); }}
              onPointerOut={() => onHover?.(null)}
              onClick={(e) => { e.stopPropagation(); onSelect?.(n.key); }}
            />
            {glyph === "jewel" && (
              <mesh geometry={RING} material={dim ? HALO.dim : HALO.lit} rotation-x={-Math.PI / 2} position-y={-0.08} dispose={null} />
            )}
          </group>
        );
      })}
    </group>
  );
}
