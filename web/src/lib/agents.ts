// How a coding agent uses Foothold: the pre-edit hook (`foothold gate`, src/foothold/gate.py and gate_adapters.py),
// the MCP servers on the hosted store (deploy/query/Caddyfile), and the agent part of the Acme graph.
// Everything here is pure except checkAgentEdit and listTools, which call the hosted endpoint.
import { API_BASE, CheckError, fromApi, type CheckChange, type CheckResult, type Scenario } from "./check";
import { QUERY_ORIGIN, type Cell, type LiveResult } from "./live";
import type { SiteData } from "./types";

// ---- the agents -------------------------------------------------------------------------------------------------

export type AgentId = "claude" | "codex" | "gemini";
export const AGENT_IDS: AgentId[] = ["claude", "codex", "gemini"];

/** The coding agents `foothold gate --agent` supports, with their hook contract (README "Agents"). */
export const AGENTS: Record<AgentId, {
  label: string; hook: string; settings: string; edits: string; answer: string; tool: string; mcpFile: string;
}> = {
  claude: {
    label: "Claude Code", hook: "PreToolUse", settings: ".claude/settings.json", edits: "Edit, MultiEdit and Write",
    answer: "deny or ask", tool: "Edit", mcpFile: ".mcp.json",
  },
  codex: {
    label: "Codex", hook: "PreToolUse", settings: ".codex/hooks.json (trusted project) or ~/.codex/hooks.json", edits: "apply_patch (every file in the patch)",
    answer: "deny only: Codex has no ask, so an edit that needs a person is denied with that reason", tool: "apply_patch", mcpFile: "~/.codex/config.toml",
  },
  gemini: {
    label: "Gemini CLI", hook: "BeforeTool", settings: ".gemini/settings.json", edits: "write_file and replace",
    answer: "deny", tool: "replace", mcpFile: ".gemini/settings.json",
  },
};

// ---- hook settings (gate_adapters.config) ----------------------------------------------------------------------

