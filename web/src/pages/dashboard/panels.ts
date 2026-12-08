// The dashboard's panels: each is one Cypher statement run live on the hosted store, with the committed scan's
// answer as the fallback. Named queries reuse the catalog's own text (foothold query --list, exported in acme.json),
// so the dashboard, the Queries page and the CLI cannot disagree.
import type { Cell } from "@/lib/live";
import type { SiteData } from "@/lib/types";

export interface Fallback { columns: string[]; rows: Cell[][] }

export const OVERVIEW_CYPHER = `RETURN
  COUNT { MATCH (n) } AS nodes,
  COUNT { MATCH ()-[r]->() } AS relationships,
  COUNT { MATCH (f:Finding) } AS routes,
  COUNT { MATCH (f:Finding {verdict: 'reachable'}) } AS reachable,
  COUNT { MATCH (f:Finding {verdict: 'unknown'}) } AS unknown,
  COUNT { MATCH (x:Fix) } AS fixes_tested,
  COUNT { MATCH (x:Fix {status: 'accepted'}) } AS fixes_accepted,
  COUNT { MATCH (i:IntendedFlow) } AS flows,
  COUNT { MATCH (e:Evidence) } AS evidence`;

/** The overview's answer from the committed scan, in the live query's column order. */
export function overviewFallback(data: SiteData): Fallback {
  const fixes = data.findings.flatMap((f) => f.fixes);
  return {
    columns: ["nodes", "relationships", "routes", "reachable", "unknown", "fixes_tested", "fixes_accepted", "flows", "evidence"],
    rows: [[
      null, null, data.stats.routes, data.stats.reachable, data.stats.unknown,
      fixes.length, fixes.filter((x) => x.status === "accepted").length, data.stats.flows, Object.keys(data.evidence).length,
    ]],
  };
}

export const MATRIX_CYPHER = `MATCH (f:Finding)-[:STARTS_AT]->(s)
MATCH (f)-[:REACHES]->(t)
RETURN s.name AS foothold, t.name AS crown_jewel, f.verdict AS verdict, f.key AS id, f.hop_count AS hops
ORDER BY foothold, crown_jewel`;

export function matrixFallback(data: SiteData): Fallback {
  return {
    columns: ["foothold", "crown_jewel", "verdict", "id", "hops"],
    rows: data.findings.map((f) => [f.foothold.name, f.jewel.name, f.verdict, f.id, f.hops.length]),
  };
}

export const FLOWS_CYPHER = `MATCH (i:IntendedFlow)
RETURN i.key AS flow, i.verdict AS verdict, i.description AS description,
       COUNT { (x:Fix)-[:BREAKS]->(i) } AS fixes_that_break_it
ORDER BY fixes_that_break_it DESC, flow`;

export function flowsFallback(data: SiteData): Fallback {
  const breaks = (id: string) => data.findings.flatMap((f) => f.fixes).filter((x) => x.broken_flows?.includes(id)).length;
  return {
    columns: ["flow", "verdict", "description", "fixes_that_break_it"],
    rows: data.flows.map((f) => [f.id, f.verdict, f.description, breaks(f.id)]),
  };
}

/** A named query from the catalog, by name, with its committed answer as the fallback. */
export function named(data: SiteData, name: string) {
  const q = data.queries.find((x) => x.name === name);
  return q ? { name: q.name, question: q.question, cypher: q.cypher, params: q.params, fallback: { columns: q.columns, rows: q.rows } } : null;
}

/** Footholds and crown jewels for the panels that take a parameter, by graph key. */
export function pickers(data: SiteData) {
  const uniq = <T extends { key: string }>(xs: T[]) => [...new Map(xs.map((x) => [x.key, x])).values()];
  return {
    footholds: uniq(data.findings.map((f) => f.foothold)).sort((a, b) => a.name.localeCompare(b.name)),
    jewels: uniq(data.findings.map((f) => f.jewel)).sort((a, b) => a.name.localeCompare(b.name)),
  };
}

/** Rows as objects keyed by column, for panels that read cells by name. */
export const asObjects = (columns: string[], rows: Cell[][]): Record<string, Cell>[] =>
  rows.map((r) => Object.fromEntries(columns.map((c, i) => [c, r[i]])));
