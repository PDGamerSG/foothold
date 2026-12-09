// The graph as an Obsidian vault: one Markdown note per keyed node, its relationships as wikilinks, its evidence as
// file and line. Open the folder as a vault and Obsidian's graph view draws the same graph Relate stores.

export interface VaultNode { label: string; key: string; props: Record<string, unknown> }
export interface VaultRel { src: string; type: string; dst: string }
export interface VaultEvidence { key: string; file: string; line: number | null; excerpt: string }
export interface VaultMeta { store: string; source: string; when: Date }

/** Statements the export runs on the hosted store, in this order. */
export const VAULT_CYPHER = {
  nodes: `MATCH (n) WHERE n.key IS NOT NULL AND NOT n:Evidence AND NOT n:SourceFile
RETURN labels(n)[0] AS label, n.key AS key, properties(n) AS props`,
  rels: `MATCH (a)-[r]->(b)
WHERE a.key IS NOT NULL AND b.key IS NOT NULL
  AND NOT a:Evidence AND NOT b:Evidence AND NOT a:SourceFile AND NOT b:SourceFile
RETURN a.key AS src, type(r) AS type, b.key AS dst`,
  evidence: `MATCH (n)-[:EVIDENCED_BY|CITES]->(e:Evidence)
WHERE n.key IS NOT NULL
RETURN n.key AS key, e.file AS file, e.line AS line, e.excerpt AS excerpt`,
} as const;

