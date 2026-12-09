import { describe, expect, it } from "vitest";
import site from "../../public/data/acme.json";
import raw from "../../public/data/scenarios.json";
import {
  AGENT_CHAIN_RECORDED, AGENT_IDS, agentChains, answerSummary, agentRoutesFallback, applyPatchText, decisionView, editFromPatch, FOOTHOLD_TOOLS,
  fromCheckEdit, GATE_PRESETS, gateCommand, gateConfig, gateReason, hookEvent, hookOutput, mcpAddCommands, mcpConfigFile,
  parseToolsList, printConfigCommand, recordedAnswer, shellQuote,
} from "./agents";
import type { Scenario } from "./check";
import type { SiteData } from "./types";

const scenarios = (raw as unknown as { scenarios: Scenario[] }).scenarios;
const byId = (id: string) => scenarios.find((s) => s.id === id)!;
const data = site as unknown as SiteData;

describe("hook settings", () => {
  it("quote a path the way shlex does", () => {
    expect(shellQuote("/opt/foothold/bin/foothold")).toBe("/opt/foothold/bin/foothold");
    expect(shellQuote("/Users/me/My Repo")).toBe("'/Users/me/My Repo'");
    expect(shellQuote("it's")).toBe(`'it'"'"'s'`);
    expect(shellQuote("")).toBe("''");
  });
  it("name the agent in the command except for Claude Code", () => {
    expect(gateCommand("claude", "/r/infra", "foothold")).toBe("foothold gate /r/infra");
    expect(gateCommand("codex", "/r/my infra", "foothold")).toBe("foothold gate '/r/my infra' --agent codex");
    expect(printConfigCommand("gemini")).toBe("uv run foothold gate infra/foothold --agent gemini --print-config");
  });
  it("match what foothold gate --print-config prints", () => {
    // Printed by `uv run foothold gate fixtures/acme --agent <a> --print-config`, with the command replaced by "CMD".
    expect(JSON.stringify(gateConfig("claude", "CMD"), null, 2)).toBe(`{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|MultiEdit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "CMD",
            "timeout": 120
          }
        ]
      }
    ]
  }
}`);
    expect(gateConfig("codex", "CMD")).toEqual({ hooks: { PreToolUse: [{ matcher: "^apply_patch$", hooks: [{ type: "command", command: "CMD" }] }] } });
    expect(gateConfig("gemini", "CMD")).toEqual({ hooks: { BeforeTool: [{ matcher: "write_file|replace", hooks: [{ type: "command", command: "CMD" }] }] } });
  });
});

describe("presets", () => {
  it("each is a recorded scenario with one hunk", () => {
    for (const p of GATE_PRESETS) {
      const s = byId(p.scenario);
      expect(s, p.scenario).toBeTruthy();
      const e = editFromPatch(s.patch);
      expect(e?.file, p.scenario).toBe(s.file);
      expect(e!.old_string).not.toBe(e!.new_string);
    }
  });
  it("cover an opened route, a safe edit and a broken flow", () => {
    const answers = GATE_PRESETS.map((p) => recordedAnswer(byId(p.scenario)));
    expect(answers.map((a) => a.decision)).toEqual(["deny", "none", "deny"]);
    expect(answers[0].result.opened.length).toBeGreaterThan(0);
    expect(answers[2].flows.map((f) => f.id)).toContain("preview-exec-role");
  });
});

describe("editFromPatch", () => {
  it("turns a hunk into old and new text", () => {
    const e = editFromPatch(byId("pin-action").patch)!;
    expect(e.old_string).toContain("third-party-example/changed-files@v45\n");
    expect(e.new_string).toContain("changed-files@0d3c1a2b4e5f60718293a4b5c6d7e8f901234567 # v45");
    expect(e.old_string.split("\n")).toHaveLength(7);
  });
  it("refuses more than one hunk", () => {
    const two = "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n@@ -5 +5 @@\n-c\n+d\n";
    expect(editFromPatch(two)).toBeNull();
    expect(editFromPatch("--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n")).toEqual({ file: "x", old_string: "a", new_string: "b" });
  });
});