const UNSAFE = /[^\w@%+=:,./-]/;
/** Python's shlex.quote: a word the shell reads back unchanged. */
export const shellQuote = (s: string): string => (!s ? "''" : UNSAFE.test(s) ? `'${s.replaceAll("'", `'"'"'`)}'` : s);

/** The hook command `foothold gate <dir> --print-config` writes: the foothold program, the input folder, the agent. */
export function gateCommand(agent: AgentId, inputDir: string, exe = "/path/to/foothold/.venv/bin/foothold"): string {
  return [exe, "gate", inputDir, ...(agent === "claude" ? [] : ["--agent", agent])].map(shellQuote).join(" ");
}

/** The hook configuration for one agent, key for key what `foothold gate --print-config` prints. */
export function gateConfig(agent: AgentId, command: string): object {
  if (agent === "codex") {
    return { hooks: { PreToolUse: [{ matcher: "^apply_patch$", hooks: [{ type: "command", command }] }] } };
  }
  if (agent === "gemini") {
    return { hooks: { BeforeTool: [{ matcher: "write_file|replace", hooks: [{ type: "command", command }] }] } };
  }
  return { hooks: { PreToolUse: [{ matcher: "Edit|MultiEdit|Write", hooks: [{ type: "command", command, timeout: 120 }] }] } };
}

/** The command that prints the hook settings for a reader's own input folder. */
export const printConfigCommand = (agent: AgentId, inputDir = "infra/foothold"): string =>
  ["uv run foothold gate", shellQuote(inputDir), ...(agent === "claude" ? [] : ["--agent", agent]), "--print-config"].join(" ");

// ---- an edit, as each agent sends it -----------------------------------------------------------------------------

export interface AgentEdit { file: string; old_string: string; new_string: string }

/**
 * A one-hunk unified diff as the edit an agent's Edit tool makes: the hunk's old side is old_string and its new side
 * new_string. Null for anything but one file with one hunk.
 */
export function editFromPatch(patch: string): AgentEdit | null {
  const lines = patch.replace(/\r\n/g, "\n").split("\n");
  const plus = lines.find((l) => l.startsWith("+++ "));
  const heads = lines.map((l, i) => [l, i] as const).filter(([l]) => l.startsWith("@@"));
  if (!plus || heads.length !== 1) return null;
  const file = plus.slice(4).trim().replace(/^b\//, "");
  const m = /^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@/.exec(heads[0][0]);
  if (!m) return null;
  let oldLeft = m[1] === undefined ? 1 : Number(m[1]);
  let newLeft = m[2] === undefined ? 1 : Number(m[2]);
  const oldLines: string[] = [], newLines: string[] = [];
  for (let i = heads[0][1] + 1; i < lines.length && (oldLeft > 0 || newLeft > 0); i++) {
    const l = lines[i];
    if (l.startsWith("\\")) continue; // "\ No newline at end of file"
    const tag = l[0] ?? " ", text = l.slice(1);
    if (tag === " ") { oldLines.push(text); newLines.push(text); oldLeft--; newLeft--; }
    else if (tag === "-") { oldLines.push(text); oldLeft--; }
    else if (tag === "+") { newLines.push(text); newLeft--; }
    else return null;
  }
  return { file, old_string: oldLines.join("\n"), new_string: newLines.join("\n") };
}

/** The same edit as a Codex apply_patch body: lines both sides share become context, the rest - and +. */
export function applyPatchText(file: string, oldText: string, newText: string): string {
  const a = oldText.split("\n"), b = newText.split("\n");
  let pre = 0;
  while (pre < a.length && pre < b.length && a[pre] === b[pre]) pre++;
  let suf = 0;
  while (suf < a.length - pre && suf < b.length - pre && a[a.length - 1 - suf] === b[b.length - 1 - suf]) suf++;
  const body = [
    ...a.slice(0, pre).map((l) => ` ${l}`),
    ...a.slice(pre, a.length - suf).map((l) => `-${l}`),
    ...b.slice(pre, b.length - suf).map((l) => `+${l}`),
    ...a.slice(a.length - suf).map((l) => ` ${l}`),
  ];
  return ["*** Begin Patch", `*** Update File: ${file}`, "@@", ...body, "*** End Patch"].join("\n");
}

/**
 * The fields of the hook event the gate reads, as each agent sends them on stdin. `root` is the input folder relative
 * to where the hook runs (a Foothold checkout: fixtures/acme), so `foothold gate fixtures/acme < event.json` gives the
 * same answer locally.
 */
export function hookEvent(agent: AgentId, edit: AgentEdit, root = "fixtures/acme"): object {
  const path = `${root}/${edit.file}`;
  if (agent === "codex") return { tool_name: "apply_patch", tool_input: { command: applyPatchText(path, edit.old_string, edit.new_string) } };
  if (agent === "gemini") return { tool_name: "replace", tool_input: { file_path: path, old_string: edit.old_string, new_string: edit.new_string } };
  return { hook_event_name: "PreToolUse", tool_name: "Edit", tool_input: { file_path: path, old_string: edit.old_string, new_string: edit.new_string } };
}

// ---- the answer -------------------------------------------------------------------------------------------------

export type Decision = "deny" | "ask" | "none";
export interface FlowBreak { id: string; before: string | null; after: string | null }
export interface GateAnswer {
  decision: Decision; reason: string; result: CheckResult; flows: FlowBreak[];
  source: "live" | "recorded"; ms: number | null;
}

/** The reason the agent reads: the gate's own, with a note in front when an agent that has no "ask" must deny. */
export const agentReason = (agent: AgentId, decision: Decision, reason: string): string =>
  decision === "ask" && agent !== "claude" ? `A person should review this edit first. ${reason}` : reason;

/** What the hook prints on stdout for one agent, or null when it prints nothing (gate_adapters.output). */
export function hookOutput(agent: AgentId, decision: Decision, reason: string): object | null {
  if (decision !== "deny" && decision !== "ask") return null;
  if (agent === "claude") {
    return { hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: decision, permissionDecisionReason: reason } };
  }
  const why = agentReason(agent, decision, reason);
  if (agent === "codex") {
    return { hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: why } };
  }
  return { decision: "deny", reason: why };
}

