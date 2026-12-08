// Plain-language facts for the "How it works" page, derived from the scan data so no number on the page is typed by hand.
import { bestFix, findingById } from "@/lib/data";
import type { Finding, Fix, Layer, SiteData } from "@/lib/types";

/** The route the page follows from start to end: a pull request from any GitHub user to the customer-data bucket. */
export const EXAMPLE_ROUTE = "F-5b7793";

export const STEPS = [
  { id: "read", title: "Read the config files", short: "Workflows, IAM, identities, agents" },
  { id: "graph", title: "Join them into one graph", short: "One node per thing, one edge per permission" },
  { id: "routes", title: "Find every route to the data", short: "One graph query, every layer at once" },
  { id: "fixes", title: "Test fixes on a copy", short: "Rescan; keep only fixes that break nothing" },
  { id: "gate", title: "Check every pull request", short: "Fail the check when a route opens" },
] as const;
export type StepId = (typeof STEPS)[number]["id"];

export type InputKind = "identities" | "workflows" | "agents" | "iam" | "resources" | "policy";
export interface InputGroup { kind: InputKind; title: string; what: string; files: { file: string; facts: number }[] }

const INPUT_KINDS: { kind: InputKind; title: string; what: string; match: (f: string) => boolean }[] = [
  { kind: "identities", title: "Identities", what: "Who holds which credential: people, laptops, build boxes. Declared in a file, never read from a machine.", match: (f) => f.endsWith("identities.yml") },
  { kind: "workflows", title: "GitHub Actions", what: "Who can make which CI job run their code, and which AWS role the job assumes.", match: (f) => f.includes(".github/workflows/") },
  { kind: "agents", title: "AI agents", what: "Which coding agents start which MCP servers, and which credentials those servers get.", match: (f) => f.endsWith(".mcp.json") },
  { kind: "iam", title: "AWS IAM export", what: "Roles, users, policies and trust: who can become whom, and who can read what.", match: (f) => f.endsWith("authz.json") },
  { kind: "resources", title: "AWS resources", what: "Buckets and secrets, with their own resource policies.", match: (f) => f.endsWith("resources.json") },
  { kind: "policy", title: "Your rules", what: "The crown jewels to protect, and the intended flows that must keep working after any fix.", match: (f) => f.endsWith("foothold.yml") },
];

/** The input files the scan's evidence cites, grouped by what they describe, with how many facts each one gave. */
export function inputGroups(data: SiteData): InputGroup[] {
  const facts = new Map<string, number>();
  for (const e of Object.values(data.evidence)) facts.set(e.file, (facts.get(e.file) ?? 0) + 1);
  return INPUT_KINDS.map(({ kind, title, what, match }) => ({
    kind, title, what,
    files: [...facts].filter(([f]) => match(f)).map(([file, n]) => ({ file, facts: n })).sort((a, b) => a.file.localeCompare(b.file)),
  })).filter((g) => g.files.length > 0);
}

/** What each relationship type means, in words a reviewer outside security can follow. */
export const VERB_MEANING: Record<string, string> = {
  "holds": "a person or machine holds a credential",
  "signs in as": "a credential signs in to AWS as a user or role",
  "runs code in": "someone can make a CI job run their code",
  "assumes through OIDC": "a CI job gets an AWS role without any stored key",
  "escalates to": "one AWS identity can become a stronger one",
  "is allowed on": "an AWS identity can read the protected data",
  "can instruct": "someone can give an AI agent instructions",
  "runs in": "an AI agent or tool runs inside a CI job",
  "connects to": "an AI agent starts an MCP server",
};

export interface VerbCount { verb: string; count: number; meaning: string }

/** Relationship types in the graph, most common first, with their meaning. */
export function verbCounts(data: SiteData): VerbCount[] {
  const counts = new Map<string, number>();
  for (const e of data.graph.edges) counts.set(e.verb, (counts.get(e.verb) ?? 0) + 1);
  return [...counts]
    .map(([verb, count]) => ({ verb, count, meaning: VERB_MEANING[verb] ?? verb }))
    .sort((a, b) => b.count - a.count || a.verb.localeCompare(b.verb));
}

export const LAYER_MEANING: Record<Layer, string> = {
  identity: "people, laptops, bots and the credentials they hold",
  agent: "AI coding agents and the MCP servers they start",
  ci: "GitHub Actions jobs",
  cloud: "AWS users and roles",
  data: "the crown jewels: production data",
};

/** Node count per layer, in graph order. */
export function layerCounts(data: SiteData): { layer: Layer; count: number }[] {
  return data.graph.layers.map((layer) => ({ layer, count: data.graph.nodes.filter((n) => n.layer === layer).length }));
}

export type FixOutcome = "accepted" | "breaks" | "no-effect" | "other";
export const outcomeOf = (fix: Fix): FixOutcome =>
  fix.status === "accepted" ? "accepted" : fix.status === "breaks-intended" ? "breaks" : fix.status === "no-effect" ? "no-effect" : "other";

/** A route's tested candidates grouped by outcome, best fix first among the accepted. */
export function fixOutcomes(f: Finding): Record<FixOutcome, Fix[]> {
  const out: Record<FixOutcome, Fix[]> = { accepted: [], breaks: [], "no-effect": [], other: [] };
  for (const fix of f.fixes) out[outcomeOf(fix)].push(fix);
  out.accepted.sort((a, b) => Number(Boolean(b.best)) - Number(Boolean(a.best)));
  return out;
}

/** The example route, its best fix and where the fix cuts it. Null when the scan has no such route. */
export function example(data: SiteData) {
  const finding = findingById(data, EXAMPLE_ROUTE) ?? data.findings.find((f) => f.verdict === "reachable") ?? null;
  if (!finding) return null;
  return { finding, best: bestFix(finding) ?? null };
}

/** The pull-request example's opened rows, and whether the check fails. */
export function prVerdict(data: SiteData) {
  const pr = data.pr_example;
  if (!pr) return null;
  return { ...pr, fails: pr.opened > 0 || pr.broken_flows.length > 0 };
}

/** The first file:line behind a hop, split for display. */
export function firstEvidence(data: SiteData, keys: string[]): { file: string; line: number; excerpt: string } | null {
  for (const k of keys) {
    const e = data.evidence[k];
    if (e) return e;
  }
  return null;
}
