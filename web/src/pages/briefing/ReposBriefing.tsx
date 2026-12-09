import { useCallback, useEffect, useMemo, useState, type RefObject } from "react";
import { Link } from "wouter";
import { Stat } from "@/components/Stat";
import { VerdictChip } from "@/components/VerdictChip";
import { WaitStatus } from "@/components/WaitStatus";
import { Button } from "@/components/ui/button";
import { lineUrl, loadRepo, loadRepoIndex, type RepoIndexRow, type RepoResult } from "@/lib/repos";
import { repoHref, shortRepo, today, warningsByType, type Brief, type BriefSection } from "@/lib/briefing";
import { DATABASES, QUERY_ORIGIN } from "@/lib/live";
import { plural } from "@/lib/words";
import { SeverityChip } from "@/pages/repos/RepoDetail";
import { headlineSentence } from "./acme";
import { BriefPanel, EvidenceLinks, RankList, useBriefQuery, type BriefQuery } from "./BriefPanel";
import {
  kindLabel, oidcEvidence, R_FOOTHOLDS_CYPHER, R_HEADLINE_CYPHER, R_JEWELS_CYPHER, R_OIDC_CYPHER, R_REPOS_CYPHER,
  rFootholdItems, rFootholdsFallback, rFootholdsFrom, rHeadlineFallback, rHeadlineFrom, rJewelItems, rJewelsFallback,
  rJewelsFrom, rOidcFallback, rOidcFrom, rOidcItems, rReadNextItems, rRepoItems, rReposFallback, rReposFrom, WARNING_WHY,
  warningItems,
} from "./repos";
import { INTRO, Terms } from "./Terms";

export const REPOS_TERMS: [string, string][] = [
  ["Foothold", "Someone outside who can get code into a CI job: any GitHub user (through a pull request or an issue), or the maintainer of an action a workflow uses by tag."],
  ["Crown jewel", "What a CI job holds: a secret, a token that can write to the repository, or a cloud role."],
  ["Route", "A chain of steps from a foothold to a crown jewel. Every step is backed by a line in a workflow file."],
  ["Hop", "One step on a route, such as \"runs code in this job\" or \"takes this cloud role\"."],
  ["Reachable or unknown", "The verdict on a route. Reachable: the files show every hop works. Unknown: at least one hop depends on something the scan could not see, such as a cloud role's trust policy."],
  ["OIDC", "A way for a job to take a cloud role without a stored key. Whoever can run code in the job gets the role."],
  ["Warning", "A risky setting in one workflow file, such as an action used by tag instead of a fixed commit. Warnings come from each repository's saved scan, not from the graph."],
];

const LEADS = {
  head: "The account's repositories in one sentence, counted live.",
  repos: "Where to look first: the repositories with the most routes.",
  shared: "One foothold in many repositories is one node in this graph, so one takeover reaches all of them.",
  jewels: "The secrets, write tokens and cloud roles that the most routes reach.",
  oidc: "Jobs that take a cloud role through OIDC. Whoever can run code in the job gets the role.",
  warnings: "Each repository's saved scan, grouped by kind of warning. The most severe come first.",
  next: "The pages that go deeper.",
};

type Saved = { owner: string; index: RepoIndexRow[]; repos: RepoResult[]; missing: number };

const section = (title: string, lead: string, q: BriefQuery, rest: Omit<BriefSection, "title" | "lead" | "source" | "cypher" | "params">): BriefSection =>
  ({ title, lead, source: q.source, cypher: q.cypher, params: q.params, ...rest });

/** Load the repository list, then every saved repository scan in parallel. A missing file is counted, not fatal. */
function useSavedScans() {
  const [saved, setSaved] = useState<Saved | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let live = true;
    setError(null);
    (async () => {
      const idx = await loadRepoIndex();
      const got = await Promise.allSettled(idx.repos.map((r) => loadRepo(r.name)));
      const repos = got.flatMap((g) => (g.status === "fulfilled" ? [g.value] : []));
      if (live) setSaved({ owner: idx.owner, index: idx.repos, repos, missing: got.length - repos.length });
    })().catch((e: unknown) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => { live = false; };
  }, [nonce]);
  const retry = useCallback(() => setNonce((n) => n + 1), []);
  return { saved, error, retry };
}

