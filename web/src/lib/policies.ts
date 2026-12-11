// Guardrail policies (web/public/data/policies.json, written by scripts/export_policies.py): each is one read-only
// Cypher statement whose rows are violations, the same ones `foothold check` runs in CI and over MCP.
import type { Cell } from "./live";

export type Severity = "high" | "medium" | "low";
export interface Policy {
  id: string; title: string; severity: Severity; why: string; refs: string[]; source: string; cypher: string;
  status: "pass" | "fail" | "not-applicable" | "error";
  fallback: { columns: string[]; rows: Cell[][] };
}
export interface PolicyData { store: string; policies: Policy[] }

export async function loadPolicies(url = "/data/policies.json"): Promise<PolicyData> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`policies.json: ${res.status}`);
  return (await res.json()) as PolicyData;
}

export interface Violation { subject: string; target: string; detail: string; finding: string }

/** A policy's answer as violations, whatever extra columns the statement returns. */
export function violations(columns: string[], rows: Cell[][]): Violation[] {
  const at = (name: string) => columns.indexOf(name);
  const pick = (row: Cell[], name: string) => {
    const i = at(name);
    const v = i < 0 ? null : row[i];
    return v === null || v === undefined ? "" : Array.isArray(v) ? v.join(", ") : String(v);
  };
  return rows.map((r) => ({ subject: pick(r, "subject"), target: pick(r, "target"), detail: pick(r, "detail"), finding: pick(r, "finding") }));
}

const ORDER: Record<Severity, number> = { high: 0, medium: 1, low: 2 };

/** Failing policies first, worst severity first, then by id; passing ones after. */
export function ordered<T extends { id: string; severity: Severity }>(items: (T & { failing: boolean })[]): (T & { failing: boolean })[] {
  return [...items].sort((a, b) => Number(b.failing) - Number(a.failing) || ORDER[a.severity] - ORDER[b.severity] || a.id.localeCompare(b.id));
}

/** One line per violation: "F-5b7793: Any GitHub user → acme-prod-customer-data (unknown)". */
export function violationText(v: Violation): string {
  const head = v.finding ? `${v.finding}: ` : "";
  const to = v.target ? ` → ${v.target}` : "";
  const detail = v.detail ? ` (${v.detail})` : "";
  return `${head}${v.subject}${to}${detail}`;
}
