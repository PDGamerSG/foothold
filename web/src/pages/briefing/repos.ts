// The repositories briefing's sections: one read-only Cypher statement each on the repositories store, with an
// answer worked out from the saved per-repository scans (web/public/data/repos/<name>.json) as the fallback.
import { repoEvidenceUrl, repoHref, shortRepo, type BriefItem, type BriefLink, type WarningType } from "@/lib/briefing";
import type { Cell } from "@/lib/live";
import { KIND_LABEL, lineUrl, type RepoFinding, type RepoResult } from "@/lib/repos";
import { plural } from "@/lib/words";
import type { Fallback } from "@/pages/dashboard/panels";
import { evidenceList, num, str, strs, type Row } from "./acme";

/** A finding of a saved scan, with the repository it came from. */
type Found = RepoFinding & { repo: string };
const found = (repos: RepoResult[]): Found[] => repos.flatMap((r) => r.findings.map((f) => ({ ...f, repo: r.repo })));
const ANYONE = "github:anyone";

/** Some findings in the store have no repo of their own; the crown jewel they reach always has one. */
const REPO_OF = "CASE WHEN coalesce(f.repo, '') = '' THEN t.repo ELSE f.repo END";

// --- 1. Headline ------------------------------------------------------------------------------------------------

export const R_HEADLINE_CYPHER = `MATCH (s:Identity)<-[:STARTS_AT]-(f:Finding)-[:REACHES]->(t:Resource)
WITH f, s, t, ${REPO_OF} AS repo
RETURN count(DISTINCT f) AS routes, count(DISTINCT repo) AS repositories,
       count(DISTINCT s) AS footholds, count(DISTINCT t) AS crown_jewels,
       count(DISTINCT CASE WHEN f.verdict = 'reachable' THEN f END) AS reachable,
       count(DISTINCT CASE WHEN f.verdict = 'unknown' THEN f END) AS unknown,
       count(DISTINCT CASE WHEN s.key = '${ANYONE}' THEN f END) AS from_anyone`;

export interface RHeadline { routes: number; repos: number; footholds: number; jewels: number; reachable: number; unknown: number; fromAnyone: number }

export function rHeadlineFallback(repos: RepoResult[]): Fallback {
  const fs = found(repos);
  return {
    columns: ["routes", "repositories", "footholds", "crown_jewels", "reachable", "unknown", "from_anyone"],
    rows: [[
      fs.length, new Set(fs.map((f) => f.repo)).size, new Set(fs.map((f) => f.foothold_key)).size,
      new Set(fs.map((f) => `${f.repo}\u0000${f.jewel_key}`)).size, fs.filter((f) => f.verdict === "reachable").length,
      fs.filter((f) => f.verdict === "unknown").length, fs.filter((f) => f.foothold_key === ANYONE).length,
    ]],
  };
}

export function rHeadlineFrom(rows: Row[]): RHeadline | null {
  const o = rows[0];
  if (!o) return null;
  return {
    routes: num(o.routes), repos: num(o.repositories), footholds: num(o.footholds), jewels: num(o.crown_jewels),
    reachable: num(o.reachable), unknown: num(o.unknown), fromAnyone: num(o.from_anyone),
  };
}

// --- 2. Repositories with the most routes -----------------------------------------------------------------------

export const R_REPOS_CYPHER = `MATCH (s:Identity)<-[:STARTS_AT]-(f:Finding)-[:REACHES]->(t:Resource)
WITH f, s, ${REPO_OF} AS repo
WITH repo, count(DISTINCT f) AS routes, count(DISTINCT CASE WHEN f.verdict = 'reachable' THEN f END) AS reachable,
     count(DISTINCT s) AS footholds, max(CASE WHEN s.key = '${ANYONE}' THEN 1 ELSE 0 END) = 1 AS from_anyone
RETURN repo AS repository, routes, reachable, footholds, from_anyone
ORDER BY routes DESC, repository LIMIT 8`;

