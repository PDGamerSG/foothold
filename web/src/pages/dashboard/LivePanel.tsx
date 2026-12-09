import { ChevronDownIcon, RefreshCwIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { CodeBlock } from "@/components/CodeBlock";
import { Button } from "@/components/ui/button";
import { formatMs, type Cell, type Database, type LiveResult } from "@/lib/live";
import { useLiveQuery, type LiveState } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";

/** Where a panel's numbers came from: the hosted store (with the server's time), loading, or the committed scan. */
export function SourceChip({ state }: { state: LiveState }) {
  if (state.status === "live") {
    return (
      <span className="label inline-flex items-center gap-1.5 text-lichen" title="Answered just now by the hosted read-only Relate store">
        <span aria-hidden className="size-1.5 rounded-full bg-lichen" />
        Live{state.result.ms !== null && ` · ${formatMs(state.result.ms)} on Relate`}
      </span>
    );
  }
  if (state.status === "loading") {
    return <span className="label inline-flex items-center gap-1.5 text-ink-3"><span aria-hidden className="size-1.5 animate-pulse rounded-full bg-ink-3" />Querying…</span>;
  }
  return (
    <span className="label inline-flex items-center gap-1.5 text-chalk" title={state.error}>
      <span aria-hidden className="size-1.5 rounded-full bg-chalk" />
      Offline · committed scan
    </span>
  );
}

/**
 * One dashboard panel: a question, its answer drawn by `children`, where the answer came from, and the Cypher that
 * produced it. The statement runs live when the panel mounts and whenever `params` change.
 */
export function LivePanel({ title, question, cypher, params = {}, fallback, controls, className, children, db = "acme" }: {
  title: string; question: string; cypher: string; params?: Record<string, unknown>; db?: Database;
  fallback: { columns: string[]; rows: Cell[][] } | null; controls?: ReactNode; className?: string;
  children: (result: LiveResult) => ReactNode;
}) {
  const state = useLiveQuery(cypher, params, fallback, db);
  const [open, setOpen] = useState(false);
  const shown = Object.entries(params).map(([k, v]) => `:param ${k} => ${JSON.stringify(v)}`).join("\n");
  return (
    <section className={cn("surface flex min-w-0 flex-col rounded-lg", className)} aria-label={title}>
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-3">
        <div className="min-w-0 space-y-0.5">
          <h3 className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />{title}</h3>
          <p className="text-body-s text-ink-3">{question}</p>
        </div>
        <div className="flex items-center gap-2">
          <SourceChip state={state} />
          <Button variant="ghost" size="icon-xs" aria-label={`Run ${title} again`} onClick={state.rerun}>
            <RefreshCwIcon className={cn(state.status === "loading" && "animate-spin motion-reduce:animate-none")} />
          </Button>
        </div>
      </header>
      {controls && <div className="border-b border-line px-4 py-2.5">{controls}</div>}
      <div className={cn("min-w-0 flex-1 px-4 py-3 transition-opacity duration-200", state.status === "loading" && "opacity-60")}>
        {state.result ? children(state.result) : <p className="text-body-s text-ink-3">No answer yet.</p>}
      </div>
      <div className="border-t border-line px-4 py-2">
        <button
          type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
          className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
        >
          <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
          {open ? "Hide the Cypher" : "Show the Cypher"}
        </button>
        {open && <CodeBlock code={shown ? `${shown}\n${cypher}` : cypher} lang="cypher" className="mt-2" />}
      </div>
    </section>
  );
}
