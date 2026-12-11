export type Layer = "identity" | "agent" | "ci" | "cloud" | "data";
export type Verdict = "reachable" | "unknown" | "unreachable";

export interface NodeRef { key: string; name: string; label: string; layer: Layer }
export interface Attack { id: string; name: string }
export interface Hop {
  id: string; type: string; verb: string; src: NodeRef; dst: NodeRef; verdict: Verdict;
  technique: string | null; technique_name: string | null; detail: string;
  evidence: string[]; attack: Attack[];
}
export interface Fix {
  candidate: string; title: string; rationale: string | null; status: string; summary: string | null;
  best: boolean | null; chosen: boolean | null; diff: string | null; lines_changed: number | null;
  routes_before: number | null; routes_after: number | null; also_closed: string[] | null;
  broken_flows: string[] | null; needs: string[] | null; error: string | null; hop: string | null;
}
export interface Exception { state: string; expires: string; reason: string; approved_by: string }
export interface Finding {
  id: string; verdict: Verdict; foothold: NodeRef; jewel: NodeRef; layers: string[];
  model_dependent: boolean; alternatives: number; hops: Hop[]; fixes: Fix[];
  decision: unknown; exception: Exception | null;
}
export interface Evidence { key: string; file: string; line: number; excerpt: string }
export interface GraphNode {
  key: string; label: string; name: string; layer: Layer; routes: number; foothold: boolean; crown_jewel: boolean;
}
export interface GraphEdge { id: string; src: string; dst: string; type: string; verb: string; verdict: Verdict }
export interface PlanStep { order: number; candidate: string; title: string; needs: string[] | null; lines_changed: number }
export interface Plan {
  steps: PlanStep[]; closed: string[]; remaining: string[]; uncovered: string[]; broken_flows: string[];
  opened: string[]; verified: boolean; lines_changed: number; patch: string;
}
export interface Flow { id: string; verdict: Verdict; via: string; description: string; evidence: string | null }
export interface QueryResult {
  name: string; question: string; cypher: string; params: Record<string, string>;
  columns: string[]; rows: (string | number)[][]; total: number;
}
export interface Stats {
  /** Attack paths: one per (foothold, crown jewel) pair. all_routes counts every route. */
  routes: number; all_routes?: number; reachable: number; unknown: number; closed_by_plan: number; plan_patches: number;
  lines_changed: number; flows: number; flows_broken: number; nodes: number; edges: number;
}
export interface PrRow { kind: "opened" | "changed" | "closed"; id: string; foothold: string; jewel: string; verdict: Verdict; route: string[]; reasons: string[] }
export interface PrExample { opened: number; closed: number; changed: number; unchanged: number; broken_flows: string[]; rows: PrRow[] }
export interface Remediation { id: string; title: string; source_finding: string; candidate: string; lines_changed: number; closed: string[]; needs: string[] }
export interface SiteData {
  scan: Record<string, unknown> & { scanned_at?: string; input?: string };
  findings: Finding[]; remediations: Remediation[]; plan: Plan | null; flows: Flow[];
  evidence: Record<string, Evidence>;
  graph: { layers: Layer[]; nodes: GraphNode[]; edges: GraphEdge[] };
  queries: QueryResult[]; history: unknown; stats: Stats; pr_example: PrExample | null;
}
