import { PlayIcon, SquareIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useSite } from "@/lib/DataProvider";
import {
  benchStats, formatSeconds, median, runBenchmark, type BenchProgress, type BenchQuery, type BenchRow, type EvaluationData,
} from "@/lib/evaluation";
import { DATABASES, formatMs, runCypher, type Database } from "@/lib/live";
import { loadRepoIndex } from "@/lib/repos";
import { WORKSPACES, useWorkspace } from "@/lib/workspace";
import { Section, SourceLink, Table, tdNum } from "./parts";

const RUNS = 5;

/** The named queries for the picked graph: the Acme catalog, or the cross-repository queries. */
function useBenchQueries(db: Database): BenchQuery[] | null {
  const { data } = useSite();
  const [repos, setRepos] = useState<BenchQuery[] | null>(null);
  useEffect(() => {
    if (db !== "repos" || repos) return;
    let live = true;
    loadRepoIndex()
      .then((i) => live && setRepos(Object.entries(i.org?.queries ?? {}).map(([name, q]) => ({ name, question: q.question, cypher: q.cypher, params: {} }))))
      .catch(() => live && setRepos([]));
    return () => { live = false; };
  }, [db, repos]);
  if (db === "repos") return repos;
  return data.queries.map((q) => ({ name: q.name, question: q.question, cypher: q.cypher, params: q.params }));
}

function Benchmark() {
  const [db] = useWorkspace();
  const queries = useBenchQueries(db);
  const [rows, setRows] = useState<BenchRow[] | null>(null);
  const [progress, setProgress] = useState<BenchProgress | null>(null);
  const [ranOn, setRanOn] = useState<Database | null>(null);
  const ctl = useRef<AbortController | null>(null);
  const running = progress !== null;

  useEffect(() => () => ctl.current?.abort(), []);

  async function start() {
    if (!queries?.length) return;
    ctl.current?.abort();
    const c = new AbortController();
    ctl.current = c;
    setRanOn(db);
    setRows(null);
    const done = await runBenchmark(queries, RUNS, (q) => runCypher(q.cypher, q.params, { db, signal: c.signal, timeoutMs: 15000 }), {
      signal: c.signal,
      onProgress: (p, r) => { setProgress(p); setRows(r.map((x) => ({ ...x, server: [...x.server], roundTrip: [...x.roundTrip] }))); },
    });
    if (ctl.current === c) {
      setRows(done);
      setProgress(null);
    }
  }
  function stop() {
    ctl.current?.abort();
    setProgress(null);
  }

  const stats = rows ? benchStats(rows) : [];
  const done = stats.filter((s) => s.server !== null);
  const top = Math.max(1, ...done.map((s) => s.server ?? 0));
  const failed = stats.filter((s) => s.error);
  const n = queries?.length ?? 0;
  const trip = median(done.map((s) => s.roundTrip ?? 0)) ?? 0;
  const inside = median(done.map((s) => s.server ?? 0)) ?? 0;

  return (
    <section className="surface flex min-w-0 flex-col rounded-lg" aria-label="Benchmark the named queries">
      <header className="space-y-1 border-b border-line px-4 py-3">
        <h3 className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />The named queries, timed from your browser</h3>
        <p className="text-body-s text-ink-3">
          Runs each of the {n || "named"} queries on the {WORKSPACES[db].short} graph {RUNS} times, one after another,
          and keeps the middle value. Switch the graph at the top of the page.
        </p>
      </header>
      <div className="flex-1 space-y-4 px-4 py-4">
        <div className="flex flex-wrap items-center gap-3">
          {running ? (
            <Button variant="outline" onClick={stop}><SquareIcon data-icon="inline-start" />Stop</Button>
          ) : (
            <Button onClick={start} disabled={!n}><PlayIcon data-icon="inline-start" />{rows ? "Run the benchmark again" : "Run the benchmark"}</Button>
          )}
          <p className="text-body-s text-ink-3 tabular-nums" role="status" aria-live="polite">
            {running && progress
              ? `Query ${progress.query} of ${progress.queries}, run ${progress.run} of ${progress.runs}`
              : queries === null ? "Loading the query list…" : !n ? "No named queries for this graph." : rows ? `Ran on ${WORKSPACES[ranOn ?? db].label}.` : `${n * RUNS} small requests, sent one at a time.`}
          </p>
        </div>

        {rows && (
          <ol className="space-y-3">
            {stats.map((s) => (
              <li key={s.name} title={s.question}>
                <div className="flex items-baseline justify-between gap-3">
                  <p className="min-w-0 truncate text-body-s text-ink-2"><span className="font-mono text-code text-snow">{s.name}</span> · {s.question}</p>
                  <p className="shrink-0 text-body-s">
                    {s.error ? <span className="text-chalk">failed</span> : s.server !== null ? (
                      <><span className="font-display text-heading-s text-snow">{formatMs(s.server)}</span><span className="text-ink-3"> · {s.roundTrip !== null ? formatMs(s.roundTrip) : "–"} round trip</span></>
                    ) : <span className="text-ink-3">waiting</span>}
                  </p>
                </div>
                <div className="mt-1 h-2 rounded-r-xs bg-lift/60" aria-hidden>
                  {s.server !== null && <div className="h-2 rounded-r-xs bg-rope transition-[width] duration-300 ease-out" style={{ width: `${Math.max(1.5, (s.server / top) * 100)}%` }} />}
                </div>
              </li>
            ))}
          </ol>
        )}

        {rows && !running && done.length > 0 && (
          <p className="text-body-m text-ink-2">
            Median time inside Relate: {formatMs(Math.min(...done.map((s) => s.server!)))} to {formatMs(top)} per query. Your round
            trip took {formatMs(trip)} in the middle case;{" "}
            {inside < trip * 0.2 ? "almost all of that is the network to the server and back." : "the rest of it is the network."}
          </p>
        )}
        {failed.length > 0 && !running && (
          <p className="text-body-s text-chalk">
            {failed.length} {failed.length === 1 ? "query" : "queries"} failed: {failed[0].error}
          </p>
        )}
        <p className="text-body-s text-ink-3">
          Server time is what Relate reports for each statement (<span className="font-mono text-code">timings.elapsed_ms</span>),
          without the network. The store is a small read-only copy on a shared Render instance: <span className="font-mono text-code wrap-anywhere">{DATABASES[db].store}</span>.
        </p>
      </div>
    </section>
  );
}