export interface RepoRow { repo: string; routes: number; reachable: number; footholds: number; fromAnyone: boolean }

export function rReposFallback(repos: RepoResult[]): Fallback {
  const rows = repos.filter((r) => r.findings.length).map((r) => [
    r.repo, r.findings.length, r.findings.filter((f) => f.verdict === "reachable").length,
    new Set(r.findings.map((f) => f.foothold_key)).size, r.findings.some((f) => f.foothold_key === ANYONE),
  ] as Cell[]);
  rows.sort((a, b) => num(b[1]) - num(a[1]) || str(a[0]).localeCompare(str(b[0])));
  return { columns: ["repository", "routes", "reachable", "footholds", "from_anyone"], rows: rows.slice(0, 8) };
}

export const rReposFrom = (rows: Row[]): RepoRow[] => rows.map((o) => ({
  repo: str(o.repository), routes: num(o.routes), reachable: num(o.reachable), footholds: num(o.footholds), fromAnyone: o.from_anyone === true,
}));

export const rRepoItems = (rows: RepoRow[]): BriefItem[] => rows.map((r) => ({
  text: shortRepo(r.repo), href: repoHref(r.repo),
  detail: `${r.routes} ${plural(r.routes, "route")} (${r.reachable} reachable now) from ${r.footholds} ${plural(r.footholds, "foothold")}.` +
    (r.fromAnyone ? " Any GitHub user is one of them." : ""),
}));

// --- 3. Footholds shared by the most repositories ---------------------------------------------------------------

export const R_FOOTHOLDS_CYPHER = `MATCH (s:Identity)<-[:STARTS_AT]-(f:Finding)-[:REACHES]->(t:Resource)
WITH s, f, ${REPO_OF} AS repo
WITH s, collect(DISTINCT repo) AS repos, count(DISTINCT f) AS routes
RETURN s.name AS foothold, s.key AS key, size(repos) AS repositories, routes, repos[0..6] AS some_repositories
ORDER BY repositories DESC, routes DESC, foothold LIMIT 8`;

export interface SharedRow { name: string; key: string; repos: number; routes: number; some: string[] }

export function rFootholdsFallback(repos: RepoResult[]): Fallback {
  const by = new Map<string, { name: string; repos: Set<string>; routes: number }>();
  for (const f of found(repos)) {
    const c = by.get(f.foothold_key) ?? { name: f.foothold, repos: new Set<string>(), routes: 0 };
    c.repos.add(f.repo);
    c.routes += 1;
    by.set(f.foothold_key, c);
  }
  const rows = [...by.entries()]
    .sort(([, a], [, b]) => b.repos.size - a.repos.size || b.routes - a.routes || a.name.localeCompare(b.name))
    .slice(0, 8)
    .map(([key, c]) => [c.name, key, c.repos.size, c.routes, [...c.repos].slice(0, 6)] as Cell[]);
  return { columns: ["foothold", "key", "repositories", "routes", "some_repositories"], rows };
}

export const rFootholdsFrom = (rows: Row[]): SharedRow[] => rows.map((o) => ({
  name: str(o.foothold), key: str(o.key), repos: num(o.repositories), routes: num(o.routes), some: strs(o.some_repositories),
}));

export const rFootholdItems = (rows: SharedRow[]): BriefItem[] => rows.map((f) => ({
  text: f.name,
  detail: `${f.repos} ${plural(f.repos, "repository", "repositories")}, ${f.routes} ${plural(f.routes, "route")}: ${f.some.map(shortRepo).join(", ")}` +
    `${f.repos > f.some.length ? " and more" : ""}.`,
}));

// --- 4. Crown jewels reached the most ---------------------------------------------------------------------------

