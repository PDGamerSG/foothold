import { ArrowLeftIcon, ArrowRightIcon } from "lucide-react";
import { useExplore } from "@/lib/explore-store";
import type { Finding } from "@/lib/types";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// At either end the button is aria-disabled, not disabled: a disabled button drops the keyboard focus that just reached it.
const STEP = cn(buttonVariants({ variant: "ghost", size: "icon-sm" }), "aria-disabled:cursor-default aria-disabled:bg-transparent aria-disabled:text-ink-4 aria-disabled:active:scale-100");

/** A key cap in the hint line. */
const Key = ({ children }: { children: React.ReactNode }) => (
  <kbd className="inline-grid h-[18px] min-w-[18px] place-items-center rounded-xs border border-line-strong bg-raised px-1 font-mono text-[11px] leading-none text-ink-2">{children}</kbd>
);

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
          className="surface-float pointer-events-auto flex max-w-[max(16rem,calc(100vw-752px))] min-w-0 items-center gap-1 rounded-lg p-1"
        >
          <button type="button" className={STEP} aria-disabled={pitch <= 0} onClick={() => step(-1, total)} aria-label="Previous pitch">
            <ArrowLeftIcon className="size-4" />
          </button>
          <span className="shrink-0 px-1.5 text-body-s font-medium whitespace-nowrap text-snow tabular-nums">Pitch {pitch + 1} of {total}</span>
          <span className="min-w-0 truncate px-1.5 text-body-s text-ink-3">{hop.src.name} → {hop.dst.name}</span>
          <button type="button" className={STEP} aria-disabled={pitch >= total - 1} onClick={() => step(1, total)} aria-label="Next pitch">
            <ArrowRightIcon className="size-4" />
          </button>
        </nav>
      )}
      <p className="label hidden items-center gap-1.5 text-ink-3 xl:flex">
        {flat ? "Click a hold to filter routes." : "Drag to orbit, scroll to zoom."}{" "}
        {finding
          ? <><Key>←</Key><Key>→</Key> step pitches{canCut && <>, <Key>F</Key> shows the cut</>}.</>
          : "Pick a route on the left."}
      </p>
    </div>
  );
}
