// The Acme briefing's sections: one read-only Cypher statement each, the committed scan's answer in the same columns
// as the fallback, and the rows turned into briefing lines. The page draws these rows; the Markdown file reads the
// same lines, so the two cannot disagree.
import { acmeEvidenceUrl, nodeHref, type BriefItem, type BriefLink } from "@/lib/briefing";
import type { Cell } from "@/lib/live";
import type { Finding, SiteData } from "@/lib/types";
import { plural } from "@/lib/words";
import type { Fallback } from "@/pages/dashboard/panels";

export type Row = Record<string, Cell>;

export const num = (c: Cell | undefined): number => (typeof c === "number" ? c : Number(c ?? 0) || 0);
export const str = (c: Cell | undefined): string => (c === null || c === undefined ? "" : String(c));
export const strs = (c: Cell | undefined): string[] => (Array.isArray(c) ? c.map((x) => str(x)) : c === null || c === undefined || c === "" ? [] : [str(c)]);

/** Evidence cells come back as [file, line] or [file, line, excerpt] lists. */
export function evidenceList(c: Cell | undefined): { file: string; line: number; excerpt: string }[] {
  if (!Array.isArray(c)) return [];
  return c.filter(Array.isArray).map((e) => {
    const a = e as Cell[];
    return { file: str(a[0]), line: num(a[1]), excerpt: str(a[2]) };
  });
}

const evidenceLinks = (c: Cell | undefined): BriefLink[] =>
  evidenceList(c).map((e) => ({ text: `${e.file}:${e.line}`, href: acmeEvidenceUrl(e.file, e.line) }));

const reachableCount = (fs: Finding[]) => fs.filter((f) => f.verdict === "reachable").length;
const fixesFor = (data: SiteData, candidate: string) => data.findings.flatMap((f) => f.fixes).filter((x) => x.candidate === candidate);

// --- 1. Headline ------------------------------------------------------------------------------------------------

export const HEADLINE_CYPHER = `MATCH (f:Finding)
RETURN count(f) AS routes,
       COUNT { MATCH (:Finding)-[:STARTS_AT]->(s:Identity) RETURN DISTINCT s } AS footholds,
       COUNT { MATCH (:Finding)-[:REACHES]->(t:Resource) RETURN DISTINCT t } AS crown_jewels,
       sum(CASE WHEN f.verdict = 'reachable' THEN 1 ELSE 0 END) AS reachable,
       sum(CASE WHEN f.verdict = 'unknown' THEN 1 ELSE 0 END) AS unknown,
       COUNT { MATCH (:Plan)-[:CLOSES]->(c:Finding) RETURN DISTINCT c } AS closed_by_plan,
       COUNT { MATCH (:Plan)-[:INCLUDES]->(x:Fix) RETURN DISTINCT x } AS plan_fixes,
       COUNT { MATCH (:Exception)-[:ACCEPTS]->(a:Finding) RETURN DISTINCT a } AS accepted`;

export interface Headline {
  routes: number; footholds: number; jewels: number; reachable: number; unknown: number;
  closed: number; planFixes: number; accepted: number;
}

export function headlineFallback(data: SiteData): Fallback {
  const fs = data.findings;
  return {
    columns: ["routes", "footholds", "crown_jewels", "reachable", "unknown", "closed_by_plan", "plan_fixes", "accepted"],
    rows: [[
      fs.length, new Set(fs.map((f) => f.foothold.key)).size, new Set(fs.map((f) => f.jewel.key)).size,
      reachableCount(fs), fs.filter((f) => f.verdict === "unknown").length,
      data.plan?.closed.length ?? 0, data.plan?.steps.length ?? 0, fs.filter((f) => f.exception).length,
    ]],
  };
}

export function headlineFrom(rows: Row[]): Headline | null {
  const o = rows[0];
  if (!o) return null;
  return {
    routes: num(o.routes), footholds: num(o.footholds), jewels: num(o.crown_jewels), reachable: num(o.reachable),
    unknown: num(o.unknown), closed: num(o.closed_by_plan), planFixes: num(o.plan_fixes), accepted: num(o.accepted),
  };
}