export const R_JEWELS_CYPHER = `MATCH (s:Identity)<-[:STARTS_AT]-(f:Finding)-[:REACHES]->(t:Resource)
WITH t, count(f) AS routes, count(DISTINCT s) AS footholds,
     sum(CASE WHEN f.verdict = 'reachable' THEN 1 ELSE 0 END) AS reachable,
     max(CASE WHEN s.key = '${ANYONE}' THEN 1 ELSE 0 END) = 1 AS from_anyone
RETURN t.name AS crown_jewel, t.kind AS kind, t.repo AS repository, routes, reachable, footholds, from_anyone
ORDER BY routes DESC, footholds DESC, repository, crown_jewel LIMIT 8`;

export interface RJewelRow { name: string; kind: string; repo: string; routes: number; reachable: number; footholds: number; fromAnyone: boolean }

export function rJewelsFallback(repos: RepoResult[]): Fallback {
  const by = new Map<string, Found[]>();
  for (const f of found(repos)) {
    const k = `${f.repo}\u0000${f.jewel_key}`;
    by.set(k, [...(by.get(k) ?? []), f]);
  }
  const rows = [...by.values()].map((fs) => [
    fs[0].jewel, fs[0].kind, fs[0].repo, fs.length, fs.filter((f) => f.verdict === "reachable").length,
    new Set(fs.map((f) => f.foothold_key)).size, fs.some((f) => f.foothold_key === ANYONE),
  ] as Cell[]);
  rows.sort((a, b) => num(b[3]) - num(a[3]) || num(b[5]) - num(a[5]) || str(a[2]).localeCompare(str(b[2])) || str(a[0]).localeCompare(str(b[0])));
  return { columns: ["crown_jewel", "kind", "repository", "routes", "reachable", "footholds", "from_anyone"], rows: rows.slice(0, 8) };
}

export const rJewelsFrom = (rows: Row[]): RJewelRow[] => rows.map((o) => ({
  name: str(o.crown_jewel), kind: str(o.kind), repo: str(o.repository), routes: num(o.routes), reachable: num(o.reachable),
  footholds: num(o.footholds), fromAnyone: o.from_anyone === true,
}));

export const kindLabel = (kind: string) => KIND_LABEL[kind] ?? kind;

export const rJewelItems = (rows: RJewelRow[]): BriefItem[] => rows.map((j) => ({
  text: j.name, href: repoHref(j.repo),
  detail: `${kindLabel(j.kind).toLowerCase()} in ${shortRepo(j.repo)}; ${j.routes} ${plural(j.routes, "route")} (${j.reachable} reachable now) ` +
    `from ${j.footholds} ${plural(j.footholds, "foothold")}${j.fromAnyone ? ", including any GitHub user" : ""}.`,
}));

// --- 5. Jobs that take a cloud role through OIDC ----------------------------------------------------------------

export const R_OIDC_CYPHER = `MATCH (j:Job)-[a:ASSUMES_VIA_OIDC]->(r:Resource)
WITH j.repo AS repository, j.name AS job, r, collect(a)[0] AS a, collect(j) AS jobs
WITH repository, job, r, a,
     COLLECT { UNWIND jobs AS x MATCH (s:Identity)-[:CAN_RUN_CODE_IN]->(x) RETURN DISTINCT s.name } AS who
RETURN repository, job, r.name AS role, a.verdict AS verdict, size(who) AS footholds, who[0..4] AS some_footholds,
       COUNT { (:Finding)-[:REACHES]->(r) } AS routes_to_role,
       COLLECT { MATCH (e:Evidence) WHERE e.key IN a.evidence RETURN [e.file, e.line] } AS evidence
ORDER BY footholds DESC, repository, job LIMIT 12`;

export interface OidcRow {
  repo: string; job: string; role: string; verdict: string; footholds: number; some: string[]; routes: number;
  evidence: { file: string; line: number }[];
}

