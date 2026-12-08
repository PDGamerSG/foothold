import { cn } from "@/lib/utils";

// Tinted ground, coloured text and a faint ring of the same colour: the hue carries the verdict, the words say it.
const STYLE = {
  reachable: "bg-rope-tint text-rope ring-rope/15", unknown: "bg-chalk-tint text-chalk ring-chalk/12",
  fixed: "bg-lichen-tint text-lichen ring-lichen/12", neutral: "bg-lift text-ink-2 ring-transparent",
} as const;

/** A verdict or a count. A plain lower-case word ("reachable") is shown in sentence case. */
export function VerdictChip({ verdict, children, className }: { verdict: keyof typeof STYLE; children: React.ReactNode; className?: string }) {
  const text = typeof children === "string" ? children.charAt(0).toUpperCase() + children.slice(1) : children;
  return (
    <span className={cn("label inline-flex items-center rounded-xs px-1.5 py-[3px] ring-1 ring-inset", STYLE[verdict], className)}>
      {text}
    </span>
  );
}
