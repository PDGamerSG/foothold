import { Drawer } from "@base-ui/react/drawer";
import { ArrowRightIcon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Pitch } from "@/components/Pitch";
import { Button } from "@/components/ui/button";
import { useSite } from "@/lib/DataProvider";
import { chalkHops, cutOf, isChalk } from "@/lib/data";
import { useExplore } from "@/lib/explore-store";
import type { Finding } from "@/lib/types";
import { cn } from "@/lib/utils";
import { RouteHead, toggleCut } from "./RoutePanel";
import { RouteList } from "./RoutesPanel";

const PEEK = "360px";
const SNAP_POINTS = [PEEK, 1];
type Snap = (typeof SNAP_POINTS)[number];

// Room inside the peek: 360 px less the handle and top padding, less a little air.
const PEEK_BODY = "max-h-[322px]";

function RouteSheet({ finding: f, peek }: { finding: Finding; peek: boolean }) {
  const { data } = useSite();
  const total = f.hops.length;
  const pitch = Math.min(useExplore((s) => s.pitch), total - 1); // a shared link may name a pitch past the end
  const cut = useExplore((s) => s.cut);
  const set = useExplore((s) => s.set);
  const step = useExplore((s) => s.step);
  const c = cutOf(f);
  return (
    <div className={cn("flex min-h-0 flex-col gap-4", peek && PEEK_BODY)}>
      <RouteHead finding={f} className="shrink-0 [&_h2]:text-heading-s" />
      <div className="flex shrink-0 gap-1" role="group" aria-label={`Pitch ${pitch + 1} of ${total}`}>
        {f.hops.map((h, i) => (
          <button
            key={h.id}
            type="button"
            onClick={() => set({ pitch: i })}
            aria-label={`Pitch ${i + 1}: ${h.src.name} → ${h.dst.name}`}
            aria-current={i === pitch ? "step" : undefined}
            className="group flex h-6 flex-1 items-center"
          >
            <span className={cn("h-1 w-full rounded-full", i > pitch ? "bg-line-strong group-hover:bg-ink-4" : isChalk(f) ? "bg-chalk" : "bg-rope")} />
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <Pitch index={pitch} hop={f.hops[pitch]} evidence={data.evidence} chalk={chalkHops(f).has(f.hops[pitch].id)} compact />
      </div>
      {f.exception && <p className="label shrink-0 text-chalk">Accepted risk until {f.exception.expires}</p>}
      <div className="flex shrink-0 gap-2">
        {c && (
          <Button size="lg" className="flex-1" aria-pressed={cut} onClick={() => toggleCut(c.index)}>
            {cut ? "Hide the cut" : "Show the cut"}
          </Button>
        )}
        {/* Focusable when disabled, so reaching the last pitch with it does not drop the keyboard focus. */}
        <Button variant="outline" size="lg" className="flex-1 aria-disabled:opacity-45" focusableWhenDisabled disabled={pitch >= total - 1} onClick={() => step(1, total)}>
          Next pitch <ArrowRightIcon data-icon="inline-end" />
        </Button>
      </div>
    </div>
  );
}

/** Below 1024 px: a bottom sheet with one pitch at a time, or the route list (from the menu, or with no route). */
export function MobileSheet({ finding, list, onList, viewToggle }: {
  finding: Finding | null; list: boolean; onList: (open: boolean) => void; viewToggle?: ReactNode;
}) {
  const { data } = useSite();
  const [snap, setSnap] = useState<Snap>(PEEK);
  useEffect(() => setSnap(list ? 1 : PEEK), [list]);
  const showList = list || !finding;
  return (
    <Drawer.Root
      open
      onOpenChange={() => { /* the sheet always stays; a swipe down only snaps it back */ }}
      modal={false}
      disablePointerDismissal
      snapPoints={SNAP_POINTS}
      snapPoint={snap}
      onSnapPointChange={(s) => {
        if (s === null) return;
        setSnap(s as Snap);
        if (s === PEEK && list) onList(false);
      }}
    >
      <Drawer.Portal>
        <Drawer.Viewport className="pointer-events-none fixed inset-0 z-30 flex items-end">
          <Drawer.Popup
            data-explore-sheet
            initialFocus={false}
            className="pointer-events-auto relative flex h-[calc(100dvh-64px)] w-full flex-col rounded-t-[16px] border-t border-line-strong bg-panel px-4 pt-2.5 shadow-[inset_0_1px_0_rgb(255_245_230/0.05),0_-16px_40px_-20px_rgb(0_0_0/0.8)] [transform:translateY(calc(var(--drawer-snap-point-offset)+var(--drawer-swipe-movement-y)))] transition-transform duration-[450ms] ease-[cubic-bezier(0.32,0.72,0,1)] outline-none data-swiping:duration-0 motion-reduce:duration-0"
          >
            <div aria-hidden className="mx-auto mb-3 h-1 w-9 shrink-0 rounded-full bg-line-strong" />
            <Drawer.Title className="sr-only">{showList ? "Routes" : `Route ${finding!.id}`}</Drawer.Title>
            <Drawer.Content className="flex min-h-0 flex-1 flex-col pb-6">
              {showList ? (
                <>
                  <div className="mb-3 flex items-center justify-between gap-3">
                    <h2 className="flex items-baseline gap-2 text-heading-m text-snow">
                      Routes <span className="text-body-s font-normal text-ink-3 tabular-nums">{data.stats.routes}</span>
                    </h2>
                    {viewToggle}
                  </div>
                  <RouteList className="flex-1" onPicked={() => onList(false)} />
                </>
              ) : (
                <RouteSheet finding={finding!} peek={snap === PEEK} />
              )}
            </Drawer.Content>
          </Drawer.Popup>
        </Drawer.Viewport>
      </Drawer.Portal>
    </Drawer.Root>
  );
}
