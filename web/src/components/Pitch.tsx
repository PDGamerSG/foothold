import type { Evidence, Hop } from "@/lib/types";
import { cn } from "@/lib/utils";
import { VerdictChip } from "./VerdictChip";
export function Pitch({ index, hop, evidence, active, compact, onFocus }: { index: number; hop: Hop; evidence: Record<string, Evidence>; active?: boolean; compact?: boolean; onFocus?: () => void }) {
  const ev = hop.evidence.map((k) => evidence[k]).filter(Boolean);
  const verb = hop.technique ? `${hop.verb} · ${hop.technique}` : hop.verb;
  const title = `${hop.src.name} → ${hop.dst.name}`;
  return (
    <article
      onClick={onFocus}
      aria-current={active ? "step" : undefined}
      className={cn("flex gap-3.5 rounded-md p-1 transition-opacity duration-200", onFocus && "cursor-pointer", active === false && "opacity-60 hover:opacity-100")}
    >
      <span className={cn("grid size-6 shrink-0 place-items-center rounded-full border font-mono text-code", active === false ? "border-line-strong text-ink-3" : "border-rope text-rope")}>{index + 1}</span>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="label text-ink-3">{verb}</p>
        {/* The title is the keyboard target; its click bubbles to the article. */}
        <p className="text-heading-s text-snow">
          {onFocus ? <button type="button" className="rounded-sm text-left">{title}</button> : title}
        </p>
        {ev.slice(0, compact ? 1 : 2).map((e) => (
          <div key={e.key} className="rounded-sm border border-line bg-raised px-2.5 py-2 font-mono text-code">
            <p className={cn("text-ink-2", compact ? "truncate" : "break-all")}>{e.file}:{e.line}</p>
            <p className={cn("text-ink-3", compact && "line-clamp-2")}>{e.excerpt}</p>
          </div>
        ))}
        <div className="flex flex-wrap gap-1.5">
          <VerdictChip verdict={hop.verdict === "unknown" ? "unknown" : "reachable"}>{hop.verdict}</VerdictChip>
          {hop.attack.map((a) => <VerdictChip key={a.id} verdict="neutral"><abbr title={a.name} className="no-underline">{a.id}</abbr></VerdictChip>)}
        </div>
      </div>
    </article>
  );
}
