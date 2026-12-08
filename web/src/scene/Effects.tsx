import { Bloom, EffectComposer, SMAA, Vignette } from "@react-three/postprocessing";

export function Effects({ enabled }: { enabled: boolean }) {
  if (!enabled) return null;
  return (
    <EffectComposer multisampling={0}>
      <Bloom mipmapBlur luminanceThreshold={1} luminanceSmoothing={0.2} intensity={0.85} radius={0.65} />
      <SMAA />
      <Vignette offset={0.32} darkness={0.55} />
    </EffectComposer>
  );
}
