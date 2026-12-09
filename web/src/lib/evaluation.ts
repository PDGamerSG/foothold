// The Evaluation page's data (web/public/data/evaluation.json, written by scripts/export_evaluation.py) and the
// pure helpers that turn it, and the live answers, into the page's numbers.
import type { Cell } from "./live";

export interface Answer { cypher: string; columns: string[]; rows: Cell[][] }
export interface IamCounts {
  escalations: number; found: number; unknown: number; missed: number; checks: number; clean: number; false_alarms: number;
}
export interface IamRun { run: string; found: number; of: number; unknown: number; missed: number; false_alarms: number }
export interface ModuleRun { run: string; found: number; unknown: number; missed: number }
export interface NotFound { id: string; path: string; module: string; outcome: string }
export interface OracleRow { foothold: string; jewel: string; model_dependent: boolean; oracle: number; foothold_routes: number }
export interface Incident {
  id: string; title: string; foothold: string; found: boolean; verdict?: string; route?: string[]; hops?: number;
  evidence_on_every_hop?: boolean; fixes_tested?: number; fixes_accepted?: number;
}
export interface Rehearsal {
  candidate: string; title: string; status: string; cut_names: string[]; routes_before: number; routes_after: number;
  graph_closed: string[]; rescan_closed: string[]; rolled_back: boolean; agrees: boolean; overclaims: boolean;
}
export interface ScaleRow {
  principals: number; nodes: number; relationships: number; findings: number; routes: number; scan_s: number;
  store_kb: number; path_query_ms: number; fix_one_s: number;
}
export interface EvaluationData {
  iam_vulnerable: {
    source: string; default: IamCounts; optional: IamCounts; runs: IamRun[]; module_runs: ModuleRun[]; not_found: NotFound[];
  };
  oracle: { pairs: number; oracle_routes: number; foothold_routes: number; identical: boolean; rows: OracleRow[] };
  incidents: Incident[];
  rehearsal: { unchanged: boolean; cypher: { cut: string; count: string }; fixes: Rehearsal[] };
  flat: {
    acme: { facts: Answer; routes: Answer };
    repos: { routes: Answer; repositories: number; per_repo: { repo: string; warnings: number }[]; by_check: Record<string, number> };
  };
  scale: { machine: string; rows: ScaleRow[] };
}

