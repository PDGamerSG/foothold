import { cn } from "@/lib/utils";
const STYLE = {
  reachable: "bg-rope-tint text-rope", unknown: "bg-chalk-tint text-chalk",
  fixed: "bg-lichen-tint text-lichen", neutral: "bg-panel text-ink-2",
} as const;
export function VerdictChip({ verdict, children, className }: { verdict: keyof typeof STYLE; children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("label inline-flex items-center gap-1.5 rounded-sm px-2 py-[3px]", STYLE[verdict], className)}>
      <span aria-hidden className="size-1.5 rounded-full bg-current" />{children}
    </span>
  );
}
