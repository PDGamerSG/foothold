// Temporary preview of the 3D scene; replaced by the real explorer page.
import { OrbitControls } from "@react-three/drei";
import { useMemo, useRef } from "react";
import { useSite } from "@/lib/DataProvider";
import { findingById, routeKeys } from "@/lib/data";
import { computeLayout } from "@/scene/layout";
import { SceneCanvas } from "@/scene/SceneCanvas";

export default function Page() {
  const { data, massif } = useSite();
  const layout = useMemo(() => (massif ? computeLayout(data.graph, massif) : null), [data, massif]);
  const draw = useRef({ current: 1 }).current;
  const f = findingById(data, "F-5b7793");
  if (!layout) return <main className="relative h-full" />;
  return (
    <main className="relative h-full">
      <SceneCanvas
        layout={layout}
        graph={data.graph}
        route={f ? routeKeys(f) : null}
        routeEdges={f ? f.hops.map((h) => h.id) : null}
        cut={null}
        draw={draw}
        hovered={null}
        poster="/img/massif-explore.jpg"
        label="The Acme attack surface as a mountain"
      >
        <OrbitControls target={[0, 1.6, 0]} />
      </SceneCanvas>
    </main>
  );
}
