import { ArrowRightIcon, SearchIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useParams, useSearch } from "wouter";
import { AppShell } from "@/components/AppShell";
import { Kicker } from "@/components/Kicker";
import { Stat } from "@/components/Stat";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  loadRepo, loadRepoIndex, parseRepo, RepoScanFailed, riskScore, scanRepoLive, type RepoIndexRow, type RepoResult,
} from "@/lib/repos";
import { cn } from "@/lib/utils";
import { Footer } from "@/pages/landing/sections/Footer";
import { RepoDetail, SeverityChip } from "./RepoDetail";

/** Owner/name box that opens a live scan of any public repository. */
export function ScanBox({ className }: { className?: string }) {
  const [, navigate] = useLocation();
  const [text, setText] = useState("");
  const repo = parseRepo(text);
  return (
    <form
      className={cn("flex flex-col gap-2 sm:flex-row", className)}
      onSubmit={(e) => { e.preventDefault(); if (repo) navigate(`/repos/scan?repo=${encodeURIComponent(repo)}`); }}
    >
      <div className="relative flex-1">
        <SearchIcon aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
        <Input
          value={text} onChange={(e) => setText(e.target.value)} aria-label="A public GitHub repository"
          placeholder="owner/name or https://github.com/owner/name" className="h-11 pl-9 text-body-m"
        />
      </div>
      <Button type="submit" size="lg" disabled={!repo}>Scan this repository<ArrowRightIcon data-icon="inline-end" /></Button>
    </form>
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

export default function ReposPage() {
  const [data, setData] = useState<{ owner: string; repos: RepoIndexRow[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => { loadRepoIndex().then(setData, (e: Error) => setError(e.message)); }, []);
  const repos = useMemo(() => (data ? [...data.repos].sort((a, b) => riskScore(b.summary) - riskScore(a.summary) || a.name.localeCompare(b.name)) : []), [data]);
  const shown = all ? repos : repos.filter((r) => r.summary.routes > 0 || r.summary.high + r.summary.medium > 0);
  const total = (k: "routes" | "from_anyone" | "high") => repos.reduce((n, r) => n + r.summary[k], 0);

  return (
    <AppShell title="Repositories">
      <div className="mx-auto max-w-7xl space-y-8 px-6 py-12 md:px-10">
        <header className="max-w-4xl space-y-4">
          <Kicker label="Repositories" />
          <h1 className="font-display text-display-m text-snow md:text-display-l">Who can reach what your CI holds?</h1>
          <p className="text-body-l text-ink-2">
            Foothold reads each public repository's GitHub Actions workflows into a Relate graph and finds every route from
            someone outside (any GitHub user, the maintainer of an action used by tag, an AI agent anyone can instruct) to what a
            job holds: secrets, a write token, a cloud role, a self-hosted runner. Below are {data ? `the ${data.repos.length}` : "the"} public
            repositories of {data ? <a className="text-snow underline decoration-line-hover underline-offset-4" href={`https://github.com/${data.owner}`}>{data.owner}</a> : "this account"} that
            have workflows. Scan any other public repository too.
          </p>
          <ScanBox />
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
  const repo = parseRepo(new URLSearchParams(useSearch()).get("repo") ?? "");
  const [state, setState] = useState<{ s: "running" } | { s: "done"; r: RepoResult; ms: number } | { s: "error"; code: string; message: string }>({ s: "running" });
  useEffect(() => {
    if (!repo) return;
    let live = true;
    setState({ s: "running" });
    const t0 = performance.now();
    scanRepoLive(repo).then(
      (r) => live && setState({ s: "done", r, ms: performance.now() - t0 }),
      (e: unknown) => live && setState(e instanceof RepoScanFailed ? { s: "error", code: e.code, message: e.message } : { s: "error", code: "error", message: String(e) }),
    );
    return () => { live = false; };
  }, [repo]);
  return (
    <AppShell title="Scan a repository" actions={<Link href="/repos" className={buttonVariants({ variant: "ghost", size: "sm" })}>All repositories</Link>}>
      <div className="mx-auto max-w-7xl space-y-6 px-6 py-10 md:px-10">
        <ScanBox />
        {!repo && <p className="text-body-s text-ink-3">Give a public repository as owner/name.</p>}
        {repo && state.s === "running" && (
          <p className="label flex items-center gap-2 text-ink-3" role="status"><span className="size-1.5 animate-pulse rounded-full bg-rope" />Fetching {repo}'s workflows from GitHub and building its graph in Relate…</p>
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
        {state.s === "done" && (
          <RepoDetail r={state.r} source={`Scanned just now${state.r.cached ? " (from the 10-minute cache)" : ""} in ${(state.ms / 1000).toFixed(1)} s by the hosted foothold api`} />
        )}
      </div>
      <Footer />
    </AppShell>
  );
}
