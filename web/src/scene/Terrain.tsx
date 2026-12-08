import { useGLTF } from "@react-three/drei";
import { useMemo } from "react";
import * as THREE from "three";
import { C } from "./palette";

export function makeTerrainMaterial(spacing: number): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ color: "#1b1815", roughness: 0.95, metalness: 0, vertexColors: true });
  m.onBeforeCompile = (shader) => {
    shader.uniforms.uSpacing = { value: spacing };
    shader.uniforms.uLine = { value: new THREE.Color("#e8dfcf") }; // bone, like contour ink on a printed topo
    shader.uniforms.uFade = { value: new THREE.Vector2(10.5, 13.5) };
    shader.uniforms.uCanvas = { value: new THREE.Color(C.canvas) };
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vWorld;")
      .replace("#include <project_vertex>", "#include <project_vertex>\nvWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vWorld;\nuniform float uSpacing;\nuniform vec3 uLine;\nuniform vec2 uFade;\nuniform vec3 uCanvas;")
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        float level = vWorld.y / uSpacing;
        float dist = abs(fract(level - 0.5) - 0.5);
        float w = max(fwidth(level), 1e-4);
        float line = 1.0 - smoothstep(0.35 * w, 1.15 * w, dist);
        line *= 1.0 - smoothstep(0.1, 0.22, w); // near-flat ground at a grazing angle: no filled patches
        line *= 1.0 - smoothstep(9.8, 11.0, length(vWorld.xz)); // no contours on the plain beyond the base ledge
        float isIndex = 1.0 - step(0.5, mod(floor(level + 0.5), 5.0));
        float fade = 1.0 - smoothstep(uFade.x, uFade.y, length(vWorld.xz));
        totalEmissiveRadiance += uLine * line * mix(0.32, 0.85, isIndex) * fade;
        diffuseColor.rgb = mix(uCanvas, diffuseColor.rgb, fade);`,
      )
      // The lights would still lift the faded ground above the night colour: blend the lit result out as well.
      .replace("#include <opaque_fragment>", "#include <opaque_fragment>\ngl_FragColor.rgb = mix(uCanvas, gl_FragColor.rgb, fade);");
  };
  return m;
}

export function Terrain({ spacing }: { spacing: number }) {
  const gltf = useGLTF("/models/massif.glb", false, true);
  const material = useMemo(() => makeTerrainMaterial(spacing), [spacing]);
  const mesh = useMemo(() => {
    let found: THREE.Mesh | null = null;
    gltf.scene.traverse((o) => { if ((o as THREE.Mesh).isMesh && !found) found = o as THREE.Mesh; });
    return found as THREE.Mesh | null;
  }, [gltf]);
  if (!mesh) return null;
  return <mesh geometry={mesh.geometry} material={material} />;
}
useGLTF.preload("/models/massif.glb", false, true);
