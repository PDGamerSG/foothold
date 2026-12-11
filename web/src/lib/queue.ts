// The risk queue: every open route and every repository warning in one ranked list, with the filters the page
// offers and the two exports (a Markdown brief and a SARIF log). Pure functions, so the ranking and the file formats
// are tested without a browser.
import type { Cell } from "./live";
import { KIND_LABEL, lineUrl, type RepoResult } from "./repos";
import type { SiteData } from "./types";

// --- Routes -------------------------------------------------------------------------------------------------------

/** One route (a Finding): a foothold that can reach a crown jewel, hop by hop. */
export interface RouteItem {
  id: string;
  verdict: string;
  foothold: string;
  jewel: string;
  /** The crown jewel's graph key: routes with the same key end at the same jewel. */
  jewelKey: string;
  hops: number;
  /** How many routes in the whole graph end at this crown jewel. */
  jewelRoutes: number;
  /** Acme: the graph layers the route crosses (identity, agent, ci, cloud, data). */
  layers: string[];
  /** Acme: the named privilege-escalation techniques the route uses. */
  techniques: string[];
  /** Acme: the best accepted fix and how many routes it closes, this one included. */
  fix: { title: string; closes: number } | null;
  /** Acme: someone signed off on leaving this route open for now. */
  acceptedRisk: boolean;
  /** Repositories: "owner/name" and what the route reaches (secret, token, cloud-role, runner). */
  repo: string | null;
  kind: string | null;
  /** Repositories: the first workflow line the route rests on. */
  source: { file: string; line: number | null; url: string } | null;
}

export interface RankedRoute extends RouteItem { rank: number }

const VERDICT_ORDER: Record<string, number> = { reachable: 0, unknown: 1 };
const byId = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true });

/**
 * The queue order: reachable routes first (every hop proven), then fewer hops (less for an attacker to do), then
 * crown jewels that more routes reach (one fix there removes more risk), then the route ID so the order is stable.
 * Rank 1 is the top of the queue. Ranks are given before any filter, so a route keeps its rank when others are hidden.
 */
export function rankRoutes(items: RouteItem[]): RankedRoute[] {
  return [...items]
    .sort((a, b) =>
      (VERDICT_ORDER[a.verdict] ?? 2) - (VERDICT_ORDER[b.verdict] ?? 2)
      || a.hops - b.hops
      || b.jewelRoutes - a.jewelRoutes
      || byId(a.id, b.id))
    .map((r, i) => ({ ...r, rank: i + 1 }));
}

/** Count routes per crown jewel, for answers that do not carry the count. */
export function withJewelCounts<T extends { jewelKey: string; jewelRoutes: number }>(items: T[]): T[] {
  const n = new Map<string, number>();
  for (const r of items) n.set(r.jewelKey, (n.get(r.jewelKey) ?? 0) + 1);
  return items.map((r) => ({ ...r, jewelRoutes: n.get(r.jewelKey) ?? 1 }));
}

const blank = (): Omit<RouteItem, "id" | "verdict" | "foothold" | "jewel" | "jewelKey" | "hops"> => ({
  jewelRoutes: 0, layers: [], techniques: [], fix: null, acceptedRisk: false, repo: null, kind: null, source: null,
});

const str = (c: Cell | undefined): string => (c === null || c === undefined ? "" : String(c));
const num = (c: Cell | undefined): number => (typeof c === "number" ? c : Number(c ?? 0) || 0);
const list = (c: Cell | undefined): string[] => (Array.isArray(c) ? c.map(str).filter(Boolean) : c ? [str(c)] : []);
const objects = (columns: string[], rows: Cell[][]) => rows.map((r) => Object.fromEntries(columns.map((c, i) => [c, r[i]])) as Record<string, Cell>);