export async function loadEvaluation(url = "/data/evaluation.json"): Promise<EvaluationData> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Could not load the evaluation results (${res.status})`);
  return (await res.json()) as EvaluationData;
}

/** The middle value (the mean of the two middle values for an even count); null for no values. */
export function median(xs: number[]): number | null {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

/** part / whole as a whole percentage; 0 when there is no whole. */
export const percent = (part: number, whole: number): number => (whole > 0 ? Math.round((part / whole) * 100) : 0);

const num = (c: Cell | undefined): number => (typeof c === "number" ? c : Number(c ?? 0) || 0);
const str = (c: Cell | undefined): string => (c === null || c === undefined ? "" : String(c));
const list = (c: Cell | undefined): string[] => (Array.isArray(c) ? c.map(str) : []);

/** Rows as objects keyed by column name. */
export function columnsOf(a: { columns: string[]; rows: Cell[][] }): Record<string, Cell>[] {
  return a.rows.map((r) => Object.fromEntries(a.columns.map((c, i) => [c, r[i]])));
}

/** Total of the `facts` column: every attack relationship a line-by-line scanner would flag on its own. */
export const factTotal = (a: { columns: string[]; rows: Cell[][] }): number => columnsOf(a).reduce((n, r) => n + num(r.facts), 0);

export interface EdgeLoad { id: string; type: string; src: string; dst: string; routes: number }

/**
 * The fewest edges, picked greedily, that together sit on every route: each pick is the edge on the most routes not
 * yet touched (ties by id, so the answer is stable). Greedy is not always the true minimum, but never misses a route.
 */
export function greedyCover(routes: string[][]): string[] {
  let left = routes.map((r) => new Set(r)).filter((r) => r.size > 0);
  const picked: string[] = [];
  while (left.length) {
    const counts = new Map<string, number>();
    for (const r of left) for (const e of r) counts.set(e, (counts.get(e) ?? 0) + 1);
    const [best] = [...counts].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0];
    picked.push(best);
    left = left.filter((r) => !r.has(best));
  }
  return picked;
}

export interface RouteFacts {
  routes: number; pairs: number; factsOnRoutes: number;
  /** Every edge on a route, most routes first. */
  edges: EdgeLoad[];
  /** Edges that together sit on every route (greedyCover). */
  cover: EdgeLoad[];
}

/** One row per route with `foothold`, `jewel`, `edges` (ids), `types` and `names` (the route's nodes, in order). */
export function routeFacts(a: { columns: string[]; rows: Cell[][] }): RouteFacts {
  const rows = columnsOf(a);
  const load = new Map<string, EdgeLoad>();
  const routes: string[][] = [];
  for (const r of rows) {
    const ids = list(r.edges), types = list(r.types), names = list(r.names);
    routes.push(ids);
    // A route uses an edge once (the paths are acyclic), so this counts routes per edge.
    ids.forEach((id, i) => {
      const e = load.get(id) ?? { id, type: types[i] ?? "", src: names[i] ?? "", dst: names[i + 1] ?? "", routes: 0 };
      e.routes += 1;
      load.set(id, e);
    });
  }
  const edges = [...load.values()].sort((x, y) => y.routes - x.routes || (x.id < y.id ? -1 : 1));
  return {
    routes: rows.length,
    pairs: new Set(rows.map((r) => `${str(r.foothold)}\u0000${str(r.jewel)}`)).size,
    factsOnRoutes: load.size,
    edges,
    cover: greedyCover(routes).map((id) => load.get(id)!),
  };
}

/** "CAN_ESCALATE_TO" → "can escalate to". */
export const relWords = (type: string): string => type.toLowerCase().replaceAll("_", " ");

export interface RepoRow { repo: string; warnings: number; routes: number; fromAnyone: number }
export interface RepoComparison {
  rows: RepoRow[];
  warnings: number; reposWithWarnings: number; routes: number; reposWithRoutes: number; fromAnyone: number; reposFromAnyone: number;
}

/** "owner/name" → "name". */
export const shortRepo = (repo: string): string => repo.slice(repo.indexOf("/") + 1);

/**
 * Per repository: warnings from the per-line checks against routes in the graph (`repo`, `routes`, `from_anyone`
 * columns). Repositories with neither are left out. Most warnings first.
 */
export function repoComparison(perRepo: { repo: string; warnings: number }[], routes: { columns: string[]; rows: Cell[][] }): RepoComparison {
  const byRepo = new Map<string, RepoRow>();
  for (const p of perRepo) byRepo.set(p.repo, { repo: p.repo, warnings: p.warnings, routes: 0, fromAnyone: 0 });
  for (const r of columnsOf(routes)) {
    const repo = str(r.repo);
    const row = byRepo.get(repo) ?? { repo, warnings: 0, routes: 0, fromAnyone: 0 };
    row.routes += num(r.routes);
    row.fromAnyone += num(r.from_anyone);
    byRepo.set(repo, row);
  }
  const rows = [...byRepo.values()]
    .filter((r) => r.warnings || r.routes)
    .sort((a, b) => b.warnings - a.warnings || b.routes - a.routes || (a.repo < b.repo ? -1 : 1));
  const sum = (f: (r: RepoRow) => number) => rows.reduce((n, r) => n + f(r), 0);
  return {
    rows,
    warnings: sum((r) => r.warnings), reposWithWarnings: rows.filter((r) => r.warnings).length,
    routes: sum((r) => r.routes), reposWithRoutes: rows.filter((r) => r.routes).length,
    fromAnyone: sum((r) => r.fromAnyone), reposFromAnyone: rows.filter((r) => r.fromAnyone).length,
  };
}

export interface RehearsalSummary {
  total: number; agree: number; disagree: number;
  /** Deleting the fact closes a route the real edit leaves open: a cut alone would accept a fix that does not work. */
  overclaim: number;
  /** The real edit closes routes the deleted fact does not: the edit changes more than the one fact. */
  editDoesMore: number;
  rolledBack: number;
}

const minus = (a: string[], b: string[]) => a.filter((x) => !b.includes(x));

export function rehearsalSummary(fixes: Rehearsal[]): RehearsalSummary {
  const agree = fixes.filter((f) => f.agrees).length;
  return {
    total: fixes.length,
    agree,
    disagree: fixes.length - agree,
    overclaim: fixes.filter((f) => minus(f.graph_closed, f.rescan_closed).length > 0).length,
    editDoesMore: fixes.filter((f) => minus(f.rescan_closed, f.graph_closed).length > 0).length,
    rolledBack: fixes.filter((f) => f.rolled_back).length,
  };
}

export interface Disagreement {
  candidate: string; title: string; status: string; cut: string[];
  graphClosed: string[]; rescanClosed: string[];
  /** Closed by deleting the fact but not by the edit (over-claimed), and the other way round. */
  graphOnly: string[]; rescanOnly: string[];
}

/** Fixes where the cut and the rescan disagree: over-claims first, then by how many findings differ. */
export function disagreements(fixes: Rehearsal[]): Disagreement[] {
  return fixes
    .filter((f) => !f.agrees)
    .map((f) => ({
      candidate: f.candidate, title: f.title, status: f.status, cut: f.cut_names,
      graphClosed: f.graph_closed, rescanClosed: f.rescan_closed,
      graphOnly: minus(f.graph_closed, f.rescan_closed), rescanOnly: minus(f.rescan_closed, f.graph_closed),
    }))
    .sort((a, b) => b.graphOnly.length - a.graphOnly.length || (b.rescanOnly.length - a.rescanOnly.length) || (a.title < b.title ? -1 : 1));
}

/** A fix's status after the rescan, in plain words. */
export const STATUS_WORDS: Record<string, string> = {
  accepted: "Accepted",
  "breaks-intended": "Rejected: breaks an intended flow",
  "opens-paths": "Rejected: opens another route",
  partial: "Rejected: closes only some routes",
  "no-effect": "Rejected: the route stays open",
  error: "Could not be tested",
};
export const statusWords = (s: string): string => STATUS_WORDS[s] ?? s;

/** 2.1 → "2.1 s", 73.9 → "74 s", 2005.1 → "33 min", 7200 → "2.0 h". */
export function formatSeconds(s: number): string {
  if (s < 10) return `${s.toFixed(1)} s`;
  if (s < 90) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${(s / 3600).toFixed(1)} h`;
}

