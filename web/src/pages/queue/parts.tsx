import { ChevronDownIcon, RefreshCwIcon, SearchIcon, XIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { CodeBlock } from "@/components/CodeBlock";
import { VerdictChip } from "@/components/VerdictChip";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NO_FILTER, type QueueFilter } from "@/lib/queue";
import type { LiveState } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { SourceChip } from "@/pages/dashboard/LivePanel";

export interface Option { value: string; label: string }

/** A native select with its label beside it, as on the dashboard. */
function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: Option[] }) {
  return (
    <label className="flex max-w-full min-w-0 items-center gap-2 text-body-s text-ink-3">
      <span className="shrink-0">{label}</span>
      <select
        value={value} onChange={(e) => onChange(e.target.value)}
        className="h-9 max-w-full min-w-0 truncate rounded-md border border-line-strong bg-raised px-2 text-body-s text-snow hover:border-line-hover sm:max-w-[15rem]"
      >
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </label>
  );
}

/** Search, level (verdict or severity), kind and repository, in one row that wraps on a phone, with the count shown. */
export function FilterBar({ filter, onChange, placeholder, level, kind, repos, shown, total, noun }: {
  filter: QueueFilter; onChange: (f: QueueFilter) => void; placeholder: string;
  level: { label: string; options: Option[] }; kind: { label: string; options: Option[] }; repos?: Option[];
  shown: number; total: number; noun: string;
}) {
  const set = (patch: Partial<QueueFilter>) => onChange({ ...filter, ...patch });
  const on = JSON.stringify(filter) !== JSON.stringify(NO_FILTER);
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2.5 border-b border-line px-4 py-3">
      <label className="relative min-w-0 flex-1 basis-60">
        <span className="sr-only">Search the {noun}</span>
        <SearchIcon aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
        <Input type="search" value={filter.q} onChange={(e) => set({ q: e.target.value })} placeholder={placeholder} className="h-9 pl-9 text-body-s" />
      </label>
      <Select label={level.label} value={filter.level} onChange={(v) => set({ level: v })} options={level.options} />
      {kind.options.length > 1 && <Select label={kind.label} value={filter.kind} onChange={(v) => set({ kind: v })} options={kind.options} />}
      {repos && <Select label="Repository" value={filter.repo} onChange={(v) => set({ repo: v })} options={repos} />}
      <div className="flex items-center gap-2 md:ml-auto">
        <p className="label text-ink-3 tabular-nums" aria-live="polite">Showing {shown} of {total} {noun}</p>
        {on && (
          <Button variant="ghost" size="xs" onClick={() => onChange(NO_FILTER)}><XIcon />Clear</Button>
        )}
      </div>
    </div>
  );
}

/** What the two verdicts mean, said once above the list. */
export function VerdictLegend({ unknown }: { unknown: string }) {
  return (
    <div className="grid gap-x-6 gap-y-1.5 border-b border-line px-4 py-2.5 text-body-s text-ink-3 md:grid-cols-2">
      <p><VerdictChip verdict="reachable" className="mr-2">Reachable</VerdictChip>Every hop is backed by a file and line: someone could walk this route today.</p>
      <p><VerdictChip verdict="unknown" className="mr-2">Unknown</VerdictChip>{unknown}</p>
    </div>
  );
}

/** The queue's frame: a title, where the rows came from, the exports, then the filters and the list. */
export function QueuePanel({ title, sub, state, actions, children, footer }: {
  title: string; sub: string; state?: LiveState & { rerun: () => void }; actions: ReactNode; children: ReactNode; footer: ReactNode;
}) {
  return (
    <section className="surface flex min-w-0 flex-col rounded-lg" aria-label={title}>
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-3">
        <div className="min-w-0 space-y-0.5">
          <h2 className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />{title}</h2>
          <p className="text-body-s text-ink-3">{sub}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {state && (
            <>
              <SourceChip state={state} />
              <Button variant="ghost" size="icon-xs" aria-label={`Run the ${title.toLowerCase()} query again`} onClick={state.rerun}>
                <RefreshCwIcon className={cn(state.status === "loading" && "animate-spin motion-reduce:animate-none")} />
              </Button>
            </>
          )}
          {actions}
        </div>
      </header>
      {children}
      <div className="border-t border-line px-4 py-2">{footer}</div>
    </section>
  );
}

/** "Show the Cypher" under a panel. */
export function CypherToggle({ cypher }: { cypher: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
      >
        <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
        {open ? "Hide the Cypher" : "Show the Cypher"}
      </button>
      {open && <CodeBlock code={cypher} lang="cypher" className="mt-2" />}
    </>
  );
}

/** When the filters hide every row. */
export function EmptyState({ total, noun, onClear }: { total: number; noun: string; onClear: () => void }) {
  return (
    <div className="space-y-3 px-4 py-12 text-center">
      <p className="text-heading-s text-snow">Nothing matches these filters.</p>
      <p className="text-body-s text-ink-3">All {total} {noun} are hidden. Change a filter or clear them all.</p>
      <Button variant="outline" size="sm" onClick={onClear}>Clear filters</Button>
    </div>
  );
}

/** A wide table that scrolls sideways inside its box on a phone, never the page. */
export function QueueTable({ head, minWidth, children }: { head: { label: string; className?: string }[]; minWidth: string; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-body-s" style={{ minWidth }}>
        <thead>
          <tr className="border-b border-line">
            {head.map((h) => <th key={h.label} scope="col" className={cn("label px-2.5 py-2 font-medium whitespace-nowrap text-ink-3 first:pl-4 last:pr-4", h.className)}>{h.label}</th>)}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const ROW = "border-b border-line/60 align-top transition-colors last:border-0 hover:bg-snow/[0.03]";
export const CELL = "px-2.5 py-3 first:pl-4 last:pr-4";

/** "Show all 414" under a long list; the export always takes every visible row. */
export function ShowMore({ shown, total, onMore }: { shown: number; total: number; onMore: () => void }) {
  if (shown >= total) return null;
  return (
    <div className="border-t border-line px-4 py-2">
      <Button variant="ghost" size="sm" onClick={onMore}>Show all {total} ({total - shown} more)</Button>
    </div>
  );
}
