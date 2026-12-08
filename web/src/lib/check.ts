// Checks a change against the Acme inputs: the hosted foothold api (POST /api/v1/check-patch and
// /check-edit) scans a copy of fixtures/acme with the change applied and compares it with the original.
import { QUERY_ORIGIN } from "./live";

export const API_BASE = import.meta.env.DEV ? "/live/api/v1" : `${QUERY_ORIGIN}/api/v1`;

export interface CheckChange {
  id: string; kind: "opened" | "changed" | "closed"; verdict: string;
  before: string | null; after: string | null; route: string[]; reasons: string[];
}
export interface CheckResult {
  blocked: boolean; opened: CheckChange[]; changed: CheckChange[]; closed: CheckChange[];
  regressions: string[]; unchanged: number; broken_flows: string[]; accepted: string[]; reason?: string;
}
export interface Scenario { id: string; title: string; author: string; story: string; file: string; patch: string; result: CheckResult }

export class CheckError extends Error {
  readonly status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

interface ApiChange { id: string; kind: CheckChange["kind"]; verdict: string; before: string | null; after: string | null; route: string | string[]; reasons?: string[] }
interface ApiDecision {
  decision: "deny" | "ask" | "none"; reason?: string; opened: ApiChange[]; changed: ApiChange[]; closed: ApiChange[];
  regressions: string[]; unchanged: number; broken_flows: ({ id: string } | string)[]; accepted?: string[];
}

/** The hosted check's answer in the same shape as the recorded scenarios (scripts/export_scenarios.py). */
export function fromApi(d: ApiDecision): CheckResult {
  const change = (c: ApiChange): CheckChange => ({
    id: c.id, kind: c.kind, verdict: c.verdict, before: c.before, after: c.after, reasons: c.reasons ?? [],
    route: Array.isArray(c.route) ? c.route : c.route.split(" → ").map((s) => s.trim()).filter(Boolean),
  });
  const broken = d.broken_flows.map((f) => (typeof f === "string" ? f : f.id));
  return {
    blocked: d.decision !== "none" || d.regressions.length > 0 || broken.length > 0,
    opened: d.opened.map(change), changed: d.changed.map(change), closed: d.closed.map(change),
    regressions: d.regressions, unchanged: d.unchanged, broken_flows: broken, accepted: d.accepted ?? [], reason: d.reason,
  };
}

async function post(path: string, body: unknown, timeoutMs = 45000): Promise<CheckResult> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: ctl.signal,
    });
  } catch {
    throw new CheckError(ctl.signal.aborted ? "The check endpoint did not answer in time." : "The check endpoint is not reachable.", 0);
  } finally {
    clearTimeout(timer);
  }
  const json = (await res.json().catch(() => null)) as (ApiDecision & { error?: { message?: string } }) | null;
  if (!res.ok || !json || json.error) throw new CheckError(json?.error?.message ?? `The check endpoint answered ${res.status}.`, res.status);
  return fromApi(json);
}

export const checkPatch = (patch: string) => post("/check-patch", { patch });
export const checkEdit = (file_path: string, new_content: string) => post("/check-edit", { file_path, new_content });

/** Whether the hosted check endpoint answers. */
export async function apiUp(timeoutMs = 12000): Promise<boolean> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE}/health`, { signal: ctl.signal });
    return res.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export async function inputFiles(): Promise<string[]> {
  const res = await fetch(`${API_BASE}/inputs`);
  if (!res.ok) throw new CheckError(`The input list answered ${res.status}.`, res.status);
  return ((await res.json()) as { files: { path: string }[] }).files.map((f) => f.path);
}

export async function inputText(path: string): Promise<string> {
  const res = await fetch(`${API_BASE}/inputs/${path.split("/").map(encodeURIComponent).join("/")}`);
  if (!res.ok) throw new CheckError(`The input file answered ${res.status}.`, res.status);
  return res.text();
}

export async function loadScenarios(url = "/data/scenarios.json"): Promise<Scenario[]> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`Could not load ${url} (${res.status})`);
  return ((await res.json()) as { scenarios: Scenario[] }).scenarios;
}

/** One line that says what the change does, for the result's headline. */
export function headline(r: CheckResult): string {
  const n = (k: number, one: string, many = `${one}s`) => `${k} ${k === 1 ? one : many}`;
  if (r.blocked) {
    const parts = [];
    if (r.opened.length) parts.push(`opens ${n(r.opened.length, "route")} to production data`);
    const worse = r.regressions.filter((id) => !r.opened.some((o) => o.id === id)).length;
    if (worse) parts.push(`strengthens ${n(worse, "route")}`);
    if (r.broken_flows.length) parts.push(`breaks ${n(r.broken_flows.length, "intended flow")}`);
    return `Blocked: this change ${parts.join(" and ") || "fails the check"}.`;
  }
  if (r.closed.length) return `Passes: closes ${n(r.closed.length, "route")} and breaks no intended flow.`;
  return "Passes: no route opens and no intended flow breaks.";
}
