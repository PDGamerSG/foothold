// Repository scans: `foothold repo` results for the account's public repositories (precomputed by
// scripts/export_repos.py) and live scans of any public repository through the hosted foothold api.
import { API_BASE } from "./check";

export interface RepoSummary { routes: number; reachable: number; from_anyone: number; high: number; medium: number; low: number }
export interface RepoIndexRow {
  repo: string; name: string; fork: boolean; sha: string; description: string; workflows: number; jobs: number;
  graph: { nodes: number; relationships: number }; summary: RepoSummary;
}
export interface RepoEvidence { file: string; line: number; excerpt: string }
export interface RepoFinding {
  id: string; foothold: string; foothold_key: string; jewel: string; jewel_key: string; kind: string;
  verdict: "reachable" | "unknown"; hops: number; routes: number; route: string[]; hop_types: string[];
  evidence: (RepoEvidence | null)[];
}
export interface RepoCheck { id: string; severity: "high" | "medium" | "low"; title: string; job: string; file: string; line: number | null; detail: string }
export interface RepoQuery { question: string; params: Record<string, string>; rows: Record<string, unknown>[] }
export interface RepoResult {
  repo: string; sha: string; default_branch?: string; fork?: boolean; description?: string; workflows: number; jobs: number;
  graph: { nodes: number; relationships: number }; footholds: string[]; findings: RepoFinding[]; checks: RepoCheck[];
  queries: Record<string, RepoQuery>; summary: RepoSummary; cached?: boolean;
}

export interface OrgQuery { question: string; cypher: string; rows: Record<string, unknown>[] }
export interface OrgResult { owner: string; repositories: number; routes: number; graph: { nodes: number; relationships: number }; queries: Record<string, OrgQuery> }

export async function loadRepoIndex(): Promise<{ owner: string; repos: RepoIndexRow[]; org?: OrgResult }> {
  const res = await fetch("/data/repos/index.json");
  if (!res.ok) throw new Error(`Could not load the repository list (${res.status})`);
  return res.json();
}

export async function loadRepo(name: string): Promise<RepoResult> {
  const res = await fetch(`/data/repos/${encodeURIComponent(name)}.json`);
  if (!res.ok) throw new Error(`No saved scan for ${name}`);
  return res.json();
}

export class RepoScanFailed extends Error {
  readonly code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

/** Scan a public repository now, on the hosted foothold api (POST /api/v1/scan-repo). */
export async function scanRepoLive(repo: string, timeoutMs = 60000): Promise<RepoResult> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/scan-repo`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ repo }), signal: ctl.signal,
    });
  } catch {
    throw new RepoScanFailed("unreachable", ctl.signal.aborted ? "The scan took too long." : "The scan endpoint is not reachable.");
  } finally {
    clearTimeout(timer);
  }
  const body = (await res.json().catch(() => null)) as (RepoResult & { error?: { code: string; message: string } }) | null;
  if (!res.ok || !body || body.error) {
    throw new RepoScanFailed(body?.error?.code ?? String(res.status), body?.error?.message ?? `The scan endpoint answered ${res.status}.`);
  }
  return body;
}

export const REPO_RE = /^[A-Za-z0-9-]{1,39}\/[A-Za-z0-9._-]{1,100}$/;

/** "https://github.com/a/b", "github.com/a/b.git" or "a/b" → "a/b"; null when it is not a repository. */
export function parseRepo(text: string): string | null {
  const t = text.trim().replace(/^https?:\/\//, "").replace(/^github\.com\//, "").replace(/\.git$/, "").replace(/\/+$/, "");
  const m = t.split("/").slice(0, 2).join("/");
  return REPO_RE.test(m) ? m : null;
}

/** A link to the line on GitHub, at the scanned commit. */
export const lineUrl = (repo: string, sha: string, file: string, line: number | null) =>
  `https://github.com/${repo}/blob/${sha || "HEAD"}/${file}${line && line > 0 ? `#L${line}` : ""}`;

/** One number that orders repositories by how bad their worst finding is. */
export const riskScore = (s: RepoSummary) => s.high * 100 + s.from_anyone * 10 + s.medium;

export const KIND_LABEL: Record<string, string> = {
  secret: "Secret", token: "Write token", "cloud-role": "Cloud role", runner: "Self-hosted runner", package: "Published package",
};
