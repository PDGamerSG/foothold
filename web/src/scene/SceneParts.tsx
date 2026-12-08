// Small pieces that live inside a scene Canvas (explorer and landing): animation drivers and DOM overlays.
import { Html } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { motion } from "motion/react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { LayerTag } from "@/components/LayerTag";
import { EASE_OUT } from "@/lib/motion";
import type { SiteData } from "@/lib/types";
import { hopFocus } from "./camera";
import { MAX_SPAN, type Layout, type Vec3 } from "./layout";
import type { Massif } from "./massif";
import { useCut } from "./useCut";

/**
 * Mounts drei Html overlays one task after the canvas, never inside a React DOM commit. Html owns a
 * React root and unmounts it synchronously in a layout-effect cleanup; when the canvas first renders
 * inside a DOM commit (a state restored from the URL), StrictMode's effect replay would make React
 * report "synchronously unmount a root while React was already rendering". The overlays then stay
 * mounted for the canvas's lifetime and hide themselves when idle.
 */
export function Deferred({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setReady(true), 0);
    return () => clearTimeout(t);
  }, []);
  return ready ? children : null;
}

/** Draws the selected route in over 1.6 s (instantly with reduced motion), then keeps its dash flowing. */
export function DrawDriver({ route, draw, reduced }: { route: string | null; draw: { current: number }; reduced: boolean }) {
  const invalidate = useThree((s) => s.invalidate);
  // Layout effect: reset before the next frame renders, so the new route never flashes in full.
  useLayoutEffect(() => {
    draw.current = reduced ? 1 : 0;
    invalidate();
  }, [route, reduced, draw, invalidate]);
  useFrame((state, delta) => {
    if (!route) return;
    if (draw.current < 1) {
      draw.current = Math.min(1, draw.current + delta / 1.6);
      state.invalidate();
    } else if (!reduced) {
      state.invalidate(); // the dash flow moves every frame
    }
  });
  return null;
}

/** Runs useCut and mirrors its value into `progress`, the ref the ropes read. */
export function CutDriver({ enabled, reduced, progress }: { enabled: boolean; reduced: boolean; progress: { current: number } }) {
  const p = useCut(enabled, reduced);
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => { invalidate(); }, [enabled, invalidate]);
  useFrame(() => { progress.current = p.current; });
  return null;
}

/**
 * The X where the rope parts, with a callout naming the pitch and the fix. Fades in past 40% of the cut.
 * Stays mounted while the canvas lives (see HoldCard on drei's Html); with no cut it is simply hidden.
 * `hidden` fades it out while the cut stays applied (the landing hides it past the cut beat).
 */
export function CutMarker({ layout, cut, progress, hidden = false }: {
  layout: Layout; progress: { current: number };
  cut: { edge: string; pitch: number; technique: string; title: string } | null;
  hidden?: boolean;
}) {
  const position = useMemo<Vec3>(() => (cut ? hopFocus(layout, cut.edge) : [0, 0, 0]), [layout, cut]);
  const [shown, setShown] = useState(false);
  const last = useRef(false);
  useFrame(() => {
    const s = cut !== null && !hidden && progress.current > 0.4;
    if (s !== last.current) { last.current = s; setShown(s); }
  });
  return (
    <Html position={position} center zIndexRange={[25, 0]} style={{ pointerEvents: "none" }}>
      {cut && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: shown ? 1 : 0 }} transition={{ duration: 0.25, ease: EASE_OUT }} className="relative">
          <span aria-hidden className="grid size-[22px] place-items-center rounded-full border border-rope bg-canvas text-[15px] leading-none text-rope">×</span>
          <div className="surface-float absolute bottom-[18px] left-[22px] w-max max-w-60 rounded-md px-3 py-2">
            <p className="label flex gap-2 text-lichen">Pitch {cut.pitch} cut <span className="font-mono text-ink-3">{cut.technique}</span></p>
            <p className="mt-0.5 text-body-s wrap-anywhere text-snow">{cut.title}</p>
          </div>
        </motion.div>
      )}
    </Html>
  );
}

export interface LedgeTag { level: string; layer: string; count: number; position: Vec3 }

/** A point on ledge k's mid line at angle a (radians, 0 faces +Z), just above the rock. */
export function ledgePoint(massif: Massif, k: number, a: number): Vec3 {
  const r = massif.ledgeMid(k, a);
  const x = r * Math.sin(a), z = r * Math.cos(a);
  return [x, massif.height(x, z) + 0.12, z];
}

/** One tag per ledge on its mid line, by default just past the left end of the holds' arc. */
export function ledgeTags(data: SiteData, massif: Massif, layout: Layout, angleOf: (ledge: number) => number = () => -MAX_SPAN / 2 - 0.25): LedgeTag[] {
  const placed = [...layout.nodes.values()];
  return data.graph.layers.map((layer, k) => (
    { level: `L${k}`, layer, count: placed.filter((p) => p.ledge === k).length, position: ledgePoint(massif, k, angleOf(k)) }
  ));
}

/** "— L3 CLOUD 9" beside the left rim of each ledge. Hidden (not unmounted) below the two-panel layout. */
export function LedgeTags({ tags }: { tags: LedgeTag[] }) {
  return (
    <>
      {tags.map((t) => (
        <Html key={t.level} position={t.position} zIndexRange={[10, 0]} style={{ pointerEvents: "none" }}>
          <div className="hidden -translate-x-full -translate-y-1/2 pr-2 whitespace-nowrap lg:block">
            <LayerTag level={t.level} layer={t.layer} count={t.count} />
          </div>
        </Html>
      ))}
    </>
  );
}
