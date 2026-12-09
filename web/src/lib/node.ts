// The node pages (/node and /node/:key): the words for each kind of node and relationship, the key in a URL, the
// radial neighbourhood layout, and answers rebuilt from the committed Acme scan for when the live store is down.
import { VERB_MEANING } from "@/pages/how/explain";
import type { Cell, Database } from "./live";
import type { SiteData } from "./types";

// ---------------------------------------------------------------------------------------------------------------
// Kinds of node

/** title: the tag; noun: the kind in a sentence, with its article; what: one or two plain sentences. */
export interface NodeKind { title: string; noun: string; what: string }

/** What each label means, in words a reader new to security can follow. */
export const NODE_KINDS: Record<string, NodeKind> = {
  Identity: {
    title: "Identity",
    noun: "an identity",
    what: "Someone or something that can act: a person, a laptop, a build machine, or an outsider such as any GitHub user. An identity an attacker could start from is a foothold.",
  },
  Principal: {
    title: "Cloud identity",
    noun: "a cloud identity",
    what: "An AWS user or role: the name AWS checks before it allows a request. Whoever can act as it gets all of its permissions.",
  },
  Credential: {
    title: "Credential",
    noun: "a credential",
    what: "A key, token or login that an identity holds, such as an AWS access key or a GitHub token. Holding it is enough to use it.",
  },
  Job: {
    title: "CI job",
    noun: "a CI job",
    what: "One job in a GitHub Actions workflow: a fresh machine that runs code from the repository, often with secrets or a cloud role.",
  },
  Workflow: {
    title: "Workflow",
    noun: "a workflow",
    what: "A GitHub Actions file: which events start it and which jobs it runs.",
  },
  Resource: {
    title: "Resource",
    noun: "a resource",
    what: "Something worth protecting: a storage bucket, a database password, a repository secret or a write token. The crown jewels, the production data the scan protects, are resources.",
  },
  Agent: {
    title: "Coding agent",
    noun: "a coding agent",
    what: "A coding agent: a program that reads instructions, such as an issue or a pull request, and runs tools on someone's behalf.",
  },
  McpServer: {
    title: "Tool server (MCP)",
    noun: "a tool server (MCP)",
    what: "A tool server a coding agent starts through the Model Context Protocol. It runs with whatever credentials it is given.",
  },
  Finding: {
    title: "Route",
    noun: "a route",
    what: "A route the scan found: a chain of steps, called hops, from a foothold to a crown jewel.",
  },
  Fix: {
    title: "Tested fix",
    noun: "a tested fix",
    what: "A candidate change the scan tried on a copy of the graph, to see whether it closes a route without breaking access the business needs.",
  },
  IntendedFlow: {
    title: "Intended flow",
    noun: "an intended flow",
    what: "Access the business needs, such as the deploy job updating the production service. A fix that breaks one is rejected.",
  },
  Evidence: {
    title: "Evidence",
    noun: "a piece of evidence",
    what: "One fact read from one line of one file. Every relationship in the graph points to the lines it was read from.",
  },
  Repo: {
    title: "Repository",
    noun: "a repository",
    what: "A source code repository on GitHub.",
  },
  Technique: {
    title: "Escalation technique",
    noun: "an escalation technique",
    what: "A known way to turn an AWS permission into more power, such as handing a stronger role to a new function.",
  },
  Policy: {
    title: "Permission policy",
    noun: "a permission policy",
    what: "A named set of AWS permissions attached to a user or role.",
  },
  Action: {
    title: "Third-party action",
    noun: "a third-party action",
    what: "A reusable GitHub Action that a job pulls in. Whoever controls its code can run code in the job.",
  },
  SourceFile: {
    title: "Source file",
    noun: "a source file",
    what: "A file the scan read: a workflow, an IAM export, a list of identities or the rules file.",
  },
  Scan: {
    title: "Scan",
    noun: "a scan",
    what: "The scan itself: when it ran and which files it read.",
  },
  Plan: {
    title: "Fix plan",
    noun: "a fix plan",
    what: "The ordered set of fixes that closes the most routes while every intended flow keeps working.",
  },
  Exception: {
    title: "Accepted risk",
    noun: "an accepted risk",
    what: "A route someone accepted on purpose, with a reason, an approver and an end date.",
  },
};

