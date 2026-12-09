import { PlayIcon } from "lucide-react";
import { useSessionState } from "@/lib/useSessionState";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useSearch } from "wouter";
import { AppShell } from "@/components/AppShell";
import { CodeBlock } from "@/components/CodeBlock";
import { Kicker } from "@/components/Kicker";
import { VerdictChip } from "@/components/VerdictChip";
import { Button, buttonVariants } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  apiUp, CheckError, checkEdit, checkPatch, headline, inputFiles, inputText, loadScenarios, type CheckChange, type CheckResult, type Scenario,
} from "@/lib/check";
import { useSite } from "@/lib/DataProvider";
import { loadRepoIndex, riskScore, type RepoIndexRow } from "@/lib/repos";
import { ScanBox } from "@/pages/repos/ReposPage";
import type { SiteData } from "@/lib/types";
import { cn } from "@/lib/utils";
import { FlatView } from "@/pages/explore/FlatView";
import { Footer } from "@/pages/landing/sections/Footer";

type Run =
  | { status: "idle" }
  | { status: "running" }
  | { status: "done"; result: CheckResult; source: "live" | "recorded"; ms: number | null }
  | { status: "error"; message: string };

/** Graph keys and edge ids along a route given by node names; names the graph does not hold are skipped. */
function routeOnGraph(data: SiteData, names: string[]) {
  const byName = new Map(data.graph.nodes.map((n) => [n.name, n.key] as const));
  const keys = names.map((n) => byName.get(n)).filter((k): k is string => Boolean(k));
  const edges: string[] = [];
  for (let i = 0; i + 1 < keys.length; i++) {
    const e = data.graph.edges.find((x) => x.src === keys[i] && x.dst === keys[i + 1]);
    if (e) edges.push(e.id);
  }
  return { keys, edges };
}

function RouteRow({ c, tone }: { c: CheckChange; tone: "rope" | "lichen" | "chalk" }) {
  return (
    <li className="space-y-1 rounded-md border border-line p-3">
      <div className="flex flex-wrap items-center gap-2">
        <VerdictChip verdict={tone === "rope" ? "reachable" : tone === "lichen" ? "fixed" : "unknown"}>{c.kind}</VerdictChip>
        <span className="font-mono text-code text-ink-3">{c.id}</span>
        {c.before !== c.after && c.before && c.after && <span className="text-body-s text-ink-3">{c.before} → {c.after}</span>}
        {c.reasons.length > 0 && <span className="text-body-s text-ink-3">{c.reasons.join("; ")}</span>}
      </div>
      <p className="text-body-s wrap-anywhere text-ink-2">
        {c.route.map((n, i) => (
          <span key={`${n}-${i}`}>{i > 0 && <span className="text-ink-4"> → </span>}<span className={i === 0 || i === c.route.length - 1 ? "text-snow" : undefined}>{n}</span></span>
        ))}
      </p>
    </li>
  );
}

function ResultView({ run, data }: { run: Extract<Run, { status: "done" }>; data: SiteData }) {
  const r = run.result;
  const lit = r.opened[0] ?? r.changed.find((c) => r.regressions.includes(c.id)) ?? r.closed[0] ?? null;
  const g = lit ? routeOnGraph(data, lit.route) : null;
  return (
    <div className="animate-in space-y-5 fade-in duration-200 motion-reduce:animate-none">
      <div className={cn("rounded-lg border p-4", r.blocked ? "border-rope/40 bg-rope-tint/50" : "border-lichen/30 bg-lichen-tint/50")}>
        <p className={cn("font-display text-[1.75rem] leading-tight", r.blocked ? "text-rope" : "text-lichen")}>{headline(r)}</p>
        <p className="mt-2 text-body-s text-ink-2">
          {r.opened.length} opened, {r.closed.length} closed, {r.changed.length} changed, {r.unchanged} unchanged.
          {r.broken_flows.length > 0 && ` Broken intended ${r.broken_flows.length === 1 ? "flow" : "flows"}: ${r.broken_flows.join(", ")}.`}
        </p>
        <p className="mt-1 label text-ink-3">
          {run.source === "live"
            ? `Checked just now by the hosted foothold api${run.ms !== null ? ` in ${(run.ms / 1000).toFixed(1)} s` : ""}: the change was applied to a copy of the inputs and scanned again.`
            : "Recorded from foothold diff on this change (scripts/export_scenarios.py); the hosted check endpoint did not answer."}
        </p>
      </div>
      {g && g.keys.length > 1 && (
        <figure className="surface rounded-lg p-3">
          <div className="overflow-x-auto"><div className="aspect-[15/8] max-h-[24rem] w-full min-w-[40rem]">
            <FlatView
              graph={data.graph} findings={data.findings} layout={null} route={g.keys} routeEdges={g.edges}
              chalk={lit!.verdict === "unknown" ? new Set(g.edges) : null} chalkRoute={lit!.verdict === "unknown"}
              pitch={-1} cutEdge={null} onSelectNode={() => {}} label={`Route ${lit!.id} on the Acme graph`}
            />
          </div></div>
          <figcaption className="border-t border-line px-1 pt-2 text-body-s text-ink-3">
            {lit!.kind === "closed" ? "A route this change closes" : "The route this change opens or strengthens"}, drawn on the current Acme graph.
            {g.keys.length < lit!.route.length && " Nodes the change adds are not in the drawing."}
          </figcaption>
        </figure>
      )}
      {(["opened", "changed", "closed"] as const).map((k) => r[k].length > 0 && (
        <section key={k} className="space-y-2">
          <h3 className="text-heading-s text-snow">{k === "opened" ? "Routes opened" : k === "changed" ? "Routes changed" : "Routes closed"}</h3>
          <ul className="space-y-2">
            {r[k].map((c) => <RouteRow key={c.id} c={c} tone={k === "closed" ? "lichen" : c.verdict === "unknown" ? "chalk" : "rope"} />)}
          </ul>
        </section>
      ))}
    </div>
  );
}

