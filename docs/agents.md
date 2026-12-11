# AI agents

Foothold treats coding agents in two ways. Their MCP configuration is an input, so an agent can be a step on a route like a workflow or a role. And agents can use Foothold: read a scan over MCP, or be stopped by `foothold gate` before an edit opens a route.

## Agent configuration in the graph

Coding agents are footholds too. Foothold reads the MCP configuration that starts each agent's tools and joins it to the identity, CI and AWS layers, so "a package maintainer can read customer data through a developer's agent" is a path with evidence like any other.

```text
F-fb6a4f REACHABLE: Maintainer of @example-mcp/aws-helper (MCP server) reaches acme-prod-customer-data in 4 hops across identity, agent, cloud, data

1. Maintainer of @example-mcp/aws-helper (MCP server)  --runs code in-->  aws-docs
   evidence repos/acme-api/.mcp.json:5
     MCP server aws-docs: npx -y @example-mcp/aws-helper (no exact version)
2. aws-docs  --holds-->  lena-aws-cli
   evidence repos/acme-api/.mcp.json:10
     MCP server aws-docs env sets AWS_PROFILE
3. lena-aws-cli  --signs in as-->  lena
   evidence identities.yml:49
4. lena  --can read-->  acme-prod-customer-data
   evidence aws/authz.json:77
```

`foothold fix` accepts "Remove AWS_PROFILE from MCP server aws-docs": the server no longer holds Lena's credential, and her own work still runs. Removing her S3 access would also close the path, but it breaks the intended flow `lena-reads-customers`; that is why Lena's own laptop path (`F-1df10a`) has no accepted fix and is reported as such.

**Inputs.** For each repo in `foothold.yml`: `.mcp.json`, `.cursor/mcp.json`, `.gemini/settings.json`, `.kiro/settings/mcp.json`, `.amazonq/mcp.json` (an `mcpServers` map) and `.vscode/mcp.json` (a `servers` map). Agents on developer machines are declared in `identities.yml`, so nothing is read from a laptop:

```yaml
identities:
  - id: dev-lena
    credentials:
      - id: lena-aws-cli
        kind: aws-profile
        aws_profile: acme-data            # an MCP server with env AWS_PROFILE=acme-data holds this
        authenticates_as: arn:aws:iam::111122223333:user/lena
    agents:
      - id: lena-claude-code
        product: claude-code
        works_on: [acme/api]              # repository MCP configs of these repos apply
        config: agents/lena-claude.json   # optional: user-level MCP config, secret values removed
```

An `env` entry `AWS_PROFILE` holds the declared credential with that `aws_profile`, and a literal `AWS_ACCESS_KEY_ID` holds the declared `aws-access-key` credential with the same `key_id`. Environment values are only compared, never stored. A reference that matches nothing declared is a scan note, not an edge.

**Rules.**

| Rule | Reads | Path | Verdict |
|---|---|---|---|
| AG-001 Unpinned MCP server package | `command` `npx`, `bunx`, `uvx` or `pipx run` with a package that has no exact version (or `@latest`) | package maintainer → MCP server → credential it holds → … | `reachable`, like an unpinned action |
| AG-002 CI agent an outsider can start | `anthropics/claude-code-action` with `allowed_non_write_users: "*"`, `allowed_bots: "*"` or `allow_fork_prs: "true"`; `openai/codex-action` with `allow-users: "*"`; `google-github-actions/run-gemini-cli` (no author check of its own), on `issues`, `issue_comment`, `pull_request_target` or `pull_request_review_comment` in a public repo | any GitHub user → agent → job → OIDC role → … | `unknown` |
| AG-003 Untrusted reader and a credential on one agent | an agent that starts a server listed in [`mcp_capabilities.json`](../src/foothold/data/mcp_capabilities.json) as reading text anyone can write (GitHub issues, web pages, error events) and a server that holds a credential | any GitHub user → agent → MCP server → credential → … | `unknown` |
| AG-004 Lethal trifecta | AG-003, plus a server the catalogue lists as sending data where outsiders read it (a GitHub server that comments and opens pull requests, `mcp-server-fetch`, `@playwright/mcp`) | the AG-003 path, marked "lethal trifecta" with the way out; named query `lethal-trifecta` lists each agent with its readers, senders, credentials and the crown jewels they reach | `unknown` |