export const kindOf = (label: string): NodeKind =>
  NODE_KINDS[label] ?? { title: label || "Node", noun: `a ${label || "node"}`, what: `A node with the label ${label || "(none)"}.` };

/** The graph in a sentence: "the Acme example", "your repositories". */
export const graphPhrase = (db: Database): string => (db === "acme" ? "the Acme example" : "your repositories");

/** Labels a route can pass through. Everything else is a record about the scan, not a step an attacker takes. */
export const ROUTE_LABELS: ReadonlySet<string> = new Set(["Identity", "Credential", "Job", "Principal", "Resource", "Agent", "McpServer"]);

// ---------------------------------------------------------------------------------------------------------------
// Keys in URLs

/** The node's page. Keys hold ":", "/", "@" and "#", so the key is one encoded path segment. */
export function nodeHref(key: string, db?: Database): string {
  return `/node/${encodeURIComponent(key)}${db ? `?db=${db}` : ""}`;
}

/** The key from the route parameter. The router leaves reserved escapes (%2F, %3A, %40, %23) in place: decode them. */
export function decodeKey(raw: string | undefined | null): string | null {
  if (!raw) return null;
  let key: string;
  try {
    key = decodeURIComponent(raw);
  } catch {
    // A bare "%" (the router already turned %25 back into "%"): decode the escapes that are whole, keep the rest.
    key = raw.replace(/(?:%[0-9A-Fa-f]{2})+/g, (m) => { try { return decodeURIComponent(m); } catch { return m; } });
  }
  return key.trim() ? key : null;
}

/** The key from the raw address ("/node/<encoded key>"), which still holds every escape exactly; null for /node. */
export function keyFromPath(pathname: string): string | null {
  const m = /^\/node\/([^/]+)\/?$/.exec(pathname);
  return m ? decodeKey(m[1]) : null;
}

export const isDatabase = (v: unknown): v is Database => v === "acme" || v === "repos";

// ---------------------------------------------------------------------------------------------------------------
// Relationships

/** The wording of each attack relationship, as the scanner words them (src/foothold/vocab.py), keyed into VERB_MEANING. */
const ATTACK_VERB: Record<string, string> = {
  HOLDS: "holds", AUTHENTICATES_AS: "signs in as", CAN_RUN_CODE_IN: "runs code in", ASSUMES_VIA_OIDC: "assumes through OIDC",
  CAN_ESCALATE_TO: "escalates to", ALLOWED: "is allowed on", CAN_INSTRUCT: "can instruct", RUNS_IN: "runs in", CONNECTS_TO: "connects to",
};

/** The other relationship types: a verb and one line on what it records. */
const OTHER_RELS: Record<string, [verb: string, meaning: string]> = {
  RUNS_ON: ["runs on", "a CI job runs on this machine"],
  CAN_ASSUME: ["can assume", "one AWS identity can take on a role"],
  EVIDENCED_BY: ["is backed by", "a fact about this node was read from this file line"],
  CITES: ["cites", "a route points to the file lines that prove its steps"],
  IN_FILE: ["is in", "a fact was read from this file"],
  STEP: ["passes through", "a route passes through this node as one of its steps"],
  STARTS_AT: ["starts at", "a route begins at this foothold"],
  REACHES: ["reaches", "a route ends at this crown jewel"],
  CLOSES: ["closes", "a fix, or the fix plan, closes this route"],
  TESTED: ["was tested on", "a fix was tried on a copy of the graph against this route"],
  EDITS: ["edits", "a fix changes this file"],
  BREAKS: ["breaks", "a fix would stop access the business needs"],
  OBSERVED: ["found", "the scan found this route"],
  READ: ["read", "the scan read this file"],
  INCLUDES: ["includes", "the fix plan includes this fix"],
  USES_TECHNIQUE: ["uses", "a route uses a known escalation technique"],
  CAN_USE: ["can use", "an AWS identity holds the permissions a technique needs"],
  EXPECTS: ["expects", "an intended flow needs access to this resource"],
  FLOW_FROM: ["comes from", "an intended flow starts at this job or role"],
  HAS_WORKFLOW: ["has the workflow", "a repository holds this workflow file"],
  HAS_JOB: ["has the job", "a workflow runs this job"],
  CAN_PUSH_TO: ["can push to", "a credential can push commits to this repository"],
  ATTACHED: ["has the policy", "an AWS identity has this set of permissions attached"],
  RUNS_AGENT: ["runs", "a person runs this coding agent"],
  USES: ["uses", "a CI job pulls in this third-party action"],
  ACCEPTS: ["accepts", "an accepted risk covers this route on purpose"],
  MEMBER_OF: ["is a member of", "an AWS identity belongs to this group"],
  RUNS_AS: ["runs as", "a cloud resource runs with this role's permissions"],
};

