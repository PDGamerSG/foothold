import { ExternalLinkIcon } from "lucide-react";
import { useSessionState } from "@/lib/useSessionState";
import { useEffect, useMemo, useState } from "react";
import { Link } from "wouter";
import { ExportButton } from "@/components/ExportButton";
import { Stat } from "@/components/Stat";
import { VerdictChip } from "@/components/VerdictChip";
import { WaitStatus } from "@/components/WaitStatus";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import {
  CHECK_LABEL, describeFilter, filterRoutes, filterWarnings, NO_FILTER, rankRoutes, repoRoutesFromLive, repoRoutesFromScans, REPOS_QUEUE_CYPHER,
  routeSources, routesMarkdown, shortRepo, warningsFrom, warningsMarkdown, warningsSarif, type QueueFilter, type RankedRoute,
} from "@/lib/queue";
import { KIND_LABEL, loadRepo, loadRepoIndex, type RepoResult } from "@/lib/repos";
import { useLiveQuery } from "@/lib/useLiveQuery";
import { WORKSPACES } from "@/lib/workspace";
import { plural } from "@/lib/words";
import { SeverityChip } from "@/pages/repos/RepoDetail";
import { CELL, CypherToggle, EmptyState, FilterBar, QueuePanel, QueueTable, ROW, ShowMore, VerdictLegend, type Option } from "./parts";

const NO_PARAMS = {};
const PAGE = 60;
const today = () => new Date().toISOString().slice(0, 10);

type Scans = { status: "loading" } | { status: "error"; message: string } | { status: "ready"; repos: RepoResult[]; failed: string[] };

/** Every saved repository scan (/data/repos/<name>.json), fetched in parallel. A file that fails is named, not fatal. */
function useRepoScans(nonce: number): Scans {
  const [state, setState] = useState<Scans>({ status: "loading" });
  useEffect(() => {
    let live = true;
    setState({ status: "loading" });
    loadRepoIndex()
      .then(async (idx) => {
        const settled = await Promise.allSettled(idx.repos.map((r) => loadRepo(r.name)));
        if (!live) return;
        const repos = settled.flatMap((s) => (s.status === "fulfilled" ? [s.value] : []));
        const failed = idx.repos.filter((_, i) => settled[i].status === "rejected").map((r) => r.name);
        setState({ status: "ready", repos, failed });
      })
      .catch((e: unknown) => live && setState({ status: "error", message: e instanceof Error ? e.message : String(e) }));
    return () => { live = false; };
  }, [nonce]);
  return state;
}

const repoOptions = (names: string[]): Option[] => [
  { value: "all", label: "All" },
  ...[...new Set(names)].sort((a, b) => shortRepo(a).localeCompare(shortRepo(b))).map((r) => ({ value: r, label: shortRepo(r) })),
];

const fileLine = (file: string, line: number | null) => `${file.replace(".github/workflows/", "")}${line ? `:${line}` : ""}`;

function LineLink({ url, file, line }: { url: string; file: string; line: number | null }) {
  return (
    <a href={url} target="_blank" rel="noopener" className="inline-flex items-center gap-1 font-mono text-code whitespace-nowrap text-ink-2 hover:text-snow" title="Open the line on GitHub, at the scanned commit">
      {fileLine(file, line)}<ExternalLinkIcon aria-hidden className="size-3 shrink-0" />
    </a>
  );
}

function RepoLink({ repo }: { repo: string | null }) {
  if (!repo) return <span className="text-ink-3">Unknown</span>;
  return <Link href={`/repos/${encodeURIComponent(shortRepo(repo))}`} className="text-snow underline decoration-line-hover underline-offset-4 hover:decoration-snow">{shortRepo(repo)}</Link>;
}

type Live = ReturnType<typeof useLiveQuery>;