/** "13 routes from 7 footholds reach 2 crown jewels; 12 are reachable now, 1 unknown." */
export function headlineSentence(h: { routes: number; footholds: number; jewels: number; reachable: number; unknown: number }, where = ""): string {
  if (!h.routes) return `No route from a foothold reaches a crown jewel${where}.`;
  return `${h.routes} ${plural(h.routes, "route")} from ${h.footholds} ${plural(h.footholds, "foothold")} ` +
    `${h.routes === 1 ? "reaches" : "reach"} ${h.jewels} ${plural(h.jewels, "crown jewel")}${where}; ` +
    `${h.reachable} ${h.reachable === 1 ? "is" : "are"} reachable now, ${h.unknown} unknown.`;
}

/** What the fix plan does about the headline, and what is left on purpose. */
export function headlineFollow(h: Headline): string {
  const parts: string[] = [];
  if (h.planFixes) {
    parts.push(`The fix plan closes ${h.closed} of them with ${h.planFixes} ${plural(h.planFixes, "change")}.`);
  } else if (h.routes) {
    parts.push("There is no fix plan in this graph yet.");
  }
  if (h.accepted) parts.push(`${h.accepted} ${h.accepted === 1 ? "route is" : "routes are"} accepted as a known risk, with a written reason and an expiry date.`);
  return parts.join(" ");
}

// --- 2. Crown jewels at risk ------------------------------------------------------------------------------------

export const JEWELS_CYPHER = `MATCH (s:Identity)<-[:STARTS_AT]-(f:Finding)-[:REACHES]->(t:Resource)
WITH t, count(f) AS routes, sum(CASE WHEN f.verdict = 'reachable' THEN 1 ELSE 0 END) AS reachable,
     min(f.hop_count) AS shortest_hops, collect(DISTINCT s.name) AS footholds
RETURN t.name AS crown_jewel, t.key AS key, routes, reachable, shortest_hops, footholds
ORDER BY routes DESC, crown_jewel`;

export interface JewelRow { name: string; key: string; routes: number; reachable: number; shortest: number; footholds: string[] }

export function jewelsFallback(data: SiteData): Fallback {
  const by = new Map<string, Finding[]>();
  data.findings.forEach((f) => by.set(f.jewel.key, [...(by.get(f.jewel.key) ?? []), f]));
  const rows = [...by.values()].map((fs) => [
    fs[0].jewel.name, fs[0].jewel.key, fs.length, reachableCount(fs), Math.min(...fs.map((f) => f.hops.length)),
    [...new Set(fs.map((f) => f.foothold.name))],
  ] as Cell[]);
  rows.sort((a, b) => num(b[2]) - num(a[2]) || str(a[0]).localeCompare(str(b[0])));
  return { columns: ["crown_jewel", "key", "routes", "reachable", "shortest_hops", "footholds"], rows };
}

export const jewelsFrom = (rows: Row[]): JewelRow[] => rows.map((o) => ({
  name: str(o.crown_jewel), key: str(o.key), routes: num(o.routes), reachable: num(o.reachable),
  shortest: num(o.shortest_hops), footholds: strs(o.footholds),
}));

export const jewelItems = (rows: JewelRow[]): BriefItem[] => rows.map((j) => ({
  text: j.name, href: nodeHref(j.key),
  detail: `${j.routes} ${plural(j.routes, "route")} (${j.reachable} reachable now), the shortest ${j.shortest} ${plural(j.shortest, "hop")}. ` +
    `Reached from ${j.footholds.length} ${plural(j.footholds.length, "foothold")}: ${j.footholds.join(", ")}.`,
}));

// --- 3. Footholds that reach the most ---------------------------------------------------------------------------

