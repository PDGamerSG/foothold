import { XIcon } from "lucide-react";
import { useMemo, useState } from "react";
import { RouteRow } from "@/components/RouteRow";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useSite } from "@/lib/DataProvider";
import { findingsThrough, groupByJewel } from "@/lib/data";
import { useExplore } from "@/lib/explore-store";
import { cn } from "@/lib/utils";

type Filter = "all" | "reachable" | "unknown";

export const GLASS = "rounded-lg border border-line-strong/80 bg-panel/80 backdrop-blur-xl";

/** Filter chips, the "Through ‹hold›" chip and the routes grouped by crown jewel. */
export function RouteList({ onPicked, className }: { onPicked?: () => void; className?: string }) {
  const { data } = useSite();
  const route = useExplore((s) => s.route);
  const node = useExplore((s) => s.node);
  const select = useExplore((s) => s.select);
  const set = useExplore((s) => s.set);
  const [filter, setFilter] = useState<Filter>("all");
  const nodeName = node ? data.graph.nodes.find((n) => n.key === node)?.name ?? node : null;

  const groups = useMemo(() => {
    const through = node ? findingsThrough(data.findings, node) : data.findings;
    return groupByJewel(through.filter((f) => filter === "all" || f.verdict === filter));
  }, [data.findings, filter, node]);

  const counts: Record<Filter, number> = { all: data.stats.routes, reachable: data.stats.reachable, unknown: data.stats.unknown };
  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <ToggleGroup
        aria-label="Filter routes by verdict"
        value={[filter]}
        onValueChange={(v) => { if (v[0]) setFilter(v[0] as Filter); }}
        spacing={1}
        className="w-full"
      >
        {(["all", "reachable", "unknown"] as const).map((f) => (
          <ToggleGroupItem
            key={f}
            value={f}
            size="sm"
            className="h-7 flex-1 gap-1.5 rounded-sm border border-transparent px-2 text-body-s text-ink-3 capitalize hover:bg-raised hover:text-snow data-[pressed]:border-line-strong data-[pressed]:bg-raised data-[pressed]:text-snow"
          >
            {f}<span className="font-mono text-code text-ink-4">{counts[f]}</span>
          </ToggleGroupItem>
        ))}
      </ToggleGroup>

      {node && (
        <div className="mt-3 flex">
          <span className="inline-flex min-w-0 items-center gap-1.5 rounded-sm border border-line-strong bg-raised py-0.5 pr-0.5 pl-2 text-body-s text-ink-2">
            <span className="truncate">Through <span className="text-snow">{nodeName}</span></span>
            <button
              type="button"
              onClick={() => set({ node: null })}
              aria-label={`Show routes through every hold, not only ${nodeName}`}
              className="grid size-5 shrink-0 place-items-center rounded-sm text-ink-3 hover:bg-line hover:text-snow"
            >
              <XIcon className="size-3.5" />
            </button>
          </span>
        </div>
      )}

      <ScrollArea className="-mx-2 mt-3 min-h-0 flex-1">
        <div className="space-y-5 px-2 pb-2">
          {groups.length === 0 && <p className="py-6 text-center text-body-s text-ink-3">No routes match.</p>}
          {groups.map((g) => (
            <section key={g.jewel.key} aria-label={`Routes to ${g.jewel.name}`}>
              <h3 className="mb-1.5 flex items-center gap-2 px-1">
                <svg aria-hidden width="8" height="8" viewBox="0 0 8 8" className="shrink-0 text-ink-2"><path d="M4 0 8 4 4 8 0 4Z" fill="currentColor" /></svg>
                <span className="label min-w-0 truncate text-ink-2">{g.jewel.name}</span>
                <span className="label ml-auto text-ink-4">{g.findings.length}</span>
              </h3>
              <div className="space-y-0.5">
                {g.findings.map((f) => (
                  <RouteRow
                    key={f.id}
                    finding={f}
                    selected={f.id === route}
                    onSelect={(keyboard) => {
                      // On desktop a second click clears the route (a second Enter keeps it: Escape clears);
                      // in the mobile sheet a press just goes back to the route.
                      if (f.id !== route) select(f.id);
                      else if (!onPicked && !keyboard) select(null);
                      onPicked?.();
                    }}
                  />
                ))}
              </div>
            </section>
          ))}
        </div>
      </ScrollArea>
    </div>
  );
}

export function RoutesPanel() {
  const { data } = useSite();
  return (
    <aside aria-label="Routes" className={cn(GLASS, "absolute top-[72px] bottom-4 left-4 z-30 flex w-[336px] flex-col p-4")}>
      <h2 className="mb-3 flex items-baseline gap-2 text-heading-s text-snow">
        Routes <span className="font-mono text-code text-ink-3">{data.stats.routes}</span>
      </h2>
      <RouteList className="flex-1" />
    </aside>
  );
}
