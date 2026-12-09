import { ArrowLeftIcon, ArrowRightIcon, CheckIcon, PlayIcon } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, useLocation, useSearch } from "wouter";
import { AppShell } from "@/components/AppShell";
import { CodeBlock } from "@/components/CodeBlock";
import { Stat } from "@/components/Stat";
import { WaitStatus } from "@/components/WaitStatus";
import { Button, buttonVariants } from "@/components/ui/button";
import { SourceChip } from "@/pages/dashboard/LivePanel";
import { checkPatch, headline, loadScenarios, type CheckResult, type Scenario } from "@/lib/check";
import { useSite } from "@/lib/DataProvider";
import { findingById } from "@/lib/data";
import { formatMs, type Cell } from "@/lib/live";
import { parseRepo } from "@/lib/repos";
import { LAYER_TEXT, layerTotals, rememberStop, STOPS, stepFromSearch, tourHref } from "@/lib/tour";
import type { Finding, SiteData } from "@/lib/types";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { EXAMPLE_ROUTE } from "@/pages/how/explain";

/** A link out of the tour to the full page; the tour remembers the stop so the page can offer the way back. */
function FullPage({ href, label, index }: { href: string; label: string; index: number }) {
  return (
    <Link href={href} onClick={() => rememberStop(index)} className={buttonVariants({ variant: "outline" })}>
      {label}
      <ArrowRightIcon data-icon="inline-end" />
    </Link>
  );
}

/** One stop: a title, a few sentences, the live part, and where to go for more. */
function Stop({ kicker, title, children, more }: { kicker: string; title: string; children: ReactNode; more?: ReactNode }) {
  return (
    <article className="space-y-6">
      <header className="space-y-2">
        <p className="label text-rope">{kicker}</p>
        <h2 className="font-display text-display-m text-snow">{title}</h2>
      </header>
      {children}
      {more && <div className="flex flex-wrap gap-2 pt-2">{more}</div>}
    </article>
  );
}

const Lead = ({ children }: { children: ReactNode }) => <p className="max-w-[44rem] text-body-l text-ink-2">{children}</p>;

/* ---------- 1. The question ---------- */

function QuestionStop({ finding }: { finding: Finding }) {
  const steps = finding.hops.length;
  return (
    <Stop kicker="Stop 1 of 6 · The question" title="Can this change let someone reach production data?">
      <Lead>
        Every company has a few things that must never leak, like the customer database or the production password. Foothold
        calls them <strong className="text-snow">crown jewels</strong>. It also lists the ways in: any GitHub user who opens a
        pull request, a stolen laptop, an AI agent that reads issues. Those are <strong className="text-snow">footholds</strong>.
        A <strong className="text-snow">route</strong> is a chain of settings that leads from one to the other.
      </Lead>
      <ol className="grid gap-3 md:grid-cols-[1fr_auto_1.3fr_auto_1fr] md:items-center">
        <li className="surface space-y-1 rounded-lg p-4">
          <p className="label text-ink-3">Foothold: a way in</p>
          <p className="text-heading-m text-snow">{finding.foothold.name}</p>
        </li>
        <ArrowRightIcon aria-hidden className="mx-auto hidden size-5 text-rope md:block" />
        <li className="space-y-1 rounded-lg border border-dashed border-rope/60 bg-rope-tint/40 p-4">
          <p className="label text-rope">Route: {steps} settings in a row</p>
          <p className="text-body-m text-snow">Each one was reviewed alone and looks fine. Together they are a path.</p>
        </li>
        <ArrowRightIcon aria-hidden className="mx-auto hidden size-5 text-rope md:block" />
        <li className="surface space-y-1 rounded-lg p-4">
          <p className="label text-ink-3">Crown jewel: must not leak</p>
          <p className="text-heading-m text-snow">{finding.jewel.name}</p>
        </li>
      </ol>
      <div className="rounded-lg border border-line bg-raised p-4 text-body-m text-ink-2">
        <p>
          <span className="mr-2 rounded-sm bg-rope-tint px-1.5 py-0.5 text-label font-semibold text-rope">Example data</span>
          Stops 1 to 5 use <strong className="text-snow">Acme</strong>, a made-up company with two repositories, five GitHub
          workflows, an AWS account and two AI agents. It is small on purpose, so every layer fits on one screen. Stop 6 runs
          the same check on real GitHub repositories.
        </p>
      </div>
    </Stop>
  );
}

/* ---------- 2. One graph ---------- */

