import { ArrowRightIcon, FolderGit2Icon, PlusIcon, RefreshCwIcon, SearchIcon, Trash2Icon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Link, useLocation, useParams, useSearch } from "wouter";
import { AppShell } from "@/components/AppShell";
import { ObsidianExport } from "@/components/ObsidianExport";
import { WaitStatus } from "@/components/WaitStatus";
import { Kicker } from "@/components/Kicker";
import { Stat } from "@/components/Stat";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  loadRepo, loadRepoIndex, parseRepo, RepoScanFailed, riskScore, scanRepoLive, type OrgResult, type RepoIndexRow, type RepoResult,
} from "@/lib/repos";
import type { Cell } from "@/lib/live";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { cn } from "@/lib/utils";
import { ago, removeMyRepo, saveMyRepo, savedScan, scanHref, useMyRepos, type MyRepo } from "@/lib/myRepos";
import { SourceChip } from "@/pages/dashboard/LivePanel";
import { Footer } from "@/pages/landing/sections/Footer";
import { RepoDetail, SeverityChip } from "./RepoDetail";

/** Owner/name box that opens a live scan of any public repository. */
export function ScanBox({ className, autoFocus = false }: { className?: string; autoFocus?: boolean }) {
  const [, navigate] = useLocation();
  const [text, setText] = useState("");
  const repo = parseRepo(text);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (autoFocus) input.current?.focus(); }, [autoFocus]);
  return (
    <form
      className={cn("flex flex-col gap-2 sm:flex-row", className)}
      onSubmit={(e) => { e.preventDefault(); if (repo) navigate(scanHref(repo, true)); }}
    >
      <div className="relative flex-1">
        <SearchIcon aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
        <Input
          ref={input} value={text} onChange={(e) => setText(e.target.value)} aria-label="A public GitHub repository"
          placeholder="owner/name or https://github.com/owner/name" className="h-11 pl-9 text-body-m"
        />
      </div>
      <Button type="submit" size="lg" disabled={!repo}>Add and scan<ArrowRightIcon data-icon="inline-end" /></Button>
    </form>
  );
}

/** Public repositories worth a first try, for a reader without one of their own to hand. */
const EXAMPLES = ["PDGamerSG/foothold", "vercel/next.js", "astral-sh/uv", "fastapi/fastapi"];

/**
 * The first thing on /repos and all of /repos/add: a box for the reader's own repository. Every scan is kept in this
 * browser, listed in the sidebar under Your repositories, and opens again from its saved result.
 */
export function AddRepoCard({ autoFocus = false, className }: { autoFocus?: boolean; className?: string }) {
  return (
    <section id="add" aria-labelledby="add-title" className={cn("relative overflow-hidden rounded-lg border border-rope/50 bg-rope-tint/40 p-5 md:p-6", className)}>
      <span aria-hidden className="absolute inset-y-0 left-0 w-1 bg-rope" />
      <div className="space-y-4">
        <div className="space-y-1">
          <h2 id="add-title" className="flex items-center gap-2 text-heading-l text-snow"><PlusIcon aria-hidden className="size-5 text-rope" />Add your own repository</h2>
          <p className="max-w-3xl text-body-m text-ink-2">
            Paste any public GitHub repository. Foothold reads its workflow files, builds the graph in Relate and lists every
            route from an outsider to what your jobs hold. It is saved in this browser under <span className="text-snow">Your repositories</span> in
            the sidebar, so you can come back to it, scan it again after a fix, and download the brief or SARIF.
          </p>
        </div>
        <ScanBox autoFocus={autoFocus} />
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-body-s text-ink-3">
          Or try:
          {EXAMPLES.map((e) => (
            <Link key={e} href={scanHref(e, true)} className="rounded-xs px-1.5 py-0.5 font-mono text-code text-ink-2 ring-1 ring-line-strong transition-colors hover:text-snow hover:ring-line-hover">{e}</Link>
          ))}
        </p>
      </div>
    </section>
  );
}