The lethal trifecta is [Simon Willison's name](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) for an agent that reads untrusted text, can read private data and can send data out: injected text can then make it copy the data out with no further access. `foothold query <store> --name lethal-trifecta` answers it from the graph in one statement.

`foothold repo` also checks CI agents in workflow files: `agent-unsandboxed` when `claude-code-action` gets `--dangerously-skip-permissions`, `--permission-mode bypassPermissions` or an unrestricted `Bash` in `--allowedTools` / `allowed_tools`, or `codex-action` gets `sandbox: danger-full-access` or `safety-strategy: unsafe`; and `agent-output-to-shell` when a later step pastes the agent step's `${{ steps.<id>.outputs.* }}` into `run:`. Both are high when outsiders can instruct the agent.

Foothold reports what an agent is configured to reach. Whether a model follows injected text cannot be decided from files, so those paths are `unknown`, marked "model-dependent" in the viewer and SARIF rule `FH003`, and reported as their own finding next to any exact path between the same foothold and crown jewel. An MCP server that is not in the catalogue writes no edge and leaves a scan note "capability of MCP server X is not known". Fix templates: remove the credential's `env` entry from the server, pin the package to an exact version, and remove the input that opens a CI agent to outsiders (the existing OIDC template also offers dropping `id-token: write`). `foothold gate` treats agent configuration files and files under `agents/` as inputs, so a coding agent that adds a credential-holding, unpinned server to `.mcp.json` is denied.

## Connect agents to a scan

**Any MCP client can read a scan.** `foothold serve` runs Relate's own MCP server on the store with `--read-only`, so the only tools are `read_cypher` and `get_schema`, and every write fails:

```bash
uv run foothold serve stores/acme.rl --print-config   # MCP client config (stdio)
uv run foothold serve stores/acme.rl                  # serve over stdio
uv run foothold serve stores/acme.rl --mcp-port 7700  # or over HTTP
```

**Or use the hosted one, with nothing to install.** The same read-only server runs on the committed Acme store at `https://foothold-query.onrender.com/mcp` (streamable HTTP, no credential). In Claude Code:

```bash
claude mcp add --transport http foothold-acme https://foothold-query.onrender.com/mcp
```

Or in a client that reads an `mcpServers` block:

```json
{ "mcpServers": { "foothold-acme": { "type": "http", "url": "https://foothold-query.onrender.com/mcp" } } }
```

Foothold's own tools (paths, evidence, tested fixes, choke points, reach, and the edit and patch checks against the Acme fixture) answer on the same host at `https://foothold-query.onrender.com/foothold/mcp`, and as JSON under `https://foothold-query.onrender.com/api/v1` (see [HTTP API](api/README.md)):

```bash
claude mcp add --transport http foothold-tools https://foothold-query.onrender.com/foothold/mcp
curl -s https://foothold-query.onrender.com/api/v1/paths/F-5b7793
```

The HTTP Query API is on the same host, so `curl` works too:

```bash
curl -s https://foothold-query.onrender.com/db/neo4j/query/v2 -H 'Content-Type: application/json' \
  -d '{"statement": "MATCH (f:Finding) RETURN f.verdict AS verdict, count(*) AS n"}'
```

**Foothold's own tools over MCP.** `foothold mcp` serves read-only tools on one scan store over stdio (needs `uv sync --extra mcp`), so any MCP client can ask security questions without writing Cypher:

| Tool | Answers |
|---|---|
| `list_paths(to)` | Every finding: verdict, foothold, crown jewel, route, model-dependent or not |
| `explain_path(finding_id)` | Every hop with its verdict, technique and the file, line and text behind it |
| `choke_points(limit)` | Nodes that the most routes pass through |
| `blast_radius(node)` | Everything one identity, credential, job or role reaches |
| `who_can_reach(jewel)` | Every identity, credential, job and role with a route to one crown jewel |
| `tested_fixes(finding_id)` | Fixes tested on a copy of the inputs: status, findings closed, flows broken, patch |
| `run_cypher(cypher)` | Rows of any read-only Cypher query; the store is opened read-only, so writes fail |
| `check_policies(only)` | Foothold's built-in guardrail policies on the store: which pass, which fail, and the rows behind each failure |
| `pulse(category)` | On a store from `foothold meetings link`: where the team's security calls and the scan disagree, each risk with the quote and file and line |
| `check_edit(file_path, new_content)` | With `--input`: would this edit open a path or break an intended flow (`deny`, `ask` or `none`, with the reason) |
| `check_patch(patch)` | With `--input`: the paths a unified diff opens or closes and the intended flows it breaks |

```bash
uv run foothold mcp stores/acme.rl --input fixtures/acme --print-config
```

prints a client configuration such as:

```json
{
  "mcpServers": {
    "foothold": {
      "command": "/path/to/foothold/.venv/bin/python3",
      "args": ["-m", "foothold", "mcp", "/path/to/foothold/stores/acme.rl", "--input", "/path/to/foothold/fixtures/acme"]
    }
  }
}
```

**A coding agent can be stopped before an edit opens a path.** `foothold gate` reads a Claude Code `PreToolUse` event on stdin. When an `Edit`, `MultiEdit` or `Write` touches a Foothold input (`foothold.yml`, `identities.yml`, `aws/authz.json`, `aws/resources.json`, a workflow or MCP configuration in a declared repo, or a file under `agents/`), it applies the edit to a copy of the inputs, scans both and compares them as `foothold diff` does. If the edit opens or strengthens a path, or breaks an intended flow, the edit is denied and the agent is told which paths and flows. Edits to other files, edits the tool would refuse anyway and safe edits get no decision, so the normal permission rules apply. When the edited inputs cannot be scanned (for example invalid JSON), the gate asks the user.

```bash
uv run foothold gate infra/foothold --print-config   # hook settings for .claude/settings.json
```

The same check works for other coding agents whose hook contract and edit-tool arguments are documented:

| Agent | Hook | Edits checked | Answer |
|---|---|---|---|
| Claude Code (`--agent claude`, default) | `PreToolUse` | `Edit`, `MultiEdit`, `Write` | `permissionDecision` `deny` or `ask` |
| OpenAI Codex (`--agent codex`) | `PreToolUse` in `.codex/hooks.json` | `apply_patch` (every file in the patch) | `permissionDecision` `deny`; Codex has no "ask", so an edit that needs a person is denied with that reason |
| Gemini CLI (`--agent gemini`) | `BeforeTool` in `.gemini/settings.json` | `write_file`, `replace` | `{"decision": "deny", "reason": ...}` |

```bash
uv run foothold gate infra/foothold --agent codex --print-config    # hook settings for Codex
uv run foothold gate infra/foothold --agent gemini --print-config   # hook settings for Gemini CLI
```

Cursor and GitHub Copilot have pre-tool hooks too, but their documentation does not give the arguments of their file-edit tools, so `--agent cursor` and `--agent copilot` refuse to run rather than guess. An event the gate does not understand gets no decision and a message on stderr. Codex and Cursor run hooks fail-open by default: a crashed hook lets the edit through.

```text
Foothold: this edit to aws/authz.json opens or strengthens 4 attack paths.
- opened F-04cdb9 reachable: Sam (frontend contractor laptop) → sam-github → build → gha-preview → prod-api-exec → db-password
- opened F-5b7793 reachable: Any GitHub user → build → gha-preview → prod-api-exec → acme-prod-customer-data
...
```

The repository paths in `foothold.yml` may point outside the input folder, for example `path: ../..` for the repository the agent works in, so edits to the real `.github/workflows` are checked too. The gate only reads files and never changes them.

**Choosing a fix.** Without `--agent`, Foothold picks the verifier's best tested fix and explains it from the verifier's results. With `--agent` (needs `uv sync --extra agent` and `ANTHROPIC_API_KEY`), Claude gets the route and every tested result. It reads the graph through the read-only MCP server above, may test up to three edits of its own through the same verifier, and returns a structured decision. The verifier keeps the last word:

- the recommendation must be a fix the verifier accepted, or Foothold keeps its own choice;
- every claim must cite IDs that exist in the store (evidence, relationships, findings, intended flows, fixes); claims that cite nothing real are dropped and counted;
- any failure (no credentials, refusal, network) falls back to the rules decision with a note.

**With Sarvam.** `--agent --provider sarvam` runs the same loop on a Sarvam model (default `sarvam-105b`, change it with `--model`) through Sarvam's chat-completions API. It needs `SARVAM_API_KEY` and no extra package. The model gets the same brief, the same read-only graph tools (when the `relate` CLI and the agent extra are installed) and the same three proposal tests. When it stops calling tools, one more request asks for the decision under the same JSON schema. The same checks apply: the recommendation must be a fix the verifier accepted, uncited claims are dropped, and any failure keeps the rules decision with a note.

```bash
SARVAM_API_KEY=... uv run foothold fix fixtures/acme F-5b7793 --agent --provider sarvam
```

Decisions are stored on the finding (`decision_json`, `decided_by`) and the chosen fix is marked `chosen: true`. `decided_by` names the model, for example `sarvam:sarvam-105b`.
