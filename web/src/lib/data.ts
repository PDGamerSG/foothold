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