export function rOidcFallback(repos: RepoResult[]): Fallback {
  type Job = { repo: string; job: string; role: string; roleKey: string; verdict: string; who: Set<string>; ev: { file: string; line: number }[] };
  const by = new Map<string, Job>();
  const toRole = new Map<string, number>();
  for (const f of found(repos)) {
    // The hop that takes the role; the node before it is the job.
    const at = f.hop_types.lastIndexOf("ASSUMES_VIA_OIDC");
    if (at < 0) continue;
    const role = `${f.repo}\u0000${f.jewel_key}`;
    toRole.set(role, (toRole.get(role) ?? 0) + 1);
    const job = f.route[at] ?? "?";
    const k = `${role}\u0000${job}`;
    const c = by.get(k) ?? { repo: f.repo, job, role: f.jewel, roleKey: role, verdict: f.verdict, who: new Set<string>(), ev: [] };
    c.who.add(f.foothold);
    const e = f.evidence[at];
    if (e && !c.ev.some((x) => x.file === e.file && x.line === e.line)) c.ev.push({ file: e.file, line: e.line });
    by.set(k, c);
  }
  const rows = [...by.values()]
    .sort((a, b) => b.who.size - a.who.size || a.repo.localeCompare(b.repo) || a.job.localeCompare(b.job))
    .slice(0, 12)
    .map((c) => [
      c.repo, c.job, c.role, c.verdict, c.who.size, [...c.who].slice(0, 4), toRole.get(c.roleKey) ?? 0, c.ev.map((e) => [e.file, e.line]),
    ] as Cell[]);
  return { columns: ["repository", "job", "role", "verdict", "footholds", "some_footholds", "routes_to_role", "evidence"], rows };
}

export const rOidcFrom = (rows: Row[]): OidcRow[] => rows.map((o) => ({
  repo: str(o.repository), job: str(o.job), role: str(o.role), verdict: str(o.verdict), footholds: num(o.footholds),
  some: strs(o.some_footholds), routes: num(o.routes_to_role), evidence: evidenceList(o.evidence),
}));

export function oidcEvidence(o: OidcRow, sha: (repo: string) => string): BriefLink[] {
  return o.evidence.map((e) => {
    const path = e.file.startsWith(`${o.repo}/`) ? e.file.slice(o.repo.length + 1) : e.file;
    return { text: `${shortRepo(o.repo)}/${path}:${e.line}`, href: repoEvidenceUrl(o.repo, sha(o.repo), e.file, e.line) };
  });
}

export const rOidcItems = (rows: OidcRow[], sha: (repo: string) => string): BriefItem[] => rows.map((o) => ({
  text: `${o.job} in ${shortRepo(o.repo)}`, href: repoHref(o.repo),
  detail: `takes ${o.role} (${o.verdict === "unknown" ? "unknown: the role's trust policy is not in the scan" : o.verdict}). ` +
    `${o.footholds} ${plural(o.footholds, "foothold")} can run code in the job${o.some.length ? `: ${o.some.join(", ")}${o.footholds > o.some.length ? " and more" : ""}` : ""}.`,
  evidence: oidcEvidence(o, sha),
}));

export function rReadNextItems(top: RepoRow | undefined): BriefItem[] {
  const items: BriefItem[] = [];
  if (top) items.push({ text: `Open ${shortRepo(top.repo)}`, href: repoHref(top.repo), detail: "the repository with the most routes: each route, its evidence, and the warnings." });
  items.push(
    { text: "All repositories", href: "/repos", detail: "every scanned repository, ranked by its worst finding, and a box to scan any other public one." },
    { text: "Risk queue", href: "/queue", detail: "every open route and warning, ranked." },
    { text: "Cypher console", href: "/console?db=repos", detail: "ask the repositories graph your own question." },
  );
  return items;
}

// --- 6. Warnings by type ----------------------------------------------------------------------------------------

