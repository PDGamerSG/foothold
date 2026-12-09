import { PlayIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation, useSearch } from "wouter";
import { AppShell } from "@/components/AppShell";
import { Kicker } from "@/components/Kicker";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useSite } from "@/lib/DataProvider";
import { DATABASES, formatMs, LiveError, QUERY_ORIGIN, runCypher, type Database, type LiveResult } from "@/lib/live";
import { loadRepoIndex } from "@/lib/repos";
import { cn } from "@/lib/utils";
import { MiniTable } from "@/pages/dashboard/marks";

const START: Record<Database, string> = {
  acme: `// Every route from a foothold to a crown jewel, shortest first
MATCH (f:Finding)-[:STARTS_AT]->(s)
MATCH (f)-[:REACHES]->(t)
RETURN f.key AS id, s.name AS foothold, t.name AS crown_jewel, f.hop_count AS hops, f.verdict AS verdict
ORDER BY hops, id`,
  repos: `// Secrets any GitHub user can reach, across every repository
MATCH (f:Finding)-[:STARTS_AT]->(:Identity {key: 'github:anyone'})
MATCH (f)-[:REACHES]->(t:Resource {kind: 'secret'})
RETURN t.repo AS repository, t.name AS secret, f.hop_count AS hops
ORDER BY repository, secret`,
};
// Catalog queries that also make sense on the repositories' graph (no fix or exception data there).
const REPO_NAMED = ["choke-points", "choke-edges", "exposure", "undecided-hops"];

/** Run any read-only Cypher on the hosted Acme store, inside the app. Writes fail on the server. */
export default function ConsolePage() {
  const { data } = useSite();
  const search = useSearch();
  const [, navigate] = useLocation();
  const db: Database = new URLSearchParams(search).get("db") === "repos" ? "repos" : "acme";
  // The statement being written is kept per store for the rest of the visit, so leaving the page does not lose it.
  const savedText = (d: Database) => { try { return sessionStorage.getItem(`foothold.console.${d}`) ?? START[d]; } catch { return START[d]; } };
  const [text, setTextState] = useState(() => savedText(db));
  const setText = (t: string) => { setTextState(t); try { sessionStorage.setItem(`foothold.console.${db}`, t); } catch { /* storage blocked */ } };
  const [orgStarters, setOrgStarters] = useState<{ name: string; question: string; cypher: string }[]>([]);
  useEffect(() => {
    loadRepoIndex().then((i) => setOrgStarters(Object.entries(i.org?.queries ?? {}).map(([name, q]) => ({ name, question: q.question, cypher: q.cypher }))), () => {});
  }, []);
  useEffect(() => { setTextState(savedText(db)); setParams({}); setState({ status: "idle" }); }, [db]);
  const [params, setParams] = useState<Record<string, string>>({});
  const [state, setState] = useState<{ status: "idle" | "running" } | { status: "done"; result: LiveResult } | { status: "error"; message: string }>({ status: "idle" });

  const run = async (statement = text, p = params) => {
    setState({ status: "running" });
    try {
      setState({ status: "done", result: await runCypher(statement, p, { db }) });
    } catch (e) {
      setState({ status: "error", message: e instanceof LiveError ? e.message : String(e) });
    }
  };
  const starters = db === "acme"
    ? data.queries.map((q) => ({ name: q.name, question: q.question, cypher: q.cypher, params: q.params }))
    : [...orgStarters.map((q) => ({ ...q, params: {} as Record<string, string> })),
       ...data.queries.filter((q) => REPO_NAMED.includes(q.name)).map((q) => ({ name: q.name, question: q.question, cypher: q.cypher, params: q.params }))];
  const load = (name: string) => {
    const q = starters.find((x) => x.name === name);
    if (!q) return;
    setText(q.cypher);
    setParams(q.params);
    void run(q.cypher, q.params);
  };

  return (
    <AppShell title="Cypher console">
      <div className="mx-auto max-w-7xl space-y-6 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-3">
          <Kicker label="Cypher console" />
          <h1 className="font-display text-display-m text-snow">Run your own Cypher.</h1>
          <p className="text-body-l text-ink-2">
            Any read-only statement runs on a hosted copy of a Foothold store: the Acme example, or all of the account's public
            repositories in one graph. Writes are refused, and each statement gets at most
            10 seconds and 12 hops. Press <kbd className="rounded-xs border border-line-strong px-1 font-mono text-code">⌘ Enter</kbd> to run.
          </p>
          <p className="font-mono text-code text-ink-3 wrap-anywhere">POST {QUERY_ORIGIN}{DATABASES[db].path}</p>
        </header>
        <div role="radiogroup" aria-label="Store" className="inline-flex rounded-lg border border-line bg-raised p-1">
          {(Object.keys(DATABASES) as Database[]).map((k) => (
            <button
              key={k} type="button" role="radio" aria-checked={db === k}
              onClick={() => navigate(k === "acme" ? "/console" : "/console?db=repos", { replace: true })}
              className={cn("rounded-md px-3 py-1.5 text-body-s transition-colors", db === k ? "bg-rope-fill text-on-rope" : "text-ink-2 hover:text-snow")}
            >
              {DATABASES[k].label} <span className="font-mono text-code opacity-70">{DATABASES[k].store}</span>
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {starters.map((q) => (
            <Button key={q.name} variant="secondary" size="xs" className="h-7 px-2.5 text-body-s" title={q.question} onClick={() => load(q.name)}>{q.name}</Button>
          ))}
        </div>
        <Textarea
          value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} aria-label="Cypher statement"
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void run(); } }}
          className="h-56 font-mono text-code"
        />
        {Object.keys(params).length > 0 && (
          <p className="font-mono text-code text-ink-3">
            {Object.entries(params).map(([k, v]) => `:param ${k} => ${JSON.stringify(v)}`).join("   ")}
            <button type="button" className="ml-3 text-ink-2 underline underline-offset-2" onClick={() => setParams({})}>clear</button>
          </p>
        )}
        <div className="flex items-center gap-3">
          <Button size="lg" onClick={() => void run()} disabled={state.status === "running" || !text.trim()}>
            <PlayIcon data-icon="inline-start" />{state.status === "running" ? "Running…" : "Run"}
          </Button>
          {state.status === "done" && (
            <span className="label text-ink-3">{state.result.rows.length} rows{state.result.ms !== null && ` in ${formatMs(state.result.ms)} on Relate`}</span>
          )}
        </div>
        {state.status === "error" && <p className="rounded-md border border-rope/40 bg-rope-tint/50 p-3 font-mono text-code text-rope">{state.message}</p>}
        {state.status === "done" && (
          <div className="surface rounded-lg p-4"><MiniTable columns={state.result.columns} rows={state.result.rows} limit={200} /></div>
        )}
      </div>
    </AppShell>
  );
}
