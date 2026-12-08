// Scene colours mirror the CSS tokens (styles/index.css): snow, rope, lichen, chalk, and the basalt canvas for sky and fog.
// `ropeLit` and `chalkLit` are the bases for the HDR route materials, which multiply by about 2.4 and clip per channel:
// these land on rope red (#ff5a37) and chalk gold (#f1c95d) on screen, where `rope` and `chalk` would wash out to
// salmon and lemon.
export const C = {
  snow: "#f1ece4", rope: "#f2573b", lichen: "#f7f3ec", chalk: "#f6a184", canvas: "#15120f", dim: 0.28,
  ropeLit: "#b83a22", chalkLit: "#a86a55",
} as const;
