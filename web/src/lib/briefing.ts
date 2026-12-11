// A day-one security briefing: what a new engineer, or a judge, should read first about one graph. The Briefing page
// builds a Brief from the answers its panels show; briefMarkdown turns that same Brief into the downloadable file, so
// the file says what the screen says.
import { lineUrl, type RepoCheck, type RepoResult } from "./repos";

/** A link in the brief. `href` may be site-relative ("/plan"); the Markdown makes it absolute. */
export interface BriefLink { text: string; href?: string }

/** One line of a section: its subject, what to know about it, and the file:line facts behind it. */
export interface BriefItem {
  text: string; href?: string; detail?: string; evidence?: BriefLink[];
  /** What the evidence links are ("Edits" for the files a fix changes); "Evidence" when unset. */
  evidenceLabel?: string;
}

export interface BriefSection {
  title: string;
  /** What the section answers, with any new word defined. */
  lead?: string;
  items: BriefItem[];
  /** Said instead of the list when there are no items. */
  empty?: string;
  /** A numbered list: an order to follow. */
  ordered?: boolean;
  /** Where the answer came from, in words ("live from the hosted Relate store"). */
  source?: string;
  cypher?: string;
  params?: Record<string, unknown>;
  more?: BriefLink;
}

export interface Brief {
  title: string;
  intro: string;
  /** Which graph, in words. */
  store: string;
  /** The day the brief was made, YYYY-MM-DD. */
  date: string;
  /** Extra facts for the top lines, such as when the scan ran or where the queries go. */
  facts?: [string, string][];
  headline: string;
  follow?: string;
  /** Where the headline's numbers came from, and the Cypher that counted them (first in the appendix). */
  headlineSource?: string;
  headlineCypher?: string;
  stats: { label: string; value: number | string }[];
  terms: [string, string][];
  sections: BriefSection[];
  /** The site's origin, for making site-relative links absolute. */
  origin: string;
}

/** Where the Acme example's files live, so a file:line fact links to the line. */
export const SOURCE_REPO = "https://github.com/PDGamerSG/foothold";

/** A file:line fact from the Acme example, linked to the line in the project's repository. */
export const acmeEvidenceUrl = (file: string, line?: number | null) =>
  `${SOURCE_REPO}/blob/main/fixtures/acme/${file}${line && line > 0 ? `#L${line}` : ""}`;

/**
 * A file:line fact from the repositories store, linked to the line on GitHub at the scanned commit. The store keeps
 * files as "owner/name/path"; GitHub wants the path inside the repository.
 */
export function repoEvidenceUrl(repo: string, sha: string, file: string, line?: number | null): string {
  const path = file.startsWith(`${repo}/`) ? file.slice(repo.length + 1) : file;
  return lineUrl(repo, sha, path, line ?? null);
}

/** The page for one node of the graph. */
export const nodeHref = (key: string) => `/node/${encodeURIComponent(key)}`;

/** The page for one of the account's repositories ("owner/name" or "name"). */
export const repoHref = (repo: string) => `/repos/${encodeURIComponent(repo.includes("/") ? repo.split("/")[1] : repo)}`;

/** "owner/name" → "name". */
export const shortRepo = (repo: string) => (repo.includes("/") ? repo.slice(repo.indexOf("/") + 1) : repo);

// --- Markdown ---------------------------------------------------------------------------------------------------

/**
 * Escape text so Markdown shows it as written. Underscores inside a word (GITHUB_TOKEN) cannot start emphasis, so
 * they stay as they are and the raw file stays readable.
 */
