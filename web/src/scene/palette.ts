import * as THREE from "three";
import type { Theme } from "@/lib/theme";

/**
 * Scene colours per app theme. They mirror the CSS tokens (styles/index.css): the page canvas is the sky, the fog
 * and the faded ground, so the scene has no edge against the page.
 *
 * Dark: a night massif. Contours glow in bone, holds are snow, and the route materials are HDR: `ropeLit` and
 * `chalkLit` multiply by about 2.4 and clip per channel, landing on rope red (#ff5a37) and chalk gold (#f1c95d) on
 * screen and passing the bloom threshold.
 *
 * Light: a printed topographic map. Paper-coloured rock, contours in ink, holds in ink, the route in rope red at its
 * own colour (no glow, no tone mapping, so the sky matches the page canvas exactly).
 */
export interface ScenePalette {
  theme: Theme;
  canvas: string;
  /** Terrain base colour, multiplied by the ambient occlusion baked into the model. */
  rock: string;
  /** Contour colour. */
  line: string;
  /** true: contours glow (added light); false: contours are ink laid over the lit rock. */
  lineGlow: boolean;
  /** Contour strength: an ordinary contour, an index contour (every fifth). */
  lineGain: [number, number];
  hemi: { sky: string; ground: string; intensity: number };
  key: { color: string; intensity: number };
  rim: { color: string; intensity: number };
  /** Holds and the ropes off the selected route. */
  ink: string;
  /** Opacity of holds off the selected route. */
  dim: number;
  /** Opacity of ropes off the route: with no route selected, with a route selected. */
  idleRope: [number, number];
  ropeLit: string;
  chalkLit: string;
  /** Colour multipliers for lit holds and route ropes: above 1 is HDR, for bloom. */
  glow: { hold: number; rope: number };
  toneMapping: THREE.ToneMapping;
  bloom: boolean;
  vignette: boolean;
}

export const SCENE: Record<Theme, ScenePalette> = {
  dark: {
    theme: "dark",
    canvas: "#15120f",
    rock: "#1b1815",
    line: "#e8dfcf", // bone, like contour ink on a printed topo
    lineGlow: true,
    lineGain: [0.32, 0.85],
    hemi: { sky: "#d6dcf2", ground: "#15120f", intensity: 0.35 },
    key: { color: "#cfdcff", intensity: 1.6 },
    rim: { color: "#ff9a6a", intensity: 0.35 },
    ink: "#f1ece4",
    dim: 0.28,
    idleRope: [0.32, 0.1],
    ropeLit: "#b83a22",
    chalkLit: "#a86a55",
    glow: { hold: 2.2, rope: 2.4 },
    toneMapping: THREE.AgXToneMapping,
    bloom: true,
    vignette: true,
  },
  light: {
    theme: "light",
    canvas: "#f6f4f0",
    rock: "#f3efe8",
    line: "#4a423a",
    lineGlow: false,
    lineGain: [0.3, 0.72],
    hemi: { sky: "#ffffff", ground: "#d8cfc2", intensity: 1.1 },
    key: { color: "#fff6ea", intensity: 1.5 },
    rim: { color: "#ffd2b8", intensity: 0.25 },
    ink: "#2b2622",
    dim: 0.22,
    idleRope: [0.4, 0.14],
    ropeLit: "#d23f1f",
    chalkLit: "#c96d1a",
    glow: { hold: 1, rope: 1 },
    toneMapping: THREE.NoToneMapping,
    bloom: false,
    vignette: false,
  },
};

/** The dark palette under its old name: snow, rope, lichen, chalk and the basalt canvas. */
export const C = {
  snow: "#f1ece4", rope: "#f2573b", lichen: "#f7f3ec", chalk: "#f6a184", canvas: "#15120f", dim: 0.28,
  ropeLit: "#b83a22", chalkLit: "#a86a55",
} as const;