export const EXPOSURE_CYPHER = `MATCH (s:Identity)<-[:STARTS_AT]-(f:Finding)-[:REACHES]->(t:Resource)
WITH s, count(f) AS routes, sum(CASE WHEN f.verdict = 'reachable' THEN 1 ELSE 0 END) AS reachable,
     min(f.hop_count) AS shortest_hops, collect(DISTINCT t.name) AS crown_jewels,
     sum(CASE WHEN EXISTS { (:Plan)-[:CLOSES]->(f) } THEN 1 ELSE 0 END) AS closed_by_plan,
     sum(CASE WHEN EXISTS { (:Exception)-[:ACCEPTS]->(f) } THEN 1 ELSE 0 END) AS accepted
RETURN s.name AS foothold, s.key AS key, routes, reachable, shortest_hops, crown_jewels, closed_by_plan, accepted
ORDER BY size(crown_jewels) DESC, routes DESC, shortest_hops, foothold`;

export interface FootholdRow {
  name: string; key: string; routes: number; reachable: number; shortest: number; jewels: string[]; closed: number; accepted: number;
}

export function exposureFallback(data: SiteData): Fallback {
  const closed = new Set(data.plan?.closed ?? []);
  const by = new Map<string, Finding[]>();
  data.findings.forEach((f) => by.set(f.foothold.key, [...(by.get(f.foothold.key) ?? []), f]));
  const rows = [...by.values()].map((fs) => [
    fs[0].foothold.name, fs[0].foothold.key, fs.length, reachableCount(fs), Math.min(...fs.map((f) => f.hops.length)),
    [...new Set(fs.map((f) => f.jewel.name))], fs.filter((f) => closed.has(f.id)).length, fs.filter((f) => f.exception).length,
  ] as Cell[]);
  rows.sort((a, b) => strs(b[5]).length - strs(a[5]).length || num(b[2]) - num(a[2]) || num(a[4]) - num(b[4]) || str(a[0]).localeCompare(str(b[0])));
  return { columns: ["foothold", "key", "routes", "reachable", "shortest_hops", "crown_jewels", "closed_by_plan", "accepted"], rows };
}

export const exposureFrom = (rows: Row[]): FootholdRow[] => rows.map((o) => ({
  name: str(o.foothold), key: str(o.key), routes: num(o.routes), reachable: num(o.reachable), shortest: num(o.shortest_hops),
  jewels: strs(o.crown_jewels), closed: num(o.closed_by_plan), accepted: num(o.accepted),
}));

/** What the plan does for one foothold's routes, in words. */
export function footholdOutcome(f: FootholdRow): string {
  if (f.closed >= f.routes) return f.routes === 1 ? "The fix plan closes it." : "The fix plan closes all of them.";
  const open = f.routes - f.closed - f.accepted;
  const parts = [f.closed ? `The fix plan closes ${f.closed}.` : "The fix plan does not close any."];
  if (f.accepted) parts.push(`${f.accepted} ${f.accepted === 1 ? "is" : "are"} accepted as a known risk.`);
  if (open > 0) parts.push(`${open} still open.`);
  return parts.join(" ");
}

export const exposureItems = (rows: FootholdRow[]): BriefItem[] => rows.map((f) => ({
  text: f.name, href: nodeHref(f.key),
  detail: `${f.routes} ${plural(f.routes, "route")} to ${f.jewels.length} ${plural(f.jewels.length, "crown jewel")} (${f.jewels.join(", ")}), ` +
    `the shortest ${f.shortest} ${plural(f.shortest, "hop")}. ${footholdOutcome(f)}`,
}));

// --- 4. Fix these first -----------------------------------------------------------------------------------------

export const FIXES_CYPHER = `MATCH (p:Plan)-[:INCLUDES]->(x:Fix)
WITH p, x, [i IN range(0, size(p.steps) - 1) WHERE p.steps[i] = x.candidate] AS at
RETURN coalesce(at[0] + 1, size(p.steps) + 1) AS step, x.title AS fix, x.candidate AS candidate,
       COUNT { (x)-[:CLOSES]->(:Finding) } AS routes_closed,
       COUNT { (x)-[:BREAKS]->(:IntendedFlow) } AS flows_broken,
       x.lines_changed AS lines_changed,
       COLLECT { MATCH (x)-[:EDITS]->(s:SourceFile) RETURN s.key } AS files
ORDER BY step`;

