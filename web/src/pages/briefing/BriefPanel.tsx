import { ChevronDownIcon, RefreshCwIcon } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { Button } from "@/components/ui/button";
import type { BriefLink } from "@/lib/briefing";
import type { Database } from "@/lib/live";
import { useLiveQuery, type LiveState } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { plural } from "@/lib/words";
import { SourceChip } from "@/pages/dashboard/LivePanel";
import { asObjects, type Fallback } from "@/pages/dashboard/panels";
import type { Row } from "./acme";

export type QueryState = LiveState & { rerun: () => void };
export interface BriefQuery { state: QueryState; rows: Row[]; source: string; cypher: string; params: Record<string, unknown> }

const NO_PARAMS: Record<string, unknown> = {};

/**
 * One briefing section's query: run live on the hosted store, with the committed answer shown while it runs and
 * when the store does not answer. Unlike the dashboard's panels the rows live in the page, so the Markdown file is
 * built from the same answer the screen shows. A fallback that arrives late (the saved repository scans) still
 * counts.
 */
export function useBriefQuery(cypher: string, fallback: Fallback | null, db: Database, params: Record<string, unknown> = NO_PARAMS): BriefQuery {
  const state = useLiveQuery(cypher, params, fallback, db);
  const result = state.status === "live" ? state.result : fallback ?? state.result;
  const rows = useMemo(() => (result ? asObjects(result.columns, result.rows) : []), [result]);
  const source = state.status === "live"
    ? "live from the hosted Relate store"
    : state.status === "loading" ? "the committed scan (the live answer was still loading)" : "the committed scan (the live store did not answer)";
  return { state, rows, source, cypher, params };
}

/** A briefing section: a heading, what it answers, the answer, where it came from, and the Cypher behind it. */
export function BriefPanel({ id, title, lead, q, more, className, children }: {
  id: string; title: string; lead: ReactNode; q?: BriefQuery; more?: BriefLink; className?: string; children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const shown = q ? Object.entries(q.params).map(([k, v]) => `:param ${k} => ${JSON.stringify(v)}`).join("\n") : "";
  return (
    <section aria-labelledby={id} className={cn("surface flex min-w-0 flex-col rounded-lg", className)}>
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-3">
        <div className="min-w-0 space-y-0.5">
          <h2 id={id} className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />{title}</h2>
          <p className="max-w-3xl text-body-s text-ink-3">{lead}</p>
        </div>
        {q && (
          <div className="flex items-center gap-2">
            <SourceChip state={q.state} />
            <Button variant="ghost" size="icon-xs" aria-label={`Run ${title} again`} onClick={q.state.rerun}>
              <RefreshCwIcon className={cn(q.state.status === "loading" && "animate-spin motion-reduce:animate-none")} />
            </Button>
          </div>
        )}
      </header>
      <div className={cn("min-w-0 flex-1 px-4 py-3 transition-opacity duration-200", q?.state.status === "loading" && "opacity-60")}>{children}</div>
      {(q || more) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2">
          {q ? (
            <button
              type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
              className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
            >
              <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
              {open ? "Hide the Cypher" : "Show the Cypher"}
            </button>
          ) : <span />}
          {more?.href && <Link href={more.href} className="text-body-s text-snow underline decoration-line-hover underline-offset-4 hover:decoration-snow">{more.text}</Link>}
          {open && q && <CodeBlock code={shown ? `${shown}\n${q.cypher}` : q.cypher} lang="cypher" className="mt-1 w-full" />}
        </div>
      )}
    </section>
  );
}

/** file:line facts as small links to the line. */
export function EvidenceLinks({ links, label = "Evidence" }: { links: BriefLink[]; label?: string }) {
  if (!links.length) return null;
  return (
    <p className="mt-1 flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0.5 text-body-s text-ink-3">
      <span className="label">{label}</span>
      {links.map((l) => (
        <a key={`${l.text}${l.href}`} href={l.href} target="_blank" rel="noreferrer" className="min-w-0 font-mono text-code break-all text-ink-2 underline decoration-line-hover underline-offset-4 hover:text-snow">
          {l.text}
        </a>
      ))}
    </p>
  );
}

/** Ranked rows with a thin bar each: the label (a link when there is a page for it), the number, and a line under it. `unit` is singular. */
export function RankList({ rows, unit, empty = "Nothing here." }: {
  rows: { key: string; label: string; href?: string; value: number; sub?: ReactNode }[]; unit: string; empty?: string;
}) {
  if (!rows.length) return <p className="text-body-s text-ink-3">{empty}</p>;
  const top = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ol className="space-y-3">
      {rows.map((r) => (
        <li key={r.key} className="min-w-0">
          <div className="flex items-baseline justify-between gap-3">
            {r.href
              ? <Link href={r.href} className="min-w-0 truncate rounded-sm text-body-m text-snow underline decoration-line-hover underline-offset-4 hover:decoration-snow" title={r.label}>{r.label}</Link>
              : <span className="min-w-0 truncate text-body-m text-snow" title={r.label}>{r.label}</span>}
            <span className="shrink-0 text-body-s text-ink-3"><span className="font-display text-heading-s text-snow tabular-nums">{r.value}</span> {plural(r.value, unit)}</span>
          </div>
          <div className="mt-1 h-1.5 rounded-r-xs bg-lift/60" aria-hidden>
            <div className="h-1.5 rounded-r-xs bg-rope transition-[width] duration-500 ease-out" style={{ width: `${Math.max(2, (r.value / top) * 100)}%` }} />
          </div>
          {r.sub && <div className="mt-1 text-body-s text-ink-3">{r.sub}</div>}
        </li>
      ))}
    </ol>
  );
}
