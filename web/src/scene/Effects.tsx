import { Bloom, EffectComposer, SMAA, Vignette } from "@react-three/postprocessing";
import type { ScenePalette } from "./palette";

/**
 * Dark: bloom on the HDR route and a vignette into the night. Light: no post-processing, so the paper stays flat and
 * the sky matches the page; the canvas's own multisampling does the antialiasing.
 */
export function Effects({ enabled, pal }: { enabled: boolean; pal: ScenePalette }) {
  if (!enabled) return null;
  if (!pal.bloom && !pal.vignette) return null;
  return (
    <EffectComposer multisampling={0}>
      <Bloom mipmapBlur luminanceThreshold={1} luminanceSmoothing={0.2} intensity={0.85} radius={0.65} />
      <SMAA />
      <Vignette offset={0.32} darkness={0.55} />
    </EffectComposer>
  );
}