export interface FixRow { step: number; title: string; candidate: string; closed: number; broken: number; lines: number; files: string[] }

/** The files a unified diff changes. */
export const diffFiles = (diff: string | null | undefined): string[] =>
  [...new Set([...(diff ?? "").matchAll(/^\+\+\+ b\/(.+)$/gm)].map((m) => m[1].trim()))];

export function fixesFallback(data: SiteData): Fallback {
  const rows = (data.plan?.steps ?? []).map((s) => {
    const tested = fixesFor(data, s.candidate);
    const closed = data.remediations.find((r) => r.candidate === s.candidate)?.closed.length
      ?? new Set(tested.flatMap((x) => x.also_closed ?? [])).size;
    return [
      s.order, s.title, s.candidate, closed, new Set(tested.flatMap((x) => x.broken_flows ?? [])).size, s.lines_changed,
      [...new Set(tested.flatMap((x) => diffFiles(x.diff)))],
    ] as Cell[];
  });
  return { columns: ["step", "fix", "candidate", "routes_closed", "flows_broken", "lines_changed", "files"], rows };
}

export const fixesFrom = (rows: Row[]): FixRow[] => rows.map((o) => ({
  step: num(o.step), title: str(o.fix), candidate: str(o.candidate), closed: num(o.routes_closed),
  broken: num(o.flows_broken), lines: num(o.lines_changed), files: strs(o.files),
}));

export const fixItems = (rows: FixRow[]): BriefItem[] => rows.map((x) => ({
  text: x.title,
  detail: `closes ${x.closed} ${plural(x.closed, "route")}, breaks ${x.broken} intended ${plural(x.broken, "flow")}, ${x.lines} ${plural(x.lines, "line")} changed.`,
  evidence: x.files.map((f) => ({ text: f, href: acmeEvidenceUrl(f) })), evidenceLabel: "Edits",
}));

// --- 5. Where routes converge -----------------------------------------------------------------------------------

export const CHOKE_CYPHER = `MATCH (f:Finding)-[:STEP]->(n)
WHERE NOT EXISTS { (f)-[:STARTS_AT]->(n) } AND NOT EXISTS { (f)-[:REACHES]->(n) }
WITH n, count(DISTINCT f) AS routes
RETURN labels(n)[0] AS kind, coalesce(n.name, n.key) AS node, n.key AS key, routes,
       COUNT { MATCH (:Finding) } AS total
ORDER BY routes DESC, node LIMIT 6`;

export interface ChokeRow { kind: string; name: string; key: string; routes: number; total: number }

const KIND_WORDS: Record<string, string> = {
  Principal: "cloud identity", Job: "CI job", Credential: "credential", Identity: "person or machine", Agent: "agent",
  McpServer: "MCP server", Resource: "cloud resource",
};
export const kindWord = (kind: string) => KIND_WORDS[kind] ?? kind.toLowerCase();

export function chokeFallback(data: SiteData): Fallback {
  const by = new Map<string, { kind: string; name: string; routes: number }>();
  for (const f of data.findings) {
    const seen = new Map(f.hops.flatMap((h) => [h.src, h.dst]).map((n) => [n.key, n]));
    seen.delete(f.foothold.key);
    seen.delete(f.jewel.key);
    for (const n of seen.values()) {
      const c = by.get(n.key) ?? { kind: n.label, name: n.name, routes: 0 };
      c.routes += 1;
      by.set(n.key, c);
    }
  }
  const rows = [...by.entries()]
    .sort(([, a], [, b]) => b.routes - a.routes || a.name.localeCompare(b.name))
    .slice(0, 6)
    .map(([key, c]) => [c.kind, c.name, key, c.routes, data.findings.length] as Cell[]);
  return { columns: ["kind", "node", "key", "routes", "total"], rows };
}