function RoutesTab({ live, ranked }: { live: Live; ranked: RankedRoute[] }) {
  const fromStore = live.result !== null;
  const [filter, setFilter] = useSessionState<QueueFilter>("queue.repos.routes", NO_FILTER);
  const [limit, setLimit] = useState(PAGE);
  const rows = filterRoutes(ranked, filter);
  const count = (v: string) => ranked.filter((r) => r.verdict === v).length;
  const kinds = [...new Set(ranked.map((r) => r.kind).filter((k): k is string => !!k))].sort();

  const markdown = () => routesMarkdown(rows, {
    origin: window.location.origin, workspace: WORKSPACES.repos.label, date: today(), total: ranked.length,
    filters: describeFilter(filter, { level: "verdict", kind: "reaches" }),
    source: fromStore ? "the live Relate store of the account's repositories" : "the saved repository scans (the store did not answer)",
  });

  return (
    <QueuePanel
      title="Routes, worst first"
      sub="One row per route from a foothold to what a CI job holds: a secret, a write token, a cloud role."
      state={live}
      actions={<ExportButton label="Markdown" filename="foothold-risk-queue-routes.md" build={markdown} disabled={!rows.length} />}
      footer={<CypherToggle cypher={REPOS_QUEUE_CYPHER} />}
    >
      <FilterBar
        filter={filter} onChange={(f) => { setFilter(f); setLimit(PAGE); }} placeholder="Search repositories, footholds, secrets"
        level={{ label: "Verdict", options: [
          { value: "all", label: `All (${ranked.length})` },
          { value: "reachable", label: `Reachable (${count("reachable")})` },
          { value: "unknown", label: `Unknown (${count("unknown")})` },
        ] }}
        kind={{ label: "Reaches", options: [{ value: "all", label: "Anything" }, ...kinds.map((k) => ({ value: k, label: KIND_LABEL[k] ?? k }))] }}
        repos={repoOptions(ranked.flatMap((r) => (r.repo ? [r.repo] : [])))}
        shown={rows.length} total={ranked.length} noun="routes"
      />
      <VerdictLegend unknown="At least one hop could not be decided from the files, for example a cloud role whose trust policy the scan cannot read. Check it by hand." />
      {rows.length === 0 ? (
        <EmptyState total={ranked.length} noun="routes" onClear={() => setFilter(NO_FILTER)} />
      ) : (
        <>
          <QueueTable
            minWidth="62rem"
            head={[
              { label: "Rank", className: "w-12" }, { label: "Verdict", className: "w-24" }, { label: "Repository" },
              { label: "Foothold → what it reaches", className: "min-w-[17rem]" }, { label: "Reaches" }, { label: "Hops", className: "w-12 text-right" },
              { label: "Line it rests on" },
            ]}
          >
            {rows.slice(0, limit).map((r) => (
              <tr key={r.id} className={ROW}>
                <td className={CELL}><span className="font-display text-heading-s text-ink-2 tabular-nums">{r.rank}</span></td>
                <td className={CELL}><VerdictChip verdict={r.verdict === "unknown" ? "unknown" : "reachable"}>{r.verdict}</VerdictChip></td>
                <td className={CELL}><RepoLink repo={r.repo} /></td>
                <td className={CELL}>
                  <span className="block text-body-m font-medium text-snow">{r.foothold}</span>
                  <span className="block text-ink-2">→ {r.jewel} <span className="text-ink-3">({r.jewelRoutes} {plural(r.jewelRoutes, "route")} reach it)</span></span>
                  <span className="font-mono text-code text-ink-3">{r.id}</span>
                </td>
                <td className={`${CELL} whitespace-nowrap text-ink-2`}>{r.kind ? KIND_LABEL[r.kind] ?? r.kind : ""}</td>
                <td className={`${CELL} text-right font-display text-heading-s text-snow tabular-nums`}>{r.hops}</td>
                <td className={CELL}>{r.source ? <LineLink url={r.source.url} file={r.source.file} line={r.source.line} /> : <span className="text-ink-3">Not saved</span>}</td>
              </tr>
            ))}
          </QueueTable>
          <ShowMore shown={Math.min(limit, rows.length)} total={rows.length} onMore={() => setLimit(Infinity)} />
        </>
      )}
    </QueuePanel>
  );
}

