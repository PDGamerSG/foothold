import { ArrowRightIcon, ChevronDownIcon, SearchIcon } from "lucide-react";
import { useState } from "react";
import { Link } from "wouter";
import { CodeBlock } from "@/components/CodeBlock";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EXAMPLES, HISTORY_QUERY, route, type Premise, type Routed } from "@/lib/ask";
import { useSite } from "@/lib/DataProvider";
import { formatWhen, parseHistory } from "@/lib/history";
import { cn } from "@/lib/utils";
import { LivePanel } from "./LivePanel";
import { MiniTable } from "./marks";
import { named } from "./panels";

const TIMELINE_CYPHER = `// history store: one route's life across revisions
MATCH (f:Finding {key: $id})-[e:FIRST_SEEN_IN|CLOSED_IN|REOPENED_IN]->(s:Scan)
RETURN type(e) AS event, s.key AS revision, s.at AS at ORDER BY at`;

const REVISIONS_CYPHER = `// history store: what each revision opened and closed
MATCH (s:Scan)
RETURN s.key AS revision, s.at AS at, s.open AS open,
  COUNT { (s)<-[:FIRST_SEEN_IN]-() } AS opened,
  COUNT { (s)<-[:CLOSED_IN]-() } AS closed
ORDER BY at`;

/**
 * A question about time, answered from the history store exported with the site. The hosted endpoint serves the
 * scan store only, so this answer is recorded at build time, and says so.
 */
function HistoryAnswer({ routed }: { routed: Routed }) {
  const { data } = useSite();
  const [open, setOpen] = useState(false);
  const h = parseHistory(data.history);
  const id = routed.params.id;
  const when = (rev: string | undefined) => {
    const r = h?.revisions.find((x) => x.revision === rev);
    return r ? `${r.revision} (${formatWhen(r.at)})` : rev ?? "";
  };
  const latest = h?.revisions[h.revisions.length - 1];
  let sentence = "";
  if (h && id) {
    const first = h.first_seen[id];
    const closed = h.closed_in[id];
    sentence = !first
      ? `${id} is not in any saved revision.`
      : `${id} was first seen in ${when(first)} and ${closed ? `was closed in ${when(closed)}` : `is still open at the latest revision, ${when(latest?.revision)}`}.`;
  }
  const cypher = id ? `:param id => ${JSON.stringify(id)}\n${TIMELINE_CYPHER}` : REVISIONS_CYPHER;
  return (
    <section className="surface flex min-w-0 flex-col rounded-lg" aria-label={`Answer: ${routed.why}`}>
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-line px-4 py-3">
        <div className="min-w-0 space-y-0.5">
          <h3 className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />Answer: {routed.why}</h3>
          <p className="text-body-s text-ink-3">
            Matched to the history store <code>stores/acme-history.rl</code>, as exported with this site. The hosted endpoint
            serves the scan store only, so this answer is recorded, not live. <Link href="/history" className="text-rope underline-offset-2 hover:underline">See every revision</Link>.
          </p>
        </div>
        <span className="label inline-flex items-center gap-1.5 text-ink-3" title="Exported from the history store when the site was built">
          <span aria-hidden className="size-1.5 rounded-full bg-ink-3" />Recorded
        </span>
      </header>
      <div className="min-w-0 flex-1 px-4 py-3">
        {!h ? (
          <p className="text-body-s text-ink-3">This site was exported without a history store.</p>
        ) : id ? (
          <p className="text-body-m text-snow">{sentence}</p>
        ) : (
          <MiniTable
            columns={["revision", "at", "open", "opened", "closed"]}
            rows={h.revisions.map((r) => [r.revision, formatWhen(r.at), r.open, r.opened, r.closed])}
            limit={15}
          />
        )}
      </div>
      <div className="border-t border-line px-4 py-2">
        <button
          type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}
          className="label inline-flex items-center gap-1 rounded-sm text-ink-3 transition-colors hover:text-snow"
        >
          <ChevronDownIcon aria-hidden className={cn("size-3.5 transition-transform duration-150", open && "rotate-180")} />
          {open ? "Hide the Cypher" : "Show the Cypher"}
        </button>
        {open && <CodeBlock code={cypher} lang="cypher" className="mt-2" />}
      </div>
    </section>
  );
}

