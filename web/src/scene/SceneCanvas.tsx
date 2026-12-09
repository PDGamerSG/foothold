import { AdaptiveDpr, PerformanceMonitor } from "@react-three/drei";
import { Canvas, useThree } from "@react-three/fiber";
import { Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import type * as THREE from "three";
import { SilentBoundary } from "@/components/SilentBoundary";
import { useSite } from "@/lib/DataProvider";
import { useTheme } from "@/lib/theme";
import { posterSrc } from "@/pages/landing/poster";
import type { SiteData } from "@/lib/types";
import { Effects } from "./Effects";
import { Holds } from "./Holds";
import type { Layout } from "./layout";
import { SCENE } from "./palette";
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
  /** Which rendered still to show until the scene is in (the theme picks its version). */
  poster: "hero" | "explore";
  /** Horizontal object-position of the poster, 0 to 1 (the landing frames the massif differently on phones). */
  posterFocus?: number;
  label: string;
  /** Called once the terrain and everything else in the scene has loaded and the canvas starts to fade in. */
  onReady?: () => void;
  /** Called if the scene fails (model error, WebGL context lost): the poster comes back and the owner may fall back. */
  onFail?: () => void;
}

/**
 * Applies the theme's tone mapping to the live renderer. three recompiles each material whose program was built for
 * another tone mapping on its next draw, so a theme switch needs no new canvas (a new one would lose the old context,
 * which the page reads as a failed scene).
 */
function ToneMapping({ mapping }: { mapping: THREE.ToneMapping }) {
  const gl = useThree((s) => s.gl);
  const invalidate = useThree((s) => s.invalidate);
  useLayoutEffect(() => {
    gl.toneMapping = mapping;
    invalidate();
  }, [gl, mapping, invalidate]);
  return null;
}

/** Mounts only when everything in the scene's Suspense boundary has loaded (the terrain model). */
function Ready({ onReady }: { onReady: () => void }) {
  useEffect(() => { onReady(); }, [onReady]);
  return null;
}

export function SceneCanvas(p: SceneProps) {
  const { massif } = useSite();
  const [theme] = useTheme();
  const pal = SCENE[theme];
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
        src={posterSrc(p.poster, theme)} alt="" aria-hidden className="absolute inset-0 h-full w-full object-cover transition-opacity duration-700"
        style={{ opacity: ready && live ? 0 : 1, objectPosition: `${(p.posterFocus ?? 0.5) * 100}% 50%` }}
      />
      {live && massif && (
        <SilentBoundary onError={fail}>
          <Canvas
            className="!absolute inset-0 transition-opacity duration-700"
            style={{ opacity: ready ? 1 : 0 }}
            dpr={[1, 1.5]}
            frameloop={p.frameloop ?? "always"}
            gl={{ antialias: true, powerPreference: "high-performance", toneMapping: pal.toneMapping }}
            camera={{ fov: 32, near: 0.1, far: 80, position: [0, 9, 20] }}
            onCreated={({ gl }) => gl.domElement.addEventListener("webglcontextlost", fail, { once: true })}
          >
            <ToneMapping mapping={pal.toneMapping} />
            <color attach="background" args={[pal.canvas]} />
            <fog attach="fog" args={[pal.canvas, 20, 42]} />
            <hemisphereLight args={[pal.hemi.sky, pal.hemi.ground, pal.hemi.intensity]} />
            <directionalLight position={[-9, 9, 6]} intensity={pal.key.intensity} color={pal.key.color} />
            <directionalLight position={[8, 4, -9]} intensity={pal.rim.intensity} color={pal.rim.color} />
            <PerformanceMonitor onDecline={() => setFx(false)} />
            <AdaptiveDpr pixelated={false} />
            <Suspense fallback={null}>
              <Terrain spacing={massif.meta.contour_spacing} pal={pal} />
              <Ropes edges={p.graph.edges} layout={p.layout} routeEdges={p.routeEdges} chalkEdges={p.chalkEdges ?? null} draw={p.draw} cut={p.cut} pal={pal} />
              <Holds
                nodes={p.graph.nodes} layout={p.layout} route={routeSet} chalk={p.chalkRoute ?? false} cutAfter={cutAfter}
                hovered={p.hovered} onHover={p.onHover} onSelect={p.onSelectNode} pal={pal}
              />
              <Ready onReady={markReady} />
            </Suspense>
            {p.children}
            <Effects enabled={fx} pal={pal} />
          </Canvas>
        </SilentBoundary>
      )}
    </div>
  );
}