/** The decision in words for a reader, and what the chosen agent does with it. */
export function decisionView(decision: Decision, agent: AgentId): { word: string; tone: "rope" | "chalk" | "lichen"; line: string } {
  const name = AGENTS[agent].label;
  if (decision === "deny") return { word: "Deny", tone: "rope", line: `${name} does not make the edit. It reads the reason and can try a narrower change.` };
  if (decision === "ask") {
    return agent === "claude"
      ? { word: "Ask", tone: "chalk", line: "Claude Code pauses and asks a person to approve or refuse the edit." }
      : { word: "Ask", tone: "chalk", line: `${name} has no "ask", so the edit is denied with a note that a person should review it.` };
  }
  return { word: "Allow", tone: "lichen", line: `Foothold has no objection. The hook prints nothing, so ${name}'s usual permission rules decide.` };
}

const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** The changes the gate counts against an edit: opened, then stronger, in its order (ScanDiff.regressions). */
export const regressionsOf = (r: CheckResult): CheckChange[] =>
  [...r.opened, ...r.changed].filter((c) => r.regressions.includes(c.id));

/** The reason the gate gives for a denied edit, line for line as gate._reason writes it. */
export function gateReason(file: string, r: CheckResult, flows: FlowBreak[]): string {
  const regressions = regressionsOf(r);
  const parts: string[] = [];
  if (regressions.length) parts.push(`opens or strengthens ${count(regressions.length, "attack path")}`);
  if (flows.length) parts.push(`breaks ${count(flows.length, "intended flow")}`);
  const lines = [`Foothold: this edit to ${file} ${parts.join(" and ")}.`];
  for (const c of regressions) {
    const what = c.kind === "opened" ? "opened" : `stronger (${c.reasons.join(", ")})`;
    lines.push(`- ${what} ${c.id} ${c.verdict}: ${c.route.join(" → ")}`);
  }
  for (const f of flows) lines.push(`- intended flow ${f.id}: ${f.before} -> ${f.after ?? "missing"}`);
  lines.push(
    "Make a narrower change. On a copy with this edit, `foothold why` shows the evidence for each hop and `foothold fix` " +
      "tests fixes that keep the intended flows.",
  );
  return lines.join("\n");
}

/** One sentence on what the edit changes, for the line under the decision. */
export function answerSummary(a: GateAnswer): string {
  const r = a.result;
  const opened = r.opened.filter((c) => r.regressions.includes(c.id)).length;
  const stronger = regressionsOf(r).length - opened;
  const parts: string[] = [];
  if (opened) parts.push(`opens ${count(opened, "route")} to a crown jewel`);
  if (stronger) parts.push(`makes ${count(stronger, "route")} stronger`);
  if (a.flows.length) parts.push(`breaks ${count(a.flows.length, "intended flow")}`);
  if (r.closed.length) parts.push(`closes ${count(r.closed.length, "route")}`);
  if (parts.length) return `This edit ${parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0]}.`;
  if (a.decision === "ask") return "Foothold cannot judge this edit on its own.";
  return "No route opens or gets stronger, and no intended flow breaks.";
}

type ApiDecision = Parameters<typeof fromApi>[0];

/** The hosted check's answer (POST /api/v1/check-edit) as a gate answer. */
export function fromCheckEdit(json: ApiDecision, ms: number | null): GateAnswer {
  const flows = json.broken_flows.map((f) =>
    typeof f === "string" ? { id: f, before: "reachable", after: null } : { id: f.id, before: (f as FlowBreak).before ?? null, after: (f as FlowBreak).after ?? null });
  return { decision: json.decision, reason: json.reason ?? "", result: fromApi(json), flows, source: "live", ms };
}

/**
 * The answer recorded for a preset when the site was built (scripts/export_scenarios.py). The recording keeps which
 * intended flows broke but not their new state, so a broken flow reads "not reachable", which is what broken means.
 */