/** Every Acme route with its best accepted fix, live from the store. */
export const ACME_QUEUE_CYPHER = `MATCH (f:Finding)-[:STARTS_AT]->(s)
MATCH (f)-[:REACHES]->(t)
OPTIONAL MATCH (x:Fix {best: true, status: 'accepted'})-[:TESTED]->(f)
RETURN f.key AS id, f.verdict AS verdict, s.name AS foothold, t.name AS crown_jewel, t.key AS jewel_key,
       f.hop_count AS hops, f.layers AS layers,
       COLLECT { MATCH (f)-[:USES_TECHNIQUE]->(q:Technique) RETURN q.name } AS techniques,
       x.title AS best_fix, COUNT { (x)-[:CLOSES]->(:Finding) } AS fix_closes,
       COUNT { (o:Finding)-[:REACHES]->(t) } AS routes_to_jewel,
       EXISTS { (:Exception {state: 'active'})-[:ACCEPTS]->(f) } AS accepted_risk
ORDER BY id`;

export function acmeRoutesFromLive(columns: string[], rows: Cell[][]): RouteItem[] {
  const seen = new Set<string>();
  const out: RouteItem[] = [];
  for (const o of objects(columns, rows)) {
    const id = str(o.id);
    if (!id || seen.has(id)) continue;
    seen.add(id);
    out.push({
      ...blank(), id, verdict: str(o.verdict), foothold: str(o.foothold), jewel: str(o.crown_jewel), jewelKey: str(o.jewel_key),
      hops: num(o.hops), jewelRoutes: num(o.routes_to_jewel), layers: list(o.layers), techniques: list(o.techniques),
      fix: o.best_fix ? { title: str(o.best_fix), closes: num(o.fix_closes) } : null, acceptedRisk: o.accepted_risk === true,
    });
  }
  return out;
}

/** The same rows from the committed scan (acme.json), for when the store does not answer. */
export function acmeRoutesFromSite(data: SiteData): RouteItem[] {
  return withJewelCounts(data.findings.map((f) => {
    const best = f.fixes.find((x) => x.best && x.status === "accepted");
    return {
      ...blank(), id: f.id, verdict: f.verdict, foothold: f.foothold.name, jewel: f.jewel.name, jewelKey: f.jewel.key,
      hops: f.hops.length, layers: f.layers,
      techniques: [...new Set(f.hops.map((h) => h.technique_name).filter((t): t is string => !!t))],
      fix: best ? { title: best.title, closes: 1 + (best.also_closed?.length ?? 0) } : null,
      acceptedRisk: f.exception?.state === "active",
    };
  }));
}

/** Every route in the account's repositories, live from the repositories store. */
export const REPOS_QUEUE_CYPHER = `MATCH (f:Finding)-[:STARTS_AT]->(s)
MATCH (f)-[:REACHES]->(t)
RETURN f.key AS id, CASE WHEN f.repo = '' THEN t.repo ELSE f.repo END AS repo,
       s.name AS foothold, s.key AS foothold_key, t.name AS crown_jewel, t.key AS jewel_key, t.kind AS kind,
       f.verdict AS verdict, f.hop_count AS hops,
       COUNT { (o:Finding)-[:REACHES]->(t) } AS routes_to_jewel
ORDER BY id`;

type Source = NonNullable<RouteItem["source"]>;

/** The first workflow line of each route in the saved scans, by foothold and crown jewel (the store keeps no lines). */
export function routeSources(repos: RepoResult[]): Map<string, Source> {
  const m = new Map<string, Source>();
  for (const r of repos) {
    for (const f of r.findings) {
      const ev = f.evidence.find(Boolean);
      if (ev) m.set(`${f.foothold_key}\u0000${f.jewel_key}`, { file: ev.file, line: ev.line, url: lineUrl(r.repo, r.sha, ev.file, ev.line) });
    }
  }
  return m;
}

