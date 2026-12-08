import { pointAt, type Layout, type Vec3 } from "./layout";

export function routeBounds(layout: Layout, keys: string[]): { center: Vec3; radius: number } {
  const ps = keys.map((k) => layout.nodes.get(k)!.position);
  const center: Vec3 = [0, 1, 2].map((i) => ps.reduce((s, p) => s + p[i], 0) / ps.length) as Vec3;
  const radius = Math.max(1.5, ...ps.map((p) => Math.hypot(p[0] - center[0], p[1] - center[1], p[2] - center[2])));
  return { center, radius };
}

export const hopFocus = (layout: Layout, ropeId: string): Vec3 => pointAt(layout.ropes.get(ropeId)!, 0.5);

/** Eye position looking at target from `distance`, `elevation` rad above the horizon, `azimuth` rad around Y (0 = from +Z). */
export function viewFrom(target: Vec3, distance: number, elevation = 0.45, azimuth = 0): Vec3 {
  const h = Math.cos(elevation) * distance;
  return [target[0] + Math.sin(azimuth) * h, target[1] + Math.sin(elevation) * distance, target[2] + Math.cos(azimuth) * h];
}