export const chokeFrom = (rows: Row[]): ChokeRow[] => rows.map((o) => ({
  kind: str(o.kind), name: str(o.node), key: str(o.key), routes: num(o.routes), total: num(o.total),
}));

export const chokeItems = (rows: ChokeRow[]): BriefItem[] => rows.map((c) => ({
  text: c.name, href: nodeHref(c.key),
  detail: `${c.kind ? `a ${kindWord(c.kind)}; ` : ""}${c.routes} of ${c.total} ${plural(c.total, "route")} pass through it.`,
}));

// --- 6. What must keep working ----------------------------------------------------------------------------------

export const FLOWS_CYPHER = `MATCH (i:IntendedFlow)
RETURN i.key AS flow, i.description AS description, i.verdict AS verdict,
       COUNT { (:Plan)-[:INCLUDES]->(:Fix)-[:BREAKS]->(i) } AS broken_by_plan,
       COUNT { (:Fix)-[:BREAKS]->(i) } AS fixes_that_break_it,
       COLLECT { MATCH (i)-[:EVIDENCED_BY]->(e:Evidence) RETURN [e.file, e.line] } AS evidence
ORDER BY broken_by_plan DESC, fixes_that_break_it DESC, flow`;

export interface FlowRow { id: string; description: string; verdict: string; brokenByPlan: number; breakers: number; evidence: BriefLink[] }

export function flowsFallback(data: SiteData): Fallback {
  const planBroken = new Set(data.plan?.broken_flows ?? []);
  const fixes = data.findings.flatMap((f) => f.fixes);
  const breakers = (id: string) => new Set(fixes.filter((x) => x.broken_flows?.includes(id)).map((x) => x.candidate)).size;
  const rows = data.flows.map((f) => {
    const e = f.evidence ? data.evidence[f.evidence] : undefined;
    return [f.id, f.description, f.verdict, planBroken.has(f.id) ? 1 : 0, breakers(f.id), e ? [[e.file, e.line]] : []] as Cell[];
  });
  rows.sort((a, b) => num(b[3]) - num(a[3]) || num(b[4]) - num(a[4]) || str(a[0]).localeCompare(str(b[0])));
  return { columns: ["flow", "description", "verdict", "broken_by_plan", "fixes_that_break_it", "evidence"], rows };
}

export const flowsFrom = (rows: Row[]): FlowRow[] => rows.map((o) => ({
  id: str(o.flow), description: str(o.description), verdict: str(o.verdict), brokenByPlan: num(o.broken_by_plan),
  breakers: num(o.fixes_that_break_it), evidence: evidenceLinks(o.evidence),
}));

/** How many tested fixes were turned down because they break this flow, in words; empty when none. */
export const flowRejected = (f: FlowRow): string =>
  f.breakers ? `${f.breakers} tested ${plural(f.breakers, "fix was", "fixes were")} rejected because ${f.breakers === 1 ? "it breaks" : "they break"} it.` : "";

/** Whether the flow still works after the plan, and how many tested fixes were turned down for breaking it. */
export function flowOutcome(f: FlowRow): string {
  const now = f.brokenByPlan ? "The fix plan breaks it." : f.verdict === "unknown" ? "The scan could not confirm it works today." : "Still works after the fix plan.";
  return f.breakers ? `${now} ${flowRejected(f)}` : now;
}

export const flowItems = (rows: FlowRow[]): BriefItem[] => rows.map((f) => ({
  text: (f.description || f.id).replace(/\.$/, ""), detail: `${flowOutcome(f)} (${f.id})`, evidence: f.evidence,
}));

// --- 7. Read next: the route to walk first ----------------------------------------------------------------------

/**
 * The route to read first: not accepted as a risk, reachable before unknown, the fewest hops, then from the foothold
 * with the most routes (the widest door), then by id so the choice is stable.
 */
