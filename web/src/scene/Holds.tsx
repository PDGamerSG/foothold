import { useMemo } from "react";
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

export function Holds({ nodes, layout, route, cutAfter, hovered, onHover, onSelect }: HoldsProps) {
  const color = useMemo(() => new THREE.Color(), []);
  return (
    <group>
      {nodes.map((n) => {
        const p = layout.nodes.get(n.key);
        if (!p) return null;
        const glyph = glyphOf(n);
        const onRoute = route?.has(n.key) ?? false;
        const beyondCut = cutAfter?.has(n.key) ?? false;
        const dim = route !== null && !onRoute;
        const hex = onRoute && !beyondCut && glyph !== "jewel" ? C.rope : C.snow;
        color.set(hex).multiplyScalar(onRoute && !beyondCut ? 2.2 : 1);
        const scale = onRoute || hovered === n.key ? 1.35 : 1;
        return (
          <group key={n.key} position={p.position}>
            <mesh
              geometry={GEOMETRY[glyph]}
              scale={scale}
              onPointerOver={(e) => { e.stopPropagation(); onHover?.(n.key); }}
              onPointerOut={() => onHover?.(null)}
              onClick={(e) => { e.stopPropagation(); onSelect?.(n.key); }}
            >
              <meshBasicMaterial color={color.clone()} toneMapped={!(onRoute && !beyondCut)} transparent opacity={dim ? C.dim : 1} />
            </mesh>
            {glyph === "jewel" && (
              <mesh rotation-x={-Math.PI / 2} position-y={-0.08}>
                <ringGeometry args={[0.3, 0.42, 40]} />
                <meshBasicMaterial color={C.snow} transparent opacity={dim ? 0.06 : 0.16} depthWrite={false} />
              </mesh>
            )}
          </group>
        );
      })}
    </group>
  );
}
