import { AdaptiveDpr, PerformanceMonitor } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import * as THREE from "three";
import { SilentBoundary } from "@/components/SilentBoundary";
import { useSite } from "@/lib/DataProvider";
import type { SiteData } from "@/lib/types";
import { Effects } from "./Effects";
import { Holds } from "./Holds";
import type { Layout } from "./layout";
import { C } from "./palette";
import { Ropes } from "./Ropes";
import { Terrain } from "./Terrain";
import { hasWebGL2 } from "./webgl";

export interface SceneProps {
  layout: Layout;
  graph: SiteData["graph"];
  route: string[] | null;
  routeEdges: string[] | null;
  /** Route hops drawn in chalk (unknown verdict), and whether the route's holds are too (the route itself is unknown). */
  chalkEdges?: Set<string> | null;
  chalkRoute?: boolean;
  cut: { edge: string; progress: { current: number } } | null;
  draw: { current: number };
  hovered: string | null;
  onHover?: (key: string | null) => void;
  onSelectNode?: (key: string) => void;
  frameloop?: "always" | "demand";
  children?: ReactNode;
  poster: string;
  /** Horizontal object-position of the poster, 0 to 1 (the landing frames the massif differently on phones). */
  posterFocus?: number;
  label: string;
  /** Called once the terrain and everything else in the scene has loaded and the canvas starts to fade in. */
  onReady?: () => void;
  /** Called if the scene fails (model error, WebGL context lost): the poster comes back and the owner may fall back. */
  onFail?: () => void;
}

/** Mounts only when everything in the scene's Suspense boundary has loaded (the terrain model). */
function Ready({ onReady }: { onReady: () => void }) {
  useEffect(() => { onReady(); }, [onReady]);
  return null;
}

export function SceneCanvas(p: SceneProps) {
  const { massif } = useSite();
  const [ready, setReady] = useState(false);
  const [fx, setFx] = useState(true);
  const [failed, setFailed] = useState(false);
  const webgl = useMemo(() => hasWebGL2(), []);
  const { onFail } = p;
  const fail = useCallback(() => { setFailed(true); onFail?.(); }, [onFail]);
  const live = webgl && !failed;
  // Keep the poster until the terrain is in: fading in on canvas creation would show an empty night sky while the model loads.
  const { onReady } = p;
  const markReady = useCallback(() => { setReady(true); onReady?.(); }, [onReady]);
  const routeSet = useMemo(() => (p.route ? new Set(p.route) : null), [p.route]);
  const cutAfter = useMemo(() => {
    if (!p.cut || !p.route || !p.routeEdges) return null;
    const i = p.routeEdges.indexOf(p.cut.edge);
    return new Set(p.route.slice(i + 1));
  }, [p.cut, p.route, p.routeEdges]);

  return (
    <div className="absolute inset-0" aria-label={p.label} role="img">
      <img
        src={p.poster} alt="" aria-hidden className="absolute inset-0 h-full w-full object-cover transition-opacity duration-700"
        style={{ opacity: ready && live ? 0 : 1, objectPosition: `${(p.posterFocus ?? 0.5) * 100}% 50%` }}
      />
      {live && massif && (
        <SilentBoundary onError={fail}>
          <Canvas
            className="!absolute inset-0 transition-opacity duration-700"
            style={{ opacity: ready ? 1 : 0 }}
            dpr={[1, 1.5]}
            frameloop={p.frameloop ?? "always"}
            gl={{ antialias: true, powerPreference: "high-performance", toneMapping: THREE.AgXToneMapping }}
            camera={{ fov: 32, near: 0.1, far: 80, position: [0, 9, 20] }}
            onCreated={({ gl }) => gl.domElement.addEventListener("webglcontextlost", fail, { once: true })}
          >
            <color attach="background" args={[C.canvas]} />
            <fog attach="fog" args={[C.canvas, 20, 42]} />
            <hemisphereLight args={["#cfd8ff", "#0b0d0c", 0.35]} />
            <directionalLight position={[-9, 9, 6]} intensity={1.6} color="#cfdcff" />
            <directionalLight position={[8, 4, -9]} intensity={0.35} color="#ff9a6a" />
            <PerformanceMonitor onDecline={() => setFx(false)} />
            <AdaptiveDpr pixelated={false} />
            <Suspense fallback={null}>
              <Terrain spacing={massif.meta.contour_spacing} />
              <Ropes edges={p.graph.edges} layout={p.layout} routeEdges={p.routeEdges} chalkEdges={p.chalkEdges ?? null} draw={p.draw} cut={p.cut} />
              <Holds
                nodes={p.graph.nodes} layout={p.layout} route={routeSet} chalk={p.chalkRoute ?? false} cutAfter={cutAfter}
                hovered={p.hovered} onHover={p.onHover} onSelect={p.onSelectNode}
              />
              <Ready onReady={markReady} />
            </Suspense>
            {p.children}
            <Effects enabled={fx} />
          </Canvas>
        </SilentBoundary>
      )}
    </div>
  );
}