const LABELS_CYPHER = `MATCH (n) UNWIND labels(n) AS label
RETURN label, count(*) AS nodes ORDER BY nodes DESC`;

function labelFallback(data: SiteData): { columns: string[]; rows: Cell[][] } {
  const counts = new Map<string, number>();
  for (const n of data.graph.nodes) counts.set(n.label, (counts.get(n.label) ?? 0) + 1);
  return { columns: ["label", "nodes"], rows: [...counts].map(([l, c]) => [l, c]) };
}

// The route walk the named queries use (foothold query --list), as on How it works.
const ROUTE_CYPHER = `// every route from a foothold to a crown jewel, up to 12 hops, never visiting a node twice
MATCH p = ACYCLIC (s:Identity {foothold: true})
  -[:HOLDS|AUTHENTICATES_AS|CAN_RUN_CODE_IN|RUNS_ON
   |ASSUMES_VIA_OIDC|CAN_ASSUME|CAN_ESCALATE_TO|ALLOWED
   |CAN_INSTRUCT|RUNS_IN|CONNECTS_TO]->{1,12}
  (t:Resource {crown_jewel: true})
WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable')
RETURN s.name AS foothold, t.name AS crown_jewel, length(p) AS hops`;

function GraphStop({ data, index }: { data: SiteData; index: number }) {
  const state = useLiveQuery(LABELS_CYPHER, {}, labelFallback(data));
  const rows = (state.result?.rows ?? []).map((r) => [String(r[0]), Number(r[1])] as [string, number]);
  const totals = layerTotals(rows);
  const files = rows.find(([l]) => l === "SourceFile")?.[1] ?? null;
  return (
    <Stop
      kicker="Stop 2 of 6 · One graph" title="Four kinds of settings, joined into one graph."
      more={<FullPage href="/how-it-works" label="How the graph is built" index={index} />}
    >
      <Lead>
        Foothold reads configuration files, never a running system: GitHub workflows, an export of the AWS permissions, a list
        of people and their machines, and AI agent settings. Each thing becomes a node and each permission becomes an
        edge, all in one <strong className="text-snow">Relate</strong> graph (Neo4j's embedded graph database). That is why one
        query can follow a route from GitHub into AWS and through an AI agent.
      </Lead>
      <div className="flex items-center justify-between gap-3">
        <p className="label text-ink-3">Counted just now on the hosted Acme graph{files !== null && `, from ${files} input files`}</p>
        <SourceChip state={state} />
      </div>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {totals.map(({ layer, count }) => (
          <li key={layer} className="surface space-y-3 rounded-lg p-4">
            <Stat value={count} label={`${LAYER_TEXT[layer].title} nodes`} />
            <p className="text-body-s text-ink-3">{LAYER_TEXT[layer].what}</p>
          </li>
        ))}
      </ul>
      <div className="space-y-2">
        <p className="text-body-s text-ink-3">The one query at the heart of it, in Cypher:</p>
        <CodeBlock code={ROUTE_CYPHER} lang="cypher" />
      </div>
    </Stop>
  );
}

/* ---------- 3. One route ---------- */

const OWNER: Record<string, string> = {
  "identity>identity": "Identity list", "identity>ci": "GitHub settings", "identity>agent": "AI agent setup",
  "agent>ci": "AI agent setup", "ci>cloud": "OIDC trust policy", "cloud>cloud": "IAM policy", "cloud>data": "Data access",
  "identity>cloud": "IAM users",
};

function RouteStop({ data, finding, index }: { data: SiteData; finding: Finding; index: number }) {
  return (
    <Stop
      kicker="Stop 3 of 6 · One route" title={`${finding.foothold.name} to ${finding.jewel.name}, hop by hop.`}
      more={<FullPage href={`/explore?route=${finding.id}`} label="Open this route in Explore" index={index} />}
    >
      <Lead>
        Here is one route Foothold found in Acme. Every hop is a setting that a different person owns. Under each hop is the
        file and line that proves it, so a reviewer can check the claim instead of trusting it.
      </Lead>
      <ol className="space-y-3">
        {finding.hops.map((h, i) => {
          const ev = h.evidence.map((k) => data.evidence[k]).find(Boolean);
          return (
            <li key={h.id} className="surface grid gap-3 rounded-lg p-4 md:grid-cols-[2.5rem_minmax(0,1fr)_minmax(0,1.1fr)]">
              <span aria-hidden className="grid size-8 place-items-center rounded-full bg-rope-tint font-mono text-code text-rope">{i + 1}</span>
              <div className="min-w-0 space-y-1">
                <p className="label text-ink-3">{OWNER[`${h.src.layer}>${h.dst.layer}`] ?? "Configuration"}</p>
                <p className="text-body-m text-snow">
                  {h.src.name} <span className="text-rope">{h.verb}</span> {h.dst.name}
                </p>
                {h.detail && <p className="text-body-s text-ink-3">{h.detail}</p>}
              </div>
              {ev ? (
                <div className="min-w-0 rounded-md border border-line bg-canvas px-3 py-2">
                  <p className="truncate font-mono text-code text-ink-3" title={`${ev.file}:${ev.line}`}>{ev.file}:{ev.line}</p>
                  <p className="mt-1 truncate font-mono text-code text-snow" title={ev.excerpt}>{ev.excerpt}</p>
                </div>
              ) : <p className="text-body-s text-ink-3">No file evidence for this hop.</p>}
            </li>
          );
        })}
      </ol>
    </Stop>
  );
}

/* ---------- 4. A pull request ---------- */

function ResultCard({ r, ms, source }: { r: CheckResult; ms: number | null; source: "live" | "recorded" }) {
  const routes = [...r.opened, ...r.changed.filter((c) => r.regressions.includes(c.id))];
  return (
    <div className={cn("space-y-3 rounded-lg border p-4", r.blocked ? "border-rope/60 bg-rope-tint/40" : "border-line bg-raised")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className={cn("text-heading-s", r.blocked ? "text-rope" : "text-lichen")}>{headline(r)}</p>
        <span className="label text-ink-3">{source === "live" ? `Live check${ms !== null ? ` · ${formatMs(ms)}` : ""}` : "Recorded answer"}</span>
      </div>
      {routes.slice(0, 2).map((c) => (
        <p key={c.id} className="font-mono text-code break-words text-snow">{c.route.join("  →  ")}</p>
      ))}
      {r.broken_flows.length > 0 && <p className="text-body-s text-chalk">Breaks: {r.broken_flows.join(", ")}</p>}
    </div>
  );
}

function PullRequestStop({ index }: { index: number }) {
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null);
  const [live, setLive] = useState<{ id: string; r?: CheckResult; ms: number | null; error?: string; running: boolean } | null>(null);
  useEffect(() => { loadScenarios().then(setScenarios, () => setScenarios([])); }, []);
  const shown = (scenarios ?? []).filter((s) => s.id === "triage-reads-customers" || s.id === "pin-action");
  const run = useCallback(async (s: Scenario) => {
    setLive({ id: s.id, ms: null, running: true });
    const t0 = performance.now();
    try {
      const r = await checkPatch(s.patch);
      setLive({ id: s.id, r, ms: performance.now() - t0, running: false });
    } catch (e) {
      setLive({ id: s.id, ms: null, running: false, error: e instanceof Error ? e.message : String(e) });
    }
  }, []);
  return (
    <Stop
      kicker="Stop 4 of 6 · A pull request" title="Every pull request is checked before it merges."
      more={<FullPage href="/try" label="Try more pull requests" index={index} />}
    >
      <Lead>
        Foothold applies the change to a copy of the settings, finds every route again and compares. If the change opens a new
        route to a crown jewel, or breaks something that must keep working, the check fails and says which route and why.
        Below are two real pull requests against Acme. Press <strong className="text-snow">Run the check</strong> to send one to
        the hosted check now.
      </Lead>
      {scenarios === null ? <p className="text-body-s text-ink-3">Loading the example pull requests…</p> : (
        <div className="grid gap-4 lg:grid-cols-2">
          {shown.map((s) => {
            const mine = live?.id === s.id ? live : null;
            return (
              <section key={s.id} className="surface flex min-w-0 flex-col gap-4 rounded-lg p-4" aria-label={s.title}>
                <header className="space-y-1">
                  <p className="label text-ink-3">{s.author} · <span className="font-mono">{s.file}</span></p>
                  <h3 className="text-heading-m text-snow">{s.title}</h3>
                  <p className="text-body-s text-ink-2">{s.story}</p>
                </header>
                <div className="mt-auto space-y-3">
                  {mine?.running ? <WaitStatus label="Scanning a copy of Acme with this change" min={2} max={10} />
                    : mine?.r ? <ResultCard r={mine.r} ms={mine.ms} source="live" />
                    : <ResultCard r={s.result} ms={null} source="recorded" />}
                  {mine?.error && <p className="text-body-s text-chalk">The hosted check did not answer ({mine.error}). The recorded answer is shown.</p>}
                  <Button variant="outline" size="sm" onClick={() => run(s)} disabled={mine?.running}>
                    <PlayIcon />
                    Run the check
                  </Button>
                </div>
              </section>
            );
          })}
        </div>
      )}
    </Stop>
  );
}

/* ---------- 5. The fix ---------- */

const PLAN_CYPHER = `MATCH (p:Plan)
RETURN COUNT { (p)-[:INCLUDES]->(:Fix) } AS changes,
       COUNT { (p)-[:CLOSES]->(:Finding) } AS routes_closed,
       COUNT { MATCH (f:Finding) } AS routes,
       COUNT { MATCH (i:IntendedFlow) } AS flows,
       COUNT { MATCH (x:Fix) } AS fixes_tested`;

function FixStop({ data, index }: { data: SiteData; index: number }) {
  const fallback = {
    columns: ["changes", "routes_closed", "routes", "flows", "fixes_tested"],
    rows: [[data.plan?.steps.length ?? 0, data.stats.closed_by_plan, data.stats.routes, data.stats.flows, data.findings.flatMap((f) => f.fixes).length]],
  };
  const state = useLiveQuery(PLAN_CYPHER, {}, fallback);
  const [changes, closed, routes, flows, tested] = (state.result?.rows[0] ?? fallback.rows[0]).map(Number);
  const steps = data.plan?.steps ?? [];
  return (
    <Stop
      kicker="Stop 5 of 6 · The fix" title="Fixes are tested on a copy before anyone is asked to merge them."
      more={<FullPage href="/plan" label="See the full fix plan" index={index} />}
    >
      <Lead>
        For each route Foothold writes candidate fixes, applies each one to a copy, and scans again. A fix is kept only if the
        route really closes and none of the <strong className="text-snow">intended flows</strong> (things that must keep
        working, like the deploy job reaching its database) break. The survivors form a short plan.
      </Lead>
      <div className="flex items-center justify-end"><SourceChip state={state} /></div>
      <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
        <Stat value={tested} label="Candidate fixes tested" />
        <Stat value={changes} label="Changes in the plan" />
        <Stat value={closed} suffix={` / ${routes}`} label="Routes the plan closes" tone="rope" />
        <Stat value={0} suffix={` / ${flows}`} label="Intended flows broken" />
      </div>
      <ol className="space-y-2">
        {steps.map((s) => (
          <li key={s.candidate} className="flex items-start gap-3 rounded-md border border-line bg-raised px-3 py-2.5">
            <CheckIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-lichen" />
            <span className="min-w-0 flex-1 text-body-m text-snow">{s.title}</span>
            <span className="shrink-0 font-mono text-code text-ink-3">{s.lines_changed} lines</span>
          </li>
        ))}
      </ol>
    </Stop>
  );
}

/* ---------- 6. Your code ---------- */

const REPOS_CYPHER = `RETURN COUNT { MATCH (f:Finding) } AS routes,
       COUNT { MATCH (f:Finding {verdict: 'reachable'}) } AS reachable,
       size(COLLECT { MATCH (f:Finding) RETURN DISTINCT f.repo }) AS repos_with_routes,
       COUNT { MATCH (j:Job) } AS jobs`;

function YoursStop({ index }: { index: number }) {
  const state = useLiveQuery(REPOS_CYPHER, {}, null, "repos");
  const row = state.result?.rows[0]?.map(Number) ?? null;
  const [, navigate] = useLocation();
  const [text, setText] = useState("");
  const repo = parseRepo(text);
  return (
    <Stop
      kicker="Stop 6 of 6 · Your code" title="The same check on real repositories."
      more={<>
        <FullPage href="/repos" label="Browse the repositories" index={index} />
        <FullPage href="/queue" label="Open the risk queue" index={index} />
        <FullPage href="/agents" label="Connect a coding agent" index={index} />
      </>}
    >
      <Lead>
        Foothold also scans real GitHub repositories. The account's public repositories are joined into one graph, so a way
        in that several repositories share is a single node. You can also scan any public repository right now: Foothold
        reads its workflow files from GitHub, builds a graph for it and runs the same queries.
      </Lead>
      <div className="flex items-center justify-between gap-3">
        <p className="label text-ink-3">Counted just now on the hosted repositories graph</p>
        <SourceChip state={state} />
      </div>
      {row ? (
        <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
          <Stat value={row[0]} label="Routes found" tone="rope" />
          <Stat value={row[1]} label="Reachable now" />
          <Stat value={row[2]} label="Repositories with a route" />
          <Stat value={row[3]} label="CI jobs in the graph" />
        </div>
      ) : <p className="text-body-s text-ink-3">{state.status === "loading" ? "Counting…" : "The repositories graph did not answer. Open Repositories for the saved scans."}</p>}
      <form
        className="surface flex flex-col gap-3 rounded-lg p-4 sm:flex-row sm:items-center"
        onSubmit={(e) => { e.preventDefault(); if (repo) { rememberStop(index); navigate(`/repos/scan?repo=${encodeURIComponent(repo)}`); } }}
      >
        <label htmlFor="tour-repo" className="text-body-s text-ink-2 sm:w-44">Scan a public repository</label>
        <input
          id="tour-repo" value={text} onChange={(e) => setText(e.target.value)} placeholder="owner/name or a GitHub URL"
          className="h-9 min-w-0 flex-1 rounded-md border border-line bg-canvas px-3 font-mono text-code text-snow placeholder:text-ink-3 focus-visible:border-rope focus-visible:outline-none"
          autoComplete="off" spellCheck={false}
        />
        <Button type="submit" disabled={!repo}>Scan it</Button>
      </form>
    </Stop>
  );
}

/* ---------- The page ---------- */

export default function TourPage() {
  const { data } = useSite();
  const search = useSearch();
  const [, navigate] = useLocation();
  const step = stepFromSearch(search);
  const go = useCallback((i: number) => navigate(tourHref(i)), [navigate]);
  const finding = findingById(data, EXAMPLE_ROUTE) ?? data.findings[0];

  // The reader is back on the tour: no need to offer the way back any more.
  useEffect(() => { rememberStop(null); }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      if (e.key === "ArrowRight" && step < STOPS.length - 1) go(step + 1);
      if (e.key === "ArrowLeft" && step > 0) go(step - 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, go]);

  const body = [
    <QuestionStop key="q" finding={finding} />,
    <GraphStop key="g" data={data} index={1} />,
    <RouteStop key="r" data={data} finding={finding} index={2} />,
    <PullRequestStop key="p" index={3} />,
    <FixStop key="f" data={data} index={4} />,
    <YoursStop key="y" index={5} />,
  ][step];

  return (
    <AppShell title="Start here">
      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-10 md:px-10 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-12">
        <nav aria-label="Tour stops" className="lg:sticky lg:top-20 lg:self-start">
          <p className="label mb-3 text-ink-3">Foothold in six stops · about 3 minutes</p>
          <ol className="flex gap-1.5 overflow-x-auto pb-1 lg:flex-col lg:gap-1 lg:overflow-visible">
            {STOPS.map((s, i) => (
              <li key={s.id} className="shrink-0">
                <Link
                  href={tourHref(i)} aria-current={i === step ? "step" : undefined}
                  className={cn(
                    "flex items-center gap-3 rounded-md border px-2.5 py-2 transition-colors",
                    i === step ? "border-line-strong bg-lift" : "border-transparent hover:bg-raised",
                  )}
                >
                  <span className={cn(
                    "grid size-6 shrink-0 place-items-center rounded-full font-mono text-code",
                    i === step ? "bg-rope-fill text-on-rope" : i < step ? "bg-lichen-tint text-lichen" : "bg-raised text-ink-3",
                  )}>
                    {i < step ? <CheckIcon aria-hidden className="size-3.5" /> : i + 1}
                  </span>
                  <span className="min-w-0">
                    <span className={cn("block text-body-s font-medium", i === step ? "text-snow" : "text-ink-2")}>{s.title}</span>
                    <span className="hidden text-label text-ink-3 lg:block">{s.short}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </nav>
        <div className="min-w-0 space-y-10" aria-live="polite">
          {body}
          <footer className="flex items-center justify-between gap-3 border-t border-line pt-6">
            <Button variant="ghost" onClick={() => go(step - 1)} disabled={step === 0}>
              <ArrowLeftIcon data-icon="inline-start" />
              Back
            </Button>
            <p className="label text-ink-3 tabular-nums">{step + 1} / {STOPS.length} · arrow keys work too</p>
            {step < STOPS.length - 1 ? (
              <Button onClick={() => go(step + 1)}>
                Next: {STOPS[step + 1].title}
                <ArrowRightIcon data-icon="inline-end" />
              </Button>
            ) : (
              <Link href="/dashboard" className={buttonVariants()}>
                Open the live dashboard
                <ArrowRightIcon data-icon="inline-end" />
              </Link>
            )}
          </footer>
        </div>
      </div>
    </AppShell>
  );
}
