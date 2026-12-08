import { useFrame, useThree } from "@react-three/fiber";
import { easing } from "maath";
import { useLayoutEffect, useMemo } from "react";
import * as THREE from "three";
import type { Layout } from "@/scene/layout";
import { landingShots, shotAt } from "./beats";

/**
 * The Blender hero camera that rendered the poster (web/blender/massif.py): a 44 mm lens on a 36 mm sensor at
 * 1440×900, with a lens shift of (-0.18, -0.05) frame widths. Matching it keeps the live canvas exactly on top of
 * the poster when it fades in, and the shift keeps the massif right of the copy column on every beat.
 */
const POSTER = { aspect: 1440 / 900, vfov: 2 * Math.atan((18 / 44) * (900 / 1440)), shiftX: -0.18, shiftY: -0.05 };

/**
 * Gives a camera the poster's lens for a w × h canvas. The poster is drawn with object-fit: cover, so this frames
 * what cover shows: the poster scaled to fill the canvas and cropped to it, at horizontal object-position `focus`
 * (0.5 centres the crop; see posterFocus).
 */
export function posterLens(cam: THREE.PerspectiveCamera, w: number, h: number, focus = 0.5) {
  const pw = Math.max(w, h * POSTER.aspect);
  const ph = pw / POSTER.aspect;
  cam.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(POSTER.vfov / 2) * (h / ph)));
  cam.aspect = w / h;
  // object-position moves the visible crop (pw − w)·(focus − ½) px right of the poster's centre; follow it.
  cam.setViewOffset(w, h, POSTER.shiftX * pw + (pw - w) * (focus - 0.5), -POSTER.shiftY * pw, w, h);
  cam.updateProjectionMatrix();
}

export function LandingCamera({ layout, routeEdges, beat, reduced, focus, onBeat }: {
  layout: Layout; routeEdges: string[]; beat: { current: number }; reduced: boolean; focus: number; onBeat?: (b: number) => void;
}) {
  const shots = useMemo(() => landingShots(layout, routeEdges), [layout, routeEdges]);
  const target = useMemo(() => new THREE.Vector3(...shots[0].target), [shots]);
  const camera = useThree((s) => s.camera);
  const size = useThree((s) => s.size);
  useLayoutEffect(() => {
    const cam = camera as THREE.PerspectiveCamera;
    posterLens(cam, size.width, size.height, focus);
    return () => cam.clearViewOffset();
  }, [camera, size, focus]);
  // Start on the current beat's shot (the hero on a fresh load, matching the poster), not on a flight from the default camera.
  useLayoutEffect(() => {
    const s = shotAt(shots, reduced ? Math.round(beat.current) : beat.current);
    camera.position.set(...s.eye);
    target.set(...s.target);
    camera.lookAt(target);
  }, [camera, shots, target, beat, reduced]);
  useFrame((_, delta) => {
    const b = reduced ? Math.round(beat.current) : beat.current;
    const s = shotAt(shots, b);
    if (reduced) {
      camera.position.set(...s.eye);
      target.set(...s.target);
    } else {
      easing.damp3(camera.position, s.eye, 0.35, delta);
      easing.damp3(target, s.target, 0.35, delta);
    }
    camera.lookAt(target);
    onBeat?.(b);
  });
  return null;
}