export function recordedAnswer(s: Scenario): GateAnswer {
  const r = s.result;
  const flows = r.broken_flows.map((id) => ({ id, before: "reachable", after: "not reachable" }));
  const decision: Decision = r.blocked ? "deny" : "none";
  return { decision, reason: decision === "deny" ? gateReason(s.file, r, flows) : "", result: r, flows, source: "recorded", ms: null };
}

/** Ask the hosted foothold api whether an edit opens a route or breaks a flow. Throws CheckError. */
export async function checkAgentEdit(edit: AgentEdit, { signal, timeoutMs = 60000 }: { signal?: AbortSignal; timeoutMs?: number } = {}): Promise<GateAnswer> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  signal?.addEventListener("abort", () => ctl.abort(), { once: true });
  const t0 = performance.now();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/check-edit`, {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: ctl.signal,
      body: JSON.stringify({ file_path: edit.file, old_string: edit.old_string, new_string: edit.new_string }),
    });
  } catch {
    throw new CheckError(signal?.aborted ? "Cancelled." : ctl.signal.aborted ? "The check endpoint did not answer in time." : "The check endpoint is not reachable.", 0);
  } finally {
    clearTimeout(timer);
  }
  const json = (await res.json().catch(() => null)) as (ApiDecision & { error?: { message?: string } }) | null;
  if (!res.ok || !json || json.error) throw new CheckError(json?.error?.message ?? `The check endpoint answered ${res.status}.`, res.status);
  return fromCheckEdit(json, performance.now() - t0);
}

/** The three edits the demo offers, each one of the recorded pull requests (web/public/data/scenarios.json). */
export const GATE_PRESETS: { scenario: string; label: string; expect: string; task: string; hint: string }[] = [
  {
    scenario: "new-mcp-server", label: "Add an MCP server", expect: "Opens a route",
    task: "Asked to query the warehouse tables, the agent adds a community MCP server to the API repository's .mcp.json. It starts the server with npx and gives it the acme-data AWS profile.",
    hint: "Try deleting the new server's env block, or pin the package to an exact version (warehouse-helper@1.4.2): either way the check allows it.",
  },
  {
    scenario: "pin-action", label: "Pin a GitHub Action", expect: "Safe",
    task: "Asked to harden the deploy workflow, the agent pins the third-party action changed-files to a commit, so whoever controls the tag can no longer change the code it runs.",
    hint: "Try deleting a space before steps: so the YAML no longer parses. Foothold cannot read the file, so it asks a person.",
  },
  {
    scenario: "drop-passrole", label: "Remove iam:PassRole", expect: "Breaks an intended flow",
    task: "Asked to close the preview role's escalation, the agent deletes iam:PassRole from the role's policy. That closes routes, but the preview job needs it to start its own functions.",
    hint: "Try putting \"iam:PassRole\" back: the check allows it. The fix Foothold picked keeps it but limits it to one role (see the fix plan).",
  },
];

// ---- the graph over MCP -----------------------------------------------------------------------------------------

export interface McpServer { name: string; path: string; what: string; tools: string }
/** The MCP servers on the hosted endpoint (deploy/query/Caddyfile). All three are read-only and need no credential. */
export const MCP_SERVERS: McpServer[] = [
  { name: "foothold-acme", path: "/mcp", what: "Relate's own MCP server on the Acme example store", tools: "relate" },
  { name: "foothold-repos", path: "/repos/mcp", what: "Relate's own MCP server on the repositories store (real data)", tools: "relate" },
  { name: "foothold-tools", path: "/foothold/mcp", what: "Foothold's own tools on the Acme scan, with the edit check", tools: "foothold" },
];
export const mcpUrl = (s: McpServer, origin = QUERY_ORIGIN) => `${origin}${s.path}`;

export type McpClient = AgentId | "json";

/** Commands that add the servers to one client, one per server. Null for a client configured only by file. */
export function mcpAddCommands(client: McpClient, servers = MCP_SERVERS): string | null {
  const line = (s: McpServer) => {
    if (client === "claude") return `claude mcp add --transport http ${s.name} ${mcpUrl(s)}`;
    if (client === "codex") return `codex mcp add ${s.name} --url ${mcpUrl(s)}`;
    if (client === "gemini") return `gemini mcp add --transport http ${s.name} ${mcpUrl(s)}`;
    return null;
  };
  if (client === "json") return null;
  return servers.map((s) => `# ${s.what}\n${line(s)}`).join("\n");
}

