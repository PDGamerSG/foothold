import { ArrowLeftIcon, ArrowRightIcon } from "lucide-react";
import { useExplore } from "@/lib/explore-store";
import type { Finding } from "@/lib/types";
import { cn } from "@/lib/utils";

// At either end the button is aria-disabled, not disabled: a disabled button drops the keyboard focus that just reached it.
const STEP = "grid size-8 shrink-0 place-items-center rounded-full text-ink-2 transition-colors hover:bg-line hover:text-snow aria-disabled:cursor-default aria-disabled:bg-transparent aria-disabled:text-ink-4";

/** The pitch stepper at the bottom centre, and the hint line under it. */
export function Stepper({ finding, canCut, flat }: { finding: Finding | null; canCut: boolean; flat?: boolean }) {
  const pitch = useExplore((s) => s.pitch);
  const step = useExplore((s) => s.step);
  const total = finding?.hops.length ?? 0;
  const hop = finding?.hops[pitch];
  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-8 z-20 flex flex-col items-center gap-2.5">
      {finding && hop && (
        <nav
          aria-label="Pitches"
          className="pointer-events-auto flex max-w-[max(16rem,calc(100vw-752px))] min-w-0 items-center gap-1 rounded-full border border-line-strong/80 bg-panel/80 p-1 backdrop-blur-xl"
        >
          <button type="button" className={STEP} aria-disabled={pitch <= 0} onClick={() => step(-1, total)} aria-label="Previous pitch">
            <ArrowLeftIcon className="size-4" />
          </button>
          <span className="shrink-0 px-1.5 text-body-s whitespace-nowrap text-snow">Pitch {pitch + 1} of {total}</span>
          <span className="label min-w-0 truncate px-1.5 text-ink-3">{hop.src.name} → {hop.dst.name}</span>
          <button type="button" className={STEP} aria-disabled={pitch >= total - 1} onClick={() => step(1, total)} aria-label="Next pitch">
            <ArrowRightIcon className="size-4" />
          </button>
        </nav>
      )}
      <p className={cn("label hidden text-ink-4 xl:block", !finding && "opacity-80")}>
        {flat ? "Click a hold to filter routes" : "Drag to orbit · scroll to zoom"} ·{" "}
        {finding ? <>← → step pitches{canCut && " · F show the cut"}</> : "pick a route on the left"}
      </p>
    </div>
  );
}
