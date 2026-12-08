import { useGLTF } from "@react-three/drei";
import { useMemo } from "react";
import * as THREE from "three";
import { C } from "./palette";

export function makeTerrainMaterial(spacing: number): THREE.MeshStandardMaterial {
  const m = new THREE.MeshStandardMaterial({ color: "#151a17", roughness: 0.95, metalness: 0, vertexColors: true });
  m.onBeforeCompile = (shader) => {
    shader.uniforms.uSpacing = { value: spacing };
    shader.uniforms.uLine = { value: new THREE.Color("#e3e1d6") };
    shader.uniforms.uFade = { value: new THREE.Vector2(11.5, 16.5) };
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

/** A copy of `source` with reversed winding and negated normals. Returns it unchanged if the normals already point up. */
export function faceUp(source: THREE.BufferGeometry): THREE.BufferGeometry {
  const normal = source.getAttribute("normal");
  let sum = 0;
  for (let i = 0; i < normal.count; i++) sum += normal.getY(i);
  if (sum >= 0) return source;
  const g = source.clone();
  const index = g.getIndex();
  if (index) {
    for (let i = 0; i < index.count; i += 3) {
      const b = index.getX(i + 1);
      index.setX(i + 1, index.getX(i + 2));
      index.setX(i + 2, b);
    }
  }
  const n = g.getAttribute("normal");
  for (let i = 0; i < n.count; i++) n.setXYZ(i, -n.getX(i), -n.getY(i), -n.getZ(i));
  return g;
}

export function Terrain({ spacing }: { spacing: number }) {
  const gltf = useGLTF("/models/massif.glb", false, true);
  const material = useMemo(() => makeTerrainMaterial(spacing), [spacing]);
  const mesh = useMemo(() => {
    let found: THREE.Mesh | null = null;
    gltf.scene.traverse((o) => { if ((o as THREE.Mesh).isMesh && !found) found = o as THREE.Mesh; });
    return found as THREE.Mesh | null;
  }, [gltf]);
  // massif.glb is exported inside out (normals point down, winding is clockwise seen from above).
  // Flip a copy at load time so FrontSide culling and lighting are right.
  const geometry = useMemo(() => (mesh ? faceUp(mesh.geometry) : null), [mesh]);
  if (!geometry) return null;
  return <mesh geometry={geometry} material={material} />;
}
useGLTF.preload("/models/massif.glb", false, true);