/** The same servers as the client's configuration file. */
export function mcpConfigFile(client: McpClient, servers = MCP_SERVERS): { file: string; lang: "json" | "bash"; text: string } {
  if (client === "codex") {
    return { file: AGENTS.codex.mcpFile, lang: "bash", text: servers.map((s) => `[mcp_servers.${s.name}]\nurl = "${mcpUrl(s)}"`).join("\n\n") };
  }
  const entry = (s: McpServer) => (client === "gemini" ? { httpUrl: mcpUrl(s) } : { type: "http", url: mcpUrl(s) });
  const file = client === "gemini" ? AGENTS.gemini.mcpFile : client === "claude" ? AGENTS.claude.mcpFile : "the client's mcpServers block";
  return { file, lang: "json", text: JSON.stringify({ mcpServers: Object.fromEntries(servers.map((s) => [s.name, entry(s)])) }, null, 2) };
}

export interface McpTool { name: string; args: string[]; line: string }

/** Plain one-line answers to "what does this tool do", by tool name. */
export const TOOL_LINES: Record<string, string> = {
  read_cypher: "Runs one read-only Cypher statement and returns the rows. Writes are refused.",
  get_schema: "Lists the node labels, their properties and the relationship types between them.",
  list_paths: "Every route from a foothold to a crown jewel, with its verdict. Filter by crown jewel with to.",
  explain_path: "Every hop of one route, with the file, line and text behind it.",
  choke_points: "The nodes the most routes pass through: the best places to cut.",
  blast_radius: "Everything one identity, credential, job or role can reach.",
  who_can_reach: "Everyone and everything with a route to one crown jewel.",
  tested_fixes: "Fixes tried on a copy of the inputs: what each closes, what it breaks, and its patch.",
  check_edit: "Would writing this file open a route or break an intended flow? Answers deny, ask or none, with the reason.",
  check_patch: "The same check for a unified diff: routes opened and closed, intended flows broken.",
};

/** The tools Relate's read-only MCP server offers (checked with tools/list on /mcp and /repos/mcp). */
export const RELATE_TOOLS: McpTool[] = [
  { name: "read_cypher", args: ["statement", "parameters", "timeout_seconds"], line: TOOL_LINES.read_cypher },
  { name: "get_schema", args: ["sample_size"], line: TOOL_LINES.get_schema },
];
/** Foothold's tools on /foothold/mcp as last checked; the page asks the server again (tools/list) when it opens. */
export const FOOTHOLD_TOOLS: McpTool[] = [
  ["list_paths", ["to"]], ["explain_path", ["finding_id"]], ["choke_points", ["limit"]], ["blast_radius", ["node"]],
  ["who_can_reach", ["jewel"]], ["tested_fixes", ["finding_id"]], ["check_edit", ["file_path", "new_content"]], ["check_patch", ["patch"]],
].map(([name, args]) => ({ name: name as string, args: args as string[], line: TOOL_LINES[name as string] }));

/** The tools in a JSON-RPC tools/list answer. Throws when the answer has none. */
export function parseToolsList(body: unknown): McpTool[] {
  const tools = (body as { result?: { tools?: unknown } } | null)?.result?.tools;
  if (!Array.isArray(tools)) throw new Error("The answer lists no tools.");
  return tools.flatMap((t: unknown) => {
    const tool = t as { name?: unknown; description?: unknown; inputSchema?: { properties?: Record<string, unknown> } } | null;
    if (!tool || typeof tool.name !== "string") return [];
    const own = typeof tool.description === "string" ? tool.description.replace(/^Read-only\.\s*/, "").split("\n")[0] : "";
    return [{ name: tool.name, args: Object.keys(tool.inputSchema?.properties ?? {}), line: TOOL_LINES[tool.name] ?? own }];
  });
}

