import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { Pitch } from "@/components/Pitch";
import { VerdictChip } from "@/components/VerdictChip";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useSite } from "@/lib/DataProvider";
import { closesCount, cutOf } from "@/lib/data";
import { useExplore } from "@/lib/explore-store";
import { useReducedMotion } from "@/lib/motion";
import type { Finding, Fix } from "@/lib/types";
import { cn } from "@/lib/utils";
import { GLASS } from "./RoutesPanel";

export function downloadPatch(finding: Finding, fix: Fix) {
  if (!fix.diff) return;
  const url = URL.createObjectURL(new Blob([fix.diff], { type: "text/x-diff" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `${finding.id}-best.patch`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast("Patch saved");
}

/** Turns the cut on (moving to the cut pitch) or off. */
export function toggleCut(cutPitch: number) {
  const s = useExplore.getState();
  s.set(s.cut ? { cut: false } : { cut: true, pitch: cutPitch });
}

export function RouteHead({ finding: f, className }: { finding: Finding; className?: string }) {
  return (
    <div className={className}>
      <div className="flex items-center gap-2">
        <VerdictChip verdict={f.verdict === "unknown" ? "unknown" : "reachable"}>{f.verdict}</VerdictChip>
        <span className="font-mono text-code text-ink-3">{f.id}</span>
      </div>
      <h2 className="mt-2.5 text-heading-m text-snow">{f.foothold.name} → {f.jewel.name}</h2>
    </div>
  );
}

function Stat({ value, children }: { value: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="border-t border-line pt-3">
      <p className="text-stat font-light text-snow">{value}</p>
      <p className="mt-1 text-body-s text-ink-3">{children}</p>
    </div>
  );
}

function EmptyState() {
  const { data } = useSite();
  const s = data.stats;
  return (
    <div className="flex h-full flex-col p-5">
      <p className="label text-ink-3">No route selected</p>
      <p className="mt-2 text-heading-m text-snow">Pick a route to climb it, pitch by pitch.</p>
      <div className="mt-auto space-y-4">
        <Stat value={s.routes}>routes from a foothold to a crown jewel</Stat>
        <Stat value={<>{s.closed_by_plan}<span className="text-ink-4"> of {s.routes}</span></>}>closed by {s.plan_patches} tested patches</Stat>
        <Stat value={s.flows_broken}>intended flows broken</Stat>
      </div>
    </div>
  );
}

function FixFooter({ finding: f }: { finding: Finding }) {
  const { data } = useSite();
  const cut = useExplore((s) => s.cut);
  const select = useExplore((s) => s.select);
  const c = cutOf(f);

  if (f.exception) {
    return (
      <div className="m-3 rounded-md border border-chalk/40 bg-chalk-tint p-3.5">
        <p className="label text-chalk">Accepted risk until {f.exception.expires}</p>
        <p className="mt-1.5 text-body-s text-ink-2">{f.exception.reason}</p>
        <p className="mt-1.5 text-body-s text-ink-3">Approved by {f.exception.approved_by}</p>
      </div>
    );
  }
  if (!c) return <p className="p-4 text-body-s text-ink-3">No tested fix closes this route yet.</p>;

  const { fix, index } = c;
  const flows = data.stats.flows;
  const kept = flows - (fix.broken_flows?.length ?? 0);
  return (
    <div className="space-y-3 p-4">
      <div>
        <p className="label text-lichen">Best tested fix · cuts pitch {index + 1}</p>
        <p className="mt-1.5 text-heading-s text-snow">{fix.title}</p>
        <p className="mt-1 text-body-s text-ink-3">
          Closes {closesCount(fix)} routes · keeps {kept} of {flows} intended flows · {fix.lines_changed} lines
        </p>
      </div>
      {cut && (fix.also_closed?.length ?? 0) > 0 && (
        <p className="flex flex-wrap items-center gap-1.5 text-body-s text-ink-3">
          Also closes
          {fix.also_closed!.map((id) => (
            <button key={id} type="button" onClick={() => select(id)} className="rounded-sm bg-lichen-tint px-1.5 font-mono text-code text-lichen hover:text-snow">
              {id}
            </button>
          ))}
        </p>
      )}
      <div className="flex gap-2">
        <Button className="flex-1" aria-pressed={cut} onClick={() => toggleCut(index)}>
          {cut ? "Hide the cut" : "Show the cut"}
        </Button>
        <Button variant="outline" className="flex-1" disabled={!fix.diff} onClick={() => downloadPatch(f, fix)}>
          Download patch
        </Button>
      </div>
    </div>
  );
}

function RouteBody({ finding: f }: { finding: Finding }) {
  const { data } = useSite();
  const pitch = useExplore((s) => s.pitch);
  const set = useExplore((s) => s.set);
  const reduced = useReducedMotion();
  const refs = useRef<(HTMLLIElement | null)[]>([]);
  useEffect(() => {
    refs.current[pitch]?.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
  }, [pitch, f.id, reduced]);

  return (
    <>
      <div className="border-b border-line p-5 pb-4">
        <RouteHead finding={f} />
        <p className="label mt-2 text-ink-3">{f.hops.length} pitches · {f.layers.join(" → ")}</p>
      </div>
      <ScrollArea className="min-h-0 flex-1">
        <ol className="space-y-5 p-4" aria-label="Pitches">
          {f.hops.map((h, i) => (
            <li key={h.id} ref={(el) => { refs.current[i] = el; }}>
              <Pitch index={i} hop={h} evidence={data.evidence} active={i === pitch} onFocus={() => set({ pitch: i })} />
            </li>
          ))}
        </ol>
      </ScrollArea>
      <div className="border-t border-line">
        <FixFooter finding={f} />
      </div>
    </>
  );
}

export function RoutePanel({ finding }: { finding: Finding | null }) {
  return (
    <aside
      aria-label={finding ? `Route ${finding.id}` : "Selected route"}
      className={cn(GLASS, "absolute top-[72px] right-4 bottom-4 z-30 flex w-[352px] flex-col overflow-hidden")}
    >
      {finding ? <RouteBody key={finding.id} finding={finding} /> : <EmptyState />}
    </aside>
  );
}