export function repoRoutesFromLive(columns: string[], rows: Cell[][], sources: Map<string, Source>): RouteItem[] {
  return objects(columns, rows).map((o) => ({
    ...blank(), id: str(o.id), verdict: str(o.verdict), foothold: str(o.foothold), jewel: str(o.crown_jewel),
    jewelKey: str(o.jewel_key), hops: num(o.hops), jewelRoutes: num(o.routes_to_jewel), repo: str(o.repo) || null,
    kind: str(o.kind) || null, source: sources.get(`${str(o.foothold_key)}\u0000${str(o.jewel_key)}`) ?? null,
  }));
}

/** The same routes from the saved per-repository scans. Their IDs restart in each repository, so they carry its name. */
export function repoRoutesFromScans(repos: RepoResult[]): RouteItem[] {
  const sources = routeSources(repos);
  return withJewelCounts(repos.flatMap((r) => r.findings.map((f) => ({
    ...blank(), id: `${shortRepo(r.repo)}/${f.id}`, verdict: f.verdict, foothold: f.foothold, jewel: f.jewel, jewelKey: f.jewel_key,
    hops: f.hops, repo: r.repo, kind: f.kind, source: sources.get(`${f.foothold_key}\u0000${f.jewel_key}`) ?? null,
  }))));
}

export const shortRepo = (repo: string) => repo.split("/").pop() ?? repo;

// --- Warnings -----------------------------------------------------------------------------------------------------

/** One check that fired on a workflow line: an action used by tag, a job with no permissions block, and so on. */
export interface WarningItem {
  repo: string; sha: string; id: string; severity: "high" | "medium" | "low"; title: string; job: string;
  file: string; line: number | null; detail: string; url: string;
}

const SEVERITY_ORDER = { high: 0, medium: 1, low: 2 } as const;

/** Short names for the check IDs, for the filter and the SARIF rules. */
export const CHECK_LABEL: Record<string, string> = {
  "outsider-reaches": "Outsider-started job holds a secret or write token",
  "outsider-runs-code": "An outsider can run code in a job",
  "outsider-maybe-runs-code": "An outsider may be able to run code in a job",
  "known-compromised-action": "Uses an action with a known compromise",
  "impostor-commit": "Action pinned to a commit from a fork",
  "agent-outsiders-instruct": "An agent that outsiders can instruct",
  "curl-pipe-shell": "A script from the internet piped into a shell",
  "unpinned-action": "Third-party action used by tag",
  "self-hosted-runner": "Self-hosted runner in a public repository",
  "no-permissions": "No permissions block",
  "agent-unsandboxed": "AI agent runs without its permission checks or sandbox",
  "agent-output-to-shell": "AI agent's output pasted into a shell script",
  "cache-poisoning": "Restores a cache that outsider-run jobs can write",
  "outsider-can-push": "Outsider-run job can push to the repository",
  "pr-runs-on-self-hosted": "Fork pull requests run on a self-hosted runner",
  "dangerous-checkout": "Turns off actions/checkout's refusal of fork code",
  "insecure-commands": "Deprecated workflow commands switched back on",
  "hardcoded-container-credentials": "Registry password written into the workflow",
  "unpinned-image": "Container image not pinned by digest",
  "unparseable-workflow": "Workflow file could not be parsed",
  "github-env": "Writes to GITHUB_ENV in a job an outsider can start",
  "bot-conditions": "Bot check that an outsider can satisfy",
  "unsound-condition": "Condition that is always true",
  "unsound-contains": "contains() on a string matches any substring",
  "artipacked": "Uploads the checkout with its token",
  "excessive-permissions": "GITHUB_TOKEN can write everything",
  "secrets-inherit": "Reusable workflow gets every secret",
  "overprovisioned-secrets": "Every secret in one value",
  "unredacted-secrets": "Secret parsed as JSON, not masked in logs",
  "use-trusted-publishing": "Publishes with a long-lived registry token",
  "debug-enabled": "Debug logging switched on",
  "github-app": "GitHub App token broader than the job needs",
};