/** The account's repositories: five live panels on the repositories store, and the saved scans' warnings. */
export function ReposBriefing({ briefRef }: { briefRef: RefObject<Brief | null> }) {
  const { saved, error, retry } = useSavedScans();
  const fb = useMemo(() => (saved ? {
    head: rHeadlineFallback(saved.repos), repos: rReposFallback(saved.repos), shared: rFootholdsFallback(saved.repos),
    jewels: rJewelsFallback(saved.repos), oidc: rOidcFallback(saved.repos),
  } : null), [saved]);

  const qHead = useBriefQuery(R_HEADLINE_CYPHER, fb?.head ?? null, "repos");
  const qRepos = useBriefQuery(R_REPOS_CYPHER, fb?.repos ?? null, "repos");
  const qShared = useBriefQuery(R_FOOTHOLDS_CYPHER, fb?.shared ?? null, "repos");
  const qJewels = useBriefQuery(R_JEWELS_CYPHER, fb?.jewels ?? null, "repos");
  const qOidc = useBriefQuery(R_OIDC_CYPHER, fb?.oidc ?? null, "repos");

  const head = useMemo(() => rHeadlineFrom(qHead.rows), [qHead.rows]);
  const repos = useMemo(() => rReposFrom(qRepos.rows), [qRepos.rows]);
  const shared = useMemo(() => rFootholdsFrom(qShared.rows), [qShared.rows]);
  const jewels = useMemo(() => rJewelsFrom(qJewels.rows), [qJewels.rows]);
  const oidc = useMemo(() => rOidcFrom(qOidc.rows), [qOidc.rows]);
  const warnings = useMemo(() => (saved ? warningsByType(saved.repos) : []), [saved]);
  const shas = useMemo(() => new Map((saved?.index ?? []).map((r) => [r.repo, r.sha])), [saved]);
  const sha = (repo: string) => shas.get(repo) ?? "";
  // No live answer yet and no saved scans to fall back on: say so, rather than "no rows".
  const empty = (q: BriefQuery, text: string) => (q.state.status !== "live" && !saved ? "Waiting for the store or the saved scans…" : text);

  const scanned = saved?.index.length;
  const sentence = head
    ? headlineSentence(head, scanned ? ` in ${head.repos} of ${scanned} repositories` : ` in ${head.repos} ${plural(head.repos, "repository", "repositories")}`)
    : "Counting routes…";
  const follow = head ? (head.fromAnyone
    ? `${head.fromAnyone} of them ${head.fromAnyone === 1 ? "starts" : "start"} from any GitHub user: no access needed.`
    : "None of them starts from any GitHub user.") : "";
  const stats = head ? [
    { label: "Routes to a crown jewel", value: head.routes },
    { label: "Reachable now", value: head.reachable },
    { label: scanned ? `Repositories with a route (of ${scanned})` : "Repositories with a route", value: head.repos },
  ] : [];

  const warningSection: BriefSection = {
    title: "Warnings by type", lead: LEADS.warnings, items: warningItems(warnings),
    empty: saved ? "No warnings in the saved scans." : "The saved scans had not loaded.",
    source: saved ? `the saved scans of ${saved.repos.length} repositories (web/public/data/repos/<name>.json, field checks)` : undefined,
  };
  const brief: Brief = {
    title: "Security briefing: your repositories",
    intro: INTRO,
    store: `Your repositories (real data: the public GitHub repositories of ${saved?.owner ?? "the account"})`,
    date: today(),
    facts: [
      ...(scanned ? [["Repositories scanned", String(scanned)] as [string, string]] : []),
      ["Queries", `POST ${QUERY_ORIGIN}${DATABASES.repos.path}`],
    ],
    headline: sentence, follow, stats, headlineSource: qHead.source, headlineCypher: qHead.cypher, terms: REPOS_TERMS,
    origin: typeof window === "undefined" ? "" : window.location.origin,
    sections: [
      section("Repositories with the most routes", LEADS.repos, qRepos, { items: rRepoItems(repos), empty: "No repository has a route." }),
      section("Footholds shared by the most repositories", LEADS.shared, qShared, { items: rFootholdItems(shared), empty: "No foothold reaches a crown jewel." }),
      section("Crown jewels reached the most", LEADS.jewels, qJewels, { items: rJewelItems(jewels), empty: "No crown jewel is reached." }),
      section("Jobs that take a cloud role", LEADS.oidc, qOidc, { items: rOidcItems(oidc, sha), empty: "No job takes a cloud role through OIDC." }),
      warningSection,
      { title: "Read next", lead: LEADS.next, items: rReadNextItems(repos[0]) },
    ],
  };
  // What the download writes: always the answers on screen now.
  useEffect(() => { briefRef.current = brief; });

  return (
    <div className="space-y-6">
      <Terms terms={REPOS_TERMS} />

      <BriefPanel id="b-head" title="The short version" lead={LEADS.head} q={qHead}>
        {head ? (
          <div className="space-y-5 py-1">
            <p className="max-w-4xl font-display text-heading-m text-snow md:text-display-m">{sentence}</p>
            {follow && <p className="max-w-3xl text-body-m text-ink-2">{follow}</p>}
            <div className="grid grid-cols-3 gap-4 border-t border-line pt-4">
              {stats.map((s, i) => <Stat key={s.label} value={s.value} label={s.label} tone={i < 2 ? "rope" : "snow"} />)}
            </div>
          </div>
        ) : qHead.state.status === "offline" && !saved ? (
          <p className="text-body-s text-ink-3">The store did not answer and the saved scans are still loading.</p>
        ) : <WaitStatus label="Asking the repositories graph" min={1} max={20} />}
      </BriefPanel>

      <div className="grid gap-6 lg:grid-cols-2">
        <BriefPanel id="b-repos" title="Repositories with the most routes" lead={LEADS.repos} q={qRepos}>
          <RankList
            unit="route" empty={empty(qRepos, "No repository has a route.")}
            rows={repos.map((r) => ({
              key: r.repo, label: shortRepo(r.repo), href: repoHref(r.repo), value: r.routes,
              sub: <>{r.reachable} reachable now, from {r.footholds} {plural(r.footholds, "foothold")}.{r.fromAnyone && <span className="text-rope"> Any GitHub user is one of them.</span>}</>,
            }))}
          />
        </BriefPanel>
        <BriefPanel id="b-shared" title="Footholds shared by the most repositories" lead={LEADS.shared} q={qShared}>
          <RankList
            unit="repo" empty={empty(qShared, "No foothold reaches a crown jewel.")}
            rows={shared.map((f) => ({
              key: f.key, label: f.name, value: f.repos,
              sub: (
                <>
                  {f.routes} {plural(f.routes, "route")}:{" "}
                  {f.some.map((r, i) => (
                    <span key={r}>{i > 0 && ", "}<Link href={repoHref(r)} className="text-ink-2 underline decoration-line-hover underline-offset-4 hover:text-snow">{shortRepo(r)}</Link></span>
                  ))}
                  {f.repos > f.some.length && " and more"}.
                </>
              ),
            }))}
          />
        </BriefPanel>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <BriefPanel id="b-jewels" title="Crown jewels reached the most" lead={LEADS.jewels} q={qJewels}>
          <RankList
            unit="route" empty={empty(qJewels, "No crown jewel is reached.")}
            rows={jewels.map((j) => ({
              key: `${j.repo}/${j.name}`, label: j.name, value: j.routes,
              sub: (
                <>
                  {kindLabel(j.kind)} in <Link href={repoHref(j.repo)} className="text-ink-2 underline decoration-line-hover underline-offset-4 hover:text-snow">{shortRepo(j.repo)}</Link>,
                  {" "}from {j.footholds} {plural(j.footholds, "foothold")}{j.fromAnyone && <span className="text-rope">, including any GitHub user</span>}.
                </>
              ),
            }))}
          />
        </BriefPanel>
        <BriefPanel id="b-oidc" title="Jobs that take a cloud role" lead={LEADS.oidc} q={qOidc}>
          {oidc.length ? (
            <ul className="divide-y divide-line">
              {oidc.map((o) => (
                <li key={`${o.repo}${o.job}${o.role}`} className="min-w-0 space-y-1 py-2.5 first:pt-0 last:pb-0">
                  <div className="flex items-start justify-between gap-3">
                    <p className="min-w-0 text-body-s wrap-anywhere text-snow">
                      {o.job} <span className="text-ink-3">in</span>{" "}
                      <Link href={repoHref(o.repo)} className="underline decoration-line-hover underline-offset-4">{shortRepo(o.repo)}</Link>
                    </p>
                    <VerdictChip verdict={o.verdict === "unknown" ? "unknown" : "reachable"} className="shrink-0">{o.verdict}</VerdictChip>
                  </div>
                  <p className="text-body-s wrap-anywhere text-ink-3">
                    Takes {o.role}. {o.footholds} {plural(o.footholds, "foothold")} can run code in the job{o.some.length ? `: ${o.some.join(", ")}${o.footholds > o.some.length ? " and more" : ""}` : ""}.
                    {o.verdict === "unknown" && " Unknown because the role's trust policy is not in the scan."}
                  </p>
                  <EvidenceLinks links={oidcEvidence(o, sha)} />
                </li>
              ))}
            </ul>
          ) : <p className="text-body-s text-ink-3">{empty(qOidc, "No job takes a cloud role through OIDC.")}</p>}
        </BriefPanel>
      </div>

      <BriefPanel id="b-warnings" title="Warnings by type" lead={LEADS.warnings}>
        {error ? (
          <div className="flex flex-wrap items-center gap-3 text-body-s text-ink-2">
            <span>The saved scans did not load: {error}</span>
            <Button variant="outline" size="sm" onClick={retry}>Try again</Button>
          </div>
        ) : !saved ? (
          <WaitStatus label="Loading the saved scan of every repository" min={1} max={5} />
        ) : (
          <>
            <p className="mb-3 text-body-s text-ink-3">
              From the saved scans of {saved.repos.length} repositories{saved.missing ? ` (${saved.missing} did not load)` : ""}. These are not in the graph, so there is no Cypher for this panel.
            </p>
            {warnings.length ? (
              <ul className="divide-y divide-line">
                {warnings.map((w) => (
                  <li key={w.id} className="grid min-w-0 gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0 md:grid-cols-[minmax(0,1fr)_auto]">
                    <div className="min-w-0 space-y-1">
                      <p className="flex flex-wrap items-center gap-2 text-body-m text-snow"><SeverityChip s={w.severity} />{w.title}</p>
                      {WARNING_WHY[w.id] && <p className="text-body-s text-ink-2">{WARNING_WHY[w.id]}</p>}
                      <p className="text-body-s text-ink-3">
                        The most in{" "}
                        {w.repos.slice(0, 4).map((r, i) => (
                          <span key={r.repo}>{i > 0 && ", "}<Link href={repoHref(r.repo)} className="text-ink-2 underline decoration-line-hover underline-offset-4 hover:text-snow">{shortRepo(r.repo)}</Link> ({r.count})</span>
                        ))}
                        {w.repos.length > 4 && ` and ${w.repos.length - 4} more`}.
                      </p>
                      {w.example && (
                        <EvidenceLinks label="For example" links={[{
                          text: `${shortRepo(w.example.repo)}/${w.example.file}${w.example.line ? `:${w.example.line}` : ""}`,
                          href: lineUrl(w.example.repo, w.example.sha, w.example.file, w.example.line),
                        }]} />
                      )}
                    </div>
                    <p className="text-body-s text-ink-3 md:text-right">
                      <span className="font-display text-heading-m text-snow tabular-nums">{w.count}</span>
                      <span className="block">in {w.repos.length} {plural(w.repos.length, "repository", "repositories")}</span>
                    </p>
                  </li>
                ))}
              </ul>
            ) : <p className="text-body-s text-ink-3">No warnings in the saved scans.</p>}
          </>
        )}
      </BriefPanel>

      <BriefPanel id="b-next" title="Read next" lead={LEADS.next}>
        <ul className="grid gap-2 md:grid-cols-2">
          {rReadNextItems(repos[0]).map((it) => (
            <li key={it.href}>
              <Link href={it.href!} className="block h-full rounded-md border border-line px-3 py-2.5 transition-colors hover:bg-snow/[0.04]">
                <span className="text-body-m text-snow">{it.text}</span>
                <span className="block text-body-s text-ink-3">{it.detail && it.detail.charAt(0).toUpperCase() + it.detail.slice(1)}</span>
              </Link>
            </li>
          ))}
        </ul>
      </BriefPanel>
    </div>
  );
}