function useApiStatus() {
  const [up, setUp] = useState<boolean | null>(null);
  useEffect(() => { let live = true; apiUp().then((u) => live && setUp(u)); return () => { live = false; }; }, []);
  return up;
}

function Examples({ scenarios, up, data }: { scenarios: Scenario[]; up: boolean | null; data: SiteData }) {
  const search = useSearch();
  const [, navigate] = useLocation();
  const id = new URLSearchParams(search).get("pr");
  const s = scenarios.find((x) => x.id === id) ?? scenarios[0];
  const [run, setRun] = useState<Run>({ status: "idle" });
  useEffect(() => setRun({ status: "idle" }), [s?.id]);
  if (!s) return null;

  const go = async () => {
    setRun({ status: "running" });
    if (up) {
      const t0 = performance.now();
      try {
        const result = await checkPatch(s.patch);
        setRun({ status: "done", result, source: "live", ms: performance.now() - t0 });
        return;
      } catch {
        // Fall through to the recorded answer: same scan code, run when the site was built.
      }
    }
    setRun({ status: "done", result: s.result, source: "recorded", ms: null });
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <nav aria-label="Example pull requests">
        <ul className="space-y-2">
          {scenarios.map((x, i) => (
            <li key={x.id}>
              <button
                type="button" onClick={() => navigate(`/try?pr=${x.id}`, { replace: true })} aria-current={x.id === s.id ? "true" : undefined}
                className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors", x.id === s.id ? "border-rope/50 bg-rope-tint/40" : "border-line bg-raised hover:border-line-hover")}
              >
                <span className="label text-ink-3">Pull request #{101 + i} · {x.author}</span>
                <span className="mt-0.5 block text-heading-s text-snow">{x.title}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0 space-y-5">
        <div className="space-y-2">
          <h2 className="text-heading-m text-snow">{s.title}</h2>
          <p className="max-w-3xl text-body-m text-ink-2">{s.story}</p>
        </div>
        <CodeBlock code={s.patch} lang="diff" className="max-h-80" />
        <div className="flex flex-wrap items-center gap-3">
          <Button size="lg" onClick={go} disabled={run.status === "running"}>
            <PlayIcon data-icon="inline-start" />{run.status === "running" ? "Scanning a copy of the inputs…" : "Run the Foothold check"}
          </Button>
          <span className="text-body-s text-ink-3">The same check runs as a GitHub Action on every pull request.</span>
        </div>
        {run.status === "done" && <ResultView run={run} data={data} />}
      </div>
    </div>
  );
}

function OwnEdit({ up, data }: { up: boolean | null; data: SiteData }) {
  const [files, setFiles] = useState<string[]>([]);
  const [file, setFile] = useState("");
  const [text, setText] = useState("");
  const [orig, setOrig] = useState("");
  const [run, setRun] = useState<Run>({ status: "idle" });
  useEffect(() => {
    if (!up) return;
    inputFiles().then((f) => { setFiles(f); setFile((cur) => cur || f.find((x) => x.endsWith("authz.json")) || f[0] || ""); }).catch(() => setFiles([]));
  }, [up]);
  useEffect(() => {
    if (!file) return;
    inputText(file).then((t) => { setText(t); setOrig(t); setRun({ status: "idle" }); }).catch(() => setText(""));
  }, [file]);

  if (up === false) {
    return (
      <div className="surface max-w-3xl space-y-3 rounded-lg p-5">
        <p className="text-heading-s text-snow">The hosted check endpoint is not answering right now.</p>
        <p className="text-body-s text-ink-3">The example pull requests still show their recorded results. To check your own edit, run the same gate locally:</p>
        <CodeBlock lang="bash" code={"uv run foothold diff fixtures/acme my-copy/ --markdown --fail-on-new"} />
      </div>
    );
  }
  const go = async () => {
    setRun({ status: "running" });
    const t0 = performance.now();
    try {
      setRun({ status: "done", result: await checkEdit(file, text), source: "live", ms: performance.now() - t0 });
    } catch (e) {
      setRun({ status: "error", message: e instanceof CheckError ? e.message : String(e) });
    }
  };
  return (
    <div className="space-y-4">
      <p className="max-w-3xl text-body-m text-ink-2">
        Edit any Acme input file as a pull request would, then run the check. Try widening a policy's Resource to "*", or
        changing a workflow trigger to pull_request_target.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-body-s text-ink-3">
          File
          <select value={file} onChange={(e) => setFile(e.target.value)} className="h-9 max-w-full rounded-md border border-line-strong bg-raised px-2 text-body-s text-snow">
            {files.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
        </label>
        <Button variant="outline" size="sm" onClick={() => setText(orig)} disabled={text === orig}>Undo my edits</Button>
      </div>
      <Textarea
        value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} aria-label={`Contents of ${file}`}
        className="h-96 font-mono text-code"
      />
      <Button size="lg" onClick={go} disabled={!file || run.status === "running" || text === orig}>
        <PlayIcon data-icon="inline-start" />{run.status === "running" ? "Scanning a copy of the inputs…" : "Check my edit"}
      </Button>
      {run.status === "error" && <p className="text-body-s text-rope">{run.message}</p>}
      {run.status === "done" && <ResultView run={run} data={data} />}
    </div>
  );
}

/** The account's real repositories, scanned: the worst first, each opening its routes and checks. */
function YourRepos() {
  const [rows, setRows] = useState<RepoIndexRow[] | null>(null);
  useEffect(() => { loadRepoIndex().then((d) => setRows(d.repos), () => setRows([])); }, []);
  const top = (rows ?? []).filter((r) => r.summary.routes || r.summary.high).sort((a, b) => riskScore(b.summary) - riskScore(a.summary)).slice(0, 8);
  return (
    <div className="space-y-5">
      <p className="max-w-3xl text-body-m text-ink-2">
        Real repositories, not a fixture: each one's GitHub Actions workflows were read into a Relate graph. Open one to see who can
        reach its secrets, tokens and runners, with the workflow line for every hop, or scan any public repository.
      </p>
      <ScanBox />
      {rows === null ? <p className="text-body-s text-ink-3">Loading…</p> : (
        <ul className="grid gap-3 md:grid-cols-2">
          {top.map((r) => (
            <li key={r.repo}>
              <Link href={`/repos/${encodeURIComponent(r.name)}`} className="surface block space-y-2 rounded-lg p-4 transition-colors hover:border-line-hover">
                <span className="flex items-center justify-between gap-3">
                  <span className="truncate text-heading-s text-snow">{r.repo}</span>
                  {r.summary.high > 0 && <span className="label shrink-0 rounded-xs bg-rope-fill px-1.5 py-[3px] text-on-rope">{r.summary.high} high</span>}
                </span>
                <span className="block text-body-s text-ink-3">
                  {r.summary.routes} routes{r.summary.from_anyone ? `, ${r.summary.from_anyone} from any GitHub user` : ""} · {r.workflows} workflows, {r.jobs} jobs
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Link href="/repos" className={buttonVariants({ variant: "outline" })}>All {rows?.length ?? ""} repositories</Link>
    </div>
  );
}

export default function TryPage() {
  const { data } = useSite();
  const up = useApiStatus();
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null);
  const [tab, setTab] = useSessionState("try.tab", "repos");
  useEffect(() => { loadScenarios().then(setScenarios, () => setScenarios([])); }, []);
  const status = useMemo(() => (
    up === null ? { tone: "bg-ink-3 animate-pulse", text: "Checking the hosted check endpoint…" }
      : up ? { tone: "bg-lichen", text: "Hosted check endpoint live: each run scans a fresh copy of the Acme inputs" }
        : { tone: "bg-chalk", text: "Hosted check endpoint offline: examples show their recorded results" }
  ), [up]);

  return (
    <AppShell title="Try a pull request">
      <div className="mx-auto max-w-7xl space-y-8 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Try a pull request" />
          <h1 className="font-display text-display-m text-snow md:text-display-l">Would this change let someone reach production data?</h1>
          <p className="text-body-l text-ink-2">
            Start with real repositories: yours, or any public one. Then try pull requests against Acme, the full example with
            AWS IAM, or write your own edit: Foothold applies it to a copy of the configuration, rebuilds the graph and compares
            every route before and after. A change that opens a route or breaks an intended flow is blocked.
          </p>
          <p className="label flex items-center gap-2 text-ink-3" role="status"><span aria-hidden className={`size-1.5 rounded-full ${status.tone}`} />{status.text}</p>
        </header>
        <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
          <TabsList variant="line" className="max-w-full gap-4 overflow-x-auto">
            <TabsTrigger value="repos">Your repositories</TabsTrigger>
            <TabsTrigger value="examples">Example pull requests</TabsTrigger>
            <TabsTrigger value="own">Write your own edit</TabsTrigger>
          </TabsList>
        </Tabs>
        {tab === "repos" && <YourRepos />}
        {tab === "examples" && (scenarios ? <Examples scenarios={scenarios} up={up} data={data} /> : <p className="text-body-s text-ink-3">Loading the examples…</p>)}
        {tab === "own" && <OwnEdit up={up} data={data} />}
      </div>
      <Footer />
    </AppShell>
  );
}