/** A file-name-safe version of a node name: no path or link characters, at most 80 characters. */
export function safeName(s: string): string {
  const t = s.replace(/[\\/:*?"<>|#^[\]{}]+/g, "-").replace(/\s+/g, " ").replace(/-{2,}/g, "-").trim().replace(/^[.-]+|[.-]+$/g, "");
  return (t || "node").slice(0, 80).trim();
}

/** A short, stable tag for a key, to tell apart nodes that share a name (FNV-1a, base 36). */
function shortHash(s: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(36).slice(0, 5);
}

const display = (n: VaultNode) => String(n.props.name ?? n.props.title ?? n.key);

/** One unique note name per node key. Names shared by several keys get their repository's name, then a short tag. */
export function noteNames(nodes: VaultNode[]): Map<string, string> {
  const group = (pick: (n: VaultNode) => string) => {
    const m = new Map<string, VaultNode[]>();
    for (const n of nodes) m.set(pick(n), [...(m.get(pick(n)) ?? []), n]);
    return m;
  };
  const repoOf = (n: VaultNode) => (typeof n.props.repo === "string" ? n.props.repo.split("/").pop() ?? "" : "");
  const out = new Map<string, string>();
  for (const [base, ns] of group((n) => safeName(display(n)))) {
    if (ns.length === 1) { out.set(ns[0].key, base); continue; }
    for (const n of ns) out.set(n.key, repoOf(n) ? `${base} (${safeName(repoOf(n))})` : base);
  }
  // Still shared (same name in the same repository, or no repository): add a stable tag from the key.
  const counts = new Map<string, number>();
  for (const v of out.values()) counts.set(v, (counts.get(v) ?? 0) + 1);
  for (const [k, v] of out) if ((counts.get(v) ?? 0) > 1) out.set(k, `${v} ~${shortHash(k)}`);
  return out;
}

const tagOf = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const HIDDEN = new Set(["key", "name"]);

function propLines(props: Record<string, unknown>): { short: string[]; long: [string, string][] } {
  const short: string[] = [];
  const long: [string, string][] = [];
  for (const [k, v] of Object.entries(props).sort(([a], [b]) => a.localeCompare(b))) {
    if (HIDDEN.has(k) || k.endsWith("_json") || v === null || v === undefined) continue;
    const text = typeof v === "string" ? v : JSON.stringify(v);
    if (text.length > 160 || text.includes("\n")) long.push([k, text]);
    else short.push(`- **${k}**: ${text.replaceAll("|", "\\|")}`);
  }
  return { short, long };
}

/** The vault's files: README.md and one note per node under a folder named for its label. */
export function buildVault(nodes: VaultNode[], rels: VaultRel[], evidence: VaultEvidence[], meta: VaultMeta): { path: string; text: string }[] {
  const names = noteNames(nodes);
  const link = (key: string) => (names.has(key) ? `[[${names.get(key)}]]` : `\`${key}\``);
  const out = new Map<string, VaultRel[]>();
  const into = new Map<string, VaultRel[]>();
  for (const r of rels) {
    if (!names.has(r.src) || !names.has(r.dst)) continue;
    out.set(r.src, [...(out.get(r.src) ?? []), r]);
    into.set(r.dst, [...(into.get(r.dst) ?? []), r]);
  }
  const ev = new Map<string, VaultEvidence[]>();
  for (const e of evidence) ev.set(e.key, [...(ev.get(e.key) ?? []), e]);

  const files = nodes.map((n) => {
    const tags = [tagOf(n.label)];
    if (n.props.foothold === true) tags.push("foothold");
    if (n.props.crown_jewel === true) tags.push("crown-jewel");
    if (n.label === "Finding" && typeof n.props.verdict === "string") tags.push(`route-${tagOf(n.props.verdict)}`);
    const { short, long } = propLines(n.props);
    const outs = (out.get(n.key) ?? []).sort((a, b) => a.type.localeCompare(b.type));
    const ins = (into.get(n.key) ?? []).sort((a, b) => a.type.localeCompare(b.type));
    const lines = [
      "---",
      `label: ${n.label}`,
      `key: ${JSON.stringify(n.key)}`,
      `tags: [${tags.join(", ")}]`,
      "---",
      `# ${display(n)}`,
      "",
      `${n.label} · key \`${n.key}\``,
      "",
      ...(short.length ? ["## Properties", ...short, ""] : []),
      ...(outs.length ? ["## Links out", ...outs.map((r) => `- ${r.type} → ${link(r.dst)}`), ""] : []),
      ...(ins.length ? ["## Linked from", ...ins.map((r) => `- ${link(r.src)} → ${r.type}`), ""] : []),
      ...((ev.get(n.key) ?? []).length
        ? ["## Evidence", ...(ev.get(n.key) ?? []).map((e) => `- \`${e.file}${e.line ? `:${e.line}` : ""}\`: ${e.excerpt.replaceAll("\n", " ")}`), ""]
        : []),
      ...long.flatMap(([k, v]) => [`## ${k}`, "```", v, "```", ""]),
    ];
    return { path: `${safeName(n.label)}/${names.get(n.key)}.md`, text: lines.join("\n") };
  });

  const counts = new Map<string, number>();
  for (const n of nodes) counts.set(n.label, (counts.get(n.label) ?? 0) + 1);
  const footholds = nodes.filter((n) => n.props.foothold === true);
  const jewels = nodes.filter((n) => n.props.crown_jewel === true);
  const readme = [
    `# Foothold graph: ${meta.store}`,
    "",
    `Exported ${meta.when.toISOString()} from ${meta.source}. One note per node; each relationship is a wikilink, each piece of evidence a file and line.`,
    "",
    "Open this folder in Obsidian (Open folder as vault), then open Graph view. Colour groups by tag: `#foothold`, `#crown-jewel`, `#finding`, `#job`, `#principal`.",
    "",
    "## Nodes",
    ...[...counts].sort((a, b) => b[1] - a[1]).map(([l, c]) => `- ${l}: ${c}`),
    `- Relationships between notes: ${rels.filter((r) => names.has(r.src) && names.has(r.dst)).length}`,
    "",
    ...(footholds.length ? ["## Footholds", ...footholds.slice(0, 60).map((n) => `- ${link(n.key)}`), ""] : []),
    ...(jewels.length ? ["## Crown jewels", ...jewels.slice(0, 60).map((n) => `- ${link(n.key)}`), ""] : []),
  ];
  return [{ path: "README.md", text: readme.join("\n") }, ...files];
}