export interface RelMeaning { verb: string; meaning: string; attack: boolean }

/** A relationship type as a verb and one line of meaning. Unknown types read as their own words. */
export function relMeaning(type: string): RelMeaning {
  const verb = ATTACK_VERB[type];
  if (verb) return { verb, meaning: VERB_MEANING[verb] ?? verb, attack: true };
  const other = OTHER_RELS[type];
  if (other) return { verb: other[0], meaning: other[1], attack: false };
  const words = type.toLowerCase().replaceAll("_", " ");
  return { verb: words, meaning: words, attack: false };
}

/** "This node holds …" for an outgoing relationship, "… holds this node" for an incoming one. */
export const relPhrase = (type: string, out: boolean): string =>
  out ? `This node ${relMeaning(type).verb} …` : `… ${relMeaning(type).verb} this node`;

export interface Neighbour { key: string; label: string; name: string; verdict: string | null }
export interface RelGroup { type: string; out: boolean; total: number; neighbours: Neighbour[] }

const str = (c: Cell | undefined): string => (c === null || c === undefined ? "" : String(c));
const num = (c: Cell | undefined): number => (typeof c === "number" ? c : Number(c ?? 0) || 0);

/** Rows of [type, out, total, [[key, label, name, verdict], …]] as groups: biggest first, outgoing before incoming. */
export function parseGroups(columns: string[], rows: Cell[][]): RelGroup[] {
  const at = (name: string) => columns.indexOf(name);
  const [ti, oi, ni, mi] = [at("type"), at("out"), at("total"), at("neighbours")];
  return rows
    .map((r) => ({
      type: str(r[ti]),
      out: r[oi] === true,
      total: num(r[ni]),
      neighbours: (Array.isArray(r[mi]) ? (r[mi] as Cell[]) : []).filter(Array.isArray).map((m) => {
        const c = m as Cell[];
        return { key: str(c[0]), label: str(c[1]), name: str(c[2]) || str(c[0]), verdict: c[3] === null || c[3] === undefined ? null : str(c[3]) };
      }),
    }))
    .filter((g) => g.type)
    .sort((a, b) => b.total - a.total || Number(b.out) - Number(a.out) || a.type.localeCompare(b.type));
}

/** At most `max` neighbours, taken in turns from each group so every relationship type is seen. */
export function pickNeighbours(groups: RelGroup[], max: number): RelGroup[] {
  const take = groups.map(() => 0);
  let left = Math.max(0, max);
  let more = true;
  while (left > 0 && more) {
    more = false;
    for (let g = 0; g < groups.length && left > 0; g++) {
      if (take[g] < groups[g].neighbours.length) {
        take[g]++;
        left--;
        more = true;
      }
    }
  }
  return groups.map((g, i) => ({ ...g, neighbours: g.neighbours.slice(0, take[i]) })).filter((g) => g.neighbours.length > 0);
}

// ---------------------------------------------------------------------------------------------------------------
// Radial layout

export interface Placed extends Neighbour { type: string; out: boolean; group: number; angle: number; x: number; y: number }
export interface GroupMark { type: string; out: boolean; count: number; angle: number; x: number; y: number }
export interface RadialLayout { width: number; height: number; cx: number; cy: number; radius: number; nodes: Placed[]; groups: GroupMark[]; hidden: number }

/** Room between two relationship types on the ring, in neighbour slots. */
const GROUP_GAP = 0.8;

/**
 * The node in the centre and up to `max` neighbours on a ring around it, the neighbours of one relationship type
 * next to each other with a gap between types. The first neighbour sits straight up; angles run clockwise.
 * `hidden` counts the relationships not drawn.
 */