export interface BenchQuery { name: string; question: string; cypher: string; params: Record<string, unknown> }
export interface BenchRow { name: string; question: string; server: number[]; roundTrip: number[]; error: string | null }
export interface BenchProgress { query: number; queries: number; run: number; runs: number }

/**
 * Run each query `runs` times, one at a time, and record the server's time (`ms` from the answer) and the round trip.
 * A query that fails stops its own runs and keeps the error; the others go on. Stops early when `signal` aborts.
 */
export async function runBenchmark(
  queries: BenchQuery[], runs: number, ask: (q: BenchQuery) => Promise<{ ms: number | null }>,
  { onProgress, signal, now = () => performance.now() }: { onProgress?: (p: BenchProgress, rows: BenchRow[]) => void; signal?: AbortSignal; now?: () => number } = {},
): Promise<BenchRow[]> {
  const rows: BenchRow[] = queries.map((q) => ({ name: q.name, question: q.question, server: [], roundTrip: [], error: null }));
  for (let i = 0; i < queries.length; i++) {
    for (let run = 1; run <= runs; run++) {
      if (signal?.aborted) return rows;
      onProgress?.({ query: i + 1, queries: queries.length, run, runs }, rows);
      const start = now();
      try {
        const { ms } = await ask(queries[i]);
        rows[i].roundTrip.push(now() - start);
        if (ms !== null) rows[i].server.push(ms);
      } catch (e) {
        if (signal?.aborted) return rows;
        rows[i].error = e instanceof Error ? e.message : String(e);
        break;
      }
    }
  }
  return rows;
}

export interface BenchStat { name: string; question: string; runs: number; server: number | null; roundTrip: number | null; error: string | null }

/** Medians per query, in the order run. */
export const benchStats = (rows: BenchRow[]): BenchStat[] =>
  rows.map((r) => ({ name: r.name, question: r.question, runs: r.roundTrip.length, server: median(r.server), roundTrip: median(r.roundTrip), error: r.error }));
