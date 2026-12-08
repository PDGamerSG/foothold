import type { Finding } from "@/lib/types";
import { cn } from "@/lib/utils";
export function RouteRow({ finding: f, selected, onSelect }: { finding: Finding; selected: boolean; onSelect: () => void }) {
  return (
    <button
      type="button" onClick={onSelect} aria-pressed={selected}
      className={cn("group flex w-full items-start gap-3 rounded-md border px-3 py-3 text-left transition-colors duration-150",
        selected ? "border-line-strong bg-panel" : "border-transparent hover:bg-raised")}
    >
      <span aria-hidden className={cn("mt-0.5 h-9 w-0.5 shrink-0 rounded-full", f.verdict === "unknown" ? "bg-chalk" : "bg-rope")} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-body-m text-snow">{f.foothold.name}</span>
        <span className="block truncate text-body-s text-ink-3">→ {f.jewel.name}</span>
      </span>
      <span className="flex shrink-0 flex-col items-end gap-1">
        <span className={cn("text-body-s", selected ? "text-snow" : "text-ink-2")}>{f.hops.length} pitches</span>
        <span className="font-mono text-code text-ink-4">{f.id}</span>
      </span>
    </button>
  );
}
