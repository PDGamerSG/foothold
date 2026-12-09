import { ArrowRightIcon, ExternalLinkIcon } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "wouter";
import { AppShell } from "@/components/AppShell";
import { CodeBlock } from "@/components/CodeBlock";
import { DataNote } from "@/components/DataNote";
import { Kicker } from "@/components/Kicker";
import { REPO } from "@/components/NavBar";
import { useSite } from "@/lib/DataProvider";
import { compareRevisions, formatWhen, parseHistory, routesAt, type History } from "@/lib/history";
import type { Finding } from "@/lib/types";
import { cn } from "@/lib/utils";
import { plural } from "@/lib/words";
import { Footer } from "@/pages/landing/sections/Footer";

const HISTORY_CYPHER = `// the history store: one Scan node per revision, in time order
MATCH (s:Scan)-[:OBSERVED]->(f:Finding)
RETURN s.key AS revision, s.at AS at, count(f) AS open
ORDER BY at;

// which revision opened the most routes
MATCH (s:Scan)<-[:FIRST_SEEN_IN]-(f:Finding)
RETURN s.key AS revision, count(f) AS opened ORDER BY opened DESC;

// one route's life: first seen, closed, reopened
MATCH (f:Finding {key: $id})-[e:FIRST_SEEN_IN|CLOSED_IN|REOPENED_IN]->(s:Scan)
RETURN type(e) AS event, s.key AS revision, s.at AS at ORDER BY at`;

const commitUrl = (sha: string) => `${REPO}/commit/${sha}`;

function RouteLine({ f, tag }: { f: Finding | undefined; tag?: string }) {
  if (!f) return null;
  return (
    <li>
      <Link href={`/explore?route=${f.id}`} className="group flex items-start gap-3 rounded-md border border-line bg-raised px-3 py-2 transition-colors hover:border-line-strong">
        <span aria-hidden className={cn("mt-1 h-7 w-[3px] shrink-0 rounded-full", f.verdict === "unknown" ? "bg-chalk" : "bg-rope")} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-body-s font-medium text-snow">{f.foothold.name}</span>
          <span className="block truncate text-body-s text-ink-3">to {f.jewel.name} · {f.hops.length} {plural(f.hops.length, "hop", "hops")}</span>
        </span>
        {tag && <span className="shrink-0 rounded-sm bg-rope-tint px-1.5 py-0.5 text-label font-semibold text-rope">{tag}</span>}
        <span className="shrink-0 font-mono text-code text-ink-3 group-hover:text-snow">{f.id}</span>
      </Link>
    </li>
  );
}

