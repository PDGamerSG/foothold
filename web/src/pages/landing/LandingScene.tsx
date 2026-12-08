// The landing's 3D layer, loaded as its own chunk after the poster is on screen.
import { Html } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import * as THREE from "three";
import { LayerTag } from "@/components/LayerTag";
import { useSite } from "@/lib/DataProvider";
import { cutOf, findingById, orgName, routeKeys } from "@/lib/data";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { capitalize, layerName } from "@/lib/words";
import { computeLayout, MAX_SPAN, type Layout, type Vec3 } from "@/scene/layout";
import type { Massif } from "@/scene/massif";
import { SceneCanvas } from "@/scene/SceneCanvas";
import { CutDriver, CutMarker, Deferred, ledgePoint, ledgeTags } from "@/scene/SceneParts";
import { BEATS, HERO_SHOT, landingShots, type Shot } from "./beats";
import { HERO_ROUTE, holdCallouts, type HoldCallout } from "./copy";
import { LandingCamera, posterLens } from "./LandingCamera";
import { HERO_POSTER, posterFocus } from "./poster";

const FIRST_PITCH = BEATS.indexOf("pitch1");
const CUT = BEATS.indexOf("cut");
const PLAN = BEATS.indexOf("plan");
const DRAW_LEAD = -0.3; // the draw-in waits about half a second, so it starts once the canvas has mostly faded in

/** Draws the hero route in once, foothold to summit, over 1.6 s; with reduced motion it is drawn from the start. */
function HeroDraw({ draw, reduced }: { draw: { current: number }; reduced: boolean }) {
  useLayoutEffect(() => { draw.current = reduced ? 1 : DRAW_LEAD; }, [draw, reduced]);
  useFrame((_, delta) => {
    if (draw.current < 1) draw.current = Math.min(1, draw.current + delta / 1.6);
  });
  return null;
}

/** A DOM label at a point in the scene, shown while `show(beat)` holds. Visibility is set per frame, outside React. */
function BeatHtml({ position, beat, show, z = 10, children }: {
  position: Vec3; beat: { current: number }; show: (b: number) => boolean; z?: number; children: ReactNode;
}) {
  const el = useRef<HTMLDivElement>(null);
  const last = useRef<boolean | null>(null);
  useFrame(() => {
    const s = show(beat.current);
    if (s === last.current || !el.current) return;
    last.current = s;
    el.current.style.opacity = s ? "1" : "0";
  });
  return (
    <Html position={position} zIndexRange={[z, 0]} style={{ pointerEvents: "none" }}>
      <div ref={el} aria-hidden className="opacity-0 transition-opacity duration-250 ease-out">{children}</div>
    </Html>
  );
}

/**
 * Which side of its hold each callout goes, seen from the hero shot: left when both route neighbours are to the
 * hold's right (the rope leaves that way, and so would a neighbour's callout), right otherwise.
 */
function calloutSides(layout: Layout, keys: string[], shot: Shot): ("left" | "right")[] {
  const eye = new THREE.Vector3(...shot.eye);
  const forward = new THREE.Vector3(...shot.target).sub(eye).normalize();
  const right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();
  const x = keys.map((k) => {
    const d = new THREE.Vector3(...layout.nodes.get(k)!.position).sub(eye);
    return d.dot(right) / d.dot(forward);
  });
  return x.map((xi, i) => {
    const nbrs = [x[i - 1], x[i + 1]].filter((v) => v !== undefined);
    return nbrs.length === 2 && nbrs.every((v) => v > xi) ? "left" : "right";
  });
}

const TAG_ROOM = 150; // px a ledge tag needs to its right
// The hold callouts hand over to the ledge tags here: shown together, the L4 tag lands on the crown-jewel callout.
const TAGS_FROM = 0.6;

/**
 * Ledge tags for the face beat, on the right of the massif (the copy covers the left). Each goes at the widest
 * angle past the holds' arc where it still fits on screen in the face shot; lower ledges are wider, so theirs come in.
 */
function FaceTags({ massif, layout, routeEdges, beat }: { massif: Massif; layout: Layout; routeEdges: string[]; beat: { current: number } }) {
  const { data } = useSite();
  const size = useThree((s) => s.size);
  const tags = useMemo(() => {
    const shot = landingShots(layout, routeEdges)[BEATS.indexOf("face")];
    const cam = new THREE.PerspectiveCamera(32, 1, 0.1, 80);
    posterLens(cam, size.width, size.height);
    cam.position.set(...shot.eye);
    cam.lookAt(new THREE.Vector3(...shot.target));
    cam.updateMatrixWorld();
    const fits = (k: number, a: number) => (new THREE.Vector3(...ledgePoint(massif, k, a)).project(cam).x + 1) / 2 * size.width <= size.width - TAG_ROOM;
    return ledgeTags(data, massif, layout, (k) => {
      let a = MAX_SPAN / 2 + 0.25;
      while (a > 0.2 && !fits(k, a)) a -= 0.05;
      return a;
    });
  }, [data, massif, layout, routeEdges, size.width, size.height]);
  return tags.map((t) => (
    <BeatHtml key={t.level} position={t.position} beat={beat} show={(b) => b > TAGS_FROM && b < 1.6}>
      <div className="hidden -translate-y-1/2 pl-2 whitespace-nowrap md:block">
        <LayerTag level={t.level} layer={t.layer} count={t.count} />
      </div>
    </BeatHtml>
  ));
}

