import { ChevronDownIcon, RefreshCwIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { CodeBlock } from "@/components/CodeBlock";
import { Button } from "@/components/ui/button";
import type { LiveState } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { SourceChip } from "@/pages/dashboard/LivePanel";

/**
 * A LivePanel whose query the page runs itself (useLiveQuery), for answers the page needs outside the panel: the
 * node's own row decides whether the other panels show; the label counts feed the filter. Same look as LivePanel.
 */
export function StatePanel({ id, title, question, cypher, params = {}, state, rerun, controls, className, headless, children }: {
  id?: string; title: string; question?: string; cypher: string; params?: Record<string, unknown>; state: LiveState; rerun: () => void;
  controls?: ReactNode; className?: string;
  /** No title row: the panel is the page header, so the source chip and refresh sit in the footer. */
  headless?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const shown = Object.entries(params).map(([k, v]) => `:param ${k} => ${JSON.stringify(v)}`).join("\n");
  const source = (
    <div className="flex items-center gap-2">
      <SourceChip state={state} />
      <Button variant="ghost" size="icon-xs" aria-label={`Run ${title} again`} onClick={rerun}>
        <RefreshCwIcon className={cn(state.status === "loading" && "animate-spin motion-reduce:animate-none")} />
      </Button>
    </div>
  );
  return (
    <section id={id} className={cn("surface flex min-w-0 scroll-mt-20 flex-col rounded-lg", className)} aria-label={title}>
      {!headless && (
        <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-3">
          <div className="min-w-0 space-y-0.5">
            <h2 className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />{title}</h2>
            {question && <p className="text-body-s text-ink-3">{question}</p>}
          </div>
          {source}
        </header>
      )}
      {controls && <div className="border-b border-line px-4 py-2.5">{controls}</div>}
      <div className={cn("min-w-0 flex-1 transition-opacity duration-200", headless ? "p-5 md:p-6" : "px-4 py-3", state.status === "loading" && "opacity-60")}>
        {children}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2">
        <button
          type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
          className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
        >
          <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
          {open ? "Hide the Cypher" : "Show the Cypher"}
        </button>
        {headless && source}
        {open && <CodeBlock code={shown ? `${shown}\n${cypher}` : cypher} lang="cypher" className="mt-2 w-full" />}
      </div>
    </section>
  );
}
