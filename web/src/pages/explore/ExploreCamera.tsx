import { CameraControls } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useRef } from "react";
import * as THREE from "three";
import type { Layout } from "@/scene/layout";
import { hopFocus, routeBounds, viewFrom } from "@/scene/camera";
import { steadyDelta } from "@/scene/clock";

/** Hands every useFrame callback a steady delta (see steadyDelta): no jump after an idle spell, no slow-down under 30 fps. */
function SteadyClock() {
  const clock = useThree((s) => s.clock);
  useLayoutEffect(() => {
    const raw = THREE.Clock.prototype.getDelta;
    clock.getDelta = function () { return steadyDelta(raw.call(this)); };
    return () => { delete (clock as Partial<THREE.Clock>).getDelta; };
  }, [clock]);
  return null;
}

/** Shifts the rendered centre to the gap between the two panels, then frames the route or the current pitch. */
export function ExploreCamera({ layout, route, routeEdges, pitch, reduced, leftPx, rightPx }: {
  layout: Layout; route: string[] | null; routeEdges: string[] | null; pitch: number; reduced: boolean; leftPx: number; rightPx: number;
}) {
  const controls = useRef<CameraControls>(null);
  const { camera, size, invalidate } = useThree();
  const framed = useRef<string[] | null>(null); // the route the camera last framed
  useEffect(() => {
    const shift = (leftPx - rightPx) / 2;
    (camera as THREE.PerspectiveCamera).setViewOffset(size.width, size.height, -shift, 0, size.width, size.height);
    invalidate();
    return () => (camera as THREE.PerspectiveCamera).clearViewOffset();
  }, [camera, size.width, size.height, leftPx, rightPx, invalidate]);

  useEffect(() => {
    const c = controls.current;
    if (!c) return;
    const smooth = !reduced;
    const fresh = framed.current !== route; // a route was just picked: show all of it first
    framed.current = route;
    // An instant move (reduced motion) fires no transition event, so ask for the frame that applies it.
    invalidate();
    if (!route || !routeEdges) {
      const eye = viewFrom([0, 1.4, 1.2], 22, 0.5, 0);
      void c.setLookAt(...eye, 0, 1.4, 1.2, smooth);
      return;
    }
    if (!(fresh && pitch === 0) && routeEdges[pitch]) {
      const t = hopFocus(layout, routeEdges[pitch]);
      const az = Math.atan2(t[0], t[2]) * 0.6;
      const eye = viewFrom(t, 9, 0.42, az);
      void c.setLookAt(...eye, ...t, smooth);
    } else {
      const { center, radius } = routeBounds(layout, route);
      const eye = viewFrom(center, radius * 3.2 + 4, 0.48, 0);
      void c.setLookAt(...eye, ...center, smooth);
    }
  }, [layout, route, routeEdges, pitch, reduced, invalidate]);

  return (
    <>
      <SteadyClock />
      <CameraControls ref={controls} makeDefault minDistance={4} maxDistance={34} maxPolarAngle={Math.PI * 0.47} smoothTime={0.6} />
    </>
  );
}