function MyRepoRow({ m }: { m: MyRepo }) {
  const s = m.summary;
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-3 py-3 md:grid-cols-[minmax(0,1fr)_repeat(3,5.5rem)_auto]">
      <Link href={scanHref(m.repo)} className="min-w-0 rounded-xs hover:underline hover:decoration-line-hover hover:underline-offset-4">
        <span className="block truncate text-heading-s text-snow">{m.repo}</span>
        <span className="block truncate text-body-s text-ink-3">{m.workflows} workflows, {m.jobs} jobs · scanned {ago(m.scannedAt)}</span>
      </Link>
      <span className="hidden text-right font-display text-heading-m tabular-nums text-snow md:block">{s.routes}</span>
      <span className={cn("hidden text-right font-display text-heading-m tabular-nums md:block", s.from_anyone ? "text-rope" : "text-ink-3")}>{s.from_anyone}</span>
      <span className={cn("hidden text-right font-display text-heading-m tabular-nums md:block", s.high ? "text-rope" : "text-ink-3")}>{s.high}</span>
      <span className="flex justify-end gap-1">
        <Link href={scanHref(m.repo, true)} aria-label={`Scan ${m.repo} again`} title="Scan again" className={buttonVariants({ variant: "ghost", size: "icon-sm" })}><RefreshCwIcon /></Link>
        <Button variant="ghost" size="icon-sm" aria-label={`Remove ${m.repo}`} title="Remove" onClick={() => removeMyRepo(m.repo)}><Trash2Icon /></Button>
      </span>
    </li>
  );
}

/** The reader's saved repositories, or nothing when there are none yet. */
export function MyReposSection() {
  const mine = useMyRepos();
  if (mine.length === 0) return null;
  return (
    <section aria-labelledby="mine" className="space-y-3">
      <h2 id="mine" className="flex items-center gap-2 text-heading-m text-snow"><FolderGit2Icon aria-hidden className="size-4 text-rope" />Your repositories</h2>
      <div className="surface rounded-lg p-2">
        <div className="hidden grid-cols-[minmax(0,1fr)_repeat(3,5.5rem)_auto] gap-x-4 px-3 pt-2 pb-1 md:grid">
          {["Repository", "Routes", "From anyone", "High", ""].map((h, i) => (
            <span key={i} className={cn("label text-ink-3", i > 0 && "text-right", i === 4 && "w-16")}>{h}</span>
          ))}
        </div>
        <ul className="divide-y divide-line">{mine.map((m) => <MyRepoRow key={m.repo} m={m} />)}</ul>
      </div>
      <p className="text-body-s text-ink-3">Kept in this browser only: another browser or a cleared one starts with an empty list.</p>
    </section>
  );
}

/** /repos/add: the add box on its own, opened from the sidebar. */
export function AddRepoPage() {
  return (
    <AppShell title="Add a repository" actions={<Link href="/repos" className={buttonVariants({ variant: "ghost", size: "sm" })}>All repositories</Link>}>
      <div className="mx-auto max-w-5xl space-y-8 px-6 py-10 md:px-10">
        <AddRepoCard autoFocus />
        <MyReposSection />
      </div>
      <Footer />
    </AppShell>
  );
}

function RepoRow({ r }: { r: RepoIndexRow }) {
  const s = r.summary;
  return (
    <li>
      <Link href={`/repos/${encodeURIComponent(r.name)}`} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 rounded-md px-3 py-3 transition-colors hover:bg-snow/[0.04] md:grid-cols-[minmax(0,1fr)_repeat(4,5.5rem)]">
        <span className="min-w-0">
          <span className="flex items-center gap-2">
            <span className="truncate text-heading-s text-snow">{r.name}</span>
            {r.fork && <span className="label rounded-xs px-1 text-ink-3 ring-1 ring-line-strong">fork</span>}
          </span>
          <span className="block truncate text-body-s text-ink-3">{r.description || `${r.workflows} workflows, ${r.jobs} jobs`}</span>
        </span>
        <span className="flex justify-end gap-1 md:hidden">
          {s.high > 0 && <SeverityChip s="high" />}
        </span>
        <span className="hidden text-right font-display text-heading-m tabular-nums text-snow md:block">{s.routes}</span>
        <span className={cn("hidden text-right font-display text-heading-m tabular-nums md:block", s.from_anyone ? "text-rope" : "text-ink-3")}>{s.from_anyone}</span>
        <span className={cn("hidden text-right font-display text-heading-m tabular-nums md:block", s.high ? "text-rope" : "text-ink-3")}>{s.high}</span>
        <span className="hidden text-right font-display text-heading-m tabular-nums text-ink-2 md:block">{s.medium}</span>
      </Link>
    </li>
  );
}

/** Every repository in one Relate store: footholds shared across repositories are one node, so these are single queries. */
/** One org query, run live on the hosted repositories store, with the saved answer as the fallback. */
function useOrgRows(org: OrgResult, name: string) {
  const q = org.queries[name];
  const cols = q?.rows[0] ? Object.keys(q.rows[0]) : [];
  const fallback = q ? { columns: cols, rows: q.rows.map((r) => cols.map((c) => r[c] as Cell)) } : null;
  const state = useLiveQuery(q?.cypher ?? "RETURN 1", {}, fallback, "repos");
  const rows = state.result ? state.result.rows.map((r) => Object.fromEntries(state.result!.columns.map((c, i) => [c, r[i]]))) : [];
  return { rows: rows as Record<string, unknown>[], state };
}