export function mdEscape(text: string): string {
  return text
    .replace(/[\\`*[\]<>]/g, (c) => `\\${c}`)
    .replace(/(^|[^A-Za-z0-9])_|_(?=[^A-Za-z0-9]|$)/g, (m) => m.replace("_", "\\_"))
    .replace(/\n+/g, " ");
}

/** A link target that Markdown will not cut short: no spaces or parentheses. */
const mdUrl = (url: string) => url.replace(/ /g, "%20").replace(/\(/g, "%28").replace(/\)/g, "%29");

export const absUrl = (href: string, origin: string) => (href.startsWith("/") ? `${origin.replace(/\/+$/, "")}${href}` : href);

export function mdLink(l: BriefLink, origin: string): string {
  return l.href ? `[${mdEscape(l.text)}](${mdUrl(absUrl(l.href, origin))})` : mdEscape(l.text);
}

/** A list item's lines: the subject (linked when there is a page for it), the detail, then evidence as a sub-list. */
function mdItem(item: BriefItem, marker: string, origin: string): string[] {
  const subject = mdLink(item, origin);
  const lines = [`${marker} ${item.detail ? `${subject}: ${mdEscape(item.detail)}` : subject}`];
  if (item.evidence?.length) {
    const pad = " ".repeat(marker.length + 1);
    lines.push(`${pad}- ${mdEscape(item.evidenceLabel ?? "Evidence")}: ${item.evidence.map((e) => mdLink(e, origin)).join(", ")}`);
  }
  return lines;
}

function mdSection(s: BriefSection, origin: string): string[] {
  const out = [`## ${mdEscape(s.title)}`, ""];
  if (s.lead) out.push(mdEscape(s.lead), "");
  if (s.items.length) {
    s.items.forEach((it, i) => out.push(...mdItem(it, s.ordered ? `${i + 1}.` : "-", origin)));
    out.push("");
  } else {
    out.push(mdEscape(s.empty ?? "Nothing to report."), "");
  }
  if (s.more) out.push(`More: ${mdLink(s.more, origin)}`, "");
  if (s.source) out.push(`*Answer: ${mdEscape(s.source)}.*`, "");
  return out;
}

/** The Cypher of one section as a fenced block, parameters first, in the console's `:param` form. */
export function cypherBlock(cypher: string, params: Record<string, unknown> = {}): string {
  const shown = Object.entries(params).map(([k, v]) => `:param ${k} => ${JSON.stringify(v)}`);
  const body = [...shown, cypher.trim()].join("\n");
  const fence = body.includes("```") ? "~~~~" : "```";
  return `${fence}cypher\n${body}\n${fence}`;
}

/** The whole brief as one Markdown file: headline, words, sections, then the Cypher used as an appendix. */
export function briefMarkdown(b: Brief): string {
  const out: string[] = [`# ${mdEscape(b.title)}`, ""];
  const facts: [string, string][] = [["Date", b.date], ["Graph", b.store], ...(b.facts ?? [])];
  facts.forEach(([k, v]) => out.push(`- ${mdEscape(k)}: ${mdEscape(v)}`));
  out.push("", mdEscape(b.intro), "", `**${mdEscape(b.headline)}**`, "");
  if (b.follow) out.push(mdEscape(b.follow), "");
  if (b.stats.length) {
    b.stats.forEach((s) => out.push(`- ${mdEscape(s.label)}: ${mdEscape(String(s.value))}`));
    out.push("");
  }
  if (b.headlineSource) out.push(`*Answer: ${mdEscape(b.headlineSource)}.*`, "");
  if (b.terms.length) {
    out.push("## Words used here", "");
    b.terms.forEach(([t, d]) => out.push(`- **${mdEscape(t)}**: ${mdEscape(d)}`));
    out.push("");
  }
  b.sections.forEach((s) => out.push(...mdSection(s, b.origin)));
  const withCypher = [
    ...(b.headlineCypher ? [{ title: "The short version", cypher: b.headlineCypher, params: undefined }] : []),
    ...b.sections.filter((s) => s.cypher),
  ];
  if (withCypher.length) {
    out.push("## Appendix: the Cypher behind each section", "");
    out.push("Each section above is the answer to one read-only Cypher query on the Relate store. Run them yourself in the Cypher console.", "");
    withCypher.forEach((s) => out.push(`### ${mdEscape(s.title)}`, "", cypherBlock(s.cypher!, s.params), ""));
  }
  return `${out.join("\n").replace(/\n{3,}/g, "\n\n").trimEnd()}\n`;
}

/** "foothold-briefing-acme-2026-12-09.md" */
export const briefFilename = (store: string, date: string) => `foothold-briefing-${store}-${date}.md`;

/** Today as YYYY-MM-DD, in the reader's own time zone. */
export function today(now = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

// --- Repository warnings ----------------------------------------------------------------------------------------

const SEVERITY_RANK: Record<RepoCheck["severity"], number> = { high: 0, medium: 1, low: 2 };

export interface WarningType {
  id: string; title: string; severity: RepoCheck["severity"]; count: number;
  /** Repositories with this warning, the most first. */
  repos: { repo: string; count: number }[];
  /** The first place it was seen, to link to. */
  example: { repo: string; sha: string; file: string; line: number | null; detail: string } | null;
}

/**
 * The per-repository checks (an action used by tag, no permissions block, ...) grouped by kind: how many, in which
 * repositories, and one example to open. Most severe first, then the most common.
 */
export function warningsByType(repos: Pick<RepoResult, "repo" | "sha" | "checks">[]): WarningType[] {
  const by = new Map<string, WarningType & { per: Map<string, number> }>();
  for (const r of repos) {
    for (const c of r.checks ?? []) {
      let w = by.get(c.id);
      if (!w) {
        w = { id: c.id, title: c.title, severity: c.severity, count: 0, repos: [], example: null, per: new Map() };
        by.set(c.id, w);
      }
      w.count += 1;
      w.per.set(r.repo, (w.per.get(r.repo) ?? 0) + 1);
      if (SEVERITY_RANK[c.severity] < SEVERITY_RANK[w.severity]) w.severity = c.severity;
      w.example ??= { repo: r.repo, sha: r.sha, file: c.file, line: c.line, detail: c.detail };
    }
  }
  return [...by.values()]
    .map(({ per, ...w }) => ({
      ...w,
      repos: [...per.entries()].map(([repo, count]) => ({ repo, count })).sort((a, b) => b.count - a.count || a.repo.localeCompare(b.repo)),
    }))
    .sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity] || b.count - a.count || a.id.localeCompare(b.id));
}

/**
 * What the Listen button reads on the briefing: the short version (the headline and the sentence after it), or the
 * page's introduction while the headline is still being counted.
 */
export function briefSpeech(b: Pick<Brief, "headline" | "follow" | "intro"> | null): string {
  const head = b?.headline?.trim() ?? "";
  if (!b || !head || head.endsWith("…")) return b?.intro ?? "The briefing has not loaded yet.";
  return [head, b.follow?.trim()].filter(Boolean).join(" ");
}