function WarningsTab({ repos }: { repos: RepoResult[] }) {
  const all = useMemo(() => warningsFrom(repos), [repos]);
  const [filter, setFilter] = useSessionState<QueueFilter>("queue.repos.warnings", NO_FILTER);
  const [limit, setLimit] = useState(PAGE);
  const rows = filterWarnings(all, filter);
  const count = (s: string) => all.filter((w) => w.severity === s).length;
  const ids = [...new Set(all.map((w) => w.id))].sort((a, b) => (CHECK_LABEL[a] ?? a).localeCompare(CHECK_LABEL[b] ?? b));
  const single = filter.repo !== "all";

  const markdown = () => warningsMarkdown(rows, {
    origin: window.location.origin, workspace: WORKSPACES.repos.label, date: today(), total: all.length,
    filters: describeFilter(filter, { level: "severity", kind: "check" }), source: "the saved repository scans",
  });

  return (
    <QueuePanel
      title="Warnings, worst first"
      sub="A warning is a risky line in a workflow file, such as a third-party action used by tag instead of a fixed commit. High first."
      actions={
        <>
          <ExportButton label="Markdown" filename="foothold-risk-queue-warnings.md" build={markdown} disabled={!rows.length} />
          <ExportButton
            label="SARIF" type="application/sarif+json" disabled={!rows.length} build={() => warningsSarif(rows)}
            filename={single ? `foothold-${shortRepo(filter.repo)}.sarif` : "foothold-warnings.sarif"}
          />
        </>
      }
      footer={
        <p className="text-body-s text-ink-3">
          Warnings are not in the graph: each comes from a repository's saved scan, <span className="font-mono text-code">/data/repos/&lt;name&gt;.json</span>.
          The SARIF file has one run per repository; pick one repository first for a file GitHub code scanning takes as is.
        </p>
      }
    >
      <FilterBar
        filter={filter} onChange={(f) => { setFilter(f); setLimit(PAGE); }} placeholder="Search checks, jobs, files, actions"
        level={{ label: "Severity", options: [
          { value: "all", label: `All (${all.length})` },
          ...(["high", "medium", "low"] as const).map((s) => ({ value: s, label: `${s[0].toUpperCase()}${s.slice(1)} (${count(s)})` })),
        ] }}
        kind={{ label: "Check", options: [{ value: "all", label: "Any check" }, ...ids.map((id) => ({ value: id, label: CHECK_LABEL[id] ?? id }))] }}
        repos={repoOptions(all.map((w) => w.repo))}
        shown={rows.length} total={all.length} noun="warnings"
      />
      <div className="grid gap-x-6 gap-y-1.5 border-b border-line px-4 py-2.5 text-body-s text-ink-3 md:grid-cols-3">
        <p><span className="mr-2 align-middle"><SeverityChip s="high" /></span>An outsider can run code, or reach a secret, today.</p>
        <p><span className="mr-2 align-middle"><SeverityChip s="medium" /></span>Someone outside could take over a step later.</p>
        <p><span className="mr-2 align-middle"><SeverityChip s="low" /></span>Wider access than the job needs.</p>
      </div>
      {rows.length === 0 ? (
        <EmptyState total={all.length} noun="warnings" onClear={() => setFilter(NO_FILTER)} />
      ) : (
        <>
          <QueueTable
            minWidth="56rem"
            head={[{ label: "Severity" }, { label: "Warning" }, { label: "Check" }, { label: "Repository" }, { label: "Line" }]}
          >
            {rows.slice(0, limit).map((w, i) => (
              <tr key={`${w.repo}-${w.file}-${w.line}-${w.id}-${i}`} className={ROW}>
                <td className={CELL}><SeverityChip s={w.severity} /></td>
                <td className={`${CELL} max-w-[28rem]`}>
                  <span className="block text-snow">{w.title}</span>
                  <span className="block text-ink-3 wrap-anywhere">{w.detail}</span>
                  <span className="block text-ink-3">in <span className="font-mono text-code">{w.job}</span></span>
                </td>
                <td className={`${CELL} font-mono text-code whitespace-nowrap text-ink-2`}>{w.id}</td>
                <td className={CELL}><RepoLink repo={w.repo} /></td>
                <td className={CELL}><LineLink url={w.url} file={w.file} line={w.line} /></td>
              </tr>
            ))}
          </QueueTable>
          <ShowMore shown={Math.min(limit, rows.length)} total={rows.length} onMore={() => setLimit(Infinity)} />
        </>
      )}
    </QueuePanel>
  );
}

/** The account's repositories: routes live from the repositories store, warnings from every saved scan. */
export function ReposQueue() {
  const [nonce, setNonce] = useState(0);
  const scans = useRepoScans(nonce);
  // The routes query starts at once, beside the file loads; the saved scans add each route's workflow line.
  const live = useLiveQuery(REPOS_QUEUE_CYPHER, NO_PARAMS, null, "repos");
  const saved = scans.status === "ready" ? scans.repos : null;
  const ranked = useMemo(() => {
    if (!saved) return [];
    return rankRoutes(live.result ? repoRoutesFromLive(live.result.columns, live.result.rows, routeSources(saved)) : repoRoutesFromScans(saved));
  }, [live.result, saved]);
  const [tab, setTab] = useState(() => (new URLSearchParams(window.location.search).get("tab") === "warnings" ? "warnings" : "routes"));

  if (scans.status === "loading") return <WaitStatus label="Loading the saved scan of every repository" min={1} max={6} />;
  if (scans.status === "error") {
    return (
      <div className="surface space-y-3 rounded-lg p-5">
        <p className="text-heading-s text-snow">The saved repository scans did not load.</p>
        <p className="text-body-s text-ink-3">{scans.message}</p>
        <Button variant="outline" size="sm" onClick={() => setNonce((n) => n + 1)}>Try again</Button>
      </div>
    );
  }
  const { repos, failed } = scans;
  const routes = ranked.length;
  const reachable = ranked.filter((r) => r.verdict === "reachable").length;
  const warnings = repos.reduce((n, r) => n + r.checks.length, 0);
  const high = repos.reduce((n, r) => n + r.checks.filter((c) => c.severity === "high").length, 0);
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-6 border-y border-line py-5 md:grid-cols-4">
        <Stat value={routes} label="Open routes" tone="rope" />
        <Stat value={reachable} label="Reachable" tone="rope" />
        <Stat value={high} label="High warnings" />
        <Stat value={repos.length} label="Repositories scanned" />
      </div>
      {failed.length > 0 && (
        <p className="rounded-md border border-line bg-raised p-3 text-body-s text-ink-2">
          {failed.length} saved {plural(failed.length, "scan")} did not load ({failed.join(", ")}), so {plural(failed.length, "its", "their")} warnings are missing.
        </p>
      )}
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <TabsList variant="line" className="gap-4">
          <TabsTrigger value="routes">Routes <span className="text-ink-3 tabular-nums">{routes}</span></TabsTrigger>
          <TabsTrigger value="warnings">Warnings <span className="text-ink-3 tabular-nums">{warnings}</span></TabsTrigger>
        </TabsList>
      </Tabs>
      {tab === "routes" ? <RoutesTab live={live} ranked={ranked} /> : <WarningsTab repos={repos} />}
    </div>
  );
}