function HoldCallouts({ layout, keys, beat }: { layout: Layout; keys: HoldCallout[]; beat: { current: number } }) {
  const sides = useMemo(
    () => calloutSides(layout, keys.map((h) => h.key), HERO_SHOT),
    [layout, keys],
  );
  return keys.map((h, i) => {
    const p = layout.nodes.get(h.key);
    if (!p) return null;
    return (
      <BeatHtml key={h.key} position={p.position} beat={beat} show={(b) => b < TAGS_FROM}>
        <div className={`hidden -translate-y-1/2 md:block ${sides[i] === "left" ? "-translate-x-[calc(100%+1rem)]" : "translate-x-4"}`}>
          <div className="surface-float w-max max-w-60 rounded-md px-2.5 py-1.5">
            <p className="label flex gap-2 text-ink-3">
              <span className={h.role.includes(".") ? "font-mono text-ink-2" : "text-ink-2"}>{h.role.includes(".") ? h.role : capitalize(h.role)}</span>
              <span>L{p.ledge} {layerName(h.layer)}</span>
            </p>
            <p className="text-heading-s wrap-anywhere text-snow">{h.name}</p>
          </div>
        </div>
      </BeatHtml>
    );
  });
}

export default function LandingScene({ beat, cutOn, index, reduced }: {
  beat: { current: number }; cutOn: boolean; index: number; reduced: boolean;
}) {
  const { data, massif } = useSite();
  const layout = useMemo(() => (massif ? computeLayout(data.graph, massif) : null), [data, massif]);
  const finding = findingById(data, HERO_ROUTE) ?? null;
  const route = useMemo(() => (finding ? routeKeys(finding) : null), [finding]);
  const routeEdges = useMemo(() => (finding ? finding.hops.map((h) => h.id) : null), [finding]);
  const c = useMemo(() => (finding ? cutOf(finding) : null), [finding]);
  const callouts = useMemo(() => (finding ? holdCallouts(finding) : []), [finding]);
  const draw = useRef({ current: reduced ? 1 : 0 }).current;
  const cutProgress = useRef({ current: 0 }).current;
  const dim = useRef<HTMLDivElement>(null);
  const wide = useMediaQuery("(min-width: 768px)"); // canvas labels are hidden on phones
  const [ready, setReady] = useState(false);
  const onReady = useCallback(() => setReady(true), []);

  // Keep the cut rope mounted while it springs back after scrolling up past the cut, then restore the whole route.
  const [lingering, setLingering] = useState(false);
  useEffect(() => {
    if (cutOn) { setLingering(true); return; }
    const t = setTimeout(() => setLingering(false), reduced ? 0 : 650);
    return () => clearTimeout(t);
  }, [cutOn, reduced]);
  const cutShown = (cutOn || lingering) && c !== null;
  const cut = useMemo(() => (cutShown && c ? { edge: c.edge, progress: cutProgress } : null), [cutShown, c, cutProgress]);
  const marker = useMemo(() => {
    if (!cut || !c || !finding) return null;
    const h = finding.hops[c.index];
    return { edge: c.edge, pitch: c.index + 1, technique: h.technique ?? h.verb, title: c.fix.title };
  }, [cut, c, finding]);

  // The canvas dims as the page settles on the pull-request beat.
  const lastDim = useRef(-1);
  const onBeat = useCallback((b: number) => {
    const t = Math.min(1, Math.max(0, b - PLAN));
    const v = Math.round(0.55 * t * t * (3 - 2 * t) * 100) / 100;
    if (v === lastDim.current || !dim.current) return;
    lastDim.current = v;
    dim.current.style.opacity = String(v);
  }, []);

  if (!layout || !finding || !route || !routeEdges) return null;
  const pitch = index - FIRST_PITCH;
  const hop = index < CUT ? finding.hops[pitch] : undefined;
  const label = `The ${orgName(data)} attack surface as a mountain, with route ${finding.id} from ${finding.foothold.name} to ${finding.jewel.name} drawn on it`
    + (hop ? `; pitch ${pitch + 1}: ${hop.src.name} to ${hop.dst.name}.` : cut ? `, cut at pitch ${c!.index + 1}.` : ".");

  return (
    <>
      <SceneCanvas
        layout={layout}
        graph={data.graph}
        route={route}
        routeEdges={routeEdges}
        cut={cut}
        draw={draw}
        hovered={null}
        frameloop="always"
        poster={HERO_POSTER}
        posterFocus={posterFocus(wide)}
        label={label}
        onReady={onReady}
      >
        <LandingCamera layout={layout} routeEdges={routeEdges} beat={beat} reduced={reduced} focus={posterFocus(wide)} onBeat={onBeat} />
        {ready && <HeroDraw draw={draw} reduced={reduced} />}
        <CutDriver enabled={cutOn} reduced={reduced} progress={cutProgress} />
        <Deferred>
          <HoldCallouts layout={layout} keys={callouts} beat={beat} />
          {massif && <FaceTags massif={massif} layout={layout} routeEdges={routeEdges} beat={beat} />}
          <CutMarker layout={layout} cut={marker} progress={cutProgress} hidden={index >= PLAN || !wide} />
        </Deferred>
      </SceneCanvas>
      <div ref={dim} aria-hidden className="pointer-events-none absolute inset-0 bg-canvas opacity-0" />
    </>
  );
}