/** Every warning from the saved scans: high first, then by repository, file and line. */
export function warningsFrom(repos: RepoResult[]): WarningItem[] {
  return repos
    .flatMap((r) => r.checks.map((c) => ({ ...c, repo: r.repo, sha: r.sha, url: lineUrl(r.repo, r.sha, c.file, c.line) })))
    .sort((a, b) =>
      SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]
      || a.repo.localeCompare(b.repo) || a.file.localeCompare(b.file) || (a.line ?? 0) - (b.line ?? 0) || a.id.localeCompare(b.id));
}

// --- Filters ------------------------------------------------------------------------------------------------------

export interface QueueFilter {
  q: string;
  /** Routes: all, reachable or unknown. Warnings: all, high, medium or low. */
  level: string;
  /** Routes: a layer crossed (Acme) or what is reached (repositories). Warnings: a check ID. */
  kind: string;
  /** Repositories only: "owner/name". */
  repo: string;
}

export const NO_FILTER: QueueFilter = { q: "", level: "all", kind: "all", repo: "all" };

const has = (q: string, ...fields: (string | null | undefined)[]) => fields.some((f) => !!f && f.toLowerCase().includes(q));

/** The values a route's kind filter matches: its layers in Acme, what it reaches in a repository. */
export const routeKinds = (r: RouteItem): string[] => (r.kind ? [r.kind] : r.layers);

export function filterRoutes<T extends RouteItem>(items: T[], f: QueueFilter): T[] {
  const q = f.q.trim().toLowerCase();
  return items.filter((r) =>
    (f.level === "all" || r.verdict === f.level)
    && (f.kind === "all" || routeKinds(r).includes(f.kind))
    && (f.repo === "all" || r.repo === f.repo)
    && (!q || has(q, r.id, r.foothold, r.jewel, r.repo, r.kind, r.fix?.title, ...r.techniques, ...r.layers)));
}

export function filterWarnings(items: WarningItem[], f: QueueFilter): WarningItem[] {
  const q = f.q.trim().toLowerCase();
  return items.filter((w) =>
    (f.level === "all" || w.severity === f.level)
    && (f.kind === "all" || w.id === f.kind)
    && (f.repo === "all" || w.repo === f.repo)
    && (!q || has(q, w.id, w.title, w.detail, w.job, w.file, w.repo)));
}

/** The filters in words, for the top of an export: "verdict reachable, search "lambda"", or "none". */
export function describeFilter(f: QueueFilter, names: { level: string; kind: string }): string {
  const parts: string[] = [];
  if (f.level !== "all") parts.push(`${names.level} ${f.level}`);
  if (f.kind !== "all") parts.push(`${names.kind} ${f.kind}`);
  if (f.repo !== "all") parts.push(`repository ${f.repo}`);
  if (f.q.trim()) parts.push(`search "${f.q.trim()}"`);
  return parts.length ? parts.join(", ") : "none";
}

// --- Markdown -----------------------------------------------------------------------------------------------------

/** Text safe inside a Markdown table cell: a pipe would end the cell and a newline the row. */
export const mdCell = (s: string): string => s.replace(/\\/g, "\\\\").replace(/\|/g, "\\|").replace(/\s*\r?\n\s*/g, " ").trim();