function Timeline({ h, selected, onSelect }: { h: History; selected: number; onSelect: (i: number) => void }) {
  const max = Math.max(...h.revisions.map((r) => r.open), 1);
  return (
    <ol className="space-y-2" aria-label="Revisions">
      {h.revisions.map((r, i) => (
        <li key={r.revision}>
          <button
            type="button" onClick={() => onSelect(i)} aria-pressed={i === selected}
            className={cn(
              "w-full space-y-2 rounded-md border px-3 py-2.5 text-left transition-colors",
              i === selected ? "border-line-strong bg-lift" : "border-transparent hover:bg-raised",
            )}
          >
            <span className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-mono text-code text-snow">{r.revision}</span>
              <span className="text-label text-ink-3">{formatWhen(r.at)}</span>
            </span>
            <span className="flex items-center gap-3">
              <span className="h-2 flex-1 overflow-hidden rounded-full bg-canvas" aria-hidden>
                <span className="flex h-full">
                  <span className="h-full bg-rope/45" style={{ width: `${((r.open - r.opened) / max) * 100}%` }} />
                  <span className="h-full bg-rope" style={{ width: `${(r.opened / max) * 100}%` }} />
                </span>
              </span>
              <span className="w-28 shrink-0 text-right text-label text-ink-2 tabular-nums">
                {r.open} open{r.opened > 0 && <span className="text-rope"> · +{r.opened}</span>}{r.closed > 0 && <span className="text-lichen"> · −{r.closed}</span>}
              </span>
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
}

function RevisionSelect({ h, value, onChange, label }: { h: History; value: number; onChange: (i: number) => void; label: string }) {
  return (
    <label className="flex flex-wrap items-center gap-2 text-body-s text-ink-3">
      {label}
      <select
        value={value} onChange={(e) => onChange(Number(e.target.value))}
        className="h-8 max-w-full min-w-0 rounded-md border border-line-strong bg-raised px-2 font-mono text-code text-snow hover:border-line-hover"
      >
        {h.revisions.map((r, i) => <option key={r.revision} value={i}>{r.revision} · {formatWhen(r.at)}</option>)}
      </select>
    </label>
  );
}

export default function HistoryPage() {
  const { data } = useSite();
  const h = useMemo(() => parseHistory(data.history), [data.history]);
  const byId = useMemo(() => new Map(data.findings.map((f) => [f.id, f])), [data.findings]);
  const ids = useMemo(() => [...new Set([...data.findings.map((f) => f.id), ...Object.keys(h?.first_seen ?? {})])], [data.findings, h]);
  const last = (h?.revisions.length ?? 1) - 1;
  const [selected, setSelected] = useState(last);
  const [from, setFrom] = useState(0);
  const [to, setTo] = useState(last);

  return (
    <AppShell title="History">
      <div className="mx-auto max-w-6xl space-y-10 px-6 py-12 md:px-10">
        <header className="max-w-3xl space-y-4">
          <Kicker label="History" />
          <h1 className="font-display text-display-m text-snow md:text-display-l">When did each route appear?</h1>
          <p className="text-body-l text-ink-2">
            A scan shows the routes open today. Foothold also keeps every scan in a second, append-only Relate store, one
            revision at a time, and records when each route was first seen, closed or reopened. That answers the questions a
            reviewer asks next: which change opened this route, and is anything we closed coming back?
          </p>
        </header>

        <DataNote what="Saved scans of the Acme example's settings at each commit of this repository that changed them, from the history store stores/acme-history.rl." />

        {!h ? (
          <p className="text-body-m text-ink-3">This scan was exported without a history store.</p>
        ) : (<>
          <section aria-labelledby="timeline" className="grid gap-8 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
            <div className="space-y-3">
              <h2 id="timeline" className="text-heading-m text-snow">Revisions</h2>
              <p className="text-body-s text-ink-3">Bars show routes open at each revision; the bright part is new in that revision. Select one to see its routes.</p>
              <Timeline h={h} selected={selected} onSelect={setSelected} />
            </div>
            <div className="surface min-w-0 space-y-4 rounded-lg p-5">
              {(() => {
                const r = h.revisions[selected];
                const rows = routesAt(h, ids, selected);
                const fresh = rows.filter((x) => x.isNew);
                return (<>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <p className="label text-ink-3">Revision {selected + 1} of {h.revisions.length} · {formatWhen(r.at)}</p>
                      <h3 className="text-heading-m text-snow">
                        {rows.length} {plural(rows.length, "route", "routes")} open at <span className="font-mono">{r.revision}</span>
                      </h3>
                      <p className="text-body-s text-ink-2">
                        {fresh.length > 0
                          ? `${fresh.length} of them first appeared in this commit.`
                          : selected === 0 ? "The first scan in the history." : "No new route in this commit."}
                      </p>
                    </div>
                    <a href={commitUrl(r.revision)} target="_blank" rel="noreferrer" className="label inline-flex items-center gap-1 text-ink-3 hover:text-snow">
                      The commit on GitHub <ExternalLinkIcon aria-hidden className="size-3.5" />
                    </a>
                  </div>
                  <ul className="space-y-2">
                    {[...rows].sort((a, b) => Number(b.isNew) - Number(a.isNew)).map((x) => (
                      <RouteLine key={x.id} f={byId.get(x.id)} tag={x.isNew ? "New here" : undefined} />
                    ))}
                  </ul>
                </>);
              })()}
            </div>
          </section>

          <section aria-labelledby="compare" className="surface space-y-5 rounded-lg p-5">
            <div className="space-y-1">
              <h2 id="compare" className="text-heading-m text-snow">Compare two revisions</h2>
              <p className="text-body-s text-ink-3">What a pull request reviewer sees between two points in time: routes that opened, routes that closed.</p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <RevisionSelect h={h} value={from} onChange={setFrom} label="From" />
              <ArrowRightIcon aria-hidden className="size-4 text-ink-3" />
              <RevisionSelect h={h} value={to} onChange={setTo} label="To" />
            </div>
            {(() => {
              const c = compareRevisions(h, ids, from, to);
              return (
                <div className="grid gap-6 md:grid-cols-2">
                  <div className="space-y-2">
                    <p className="text-heading-s text-rope">Opened: {c.opened.length}</p>
                    {c.opened.length ? <ul className="space-y-2">{c.opened.map((id) => <RouteLine key={id} f={byId.get(id)} />)}</ul>
                      : <p className="text-body-s text-ink-3">No route opened between these revisions.</p>}
                  </div>
                  <div className="space-y-2">
                    <p className="text-heading-s text-lichen">Closed: {c.closed.length}</p>
                    {c.closed.length ? <ul className="space-y-2">{c.closed.map((id) => <RouteLine key={id} f={byId.get(id)} />)}</ul>
                      : <p className="text-body-s text-ink-3">No route closed between these revisions. {c.stayed} stayed open.</p>}
                  </div>
                </div>
              );
            })()}
          </section>

          <section aria-labelledby="how" className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="space-y-3">
              <h2 id="how" className="text-heading-m text-snow">How the history is kept</h2>
              <p className="text-body-m text-ink-2">
                <span className="font-mono text-code text-snow">foothold history add</span> copies a scan's routes into the history
                store under a revision name. The store has its own small graph: a <span className="text-snow">Scan</span> node per
                revision linked in time order, <span className="text-snow">OBSERVED</span> edges to the routes it saw, and
                <span className="text-snow"> FIRST_SEEN_IN</span>, <span className="text-snow">CLOSED_IN</span> and
                <span className="text-snow"> REOPENED_IN</span> edges derived after each add. Every answer on this page is one
                traversal of that graph.
              </p>
              <CodeBlock code={`uv run foothold history show stores/acme-history.rl\nuv run foothold history show stores/acme-history.rl --finding F-fb6a4f`} lang="bash" />
            </div>
            <CodeBlock code={HISTORY_CYPHER} lang="cypher" />
          </section>
        </>)}
      </div>
      <Footer />
    </AppShell>
  );
}