export const TOP_ROUTE_CYPHER = `MATCH (s:Identity)<-[:STARTS_AT]-(f:Finding)-[:REACHES]->(t:Resource)
WHERE NOT EXISTS { (:Exception)-[:ACCEPTS]->(f) }
WITH f, s, t, COUNT { (:Finding)-[:STARTS_AT]->(s) } AS from_same
RETURN f.key AS id, s.name AS foothold, t.name AS crown_jewel, f.verdict AS verdict, f.hop_count AS hops,
       f.path_json AS path_json,
       COLLECT { MATCH (f)-[:CITES]->(e:Evidence) RETURN [e.file, e.line, e.excerpt] ORDER BY e.file, e.line } AS evidence
ORDER BY f.verdict = 'reachable' DESC, hops, from_same DESC, id LIMIT 1`;

export interface TopRoute {
  id: string; foothold: string; jewel: string; verdict: string; hops: number; path: string[];
  evidence: { file: string; line: number; excerpt: string }[];
}

/** The node names along a route, in order, from the stored path JSON. */
export function pathNames(pathJson: string): string[] {
  try {
    const hops = JSON.parse(pathJson) as { src?: { name?: string }; dst?: { name?: string } }[];
    if (!Array.isArray(hops) || !hops.length) return [];
    return [hops[0].src?.name ?? "?", ...hops.map((h) => h.dst?.name ?? "?")];
  } catch {
    return [];
  }
}

export function topRouteFallback(data: SiteData): Fallback {
  const count = new Map<string, number>();
  data.findings.forEach((f) => count.set(f.foothold.key, (count.get(f.foothold.key) ?? 0) + 1));
  const f = data.findings
    .filter((x) => !x.exception)
    .sort((a, b) => Number(b.verdict === "reachable") - Number(a.verdict === "reachable") || a.hops.length - b.hops.length
      || (count.get(b.foothold.key) ?? 0) - (count.get(a.foothold.key) ?? 0) || a.id.localeCompare(b.id))[0];
  const columns = ["id", "foothold", "crown_jewel", "verdict", "hops", "path_json", "evidence"];
  if (!f) return { columns, rows: [] };
  const ev = [...new Set(f.hops.flatMap((h) => h.evidence))].map((k) => data.evidence[k]).filter(Boolean)
    .sort((a, b) => a.file.localeCompare(b.file) || a.line - b.line)
    .map((e) => [e.file, e.line, e.excerpt]);
  return { columns, rows: [[f.id, f.foothold.name, f.jewel.name, f.verdict, f.hops.length, JSON.stringify(f.hops.map((h) => ({ src: h.src, dst: h.dst }))), ev]] };
}

export function topRouteFrom(rows: Row[]): TopRoute | null {
  const o = rows[0];
  if (!o) return null;
  return {
    id: str(o.id), foothold: str(o.foothold), jewel: str(o.crown_jewel), verdict: str(o.verdict), hops: num(o.hops),
    path: pathNames(str(o.path_json)), evidence: evidenceList(o.evidence),
  };
}

export const routeLine = (r: TopRoute) => (r.path.length ? r.path.join(" → ") : `${r.foothold} → … → ${r.jewel}`);

export function readNextItems(top: TopRoute | null): BriefItem[] {
  const items: BriefItem[] = [];
  if (top) {
    items.push({
      text: "Walk the first route in the explorer", href: `/explore?route=${encodeURIComponent(top.id)}`,
      detail: `${routeLine(top)}. ${top.verdict === "reachable" ? "Reachable" : "Unknown"}, ${top.hops} ${plural(top.hops, "hop")} (${top.id}).`,
      evidence: top.evidence.map((e) => ({ text: `${e.file}:${e.line}`, href: acmeEvidenceUrl(e.file, e.line) })),
    });
  }
  items.push(
    { text: "Try a pull request", href: "/try", detail: "change a workflow or a policy and see which routes it opens or closes before it merges." },
    { text: "Risk queue", href: "/queue", detail: "every open route, ranked, so you can work down the list." },
    { text: "Fix plan", href: "/plan", detail: "the patch behind the fixes above and how each one was checked." },
  );
  return items;
}