/** A link inside a table cell: brackets escaped in the text; spaces, pipes and parentheses encoded in the address. */
export const mdLink = (text: string, url: string): string =>
  `[${mdCell(text).replace(/[[\]]/g, "\\$&")}](${url.replace(/[ |()]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase().padStart(2, "0")}`)})`;

const row = (cells: string[]) => `| ${cells.join(" | ")} |`;

export interface BriefMeta {
  /** The site's origin, so links in the file open the same pages: "https://foothold.pallabdas.me". */
  origin: string;
  /** "Acme example" or "Your repositories". */
  workspace: string;
  date: string;
  total: number;
  filters: string;
  /** Where the rows came from: "the live Relate store", "the committed scan". */
  source: string;
}

const LEGEND = [
  "A route is a chain of access from a foothold (someone who can get in, such as any GitHub user) to a crown jewel",
  "(production data or what a CI job holds). Each link in the chain is a hop. Reachable: every hop is backed by a",
  "file and line. Unknown: at least one hop could not be decided, so a person should check it.",
].join(" ");

/** The visible routes as a Markdown brief, in queue order, each linked to where it can be opened. */
export function routesMarkdown(rows: RankedRoute[], m: BriefMeta): string {
  const repos = rows.some((r) => r.repo);
  const head = [
    `# Risk queue: routes (${m.workspace})`,
    "",
    `Exported ${m.date} from ${m.origin}/queue. Showing ${rows.length} of ${m.total} routes. Filters: ${m.filters}. Source: ${m.source}.`,
    "",
    LEGEND,
    "",
    "Order: reachable first, then fewer hops, then crown jewels that more routes reach.",
    "",
  ];
  if (!rows.length) return [...head, "No routes match these filters.", ""].join("\n");
  const table = repos
    ? [
        row(["Rank", "Verdict", "Repository", "Foothold", "Reaches", "Kind", "Hops", "Line"]),
        row(["---:", "---", "---", "---", "---", "---", "---:", "---"]),
        ...rows.map((r) => row([
          String(r.rank), r.verdict,
          r.repo ? mdLink(shortRepo(r.repo), `${m.origin}/repos/${encodeURIComponent(shortRepo(r.repo))}`) : "",
          mdCell(r.foothold), mdCell(r.jewel), mdCell(r.kind ? KIND_LABEL[r.kind] ?? r.kind : ""), String(r.hops),
          r.source ? mdLink(`${r.source.file.replace(".github/workflows/", "")}${r.source.line ? `:${r.source.line}` : ""}`, r.source.url) : "",
        ])),
      ]
    : [
        row(["Rank", "Verdict", "Route", "Foothold", "Crown jewel", "Hops", "Layers crossed", "Technique", "Fix"]),
        row(["---:", "---", "---", "---", "---", "---:", "---", "---", "---"]),
        ...rows.map((r) => row([
          String(r.rank), r.verdict, mdLink(r.id, `${m.origin}/explore?route=${encodeURIComponent(r.id)}`),
          mdCell(r.foothold), mdCell(r.jewel), String(r.hops), mdCell(r.layers.join(", ")), mdCell(r.techniques.join("; ")),
          r.fix
            ? `${mdLink(r.fix.title, `${m.origin}/plan`)} (closes ${r.fix.closes} ${r.fix.closes === 1 ? "route" : "routes"})`
            : r.acceptedRisk ? "Accepted risk" : "No tested fix",
        ])),
      ];
  return [...head, ...table, ""].join("\n");
}

/** The visible warnings as a Markdown brief, each linked to its line on GitHub. */
export function warningsMarkdown(rows: WarningItem[], m: BriefMeta): string {
  const head = [
    `# Risk queue: warnings (${m.workspace})`,
    "",
    `Exported ${m.date} from ${m.origin}/queue. Showing ${rows.length} of ${m.total} warnings. Filters: ${m.filters}. Source: ${m.source}.`,
    "",
    "A warning is a risky line in a GitHub Actions workflow, such as a third-party action used by tag instead of a commit SHA.",
    "",
    "Order: high first, then medium, then low; within each, by repository, file and line.",
    "",
  ];
  if (!rows.length) return [...head, "No warnings match these filters.", ""].join("\n");
  return [
    ...head,
    row(["Severity", "Warning", "Check", "Repository", "Job", "Line"]),
    row(["---", "---", "---", "---", "---", "---"]),
    ...rows.map((w) => row([
      w.severity, `${mdCell(w.title)}: ${mdCell(w.detail)}`, `\`${w.id}\``, mdCell(shortRepo(w.repo)), mdCell(w.job),
      mdLink(`${w.file.replace(".github/workflows/", "")}${w.line ? `:${w.line}` : ""}`, w.url),
    ])),
    "",
  ].join("\n");
}