/** Said before any answer when the question assumes a route the scan does not have. */
function PremiseNote({ p }: { p: Premise }) {
  return (
    <div role="status" className="space-y-2 rounded-md border border-rope/40 bg-rope-tint px-4 py-3">
      <p className="text-body-m font-medium text-rope">{p.sentence}</p>
      {p.reachers.length ? (
        <>
          <p className="text-body-s text-snow">
            {p.reachers.length === 1 ? "One foothold does reach" : `${p.reachers.length} footholds do reach`} {p.jewel.name}:
          </p>
          <ul className="flex flex-wrap gap-1.5">
            {p.reachers.map((x) => (
              <li key={x.key}>
                <Link href={`/explore?route=${encodeURIComponent(x.finding)}`} className="inline-flex items-center gap-1.5 rounded-xs bg-raised px-2 py-0.5 text-body-s text-snow ring-1 ring-line ring-inset hover:ring-line-hover">
                  {x.name}<span className="font-mono text-code text-ink-3">{x.finding}</span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      ) : <p className="text-body-s text-snow">No foothold reaches {p.jewel.name} in this scan.</p>}
      <p className="text-body-s text-ink-2">The answer below lists everything that can reach {p.jewel.name}.</p>
    </div>
  );
}

/** The answer to one routed question: the catalog query it matched, run live, with its Cypher. */
function Answer({ routed }: { routed: Routed }) {
  const { data } = useSite();
  if (routed.query === HISTORY_QUERY) return <HistoryAnswer routed={routed} />;
  const q = named(data, routed.query);
  if (!q) return null;
  const same = JSON.stringify(routed.params) === JSON.stringify(q.params) || Object.keys(q.params).length === 0;
  return (
    <LivePanel
      key={`${routed.query}:${JSON.stringify(routed.params)}`}
      title={`Answer: ${routed.why}`} question={`Matched to the named query ${routed.query}. ${q.question}`}
      cypher={q.cypher} params={routed.params} fallback={same ? q.fallback : null}
    >
      {(r) => <MiniTable columns={r.columns.filter((c) => c !== "key" && c !== "edge")} rows={r.rows.map((row) => row.filter((_, i) => r.columns[i] !== "key" && r.columns[i] !== "edge"))} limit={15} />}
    </LivePanel>
  );
}

/**
 * Ask the graph in plain words. Each question is matched to a reviewed Cypher query from the catalog, with
 * parameters taken from the names it mentions, and answered live by the hosted store.
 */
export function AskTheGraph() {
  const { data } = useSite();
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<Routed | null>(null);
  const ask = (q: string) => {
    setText(q);
    if (q.trim()) setAsked(route(q, data));
  };
  return (
    <section aria-labelledby="ask" className="space-y-4">
      <div className="space-y-1">
        <h2 id="ask" className="text-heading-m text-snow">Ask the graph</h2>
        <p className="text-body-s text-ink-3">
          Ask in plain words. Your question is matched to one of the reviewed Cypher queries below, with the names it mentions as
          parameters, and Relate answers it live. Questions about time are answered from the saved history of past scans. No
          language model is involved, so you always see exactly which query ran.
        </p>
      </div>
      <form
        className="flex flex-col gap-2 sm:flex-row"
        onSubmit={(e) => { e.preventDefault(); ask(text); }}
      >
        <div className="relative flex-1">
          <SearchIcon aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
          <Input
            value={text} onChange={(e) => setText(e.target.value)} aria-label="Your question"
            placeholder="Who can reach db-password?" className="h-11 pl-9 text-body-m"
          />
        </div>
        <Button type="submit" size="lg" disabled={!text.trim()}>Ask<ArrowRightIcon data-icon="inline-end" /></Button>
      </form>
      <ul className="flex flex-wrap gap-1.5" aria-label="Example questions">
        {EXAMPLES.map((q) => (
          <li key={q}>
            <Button variant="secondary" size="xs" className="h-auto min-h-7 px-2.5 py-1 text-left text-body-s whitespace-normal" onClick={() => ask(q)}>{q}</Button>
          </li>
        ))}
      </ul>
      {asked?.caveat && (
        <p role="status" className="rounded-md border border-chalk/40 bg-chalk-tint px-3 py-2 text-body-s text-chalk">{asked.caveat}</p>
      )}
      {asked?.premise && <PremiseNote p={asked.premise} />}
      {asked && <Answer routed={asked} />}
    </section>
  );
}