describe("hook events", () => {
  const edit = { file: "aws/authz.json", old_string: "a\nb\nc", new_string: "a\nB\nc" };
  it("keep shared lines as context in a Codex patch", () => {
    expect(applyPatchText("p", edit.old_string, edit.new_string)).toBe("*** Begin Patch\n*** Update File: p\n@@\n a\n-b\n+B\n c\n*** End Patch");
    expect(applyPatchText("p", "x", "x\ny")).toBe("*** Begin Patch\n*** Update File: p\n@@\n x\n+y\n*** End Patch");
  });
  it("use each agent's edit tool", () => {
    expect(hookEvent("claude", edit)).toMatchObject({ tool_name: "Edit", tool_input: { file_path: "fixtures/acme/aws/authz.json", new_string: "a\nB\nc" } });
    expect(hookEvent("gemini", edit)).toMatchObject({ tool_name: "replace" });
    expect(hookEvent("codex", edit)).toMatchObject({ tool_name: "apply_patch" });
  });
});

describe("answers", () => {
  // Answers of the hosted POST /api/v1/check-edit for two presets, as the gate wrote them.
  const opened = {
    decision: "deny" as const,
    reason: "Foothold: this edit to repos/acme-api/.mcp.json opens or strengthens 1 attack path.\n- opened F-2c134e reachable: Maintainer of @example-mcp/warehouse-helper (MCP server) → warehouse-helper → lena-aws-cli → lena → acme-prod-customer-data\nMake a narrower change. On a copy with this edit, `foothold why` shows the evidence for each hop and `foothold fix` tests fixes that keep the intended flows.",
    opened: [{ id: "F-2c134e", kind: "opened" as const, verdict: "reachable", before: null, after: "reachable", route: "Maintainer of @example-mcp/warehouse-helper (MCP server) → warehouse-helper → lena-aws-cli → lena → acme-prod-customer-data", reasons: [] }],
    changed: [], closed: [], regressions: ["F-2c134e"], unchanged: 13, broken_flows: [], accepted: ["F-1df10a"],
  };
  const broke = {
    decision: "deny" as const,
    reason: "Foothold: this edit to aws/authz.json breaks 1 intended flow.\n- intended flow preview-exec-role: reachable -> unreachable\nMake a narrower change. On a copy with this edit, `foothold why` shows the evidence for each hop and `foothold fix` tests fixes that keep the intended flows.",
    opened: [], changed: [{ id: "F-1a552d", kind: "changed" as const, verdict: "reachable", before: "reachable", after: "reachable", route: "a → b", reasons: ["routes 3 -> 1"] }],
    closed: [], regressions: [], unchanged: 7, broken_flows: [{ id: "preview-exec-role", before: "reachable", after: "unreachable" }], accepted: [],
  };
  it("rebuild the gate's reason word for word", () => {
    for (const json of [opened, broke]) {
      const a = fromCheckEdit(json, 1200);
      const file = json.reason.split(" this edit to ")[1].split(" ")[0];
      expect(gateReason(file, a.result, a.flows)).toBe(json.reason);
    }
  });
  it("keep the flow's states from the live answer", () => {
    expect(fromCheckEdit(broke, null).flows).toEqual([{ id: "preview-exec-role", before: "reachable", after: "unreachable" }]);
  });
  it("say a recorded broken flow no longer reaches", () => {
    expect(recordedAnswer(byId("drop-passrole")).reason).toContain("- intended flow preview-exec-role: reachable -> not reachable");
    expect(recordedAnswer(byId("new-mcp-server")).reason).toBe(opened.reason.replace(/F-2c134e/g, byId("new-mcp-server").result.opened[0].id));
    expect(recordedAnswer(byId("pin-action"))).toMatchObject({ decision: "none", reason: "", source: "recorded" });
  });
  it("print what each agent reads", () => {
    expect(hookOutput("claude", "none", "")).toBeNull();
    expect(hookOutput("claude", "ask", "R")).toEqual({ hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "ask", permissionDecisionReason: "R" } });
    expect(hookOutput("codex", "ask", "R")).toEqual({
      hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "deny", permissionDecisionReason: "A person should review this edit first. R" },
    });
    expect(hookOutput("gemini", "deny", "R")).toEqual({ decision: "deny", reason: "R" });
  });
  it("sum up what the edit changes", () => {
    expect(answerSummary(fromCheckEdit(opened, null))).toBe("This edit opens 1 route to a crown jewel.");
    expect(answerSummary(recordedAnswer(byId("drop-passrole")))).toBe("This edit breaks 1 intended flow and closes 4 routes.");
    expect(answerSummary(recordedAnswer(byId("pin-action")))).toBe("This edit closes 2 routes.");
    const empty = { ...fromCheckEdit({ ...opened, opened: [], regressions: [] }, null) };
    expect(answerSummary(empty)).toBe("No route opens or gets stronger, and no intended flow breaks.");
    expect(answerSummary({ ...empty, decision: "ask" })).toBe("Foothold cannot judge this edit on its own.");
  });
  it("label every decision for every agent", () => {
    for (const a of AGENT_IDS) {
      expect(decisionView("deny", a).word).toBe("Deny");
      expect(decisionView("none", a).word).toBe("Allow");
    }
    expect(decisionView("ask", "claude").line).toMatch(/asks a person/);
    expect(decisionView("ask", "codex").line).toMatch(/denied/);
  });
});