// --- SARIF --------------------------------------------------------------------------------------------------------

export const SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json";
const INFO_URI = "https://github.com/PDGamerSG/foothold";
const LEVEL = { high: "error", medium: "warning", low: "note" } as const;
// GitHub code scanning reads security-severity: 7.0 to 8.9 is high, 4.0 to 6.9 medium, below 4.0 low.
const SECURITY_SEVERITY = { high: "8.0", medium: "5.0", low: "2.0" } as const;
const CHECK_HELP =
  "Foothold reads a repository's GitHub Actions workflows and flags lines that let someone outside the repository run " +
  "code in a job, or that give a job more than it needs. Open the line, then pin the action to a commit SHA, add a " +
  "permissions block, or stop running untrusted code next to secrets, as the message says. Run `foothold repo " +
  "<owner/name>` for the routes these lines open.";

/** "unpinned-action" → "UnpinnedAction". */
const ruleName = (id: string) => id.split(/[^A-Za-z0-9]+/).filter(Boolean).map((w) => w[0].toUpperCase() + w.slice(1)).join("");

/** A short, stable fingerprint (FNV-1a, 32 bits, as hex), so code scanning can match a warning across uploads. */
export function fingerprint(s: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}

/**
 * The warnings as a SARIF 2.1.0 log: one run per repository (each names its repository and commit), one result per
 * warning. The rule ID is the check ID, the level follows the severity, and the location is the workflow file and line,
 * relative to the repository root, as GitHub code scanning expects. Filter to one repository for a file that
 * `github/codeql-action/upload-sarif` takes as is.
 */
export function warningsSarif(rows: WarningItem[]): string {
  const byRepo = new Map<string, WarningItem[]>();
  for (const w of rows) byRepo.set(w.repo, [...(byRepo.get(w.repo) ?? []), w]);
  const runs = [...byRepo].map(([repo, ws]) => {
    const ids = [...new Set(ws.map((w) => w.id))];
    const index = new Map(ids.map((id, i) => [id, i]));
    const rules = ids.map((id) => {
      const first = ws.find((w) => w.id === id)!;
      return {
        id,
        name: ruleName(id),
        shortDescription: { text: CHECK_LABEL[id] ?? first.title },
        fullDescription: { text: CHECK_HELP },
        help: { text: CHECK_HELP, markdown: CHECK_HELP },
        helpUri: INFO_URI,
        defaultConfiguration: { level: LEVEL[first.severity] },
        properties: {
          "security-severity": SECURITY_SEVERITY[first.severity],
          tags: ["security", "github-actions"],
          precision: first.severity === "high" ? "high" : "medium",
        },
      };
    });
    return {
      tool: { driver: { name: "Foothold", informationUri: INFO_URI, rules } },
      versionControlProvenance: [{ repositoryUri: `https://github.com/${repo}`, ...(ws[0].sha ? { revisionId: ws[0].sha } : {}) }],
      results: ws.map((w) => ({
        ruleId: w.id,
        ruleIndex: index.get(w.id)!,
        level: LEVEL[w.severity],
        message: { text: `${w.title}: ${w.detail}` },
        locations: [{
          physicalLocation: {
            artifactLocation: { uri: w.file },
            region: { startLine: w.line && w.line > 0 ? w.line : 1 },
          },
        }],
        partialFingerprints: { "footholdCheck/v1": fingerprint(`${w.repo}\u0000${w.id}\u0000${w.file}\u0000${w.job}\u0000${w.detail}`) },
        properties: { repository: repo, job: w.job, severity: w.severity, url: w.url },
      })),
    };
  });
  return `${JSON.stringify({ $schema: SARIF_SCHEMA, version: "2.1.0", runs }, null, 2)}\n`;
}
