import { hopFocus, routeBounds, viewFrom } from "@/scene/camera";
import type { Layout, Vec3 } from "@/scene/layout";

export interface Shot { eye: Vec3; target: Vec3 }
export const BEATS = ["hero", "face", "pitch1", "pitch2", "pitch3", "pitch4", "cut", "plan", "pr"] as const;

/** Oblique, massif right of centre (the DOM copy sits left). Matches the Blender hero camera behind the poster. */
export const HERO_SHOT: Shot = { eye: [5.0, 7.6, 21.0], target: [-1.0, 1.4, 0.0] };

/** An element marked `data-beat`: its index in BEATS and its centre's distance from the top of the viewport. */
export interface BeatMark { beat: number; centre: number }

/**
 * The continuous beat at viewport height `mid`, from the marked elements in page order. Each mark counts as its own
 * BEATS index, not its position in the list, so a section that renders nothing (no plan, a route with fewer than
 * four pitches) leaves the shots of the later beats where they are; between two marks the beat moves linearly.
 */
export function beatAt(mid: number, marks: BeatMark[]): number {
  if (!marks.length) return 0;
  if (mid <= marks[0].centre) return marks[0].beat;
  for (let i = 0; i < marks.length - 1; i++) {
    const a = marks[i], b = marks[i + 1];
    if (mid <= b.centre) return a.beat + ((b.beat - a.beat) * (mid - a.centre)) / (b.centre - a.centre || 1);
  }
  return marks[marks.length - 1].beat;
}

/** BEATS index of a `data-beat` name, or -1 for a name that is not a beat. */
export const beatIndex = (name: string | undefined): number => BEATS.indexOf(name as (typeof BEATS)[number]);

const lerp3 = (a: Vec3, b: Vec3, t: number): Vec3 => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];

export function shotAt(shots: Shot[], beat: number): Shot {
  const b = Math.max(0, Math.min(shots.length - 1, beat));
  const i = Math.min(shots.length - 2, Math.floor(b));
  const t = b - i;
  const s = t * t * (3 - 2 * t);
  if (t === 0) return shots[i];
  if (i + 1 === shots.length - 1 && t === 1) return shots[i + 1];
  return { eye: lerp3(shots[i].eye, shots[i + 1].eye, s), target: lerp3(shots[i].target, shots[i + 1].target, s) };
}

export function landingShots(layout: Layout, routeEdges: string[]): Shot[] {
  const keys = new Set<string>();
  for (const id of routeEdges) { const r = layout.ropes.get(id)!; keys.add(r.src); keys.add(r.dst); }
  const { center } = routeBounds(layout, [...keys]);
  const hero = HERO_SHOT;
  const face: Shot = { eye: [0.0, 14.0, 20.5], target: [0.0, 1.0, 1.6] };
  const pitches = routeEdges.slice(0, 4).map((id) => {
    const t = hopFocus(layout, id);
    return { eye: viewFrom(t, 8.5, 0.38, Math.atan2(t[0], t[2]) * 0.5 + 0.25), target: t };
  });
  while (pitches.length < 4) pitches.push(pitches[pitches.length - 1] ?? face);
  const cutT = hopFocus(layout, routeEdges[Math.min(2, routeEdges.length - 1)]);
  const cut: Shot = { eye: viewFrom(cutT, 10, 0.45, 0.35), target: cutT };
  const plan: Shot = { eye: viewFrom([0, 3.2, 0], 13, 0.62, -0.6), target: [0, 3.2, 0] };
  const pr: Shot = { eye: viewFrom(center, 26, 0.18, 0.2), target: [0, 1.2, 0] };
  return [hero, face, ...pitches, cut, plan, pr];
}