function OrgPanel({ org }: { org: OrgResult }) {
  const sharedQ = useOrgRows(org, "shared-footholds");
  const secretsQ = useOrgRows(org, "secrets-at-risk");
  const jobsQ = useOrgRows(org, "repo-choke-jobs");
  const shared = sharedQ.rows, secrets = secretsQ.rows, jobs = jobsQ.rows;
  const max = Math.max(1, ...shared.map((r) => Number(r.repositories)));
  const [show, setShow] = useState<string | null>(null);
  return (
    <section aria-labelledby="org" className="space-y-4">
      <div className="space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="org" className="flex items-center gap-2 text-heading-m text-snow"><span aria-hidden className="h-4 w-1 rounded-full bg-rope" />Across all {org.repositories} repositories</h2>
          <ObsidianExport db="repos" />
        </div>
        <p className="max-w-3xl text-body-s text-ink-3">
          All the repositories in one Relate graph ({org.graph.nodes} nodes, {org.graph.relationships} relationships), served read-only
          and queried live as this page loads. A foothold that appears in several repositories, such as the maintainer of an action
          you use everywhere, is one node, so its reach across the whole account is one query. <Link href="/console?db=repos" className="text-snow underline decoration-line-hover underline-offset-4">Query it yourself</Link>.
        </p>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="surface space-y-3 rounded-lg p-4">
          <div className="flex items-center justify-between gap-3"><p className="text-heading-s text-snow">Footholds shared across repositories</p><SourceChip state={sharedQ.state} /></div>
          <ol className="space-y-2.5">
            {shared.slice(0, 8).map((r) => (
              <li key={String(r.foothold)} title={(r.some_repositories as string[] | undefined)?.join(", ")}>
                <div className="flex items-baseline justify-between gap-3">
                  <span className="min-w-0 truncate text-body-s text-ink-2">{String(r.foothold)}</span>
                  <span className="shrink-0 text-body-s text-ink-3"><span className="font-display text-heading-s text-snow">{String(r.repositories)}</span> repos · {String(r.secrets)} secrets</span>
                </div>
                <div className="mt-1 h-2 rounded-r-xs bg-lift/60"><div className="h-2 rounded-r-xs bg-rope" style={{ width: `${(Number(r.repositories) / max) * 100}%` }} /></div>
              </li>
            ))}
          </ol>
        </div>
        <div className="surface space-y-3 rounded-lg p-4">
          <div className="flex items-center justify-between gap-3"><p className="text-heading-s text-snow">Secrets an outsider can reach first</p><SourceChip state={secretsQ.state} /></div>
          <ul className="divide-y divide-line">
            {secrets.slice(0, 9).map((r, i) => (
              <li key={i} className="flex items-baseline justify-between gap-3 py-1.5 text-body-s">
                <span className="min-w-0 truncate"><span className="text-snow">{String(r.secret).replace(/^secret /, "")}</span> <span className="text-ink-3">in {String(r.repository).split("/")[1]}</span></span>
                <span className={cn("label shrink-0", r.from_anyone ? "text-rope" : "text-ink-3")}>{r.from_anyone ? "any GitHub user" : `${String(r.footholds)} footholds`}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
      {jobs.length > 0 && (
        <p className="text-body-s text-ink-3">
          Busiest job: <span className="text-snow">{String(jobs[0].job)}</span> in {String(jobs[0].repository)}, on {String(jobs[0].routes)} routes.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {Object.entries(org.queries).map(([name]) => (
          <Button key={name} variant="ghost" size="xs" className="h-7 px-2 text-body-s" onClick={() => setShow(show === name ? null : name)}>
            {show === name ? "Hide" : "Show"} the Cypher: {name}
          </Button>
        ))}
      </div>
      {show && <pre className="overflow-x-auto rounded-md border border-line bg-canvas p-3 font-mono text-code text-ink-2">{org.queries[show].cypher}</pre>}
    </section>
  );
}

export default function ReposPage() {
  const [data, setData] = useState<{ owner: string; repos: RepoIndexRow[]; org?: OrgResult } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => { loadRepoIndex().then(setData, (e: Error) => setError(e.message)); }, []);
  const repos = useMemo(() => (data ? [...data.repos].sort((a, b) => riskScore(b.summary) - riskScore(a.summary) || a.name.localeCompare(b.name)) : []), [data]);
  const shown = all ? repos : repos.filter((r) => r.summary.routes > 0 || r.summary.high + r.summary.medium > 0);
  const total = (k: "routes" | "from_anyone" | "high") => repos.reduce((n, r) => n + r.summary[k], 0);

  return (
    <AppShell title="Repositories">
      <div className="mx-auto max-w-7xl space-y-8 px-6 py-12 md:px-10">
        <AddRepoCard />
        <MyReposSection />
        <header className="max-w-4xl space-y-4 border-t border-line pt-8">
          <Kicker label="Example account" />
          <h1 className="font-display text-display-m text-snow md:text-display-l">Who can reach what your CI holds?</h1>
          <p className="text-body-l text-ink-2">
            Foothold reads each public repository's GitHub Actions workflows into a Relate graph and finds every route from
            someone outside (any GitHub user, the maintainer of an action used by tag, an AI agent anyone can instruct) to what a
            job holds: secrets, a write token, a cloud role, a self-hosted runner. Below are {data ? `the ${data.repos.length}` : "the"} public
            repositories of {data ? <a className="text-snow underline decoration-line-hover underline-offset-4" href={`https://github.com/${data.owner}`}>{data.owner}</a> : "this account"} that
            have workflows. Add your own repository above to scan it the same way.
          </p>
        </header>
        {error && <p className="text-body-s text-rope">{error}</p>}
        {data && (
          <>
            <div className="grid grid-cols-2 gap-6 border-y border-line py-5 md:grid-cols-4">
              <Stat value={repos.length} label="Repositories scanned" />
              <Stat value={total("routes")} label="Routes to what a job holds" />
              <Stat value={total("from_anyone")} label="Routes from any GitHub user" />
              <Stat value={total("high")} label="High checks" />
            </div>
            {data.org && <OrgPanel org={data.org} />}
            <section className="surface rounded-lg p-2" aria-label="Repositories">
              <div className="hidden grid-cols-[minmax(0,1fr)_repeat(4,5.5rem)] gap-x-4 px-3 pt-2 pb-1 md:grid">
                {["Repository", "Routes", "From anyone", "High", "Medium"].map((h, i) => (
                  <span key={h} className={cn("label text-ink-3", i > 0 && "text-right")}>{h}</span>
                ))}
              </div>
              <ul className="divide-y divide-line">{shown.map((r) => <RepoRow key={r.repo} r={r} />)}</ul>
              <div className="px-3 py-2">
                <Button variant="ghost" size="sm" onClick={() => setAll((a) => !a)}>
                  {all ? "Show only repositories with findings" : `Show all ${repos.length}, including ${repos.length - shown.length} with nothing found`}
                </Button>
              </div>
            </section>
          </>
        )}
      </div>
      <Footer />
    </AppShell>
  );
}

/** A saved scan of one of the account's repositories, with a button to scan it again live. */
export function RepoPage() {
  const params = useParams<{ name: string }>();
  const name = decodeURIComponent(params.name ?? "");
  const [r, setR] = useState<RepoResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { setR(null); loadRepo(name).then(setR, (e: Error) => setError(e.message)); }, [name]);
  return (
    <AppShell title={`Repositories / ${name}`} actions={<Link href="/repos" className={buttonVariants({ variant: "ghost", size: "sm" })}>All repositories</Link>}>
      <div className="mx-auto max-w-7xl space-y-6 px-6 py-10 md:px-10">
        {error && <p className="text-body-s text-rope">{error}</p>}
        {r && (
          <>
            <RepoDetail r={r} source="Saved scan from scripts/export_repos.py" />
            <div className="flex flex-wrap gap-2">
              <Link href={`/repos/scan?repo=${encodeURIComponent(r.repo)}`} className={buttonVariants({ variant: "outline" })}>Scan it again now</Link>
            </div>
          </>
        )}
      </div>
      <Footer />
    </AppShell>
  );
}

/** A live scan of any public repository through the hosted foothold api. */
export function RepoScanPage() {
  const params = new URLSearchParams(useSearch());
  const repo = parseRepo(params.get("repo") ?? "");
  const fresh = params.get("fresh") === "1";
  const [, navigate] = useLocation();
  const mine = useMyRepos();
  const entry = repo ? mine.find((m) => m.repo.toLowerCase() === repo.toLowerCase()) : undefined;
  const [state, setState] = useState<
    | { s: "running" } | { s: "done"; r: RepoResult; ms: number } | { s: "mine"; r: RepoResult }
    | { s: "saved"; r: RepoResult; why: string } | { s: "error"; code: string; message: string }
  >({ s: "running" });
  useEffect(() => {
    if (!repo) return;
    // One of the reader's repositories opens from its saved scan; "Scan again" asks for a fresh one.
    const kept = fresh ? null : savedScan(repo);
    if (kept) { setState({ s: "mine", r: kept }); return; }
    let live = true;
    setState({ s: "running" });
    const t0 = performance.now();
    scanRepoLive(repo).then(
      (r) => {
        if (!live) return;
        const added = !mine.some((m) => m.repo.toLowerCase() === r.repo.toLowerCase());
        saveMyRepo(r);
        setState({ s: "done", r, ms: performance.now() - t0 });
        toast(added ? `${r.repo} added to Your repositories` : `${r.repo} scanned again and saved`, {
          action: added ? { label: "Undo", onClick: () => removeMyRepo(r.repo) } : undefined,
        });
      },
      async (e: unknown) => {
        const code = e instanceof RepoScanFailed ? e.code : "error";
        const message = e instanceof Error ? e.message : String(e);
        // GitHub's limit for the hosted endpoint, or the endpoint down: one of this account's repositories still
        // has its saved scan.
        try {
          const idx = await loadRepoIndex();
          const row = idx.repos.find((x) => x.repo.toLowerCase() === repo.toLowerCase());
          if (row) {
            const saved = await loadRepo(row.name);
            if (live) setState({ s: "saved", r: saved, why: message });
            return;
          }
        } catch { /* no saved scan: show the error */ }
        if (live) setState({ s: "error", code, message });
      },
    );
    return () => { live = false; };
    // `mine` is read once per scan, not a reason to scan again.
  }, [repo, fresh]);
  const shown = state.s === "done" || state.s === "mine" ? state.r : null;
  return (
    <AppShell title={repo ? `Your repositories / ${repo}` : "Scan a repository"} actions={<Link href="/repos" className={buttonVariants({ variant: "ghost", size: "sm" })}>All repositories</Link>}>
      <div className="mx-auto max-w-7xl space-y-6 px-6 py-10 md:px-10">
        <ScanBox />
        {!repo && <p className="text-body-s text-ink-3">Give a public repository as owner/name.</p>}
        {repo && state.s === "running" && (
          <WaitStatus label={`Reading ${repo}'s workflow files from GitHub and building its graph in Relate`} min={2} max={20} />
        )}
        {repo && state.s === "error" && (
          <div className="surface max-w-3xl space-y-2 rounded-lg p-5">
            <p className="text-heading-s text-snow">{repo} could not be scanned: {state.message}</p>
            <p className="text-body-s text-ink-3">
              {state.code === "unreachable" || state.code === "404"
                ? "The hosted scan endpoint is not answering. The same scan runs locally:"
                : "You can run the same scan locally:"}
            </p>
            <pre className="overflow-x-auto rounded-md border border-line bg-canvas p-3 font-mono text-code text-ink-2">uv run foothold repo {repo}</pre>
          </div>
        )}
        {state.s === "saved" && (
          <>
            <p className="rounded-md border border-line bg-raised p-3 text-body-s text-ink-2">
              A live scan did not run ({state.why}). Showing the saved scan of this repository; scan again later for a fresh one.
            </p>
            <RepoDetail r={state.r} source="Saved scan from scripts/export_repos.py" />
          </>
        )}
        {repo && shown && (
          <div className="flex flex-wrap items-center gap-2 rounded-md border border-line bg-raised p-2 pl-3">
            <p className="mr-auto text-body-s text-ink-2">
              {entry
                ? <>Saved in <span className="text-snow">Your repositories</span> · scanned {ago(entry.scannedAt)}</>
                : "Not in Your repositories"}
            </p>
            <Link href={scanHref(repo, true)} className={buttonVariants({ variant: "outline", size: "sm" })}><RefreshCwIcon data-icon="inline-start" />Scan again</Link>
            {entry
              ? <Button variant="ghost" size="sm" onClick={() => { removeMyRepo(repo); navigate("/repos"); }}><Trash2Icon data-icon="inline-start" />Remove</Button>
              : <Button variant="ghost" size="sm" onClick={() => saveMyRepo(shown)}><PlusIcon data-icon="inline-start" />Add to Your repositories</Button>}
          </div>
        )}
        {state.s === "done" && (
          <RepoDetail r={state.r} source={`Scanned just now${state.r.cached ? " (from the 10-minute cache)" : ""} in ${(state.ms / 1000).toFixed(1)} s by the hosted foothold api`} />
        )}
        {state.s === "mine" && (
          <RepoDetail r={state.r} source={`Saved in this browser from a scan ${entry ? ago(entry.scannedAt) : "earlier"} by the hosted foothold api`} />
        )}
      </div>
      <Footer />
    </AppShell>
  );
}
