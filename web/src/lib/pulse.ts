// The Pulse page's data (web/public/data/pulse.json, written by scripts/export_site_data.py): risks found by joining
// what was said on security calls with what the graph still shows. Parsing, filtering and the Markdown brief are here,
// as pure functions, so the page and its tests share them.

export type Severity = "high" | "medium" | "low";
export const SEVERITIES: Severity[] = ["high", "medium", "low"];

export interface PulseFinding { id: string; foothold: string; jewel: string; verdict: string; route: string[] }

export type PulseSource =
  | { kind: "meeting"; meeting: string; title: string; date: string; utterance: string; start: string; speaker: string; text: string }
  | { kind: "evidence" | "config"; file: string; line: number | null; excerpt: string };

export interface Risk {
  id: string; category: string; severity: Severity; score: number; title: string; reason: string;
  finding: PulseFinding | null; sources: PulseSource[]; cypher: string;
}

export interface PulseCategory { label: string; why: string }

export interface Pulse {
  store: string;
  categories: Record<string, PulseCategory>;
  risks: Risk[];
  markdown: string;
}

export interface PulseFilter { category: string; severity: string }
export const ALL = "all";
export const NO_PULSE_FILTER: PulseFilter = { category: ALL, severity: ALL };

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const str = (v: unknown, d = ""): string => (typeof v === "string" ? v : typeof v === "number" ? String(v) : d);

function source(v: unknown): PulseSource | null {
  if (!isRecord(v)) return null;
  if (v.kind === "meeting") {
    return {
      kind: "meeting", meeting: str(v.meeting), title: str(v.title), date: str(v.date), utterance: str(v.utterance),
      start: str(v.start), speaker: str(v.speaker), text: str(v.text),
    };
  }
  if (v.kind === "evidence" || v.kind === "config") {
    const line = typeof v.line === "number" && Number.isFinite(v.line) ? v.line : null;
    return { kind: v.kind, file: str(v.file), line, excerpt: str(v.excerpt) };
  }
  return null;
}

function finding(v: unknown): PulseFinding | null {
  if (!isRecord(v) || typeof v.id !== "string") return null;
  return {
    id: v.id, foothold: str(v.foothold), jewel: str(v.jewel), verdict: str(v.verdict),
    route: Array.isArray(v.route) ? v.route.map((x) => str(x)).filter(Boolean) : [],
  };
}

const severity = (v: unknown): Severity => (v === "high" || v === "medium" || v === "low" ? v : "low");

/** The file as the page needs it, or null when it is not a pulse file. Unknown fields are ignored. */
export function parsePulse(raw: unknown): Pulse | null {
  if (!isRecord(raw) || !Array.isArray(raw.risks)) return null;
  const categories: Record<string, PulseCategory> = {};
  if (isRecord(raw.categories)) {
    for (const [k, c] of Object.entries(raw.categories)) {
      if (isRecord(c)) categories[k] = { label: str(c.label, k), why: str(c.why) };
    }
  }
  const risks: Risk[] = raw.risks.filter(isRecord).map((r) => ({
    id: str(r.id), category: str(r.category, "other"), severity: severity(r.severity),
    score: typeof r.score === "number" ? r.score : 0, title: str(r.title), reason: str(r.reason),
    finding: finding(r.finding),
    sources: Array.isArray(r.sources) ? r.sources.map(source).filter((s): s is PulseSource => s !== null) : [],
    cypher: str(r.cypher),
  }));
  for (const r of risks) categories[r.category] ??= { label: r.category, why: "" };
  return { store: str(raw.store), categories, risks, markdown: str(raw.markdown) };
}

export async function loadPulse(url = "/data/pulse.json"): Promise<Pulse> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`pulse.json: ${res.status}`);
  const p = parsePulse(await res.json().catch(() => null));
  if (!p) throw new Error("pulse.json is not a pulse file");
  return p;
}

export function filterRisks(risks: Risk[], f: PulseFilter): Risk[] {
  return risks.filter((r) => (f.category === ALL || r.category === f.category) && (f.severity === ALL || r.severity === f.severity));
}