/** Ask an MCP server on the hosted endpoint for its tools (streamable HTTP, one JSON-RPC POST, no session). */
export async function listTools(path: string, { signal, timeoutMs = 20000 }: { signal?: AbortSignal; timeoutMs?: number } = {}): Promise<McpTool[]> {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  signal?.addEventListener("abort", () => ctl.abort(), { once: true });
  try {
    const res = await fetch(`${import.meta.env.DEV ? "/live" : QUERY_ORIGIN}${path}`, {
      method: "POST", signal: ctl.signal,
      headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18" },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list", params: {} }),
    });
    if (!res.ok) throw new Error(`The MCP server answered ${res.status}.`);
    return parseToolsList(await res.json());
  } finally {
    clearTimeout(timer);
  }
}

/** Questions an agent can ask once the servers are added, with the tool it would call. */
export const EXAMPLE_QUESTIONS: { question: string; tool: string; server: string }[] = [
  { question: "Which routes reach the customer data bucket, and what file and line is behind each hop?", tool: "list_paths, then explain_path", server: "foothold-tools" },
  { question: "If Sam's GitHub token leaked, what could someone reach with it?", tool: "blast_radius", server: "foothold-tools" },
  { question: "Before I add this MCP server to .mcp.json, would it open a route to production data?", tool: "check_edit", server: "foothold-tools" },
  { question: "Which agents can someone outside the company instruct, and what can those agents touch?", tool: "read_cypher", server: "foothold-acme" },
];

// ---- agents in the graph ----------------------------------------------------------------------------------------

/** Who runs or can instruct each agent, the MCP servers it starts, what those hold, and the CI job it runs in. */
export const AGENT_CHAIN_CYPHER = `MATCH (a:Agent)
RETURN a.name AS agent, a.product AS product, a.surface AS runs_on, a.evidence AS evidence,
  COLLECT { MATCH (i:Identity)-[:RUNS_AGENT]->(a) RETURN i.name } AS run_by,
  COLLECT { MATCH (i:Identity)-[r:CAN_INSTRUCT]->(a) RETURN [i.name, r.verdict, r.via] } AS instructed_by,
  COLLECT { MATCH (a)-[:CONNECTS_TO]->(m:McpServer) RETURN [m.name, m.command, m.file] } AS mcp_servers,
  COLLECT { MATCH (a)-[:CONNECTS_TO]->(:McpServer)<-[r:CAN_RUN_CODE_IN]-(i:Identity) RETURN DISTINCT [i.name, r.via] } AS server_code_from,
  COLLECT { MATCH (a)-[:CONNECTS_TO]->(:McpServer)-[:HOLDS]->(c:Credential) RETURN DISTINCT [c.key, c.scope] } AS credentials,
  COLLECT { MATCH (a)-[:RUNS_IN]->(j:Job) RETURN j.name } AS runs_in,
  COLLECT { MATCH (a)-[:RUNS_IN]->(:Job)-[:ASSUMES_VIA_OIDC]->(p:Principal) RETURN DISTINCT p.name } AS job_roles
ORDER BY runs_on DESC, agent`;

/**
 * The same query's answer on the committed store (stores/acme.rl, the file the hosted store serves), shown when the
 * store does not answer. The committed acme.json keeps only nodes on a route, so it cannot rebuild every agent.
 */
export const AGENT_CHAIN_RECORDED: { columns: string[]; rows: Cell[][] } = {
  columns: ["agent", "product", "runs_on", "evidence", "run_by", "instructed_by", "mcp_servers", "server_code_from", "credentials", "runs_in", "job_roles"],
  rows: [
    [
      "lena-claude-code", "claude-code", "local", "identities.yml:53", ["Lena (data engineer laptop)"], [],
      [["aws-docs", "npx -y @example-mcp/aws-helper", "repos/acme-api/.mcp.json"]],
      [["Maintainer of @example-mcp/aws-helper (MCP server)", "unpinned MCP server package @example-mcp/aws-helper"]],
      [["lena-aws-cli", "profile acme-data in ~/.aws/config"]], [], [],
    ],
    [
      "claude-code-action in triage", "claude-code-action", "ci", "repos/acme-web/.github/workflows/triage.yml:21", [],
      [["Any GitHub user", "unknown", "anthropics/claude-code-action with allowed_non_write_users set, on issues"]], [], [], [], ["triage"], ["gha-triage"],
    ],
  ],
};