/** What each kind of warning means, in one plain sentence. */
export const WARNING_WHY: Record<string, string> = {
  "outsider-runs-code": "Someone outside the project can make this job run their code.",
  "outsider-reaches": "A job that any GitHub user can start holds a token that can write.",
  "known-compromised-action": "The workflow uses an action whose tag was once moved to malicious code.",
  "impostor-commit":
    "The pinned commit is not in the action's own history: GitHub serves it from a fork, whose author decides what runs.",
  "outsider-maybe-runs-code": "Someone outside may be able to run code in this job; the scan could not tell for sure.",
  "unpinned-action": "Whoever controls the tag can point it at new code, and the job runs it. A commit SHA cannot move.",
  "no-permissions": "The job's GITHUB_TOKEN gets the repository default, which may be write access to everything.",
  "self-hosted-runner": "Code from this job runs on a machine you keep, and what it leaves there is there for the jobs after it.",
  "curl-pipe-shell": "The job runs whatever the download server sends at that moment; nothing pins or checks it.",
  "agent-outsiders-instruct": "Anyone who can open an issue or comment can give the AI agent instructions, and it acts with the job's token.",
  "agent-unsandboxed": "The AI agent runs any command it writes, with the job's token and secrets, without asking.",
  "agent-output-to-shell": "Text the AI agent writes becomes shell code in a later step, so steering the agent runs commands.",
  "cache-poisoning": "A job an outsider runs code in can write the cache this job restores, so their code can run here too.",
  "outsider-can-push": "Code an outsider runs in this job can push to the default branch with the job's token.",
  "pr-runs-on-self-hosted": "A fork's pull request runs its code on a machine you keep, where later jobs run too.",
  "dangerous-checkout": "The step opts out of actions/checkout's refusal to check out a fork's pull request in a privileged job.",
  "insecure-commands": "Anything the job prints can set environment variables and PATH for later steps.",
  "hardcoded-container-credentials": "Anyone who can read the workflow can log in to that container registry.",
  "unpinned-image": "Whoever publishes the image decides what runs in the job; a digest cannot move.",
  "unparseable-workflow": "Foothold could not parse this file, so nothing in it was checked. GitHub may still run it, so treat its routes as unknown.",
  "github-env": "A value an outsider controls becomes an environment variable or PATH entry for every later step.",
  "bot-conditions": "The check passes when a bot acts on an outsider's pull request, so it does not keep outsiders out.",
  "unsound-condition": "Text outside the expression makes the condition a non-empty string, which is always true.",
  "unsound-contains": "contains() on a string matches any part of it, so a branch named after part of the text passes.",
  "artipacked": "The uploaded files include the token the checkout saved in .git/config.",
  "excessive-permissions": "The job's token can write code, releases, packages and settings.",
  "secrets-inherit": "The called workflow gets every secret, not only the ones it needs.",
  "overprovisioned-secrets": "Every secret is loaded into one value that any step can read.",
  "unredacted-secrets": "Fields read from a JSON secret are not masked in the logs.",
  "use-trusted-publishing": "A long-lived registry token sits in the secrets; OIDC trusted publishing leaves none to steal.",
  "debug-enabled": "Debug logs write extra detail, including environment values, where anyone can read them.",
  "github-app": "The GitHub App token reaches every repository of the installation, or stays valid after the job.",
};

export function warningItems(rows: WarningType[]): BriefItem[] {
  return rows.map((w) => {
    const ex = w.example;
    return {
      text: `${w.title} (${w.severity})`,
      detail: `${w.count} in ${w.repos.length} ${plural(w.repos.length, "repository", "repositories")}, the most in ` +
        `${w.repos.slice(0, 3).map((r) => `${shortRepo(r.repo)} (${r.count})`).join(", ")}. ${WARNING_WHY[w.id] ?? ""}`.trim(),
      evidence: ex ? [{ text: `${shortRepo(ex.repo)}/${ex.file}${ex.line ? `:${ex.line}` : ""}`, href: lineUrl(ex.repo, ex.sha, ex.file, ex.line) }] : [],
    };
  });
}
