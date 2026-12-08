import { MenuIcon, SearchIcon } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "wouter";
import { Logo } from "@/components/Logo";
import { buttonVariants } from "@/components/ui/button";
import {
  Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList, CommandShortcut,
} from "@/components/ui/command";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useSite } from "@/lib/DataProvider";
import { chokeRanks, cutOf, findingById, findingsThrough, routeKeys } from "@/lib/data";
import { useExplore } from "@/lib/explore-store";
import { useReducedMotion } from "@/lib/motion";
import type { Finding, SiteData } from "@/lib/types";
import { parseExploreUrl, serializeExploreUrl, type View } from "@/lib/url-state";
import { cn } from "@/lib/utils";
import { computeLayout, MAX_SPAN, type Layout, type Vec3 } from "@/scene/layout";
import type { Massif } from "@/scene/massif";
import { SceneCanvas } from "@/scene/SceneCanvas";
import { hasWebGL2 } from "@/scene/webgl";
import { ExploreCamera } from "./ExploreCamera";
import { FlatView } from "./FlatView";
import { HoldCard, type HoldInfo } from "./HoldCard";
import { MobileSheet } from "./MobileSheet";
import { RoutePanel } from "./RoutePanel";
import { RoutesPanel } from "./RoutesPanel";
import { CutDriver, CutMarker, Deferred, DrawDriver, LedgeTags, type LedgeTag } from "./SceneParts";
import { Stepper } from "./Stepper";
import { TableView } from "./TableView";
import { useExploreKeys } from "./useExploreKeys";

// Room the glass panels take on each side (panel width + 16 px margin), for the camera's view offset.
const LEFT_PX = 352;
const RIGHT_PX = 368;

function useMediaQuery(query: string): boolean {
  const [match, setMatch] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setMatch(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [query]);
  return match;
}

/** Store ⇄ query string: read once on mount, then mirror every change with replaceState. */
function useUrlSync() {
  useLayoutEffect(() => {
    useExplore.getState().set(parseExploreUrl(window.location.search));
    let last = window.location.search;
    return useExplore.subscribe((s) => {
      const q = serializeExploreUrl(s);
      if (q === last) return;
      last = q;
      window.history.replaceState(window.history.state, "", `/explore${q}`);
    });
  }, []);
}

