import { isChalk } from "@/lib/data";
import type { Finding } from "@/lib/types";
import { cn } from "@/lib/utils";
import { plural } from "@/lib/words";

/** One route in the list. `onSelect` learns whether the press came from the keyboard (Enter or Space). */
export function RouteRow({ finding: f, selected, onSelect }: { finding: Finding; selected: boolean; onSelect: (keyboard: boolean) => void }) {
  return (
    <button
      // A keyboard press fires a click with detail 0; a pointer click counts its presses from 1.
      type="button" onClick={(e) => onSelect(e.detail === 0)} aria-pressed={selected}
      className={cn("group flex w-full items-start gap-3 rounded-md border px-3 py-2.5 text-left transition-[background-color,border-color,transform] duration-150 active:scale-[0.99] motion-reduce:scale-none!",
        selected ? "border-line-strong bg-lift shadow-[inset_0_1px_0_rgb(255_245_230/0.05)]" : "border-transparent hover:bg-snow/[0.04]")}
    >
      <span aria-hidden className={cn("mt-0.5 h-9 w-[3px] shrink-0 rounded-full", isChalk(f) ? "bg-chalk" : "bg-rope")} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-body-m font-medium text-snow">{f.foothold.name}</span>
        <span className="block truncate text-body-s text-ink-3">→ {f.jewel.name}</span>
      </span>
      <span className="flex shrink-0 flex-col items-end gap-1">
        <span className={cn("text-body-s tabular-nums", selected ? "text-snow" : "text-ink-2")}>{f.hops.length} {plural(f.hops.length, "pitch", "pitches")}</span>
        <span className="font-mono text-code text-ink-3">{f.id}</span>
      </span>
    </button>
  );
}