/** How many risks fall in each category and each severity, counted from the risks given. */
export function countRisks(risks: Risk[]): { byCategory: Record<string, number>; bySeverity: Record<Severity, number> } {
  const byCategory: Record<string, number> = {};
  const bySeverity: Record<Severity, number> = { high: 0, medium: 0, low: 0 };
  for (const r of risks) {
    byCategory[r.category] = (byCategory[r.category] ?? 0) + 1;
    bySeverity[r.severity] += 1;
  }
  return { byCategory, bySeverity };
}

/** The order the export writes categories in; a category the file adds later comes after these. */
export const CATEGORY_ORDER = ["contradiction", "unrecorded_acceptance", "expiring", "undiscussed"];

/** Category keys in the export's order, then any other category the file or a risk names. */
export const categoryOrder = (p: Pick<Pulse, "categories">): string[] =>
  [...new Set([...CATEGORY_ORDER.filter((c) => c in p.categories), ...Object.keys(p.categories)])];

/** A route as one line. */
export const routeText = (route: string[]): string => route.join(" → ");

/** "file:line", or the file alone when the line is not known. */
export const fileAt = (s: { file: string; line: number | null }): string => (s.line != null ? `${s.file}:${s.line}` : s.file);

/** A source as the brief writes it, without the leading list marker. */
export function sourceLine(s: PulseSource): string {
  if (s.kind === "meeting") return `${s.title}, ${s.date} ${s.start}, ${s.speaker}: “${s.text}”`;
  return `\`${fileAt(s)}\` ${s.excerpt}`.trimEnd();
}

/** Counts by severity: "3 high, 4 medium, 2 low", leaving out a severity with none. */
export function severityLine(risks: Risk[]): string {
  const { bySeverity } = countRisks(risks);
  return SEVERITIES.filter((s) => bySeverity[s] > 0).map((s) => `${bySeverity[s]} ${s}`).join(", ");
}

/**
 * The risks given as a Markdown brief, in the same layout as the brief the export writes for every risk
 * (src/foothold/pulse.py): grouped by category, each risk with its route and sources. `filters` adds one line
 * saying what was left out.
 */
export function pulseMarkdown(p: Pick<Pulse, "store" | "categories">, risks: Risk[], opts: { filters?: string; total?: number } = {}): string {
  const n = risks.length;
  const lines = [
    "# Foothold pulse",
    "",
    `${n} risk${n === 1 ? "" : "s"} from \`${p.store}\`: what the team said in calls, checked against the scan.`,
    "",
  ];
  if (opts.filters) lines.push(`Showing ${n} of ${opts.total ?? n} risks. Filters: ${opts.filters}.`, "");
  if (!n) lines.push("No risks match.", "");
  const order = [...new Set([...categoryOrder(p), ...risks.map((r) => r.category)])];
  for (const cat of order) {
    const group = risks.filter((r) => r.category === cat);
    if (!group.length) continue;
    const c = p.categories[cat];
    lines.push(`## ${c?.label || cat} (${group.length})`, "", c?.why ?? "", "");
    for (const r of group) {
      lines.push(`### ${r.severity.toUpperCase()} ${r.title}`, "", r.reason, "");
      if (r.finding && r.finding.route.length) lines.push(`Route: ${routeText(r.finding.route)}`, "");
      for (const s of r.sources) lines.push(`- ${sourceLine(s)}`);
      lines.push("");
    }
  }
  return `${lines.join("\n").trimEnd()}\n`;
}

/** The filters in words, for the brief: "category: Undiscussed, severity: high", or "" when none is set. */
export function describePulseFilter(f: PulseFilter, categories: Record<string, PulseCategory>): string {
  const parts: string[] = [];
  if (f.category !== ALL) parts.push(`category: ${categories[f.category]?.label ?? f.category}`);
  if (f.severity !== ALL) parts.push(`severity: ${f.severity}`);
  return parts.join(", ");
}

/** What the Listen button reads for a risk. */
export const riskSpeech = (r: Pick<Risk, "title" | "reason">): string => `${r.title.replace(/[.\s]+$/, "")}. ${r.reason}`.trim();