export interface AgentChain {
  agent: string; product: string; runsOn: string; evidence: string;
  runBy: string[]; instructedBy: { name: string; verdict: string; via: string }[];
  servers: { name: string; command: string; file: string }[]; serverCodeFrom: { name: string; via: string }[];
  credentials: { key: string; scope: string }[]; jobs: string[]; jobRoles: string[];
}

const strs = (c: Cell | undefined): string[] => (Array.isArray(c) ? c.map((x) => (x === null ? "" : String(x))) : []);
const tuples = (c: Cell | undefined): string[][] => (Array.isArray(c) ? c.map((x) => strs(x)) : []);
const text = (c: Cell | undefined): string => (c === null || c === undefined ? "" : String(c));

/** The agent chain query's rows as one record per agent; columns are found by name. */
export function agentChains(r: { columns: string[]; rows: Cell[][] }): AgentChain[] {
  const at = (row: Cell[], name: string) => row[r.columns.indexOf(name)];
  return r.rows.map((row) => ({
    agent: text(at(row, "agent")), product: text(at(row, "product")), runsOn: text(at(row, "runs_on")), evidence: text(at(row, "evidence")),
    runBy: strs(at(row, "run_by")).filter(Boolean),
    instructedBy: tuples(at(row, "instructed_by")).map(([name, verdict, via]) => ({ name, verdict: verdict ?? "", via: via ?? "" })),
    servers: tuples(at(row, "mcp_servers")).map(([name, command, file]) => ({ name, command: command ?? "", file: file ?? "" })),
    serverCodeFrom: tuples(at(row, "server_code_from")).map(([name, via]) => ({ name, via: via ?? "" })),
    credentials: tuples(at(row, "credentials")).map(([key, scope]) => ({ key, scope: scope ?? "" })),
    jobs: strs(at(row, "runs_in")).filter(Boolean), jobRoles: strs(at(row, "job_roles")).filter(Boolean),
  }));
}

/** Routes with a step through an agent or an MCP server, each with its steps in order. */
export const AGENT_ROUTES_CYPHER = `MATCH (f:Finding)-[:REACHES]->(r:Resource)
WHERE EXISTS { MATCH (f)-[:STEP]->(n) WHERE n:Agent OR n:McpServer }
RETURN f.key AS id, f.verdict AS verdict, r.name AS crown_jewel, f.hop_count AS hops,
  f.model_dependent AS model_dependent,
  COLLECT { MATCH (f)-[s:STEP]->(n) RETURN coalesce(n.name, n.key) ORDER BY s.order } AS route,
  COLLECT { MATCH (f)-[:STEP]->(n) WHERE n:Agent OR n:McpServer RETURN n.name } AS through
ORDER BY verdict, hops, id`;

const AGENT_LABELS = new Set(["Agent", "McpServer"]);

/** The routes query's answer rebuilt from the committed scan, in the query's order. */
export function agentRoutesFallback(data: SiteData): Omit<LiveResult, "ms"> {
  const rows = data.findings
    .filter((f) => f.hops.some((h) => AGENT_LABELS.has(h.dst.label) || AGENT_LABELS.has(h.src.label)))
    .map((f) => {
      const nodes = f.hops.length ? [f.hops[0].src, ...f.hops.map((h) => h.dst)] : [];
      return [
        f.id, f.verdict, f.jewel.name, f.hops.length, f.model_dependent,
        nodes.map((n) => n.name || n.key), nodes.filter((n) => AGENT_LABELS.has(n.label)).map((n) => n.name),
      ] as Cell[];
    })
    .sort((a, b) => String(a[1]).localeCompare(String(b[1])) || Number(a[3]) - Number(b[3]) || String(a[0]).localeCompare(String(b[0])));
  return { columns: ["id", "verdict", "crown_jewel", "hops", "model_dependent", "route", "through"], rows };
}
