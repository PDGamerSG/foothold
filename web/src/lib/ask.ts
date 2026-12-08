// Ask the graph in plain words. A question is matched to one of the catalog's named queries and its
// parameters are taken from the node names it mentions. No language model: every answer is a fixed,
// reviewed Cypher statement, so the reader can see exactly which query ran.
import type { GraphNode, SiteData } from "./types";

export interface Routed { query: string; params: Record<string, string>; why: string }

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9@/.:-]+/g, " ").trim();

/** Words in a node's name that are specific enough to identify it ("sam", "priya", "db-password"). */
function handles(n: GraphNode): string[] {
  const name = norm(n.name);
  const words = name.split(" ").filter((w) => w.length >= 3 && !STOP.has(w));
  // Parts of hyphenated names ("acme-prod-customer-data" answers to "customer"), only for crown jewels and
  // footholds, whose parts are distinctive.
  const parts = n.crown_jewel || n.foothold
    ? words.flatMap((w) => w.split(/[-_/:@.]+/)).filter((w) => w.length >= 5 && !STOP.has(w))
    : [];
  return [name, ...words, ...parts];
}
const STOP = new Set(["the", "any", "user", "laptop", "engineer", "backend", "frontend", "data", "maintainer", "server", "mcp",
  "box", "build", "self-hosted", "contractor", "github", "prod", "acme", "role", "job", "of", "and", "for", "with",
  "example", "third", "party", "changed", "files", "helper"]);

/** Nodes the question names, best match first: whole names beat single words, longer beat shorter. */
export function mentions(q: string, nodes: GraphNode[]): GraphNode[] {
  const text = ` ${norm(q)} `;
  const scored: [GraphNode, number][] = [];
  for (const n of nodes) {
    let best = 0;
    for (const h of handles(n)) {
      if (text.includes(` ${h} `) || (h.length > 6 && text.includes(h))) best = Math.max(best, h === norm(n.name) ? 100 + h.length : h.length);
    }
    if (n.key === "github:anyone" && /\b(anyone|outsider|any github user|stranger|fork|public)\b/.test(text)) best = Math.max(best, 90);
    if (best) scored.push([n, best]);
  }
  return scored.sort((a, b) => b[1] - a[1]).map(([n]) => n);
}

const has = (q: string, re: RegExp) => re.test(q.toLowerCase());

/** Match a question to a named query and its parameters. */
export function route(question: string, data: SiteData): Routed {
  const q = question.trim();
  const named = mentions(q, data.graph.nodes);
  const jewel = named.find((n) => n.crown_jewel);
  const start = named.find((n) => !n.crown_jewel);
  const foothold = named.find((n) => n.foothold);

  if (foothold && jewel && has(q, /\b(how|route|routes|path|paths|shortest|get to|gets to)\b/)) {
    return { query: "ranked-routes", params: { foothold: foothold.key, jewel: jewel.key }, why: `the shortest routes from ${foothold.name} to ${jewel.name}` };
  }
  if (has(q, /\b(break|breaks|broke|business|intended)\b/)) return { query: "fixes-that-break", params: {}, why: "fixes rejected because they break an intended flow" };
  if (has(q, /\b(fix|fixes|patch|patches|remediat\w*|close|closes)\b/)) return { query: "fix-coverage", params: {}, why: "tested fixes ranked by the routes they close" };
  if (has(q, /\b(choke|bottleneck|converge|most routes|pass through|single point)\b/)) {
    return has(q, /\b(fact|edge|relationship|permission|link)\b/)
      ? { query: "choke-edges", params: {}, why: "the single facts that carry the most routes" }
      : { query: "choke-points", params: {}, why: "the nodes the most routes pass through" };
  }
  if (has(q, /\b(technique|techniques|escalat\w*|att&ck|attack|mitre)\b/)) return { query: "technique-exposure", params: {}, why: "escalation techniques on routes and who can use them" };
  if (has(q, /\b(unknown|undecided|unsure|cannot decide|can't decide|why unknown)\b/)) return { query: "undecided-hops", params: {}, why: "the hops the scan could not decide" };
  const quoted = q.match(/["“']([^"”']{3,})["”']/);
  if (quoted) return { query: "search-evidence", params: { text: quoted[1] }, why: `evidence that mentions “${quoted[1]}”` };
  if (has(q, /\b(file|files|evidence|source|line|config)\b/)) return { query: "evidence-hotspots", params: {}, why: "the input files behind the most routes" };
  if (jewel && (has(q, /\b(who|what|which|reach|reaches|access|read|get)\b/) || !start)) {
    return { query: "who-can-reach", params: { jewel: jewel.key }, why: `everything that can reach ${jewel.name}` };
  }
  if (start) return { query: "blast-radius", params: { key: start.key }, why: `everything ${start.name} reaches if it is compromised` };
  return { query: "exposure", params: {}, why: "footholds ranked by the crown jewels and routes they reach" };
}

export const EXAMPLES = [
  "Who can reach db-password?",
  "What does Sam's laptop reach if it is stolen?",
  "How does any GitHub user get to the customer data?",
  "Which fix closes the most routes?",
  "Where do the routes converge?",
  "Which fixes break the business?",
  "Which files are behind the most routes?",
  "Which footholds are most exposed?",
];
