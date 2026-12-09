import { ChevronDownIcon, RefreshCwIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { CodeBlock } from "@/components/CodeBlock";
import { REPO } from "@/components/NavBar";
import { Button } from "@/components/ui/button";
import type { LiveState } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { SourceChip } from "@/pages/dashboard/LivePanel";

/** A numbered page section: heading, a short plain-words intro, then its panels. */
export function Section({ id, n, title, intro, children }: { id: string; n: number; title: string; intro: ReactNode; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="scroll-mt-20 space-y-5">
      <div className="max-w-3xl space-y-2">
        <p className="label text-ink-3">Part {n}</p>
        <h2 id={id} className="text-heading-m text-snow">{title}</h2>
        <div className="space-y-2 text-body-m text-ink-2">{intro}</div>
      </div>
      {children}
    </section>
  );
}

/** A link to a committed file on GitHub, in mono, for "where does this number come from". */
export function SourceLink({ path, anchor }: { path: string; anchor?: string }) {
  return (
    <a
      href={`${REPO}/blob/main/${path}${anchor ? `#${anchor}` : ""}`} target="_blank" rel="noreferrer"
      className="font-mono text-code text-ink-2 underline decoration-line-strong underline-offset-4 wrap-anywhere hover:text-snow hover:decoration-snow"
    >
      {path}
    </a>
  );
}

/** A headline figure: the count large, "of N" smaller, what it counts, and one line of why it matters. */
export function Tile({ value, of, label, note, tone = "snow" }: { value: number | string; of?: number; label: string; note: ReactNode; tone?: "snow" | "rope" | "lichen" }) {
  return (
    <div className="surface flex min-w-0 flex-col gap-2 rounded-lg p-5">
      <p className="whitespace-nowrap">
        <span className={cn("font-display text-stat", tone === "rope" ? "text-rope" : tone === "lichen" ? "text-lichen" : "text-snow")}>{value}</span>
        {of !== undefined && <span className="ml-2 font-display text-heading-m text-ink-3">of {of}</span>}
      </p>
      <p className="text-heading-s text-snow">{label}</p>
      <p className="text-body-s text-ink-3">{note}</p>
    </div>
  );
}

export interface CompareBar { label: string; sub: string; value: number; tone: "flat" | "graph" }

/**
 * Two or three counts on one scale: the flat list in a muted bar, what the graph makes of it in rope orange. The
 * numbers count different things (facts, routes), which each label says; the bars show how much there is to read.
 */
export function CompareBars({ bars }: { bars: CompareBar[] }) {
  const top = Math.max(1, ...bars.map((b) => b.value));
  return (
    <ul className="space-y-4">
      {bars.map((b) => (
        <li key={b.label}>
          <div className="flex items-baseline justify-between gap-3">
            <p className="min-w-0 text-body-s text-ink-2">
              <span className="text-snow">{b.label}</span> <span className="text-ink-3">· {b.sub}</span>
            </p>
            <span className={cn("shrink-0 font-display text-heading-m", b.tone === "graph" ? "text-rope" : "text-snow")}>{b.value}</span>
          </div>
          <div className="mt-1.5 h-2.5 rounded-r-xs bg-lift/60" aria-hidden>
            <div
              className={cn("h-2.5 rounded-r-xs transition-[width] duration-500 ease-out", b.tone === "graph" ? "bg-rope" : "bg-ink-3")}
              style={{ width: `${Math.max(1.5, (b.value / top) * 100)}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One chip for several live queries: offline if any is, loading while any is, else live with the server times summed. */
function combined(states: LiveState[]): LiveState {
  const off = states.find((s) => s.status === "offline");
  if (off) return off;
  if (states.some((s) => s.status === "loading")) return { status: "loading", result: null };
  const ms = states.reduce<number | null>((t, s) => (s.result?.ms == null ? t : (t ?? 0) + s.result.ms), null);
  return { status: "live", result: { columns: [], rows: [], ms } };
}

/** A panel answered by one or more live queries, with where the answer came from and every statement it ran. */
export function LiveFrame({ title, question, states, cyphers, rerun, children, className }: {
  title: string; question: string; states: LiveState[]; cyphers: { label: string; cypher: string }[];
  rerun: () => void; children: ReactNode; className?: string;
}) {
  const [open, setOpen] = useState(false);
  const state = combined(states);
  return (
    <section className={cn("surface flex min-w-0 flex-col rounded-lg", className)} aria-label={title}>
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-3">
        <div className="min-w-0 space-y-0.5">
          <h3 className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />{title}</h3>
          <p className="text-body-s text-ink-3">{question}</p>
        </div>
        <div className="flex items-center gap-2">
          <SourceChip state={state} />
          <Button variant="ghost" size="icon-xs" aria-label={`Run ${title} again`} onClick={rerun}>
            <RefreshCwIcon className={cn(state.status === "loading" && "animate-spin motion-reduce:animate-none")} />
          </Button>
        </div>
      </header>
      <div className={cn("min-w-0 flex-1 space-y-5 px-4 py-4 transition-opacity duration-200", state.status === "loading" && "opacity-60")}>{children}</div>
      <div className="border-t border-line px-4 py-2">
        <button
          type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
          className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
        >
          <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
          {open ? "Hide the Cypher" : cyphers.length > 1 ? `Show the ${cyphers.length} Cypher queries` : "Show the Cypher"}
        </button>
        {open && (
          <div className="mt-2 space-y-3">
            {cyphers.map((c) => (
              <div key={c.label} className="space-y-1">
                <p className="label text-ink-3">{c.label}</p>
                <CodeBlock code={c.cypher} lang="cypher" />
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

/** A plain table that scrolls sideways inside its box on a narrow screen. */
export function Table({ head, children, minWidth = 0, caption }: { head: ReactNode[]; children: ReactNode; minWidth?: number; caption?: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-body-s" style={minWidth ? { minWidth } : undefined}>
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr className="border-b border-line">
            {head.map((h, i) => <th key={i} scope="col" className="label py-2 pr-4 align-bottom font-medium text-ink-3">{h}</th>)}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const td = "py-2 pr-4 align-top";
// Proportional figures: Mona Sans draws its tabular zero with a bar (see Stat).
export const tdNum = "py-2 pr-4 align-top font-display text-snow whitespace-nowrap";