export function radialLayout(groups: RelGroup[], { width, height, radius, max }: { width: number; height: number; radius: number; max: number }): RadialLayout {
  const cx = width / 2, cy = height / 2;
  const picked = pickNeighbours(groups, max);
  const shown = picked.reduce((n, g) => n + g.neighbours.length, 0);
  const total = groups.reduce((n, g) => n + Math.max(g.total, g.neighbours.length), 0);
  const gaps = picked.length > 1 ? picked.length : 0;
  const units = shown + gaps * GROUP_GAP;
  const step = units > 0 ? (2 * Math.PI) / units : 0;
  const nodes: Placed[] = [];
  const marks: GroupMark[] = [];
  let u = 0;
  picked.forEach((g, gi) => {
    const first = u;
    for (const n of g.neighbours) {
      const angle = -Math.PI / 2 + u * step;
      nodes.push({ ...n, type: g.type, out: g.out, group: gi, angle, x: cx + radius * Math.cos(angle), y: cy + radius * Math.sin(angle) });
      u += 1;
    }
    // The type's word sits on the spoke of its middle neighbour, so it is never left floating in an empty arc.
    const mid = -Math.PI / 2 + (first + Math.floor((g.neighbours.length - 1) / 2)) * step;
    // Neighbouring types' words sit at two depths, so short groups side by side do not print over each other.
    const depth = picked.length > 2 && gi % 2 ? 0.72 : 0.5;
    marks.push({ type: g.type, out: g.out, count: g.neighbours.length, angle: mid, x: cx + radius * depth * Math.cos(mid), y: cy + radius * depth * Math.sin(mid) });
    if (gaps) u += GROUP_GAP;
  });
  return { width, height, cx, cy, radius, nodes, groups: marks, hidden: Math.max(0, total - shown) };
}

/**
 * Where a neighbour's name goes: just outside its dot, running outwards along the spoke so names never overlap.
 * Names on the left half are turned the other way round so no text reads upside down.
 */
export function radialLabel(angle: number, x: number, y: number, gap: number): { x: number; y: number; anchor: "start" | "end"; rotate: number } {
  const deg = (angle * 180) / Math.PI;
  const left = Math.cos(angle) < -1e-9;
  return {
    x: x + gap * Math.cos(angle), y: y + gap * Math.sin(angle),
    anchor: left ? "end" : "start",
    rotate: left ? deg + 180 : deg,
  };
}

/** A line from (x1, y1) to (x2, y2), pulled back `a` from the start and `b` from the end, so arrowheads clear the dots. */
export function trimLine(x1: number, y1: number, x2: number, y2: number, a: number, b: number) {
  const dx = x2 - x1, dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len, uy = dy / len;
  return { x1: x1 + ux * a, y1: y1 + uy * a, x2: x2 - ux * b, y2: y2 - uy * b };
}

/** The few words a neighbour is drawn with: a route's ID, a file's own name (and line), else the node's name. */
export function ringLabel(n: Pick<Neighbour, "key" | "label" | "name">): string {
  if (n.label === "Finding") return n.key;
  if (n.label === "Evidence" || n.label === "SourceFile") return n.name.split("/").pop() || n.name;
  return n.name;
}

/** Text no longer than n characters, with an ellipsis when cut. */
export const shorten = (s: string, n: number): string => (s.length > n ? `${s.slice(0, Math.max(1, n - 1))}…` : s);

// ---------------------------------------------------------------------------------------------------------------
// Properties

export interface Prop { name: string; text: string; json: boolean }

