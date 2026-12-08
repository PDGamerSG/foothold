import type { Evidence, Hop } from "@/lib/types";
import { cn } from "@/lib/utils";
import { capitalize } from "@/lib/words";
import { VerdictChip } from "./VerdictChip";

/**
 * One hop of a route: verb, the two holds, file:line evidence, verdict and ATT&CK ids. Long tokens (ARNs, policy
 * actions, paths) wrap rather than widen the card. `chalk` draws the pitch number in chalk (an unknown hop or route).
 */
export function Pitch({ index, hop, evidence, active, compact, chalk, onFocus }: {
  index: number; hop: Hop; evidence: Record<string, Evidence>; active?: boolean; compact?: boolean; chalk?: boolean; onFocus?: () => void;
}) {
  const ev = hop.evidence.map((k) => evidence[k]).filter(Boolean);
  const title = `${hop.src.name} → ${hop.dst.name}`;
  const current = active ? "step" : undefined;
  const tone = chalk || hop.verdict === "unknown" ? "bg-chalk-tint text-chalk ring-chalk/40" : "bg-rope-tint text-rope ring-rope/40";
  return (
    <article
      onClick={onFocus}
      aria-current={onFocus ? undefined : current}
      className={cn("flex min-w-0 gap-3.5 rounded-md p-1 transition-opacity duration-150", onFocus && "cursor-pointer", active === false && "opacity-60 hover:opacity-100")}
    >
      <span className={cn("grid size-6 shrink-0 place-items-center rounded-full font-display text-[0.875rem] leading-none tabular-nums ring-1 ring-inset", active === false ? "text-ink-3 ring-line-strong" : tone)}>{index + 1}</span>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="flex flex-wrap items-baseline gap-x-2 text-body-s wrap-anywhere text-ink-2">
          {capitalize(hop.verb)}
          {hop.technique && <span className="font-mono text-code text-ink-3">{hop.technique}</span>}
        </p>
        {/* The title is the keyboard target; its click bubbles to the article. */}
        <p className="text-heading-s wrap-anywhere text-snow">
          {onFocus ? <button type="button" aria-current={current} className="rounded-sm text-left">{title}</button> : title}
        </p>
        {ev.slice(0, compact ? 1 : 2).map((e) => (
          <div key={e.key} className="min-w-0 rounded-sm border border-line bg-canvas/70 px-2.5 py-2 font-mono text-code">
            <p className={cn("text-snow", compact ? "truncate" : "break-all")} title={compact ? `${e.file}:${e.line}` : undefined}>{e.file}:{e.line}</p>
            <p className={cn("mt-0.5 wrap-anywhere text-ink-3", compact && "line-clamp-2")}>{e.excerpt}</p>
          </div>
        ))}
        <div className="flex flex-wrap gap-1.5">
          <VerdictChip verdict={hop.verdict === "unknown" ? "unknown" : "reachable"}>{hop.verdict}</VerdictChip>
          {hop.attack.map((a) => <VerdictChip key={a.id} verdict="neutral"><abbr title={a.name} className="font-mono no-underline">{a.id}</abbr></VerdictChip>)}
        </div>
      </div>
    </article>
  );
}
