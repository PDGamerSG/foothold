import type { Finding, Fix, NodeRef, SiteData } from "./types";

export interface JewelGroup { jewel: NodeRef; findings: Finding[] }

const VERDICT_ORDER = { reachable: 0, unknown: 1, unreachable: 2 } as const;

export async function loadSiteData(url = "/data/acme.json"): Promise<SiteData> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Could not load ${url} (${res.status})`);
  return (await res.json()) as SiteData;
}

export function groupByJewel(findings: Finding[]): JewelGroup[] {
  const map = new Map<string, JewelGroup>();
  for (const f of findings) {
    const g = map.get(f.jewel.key) ?? { jewel: f.jewel, findings: [] };
    g.findings.push(f);
    map.set(f.jewel.key, g);
  }
  const groups = [...map.values()];
  for (const g of groups) {
    g.findings.sort(
      (a, b) => VERDICT_ORDER[a.verdict] - VERDICT_ORDER[b.verdict] || a.hops.length - b.hops.length || a.id.localeCompare(b.id),
    );
  }
  return groups.sort((a, b) => b.findings.length - a.findings.length || a.jewel.name.localeCompare(b.jewel.name));
}

export const bestFix = (f: Finding): Fix | undefined => f.fixes.find((x) => x.best);
export const closesCount = (fix: Fix): number => 1 + (fix.also_closed?.length ?? 0);
export const routeKeys = (f: Finding): string[] => [f.hops[0].src.key, ...f.hops.map((h) => h.dst.key)];
export const findingById = (data: SiteData, id: string) => data.findings.find((f) => f.id === id);

/** The scanned organisation's display name, from the scan input ("acme" → "Acme"). */
export const orgName = (data: SiteData): string => {
  const s = String(data.scan.input ?? "");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

/** The pitch the best tested fix cuts: its index in f.hops and the hop id. A combined fix names
 *  several hops (comma-separated); the cut falls on the first of them on this route. */
export function cutOf(f: Finding): { fix: Fix; index: number; edge: string } | null {
  const fix = bestFix(f);
  if (!fix?.hop) return null;
  const ids = fix.hop.split(",");
  const index = f.hops.findIndex((h) => ids.includes(h.id));
  return index < 0 ? null : { fix, index, edge: f.hops[index].id };
}

/** The hops of a route drawn in chalk, never rope orange: every hop of an unknown route, else the hops whose own
 *  verdict is unknown. `isChalk` says whether the route as a whole (its holds, its list marker) is chalk. */
export const isChalk = (f: Finding): boolean => f.verdict === "unknown";
export const chalkHops = (f: Finding): Set<string> =>
  new Set(f.hops.filter((h) => isChalk(f) || h.verdict === "unknown").map((h) => h.id));

/** The routes (findings) that pass through a hold: its key is on the route, foothold to crown jewel.
 *  The node filter, the hold card and every "routes pass here" count use this, so they cannot disagree. */
export const findingsThrough = (findings: Finding[], key: string): Finding[] =>
  findings.filter((f) => routeKeys(f).includes(key));

/** Choke-point rank per hold, by how many routes pass through it (1 = most; ties share a rank).
 *  Only a route's interior holds count, as in the choke-points query: footholds start routes and
 *  crown jewels end them. Holds that no route passes through get no rank. */
export function chokeRanks(findings: Finding[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const f of findings) {
    for (const k of new Set(routeKeys(f).slice(1, -1))) counts.set(k, (counts.get(k) ?? 0) + 1);
  }
  const values = [...counts.values()];
  return new Map([...counts].map(([k, n]) => [k, 1 + values.filter((v) => v > n).length] as const));
}