/** The scanned organisation's display name, from the scan input ("acme" → "Acme"). */
const orgName = (data: SiteData) => {
  const s = String(data.scan.input ?? "");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

function formatScanned(iso: string | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const date = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(d);
  const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" }).format(d);
  return `${date} ${time} UTC`;
}

function ledgeTags(data: SiteData, massif: Massif, layout: Layout): LedgeTag[] {
  const a = -MAX_SPAN / 2 - 0.25;
  const placed = [...layout.nodes.values()];
  return data.graph.layers.map((layer, k) => {
    const r = massif.ledgeMid(k, a);
    const x = r * Math.sin(a), z = r * Math.cos(a);
    return { level: `L${k}`, layer, count: placed.filter((p) => p.ledge === k).length, position: [x, massif.height(x, z) + 0.12, z] as Vec3 };
  });
}

function ViewToggle({ view, can3d }: { view: View; can3d: boolean }) {
  const set = useExplore((s) => s.set);
  return (
    <ToggleGroup
      aria-label="View"
      value={[view]}
      onValueChange={(v) => { if (v[0]) set({ view: v[0] as View }); }}
      spacing={0}
      className="rounded-md border border-line-strong bg-raised/60 p-0.5"
    >
      {([["3d", "3D"], ["flat", "Flat"], ["table", "Table"]] as const).map(([v, label]) => (
        <ToggleGroupItem
          key={v}
          value={v}
          size="sm"
          disabled={v === "3d" && !can3d}
          className="h-7 rounded-sm! border-0 px-3 text-body-s text-ink-3 hover:bg-transparent hover:text-snow data-[pressed]:bg-line-strong data-[pressed]:text-snow"
        >
          {label}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}

function SearchDialog({ open, onOpenChange, can3d }: { open: boolean; onOpenChange: (o: boolean) => void; can3d: boolean }) {
  const { data } = useSite();
  const techniques = useMemo(() => {
    const out = new Map<string, { id: string; name: string; finding: Finding; pitch: number }>();
    for (const f of data.findings) {
      f.hops.forEach((h, i) => {
        if (h.technique && !out.has(h.technique)) out.set(h.technique, { id: h.technique, name: h.technique_name ?? h.verb, finding: f, pitch: i });
        for (const a of h.attack) if (!out.has(a.id)) out.set(a.id, { id: a.id, name: a.name, finding: f, pitch: i });
      });
    }
    return [...out.values()];
  }, [data.findings]);
  const go = (p: Parameters<ReturnType<typeof useExplore.getState>["set"]>[0]) => {
    const s = useExplore.getState();
    s.set({ ...p, view: s.view === "table" ? (can3d ? "3d" : "flat") : s.view });
    onOpenChange(false);
  };
  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} title="Search" description="Search holds, routes and techniques" className="sm:max-w-lg">
      <Command>
        <CommandInput placeholder="Search holds, routes, techniques" />
        <CommandList className="max-h-96">
          <CommandEmpty>Nothing matches.</CommandEmpty>
          <CommandGroup heading="Routes">
            {data.findings.map((f) => (
              <CommandItem key={f.id} value={`${f.id} ${f.foothold.name} ${f.jewel.name}`} onSelect={() => go({ route: f.id, pitch: 0, cut: false })}>
                <span className="truncate">{f.foothold.name} → {f.jewel.name}</span>
                <CommandShortcut className="font-mono tracking-normal whitespace-nowrap">{f.id}</CommandShortcut>
              </CommandItem>
            ))}
          </CommandGroup>
          <CommandGroup heading="Holds">
            {data.graph.nodes.map((n) => {
              const count = findingsThrough(data.findings, n.key).length;
              return (
                <CommandItem key={n.key} value={`${n.name} ${n.key}`} onSelect={() => go({ node: n.key })}>
                  <span className="truncate">{n.name}</span>
                  <CommandShortcut className="tracking-normal whitespace-nowrap">{count} {count === 1 ? "route" : "routes"}</CommandShortcut>
                </CommandItem>
              );
            })}
          </CommandGroup>
          <CommandGroup heading="Techniques">
            {techniques.map((t) => (
              <CommandItem key={t.id} value={`${t.id} ${t.name}`} onSelect={() => go({ route: t.finding.id, pitch: t.pitch, cut: false })}>
                <span className="truncate">{t.name}</span>
                <CommandShortcut className="font-mono tracking-normal whitespace-nowrap">{t.id}</CommandShortcut>
              </CommandItem>
            ))}
          </CommandGroup>
        </CommandList>
      </Command>
    </CommandDialog>
  );
}

/** The 3D scene with everything that rides inside the Canvas. Owns the hover subscription so a hover re-renders only this. */
function Scene({ layout, finding, route, routeEdges, pitch, cutShown, desktop, reduced, onSelectNode }: {
  layout: Layout; finding: Finding | null; route: string[] | null; routeEdges: string[] | null; pitch: number;
  cutShown: boolean; desktop: boolean; reduced: boolean; onSelectNode: (key: string) => void;
}) {
  const { data, massif } = useSite();
  const hovered = useExplore((s) => s.hovered);
  const hover = useExplore((s) => s.hover);
  const draw = useRef({ current: 1 }).current;
  const cutProgress = useRef({ current: 0 }).current;
  const c = useMemo(() => (finding ? cutOf(finding) : null), [finding]);
  const cut = useMemo(() => (cutShown && c ? { edge: c.edge, progress: cutProgress } : null), [cutShown, c, cutProgress]);
  const tags = useMemo(() => (massif ? ledgeTags(data, massif, layout) : []), [data, massif, layout]);
  // Same count as the node filter (findingsThrough), so the card and the list always agree.
  const choke = useMemo(() => chokeRanks(data.findings), [data.findings]);
  const info: HoldInfo | null = useMemo(() => {
    const node = hovered ? data.graph.nodes.find((n) => n.key === hovered) : undefined;
    const placed = hovered ? layout.nodes.get(hovered) : undefined;
    if (!node || !placed) return null;
    return {
      node, ledge: placed.ledge, count: findingsThrough(data.findings, node.key).length, total: data.stats.routes,
      choke: choke.get(node.key) ?? null, onRoute: route?.includes(node.key) ?? false,
    };
  }, [hovered, data, layout, choke, route]);

  const hop = finding?.hops[pitch];
  const org = orgName(data);
  const label = finding && hop
    ? `The ${org} attack surface as a mountain. Route ${finding.id}, ${finding.foothold.name} to ${finding.jewel.name}; pitch ${pitch + 1} of ${finding.hops.length}: ${hop.src.name} to ${hop.dst.name}.`
    : `The ${org} attack surface as a mountain: ${data.stats.nodes} holds on ${data.graph.layers.length} ledges, ${data.stats.routes} routes. No route selected.`;
  const marker = useMemo(() => {
    if (!cut || !c || !finding) return null;
    const h = finding.hops[c.index];
    return { edge: c.edge, pitch: c.index + 1, technique: h.technique ?? h.verb, title: c.fix.title };
  }, [cut, c, finding]);

  return (
    <div className={cn("absolute inset-x-0 top-0 bottom-[340px] lg:bottom-0", hovered && "cursor-pointer")}>
      <SceneCanvas
        layout={layout}
        graph={data.graph}
        route={route}
        routeEdges={routeEdges}
        cut={cut}
        draw={draw}
        hovered={hovered}
        onHover={hover}
        onSelectNode={onSelectNode}
        frameloop="demand"
        poster="/img/massif-explore.jpg"
        label={label}
      >
        <ExploreCamera
          layout={layout} route={route} routeEdges={routeEdges} pitch={pitch} reduced={reduced}
          leftPx={desktop ? LEFT_PX : 0} rightPx={desktop ? RIGHT_PX : 0}
        />
        <DrawDriver route={finding?.id ?? null} draw={draw} reduced={reduced} />
        <CutDriver enabled={cut !== null} reduced={reduced} progress={cutProgress} />
        <Deferred>
          <CutMarker layout={layout} cut={marker} progress={cutProgress} />
          <HoldCard layout={layout} info={info} inset={desktop ? [LEFT_PX, RIGHT_PX] : [0, 0]} />
          <LedgeTags tags={tags} />
        </Deferred>
      </SceneCanvas>
    </div>
  );
}

export default function Page() {
  const { data, massif } = useSite();
  const layout = useMemo(() => (massif ? computeLayout(data.graph, massif) : null), [data, massif]);
  const webgl = useMemo(() => hasWebGL2(), []);
  const can3d = webgl && layout !== null;
  // Two glass panels need about 1024 px; below that the explorer uses the sheet layout.
  const desktop = useMediaQuery("(min-width: 1024px)");
  const reduced = useReducedMotion();
  const [searchOpen, setSearchOpen] = useState(false);
  const [list, setList] = useState(false);
  useUrlSync();

  const routeId = useExplore((s) => s.route);
  const storedPitch = useExplore((s) => s.pitch);
  const cutOn = useExplore((s) => s.cut);
  const view = useExplore((s) => s.view);
  const set = useExplore((s) => s.set);
  const select = useExplore((s) => s.select);

  const finding = routeId ? findingById(data, routeId) ?? null : null;
  const route = useMemo(() => (finding ? routeKeys(finding) : null), [finding]);
  const routeEdges = useMemo(() => (finding ? finding.hops.map((h) => h.id) : null), [finding]);
  const pitch = finding ? Math.min(storedPitch, finding.hops.length - 1) : 0;
  const c = useMemo(() => (finding ? cutOf(finding) : null), [finding]);
  const cutShown = cutOn && c !== null;
  const shown: View = view === "3d" && !can3d ? "flat" : view;

  // A link to a route that does not exist, or a pitch past its end: fix the state rather than show half of it.
  useEffect(() => {
    if (routeId && !finding) select(null);
    else if (finding && storedPitch > finding.hops.length - 1) set({ pitch: finding.hops.length - 1 });
  }, [routeId, finding, storedPitch, select, set]);
  useExploreKeys(finding?.hops.length ?? 0, c?.index ?? null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearchOpen((o) => !o); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const onSelectNode = (key: string) => {
    set({ node: key });
    if (!desktop) setList(true);
  };
  const hop = finding?.hops[pitch];
  const scanned = formatScanned(data.scan.scanned_at);
  const org = orgName(data);
  const flatLabel = finding
    ? `Flat view of the ${org} graph, one column per ledge. Route ${finding.id} selected, ${finding.foothold.name} to ${finding.jewel.name}.`
    : `Flat view of the ${org} graph, one column per ledge: ${data.stats.nodes} holds, ${data.stats.edges} relationships.`;

  return (
    <main className="relative h-full overflow-hidden bg-canvas">
      <h1 className="sr-only">Explore the {org} attack routes</h1>

      {shown === "3d" && layout && (
        <Scene
          layout={layout} finding={finding} route={route} routeEdges={routeEdges} pitch={pitch}
          cutShown={cutShown} desktop={desktop} reduced={reduced} onSelectNode={onSelectNode}
        />
      )}

      {shown === "flat" && (
        <div className="absolute inset-x-0 top-14 bottom-[350px] overflow-auto lg:top-[72px] lg:right-[384px] lg:bottom-28 lg:left-[368px] lg:overflow-hidden">
          {!can3d && (
            <p role="status" className="label px-4 pt-2 text-center text-ink-3">
              {webgl ? "The 3D model did not load; showing the flat view." : "3D needs WebGL 2; showing the flat view."}
            </p>
          )}
          <div className="h-full min-w-[900px] lg:min-w-0">
            <FlatView
              graph={data.graph} findings={data.findings} layout={layout} route={route} routeEdges={routeEdges} pitch={pitch}
              cutEdge={cutShown ? c!.edge : null} onSelectNode={onSelectNode} label={flatLabel}
            />
          </div>
        </div>
      )}

      {shown === "table" && (
        <div className="absolute inset-x-0 top-14 bottom-[350px] lg:inset-x-4 lg:top-[72px] lg:bottom-4 lg:overflow-hidden lg:rounded-lg lg:border lg:border-line-strong/80 lg:bg-panel/80 lg:backdrop-blur-xl">
          <TableView openIn={can3d ? "3d" : "flat"} />
        </div>
      )}

      <header className="absolute inset-x-0 top-0 z-40 flex h-14 items-center gap-3 border-b border-line/70 bg-canvas/70 px-4 backdrop-blur-md">
        <Logo />
        {desktop ? (
          <>
            <span className="text-body-s text-ink-3">/ {data.scan.input}</span>
            <span className="label hidden truncate text-ink-4 xl:inline">
              scanned {scanned} · {data.stats.routes} routes · {data.stats.nodes} nodes
            </span>
            <div className="absolute left-1/2 -translate-x-1/2">
              <ViewToggle view={shown} can3d={can3d} />
            </div>
            <div className="ml-auto flex items-center gap-2">
              <button
                type="button"
                onClick={() => setSearchOpen(true)}
                aria-keyshortcuts="Meta+K Control+K"
                className="hidden h-8 w-72 items-center gap-2 rounded-md border border-line-strong bg-raised/60 px-2.5 text-body-s text-ink-3 transition-colors hover:text-snow xl:flex"
              >
                <SearchIcon className="size-3.5" />
                Search holds, routes, techniques
                <kbd className="ml-auto font-mono text-code text-ink-4">⌘K</kbd>
              </button>
              <button type="button" onClick={() => setSearchOpen(true)} aria-label="Search" className={cn(buttonVariants({ variant: "ghost", size: "icon" }), "xl:hidden")}>
                <SearchIcon />
              </button>
              <Link href="/plan" className={buttonVariants({ variant: "ghost", size: "sm" })}>Plan</Link>
              <Link href="/queries" className={buttonVariants({ variant: "outline", size: "sm" })}>Queries</Link>
            </div>
          </>
        ) : (
          <>
            <span className="label ml-auto text-ink-3">{data.stats.routes} routes</span>
            <button
              type="button"
              onClick={() => setList((o) => !o)}
              aria-label="Routes"
              aria-expanded={list}
              className={buttonVariants({ variant: "ghost", size: "icon" })}
            >
              <MenuIcon />
            </button>
          </>
        )}
      </header>

      {desktop && shown !== "table" && (
        <>
          <RoutesPanel />
          <RoutePanel finding={finding} />
          <Stepper finding={finding} canCut={c !== null} flat={shown === "flat"} />
        </>
      )}
      {!desktop && <MobileSheet finding={finding} list={list} onList={setList} viewToggle={<ViewToggle view={shown} can3d={can3d} />} />}

      <SearchDialog open={searchOpen} onOpenChange={setSearchOpen} can3d={can3d} />
      <p aria-live="polite" className="sr-only">
        {finding && hop ? `Pitch ${pitch + 1} of ${finding.hops.length}: ${hop.src.name} → ${hop.dst.name}` : ""}
      </p>
    </main>
  );
}