const isJsonText = (s: string) => /^\s*[[{]/.test(s) && (() => { try { JSON.parse(s); return true; } catch { return false; } })();

/** One property value as display text. Lists are joined; JSON text is pretty-printed. */
export function propText(v: unknown): { text: string; json: boolean } {
  if (v === null || v === undefined) return { text: "", json: false };
  if (typeof v === "boolean") return { text: v ? "yes" : "no", json: false };
  if (typeof v === "string") {
    if (isJsonText(v)) return { text: JSON.stringify(JSON.parse(v), null, 2), json: true };
    return { text: v, json: false };
  }
  if (Array.isArray(v) && v.every((x) => x === null || typeof x !== "object")) return { text: v.map((x) => String(x)).join(", "), json: false };
  if (typeof v === "object") return { text: JSON.stringify(v, null, 2), json: true };
  return { text: String(v), json: false };
}

/**
 * A node's properties split into short ones (a key/value list) and long ones (JSON blobs, diffs, patches) that sit
 * behind a toggle. `key` and `name` are left out: the page header shows them.
 */
export function splitProps(props: Record<string, unknown>, longAt = 160): { short: Prop[]; long: Prop[] } {
  const short: Prop[] = [], long: Prop[] = [];
  for (const name of Object.keys(props).sort()) {
    if (name === "key" || name === "name") continue;
    const { text, json } = propText(props[name]);
    if (text === "") continue;
    (json || text.length > longAt || text.includes("\n") ? long : short).push({ name, text, json });
  }
  return { short, long };
}

/** The name a node is shown by: its name, else a fix's title, else file:line for evidence, else its key. */
export function displayName(props: Record<string, unknown>, key: string): string {
  const s = (v: unknown) => (typeof v === "string" && v.trim() ? v : null);
  if (s(props.name)) return s(props.name)!;
  if (s(props.title)) return s(props.title)!;
  if (s(props.file)) return props.line ? `${props.file}:${props.line}` : s(props.file)!;
  return key;
}

// ---------------------------------------------------------------------------------------------------------------
// Evidence files in the repositories store

/** "owner/repo/.github/workflows/ci.yml" → the repository and the path inside it, when the repository is known. */
export function repoOfFile(file: string, repos: Iterable<string>): { repo: string; path: string } | null {
  let best: string | null = null;
  for (const r of repos) {
    if (file.startsWith(`${r}/`) && (!best || r.length > best.length)) best = r;
  }
  return best ? { repo: best, path: file.slice(best.length + 1) } : null;
}

// ---------------------------------------------------------------------------------------------------------------
// Answers rebuilt from the committed Acme scan (web/public/data/acme.json), in the live queries' own columns.
// The committed file holds the attack graph and the routes, not every record, so these are partial: the panel says so.

export type Rows = { columns: string[]; rows: Cell[][] };

export const LIST_COLUMNS = ["label", "name", "key", "relationships"];
export const HEADER_COLUMNS = ["labels", "props", "name", "relationships", "outgoing", "incoming"];
export const GROUP_COLUMNS = ["type", "out", "total", "neighbours"];
export const ROUTE_COLUMNS = ["route", "verdict", "hops", "other_paths", "repo", "foothold", "foothold_key", "jewel", "jewel_key"];
export const REMOVAL_COLUMNS = ["total", "through", "certain"];
export const EVIDENCE_COLUMNS = ["key", "file", "line", "excerpt", "fact", "out", "other", "other_label", "other_key"];

function degrees(data: SiteData): Map<string, { out: number; in: number }> {
  const d = new Map<string, { out: number; in: number }>();
  const get = (k: string) => d.get(k) ?? (d.set(k, { out: 0, in: 0 }), d.get(k)!);
  for (const e of data.graph.edges) { get(e.src).out++; get(e.dst).in++; }
  return d;
}

/** The committed graph's nodes, filtered and ranked as the live list query does. */
export function listFallback(data: SiteData, label: string, q: string, limit = 60): Rows {
  const d = degrees(data);
  const needle = q.trim().toLowerCase();
  const rows = data.graph.nodes
    .filter((n) => (!label || n.label === label) && (!needle || n.key.toLowerCase().includes(needle) || n.name.toLowerCase().includes(needle)))
    .map((n) => { const x = d.get(n.key); return [n.label, n.name || n.key, n.key, (x?.out ?? 0) + (x?.in ?? 0)] as Cell[]; })
    .sort((a, b) => num(b[3]) - num(a[3]) || str(a[2]).localeCompare(str(b[2])))
    .slice(0, limit);
  return { columns: LIST_COLUMNS, rows };
}

/** Label counts from the committed graph. */
export function labelsFallback(data: SiteData): Rows {
  const c = new Map<string, number>();
  for (const n of data.graph.nodes) c.set(n.label, (c.get(n.label) ?? 0) + 1);
  const rows = [...c].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([l, n]) => [l, n] as Cell[]);
  return { columns: ["label", "nodes"], rows };
}

/** The node's header row from the committed scan: a graph node, a route or a piece of evidence. Null when absent. */
export function headerFallback(data: SiteData, key: string): Rows | null {
  const d = degrees(data).get(key) ?? { out: 0, in: 0 };
  const row = (label: string, props: Record<string, Cell>, name: string): Rows =>
    ({ columns: HEADER_COLUMNS, rows: [[[label], props as unknown as Cell, name, d.out + d.in, d.out, d.in]] });
  const n = data.graph.nodes.find((x) => x.key === key);
  if (n) return row(n.label, { key: n.key, name: n.name, layer: n.layer, foothold: n.foothold, crown_jewel: n.crown_jewel }, n.name || n.key);
  const f = data.findings.find((x) => x.id === key);
  if (f) {
    return row("Finding", {
      key: f.id, verdict: f.verdict, foothold: f.foothold.key, jewel: f.jewel.key, hop_count: f.hops.length,
      alternatives: f.alternatives, layers: f.layers, model_dependent: f.model_dependent,
    }, `${f.foothold.name} → ${f.jewel.name}`);
  }
  const e = data.evidence[key];
  if (e) return row("Evidence", { key: e.key, file: e.file, line: e.line, excerpt: e.excerpt }, `${e.file}:${e.line}`);
  return null;
}

/** The node's relationships in the committed attack graph, grouped as the live query groups them. */
export function groupsFallback(data: SiteData, key: string): Rows {
  const nodes = new Map(data.graph.nodes.map((n) => [n.key, n]));
  const groups = new Map<string, { type: string; out: boolean; ms: Cell[][] }>();
  for (const e of data.graph.edges) {
    const out = e.src === key;
    if (!out && e.dst !== key) continue;
    const other = nodes.get(out ? e.dst : e.src);
    const id = `${e.type}\u0000${out}`;
    const g = groups.get(id) ?? (groups.set(id, { type: e.type, out, ms: [] }), groups.get(id)!);
    const k = out ? e.dst : e.src;
    g.ms.push([k, other?.label ?? "", other?.name || k, e.verdict]);
  }
  return { columns: GROUP_COLUMNS, rows: [...groups.values()].map((g) => [g.type, g.out, g.ms.length, g.ms]) };
}

const onRoute = (f: SiteData["findings"][number], key: string) =>
  f.id === key || f.foothold.key === key || f.jewel.key === key || f.hops.some((h) => h.src.key === key || h.dst.key === key);

/** The committed routes that pass through the node (or are the node). */
export function routesFallback(data: SiteData, key: string): Rows {
  const order = { reachable: 0, unknown: 1, unreachable: 2 } as const;
  const rows = data.findings
    .filter((f) => onRoute(f, key))
    .sort((a, b) => order[a.verdict] - order[b.verdict] || a.hops.length - b.hops.length || a.id.localeCompare(b.id))
    .map((f) => [f.id, f.verdict, f.hops.length, f.alternatives, null, f.foothold.name, f.foothold.key, f.jewel.name, f.jewel.key] as Cell[]);
  return { columns: ROUTE_COLUMNS, rows };
}

/** All routes, the routes through the node, and those with no other path (or that start or end at it). */
export function removalFallback(data: SiteData, key: string): Rows {
  let through = 0, certain = 0;
  for (const f of data.findings) {
    const ends = f.foothold.key === key || f.jewel.key === key;
    const step = f.hops.some((h) => h.src.key === key || h.dst.key === key);
    if (ends || step) through++;
    if (ends || (step && !f.alternatives)) certain++;
  }
  return { columns: REMOVAL_COLUMNS, rows: [[data.findings.length, through, certain]] };
}

/** The file lines behind each committed relationship of the node. */
export function evidenceFallback(data: SiteData, key: string): Rows {
  const seen = new Set<string>();
  const rows: Cell[][] = [];
  for (const f of data.findings) {
    for (const h of f.hops) {
      const out = h.src.key === key;
      if (!out && h.dst.key !== key) continue;
      const other = out ? h.dst : h.src;
      for (const ek of h.evidence) {
        const e = data.evidence[ek];
        const id = `${ek}\u0000${h.id}`;
        if (!e || seen.has(id)) continue;
        seen.add(id);
        rows.push([e.key, e.file, e.line, e.excerpt, h.type, out, other.name, other.label, other.key]);
      }
    }
  }
  rows.sort((a, b) => str(a[1]).localeCompare(str(b[1])) || num(a[2]) - num(b[2]));
  return { columns: EVIDENCE_COLUMNS, rows: rows.slice(0, 40) };
}