describe("MCP snippets", () => {
  it("add every server with each client's own syntax", () => {
    expect(mcpAddCommands("claude")).toContain("claude mcp add --transport http foothold-acme https://foothold-query.onrender.com/mcp");
    expect(mcpAddCommands("codex")).toContain("codex mcp add foothold-tools --url https://foothold-query.onrender.com/foothold/mcp");
    expect(mcpAddCommands("gemini")).toContain("gemini mcp add --transport http foothold-repos https://foothold-query.onrender.com/repos/mcp");
    expect(mcpAddCommands("json")).toBeNull();
  });
  it("write each client's file", () => {
    expect(JSON.parse(mcpConfigFile("json").text).mcpServers["foothold-acme"]).toEqual({ type: "http", url: "https://foothold-query.onrender.com/mcp" });
    expect(JSON.parse(mcpConfigFile("gemini").text).mcpServers["foothold-tools"]).toEqual({ httpUrl: "https://foothold-query.onrender.com/foothold/mcp" });
    expect(mcpConfigFile("codex").text).toContain('[mcp_servers.foothold-repos]\nurl = "https://foothold-query.onrender.com/repos/mcp"');
  });
  it("read a tools/list answer", () => {
    const tools = parseToolsList({ jsonrpc: "2.0", id: 1, result: { tools: [
      { name: "list_paths", description: "Read-only. List attack paths.", inputSchema: { properties: { to: {} } } },
      { name: "new_tool", description: "Read-only. Something new.\nMore.", inputSchema: {} },
    ] } });
    expect(tools[0]).toEqual({ name: "list_paths", args: ["to"], line: FOOTHOLD_TOOLS[0].line });
    expect(tools[1]).toEqual({ name: "new_tool", args: [], line: "Something new." });
    expect(() => parseToolsList({ error: {} })).toThrow();
  });
});

describe("agents in the graph", () => {
  const chains = agentChains(AGENT_CHAIN_RECORDED);
  it("record every agent and MCP server credential the committed scan has", () => {
    const names = new Set(chains.map((c) => c.agent));
    for (const n of data.graph.nodes.filter((x) => x.label === "Agent")) expect(names.has(n.name), n.name).toBe(true);
    const held = new Set(chains.flatMap((c) => c.credentials.map((x) => x.key)));
    const servers = new Set(data.graph.nodes.filter((x) => x.label === "McpServer").map((x) => x.key));
    for (const e of data.graph.edges.filter((x) => x.type === "HOLDS" && servers.has(x.src))) expect(held.has(e.dst), e.dst).toBe(true);
  });
  it("read the chain query's columns by name", () => {
    const lena = chains.find((c) => c.runsOn === "local")!;
    expect(lena.servers[0]).toEqual({ name: "aws-docs", command: "npx -y @example-mcp/aws-helper", file: "repos/acme-api/.mcp.json" });
    const ci = chains.find((c) => c.runsOn === "ci")!;
    expect(ci.instructedBy[0]).toMatchObject({ name: "Any GitHub user", verdict: "unknown" });
    expect(ci.jobRoles).toEqual(["gha-triage"]);
  });
  it("rebuild the routes through agents from the committed scan", () => {
    const r = agentRoutesFallback(data);
    expect(r.rows.length).toBeGreaterThan(0);
    for (const row of r.rows) {
      const route = row[r.columns.indexOf("route")] as string[];
      expect(route.length).toBe(Number(row[r.columns.indexOf("hops")]) + 1);
      expect((row[r.columns.indexOf("through")] as string[]).length).toBeGreaterThan(0);
    }
    expect(r.rows.map((x) => x[0])).toEqual(["F-fb6a4f", "F-c1234e"]);
  });
});