function Scale({ ev }: { ev: EvaluationData }) {
  const rows = ev.scale.rows;
  const big = rows[rows.length - 1];
  const fmt = (n: number) => n.toLocaleString("en-US");
  return (
    <section className="surface flex min-w-0 flex-col rounded-lg" aria-label="Scale on a large made-up account">
      <header className="space-y-1 border-b border-line px-4 py-3">
        <h3 className="flex items-center gap-2 text-heading-s text-snow"><span aria-hidden className="h-3.5 w-1 rounded-full bg-rope" />At scale: a made-up account of {fmt(big.principals)} principals</h3>
        <p className="text-body-s text-ink-3">Principals are the AWS users and roles. Measured once on one laptop and committed.</p>
      </header>
      <div className="flex-1 space-y-4 px-4 py-4">
        <p className="text-body-m text-ink-2">
          With {fmt(big.principals)} principals and {fmt(big.relationships)} relationships, the Relate query that finds every route
          takes <span className="text-snow">{formatMs(big.path_query_ms)}</span>. The full scan takes {formatSeconds(big.scan_s)}.
          Testing fixes for one finding takes <span className="whitespace-nowrap text-rope">{formatSeconds(big.fix_one_s)}</span>, because every
          candidate fix is checked by a full rescan.
        </p>
        <Table head={["Principals", "Relation­ships", "Routes", "Route query", "Full scan", "Fix one finding"]} minWidth={440} caption="Timings by account size">
          {rows.map((r) => (
            <tr key={r.principals} className="border-b border-line/60 last:border-0">
              <td className={tdNum}>{fmt(r.principals)}</td>
              <td className={tdNum}>{fmt(r.relationships)}</td>
              <td className={tdNum}>{fmt(r.routes)}</td>
              <td className={tdNum}>{formatMs(r.path_query_ms)}</td>
              <td className={tdNum}>{formatSeconds(r.scan_s)}</td>
              <td className={tdNum}>{formatSeconds(r.fix_one_s)}</td>
            </tr>
          ))}
        </Table>
        <p className="text-body-s text-ink-3">
          {ev.scale.machine}. Method and seed: <SourceLink path="eval/README.md" anchor="scale" />.
        </p>
      </div>
    </section>
  );
}

/** Part 4: how fast the graph answers, live on the hosted store and at scale. */
export function Speed({ ev }: { ev: EvaluationData }) {
  return (
    <Section
      id="speed" n={4} title="Speed on Relate"
      intro={
        <p>
          A check that runs on every pull request has to be quick. Every number on the left is measured now, from your browser,
          against the hosted store. The table on the right is the committed benchmark on a much larger account.
        </p>
      }
    >
      <div className="grid gap-6 lg:grid-cols-2">
        <Benchmark />
        <Scale ev={ev} />
      </div>
    </Section>
  );
}
