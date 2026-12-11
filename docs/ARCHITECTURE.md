# Architecture

Foothold is a command-line tool that turns a folder of exported configuration files into one Relate graph, finds every route from a foothold to a crown jewel in it, and tests fixes by editing copies of the files and scanning again. Everything else (the GitHub Action, the coding-agent gate, the MCP server, the HTTP API and the hosted web app) runs the same scan or reads a store it wrote.

For the reasoning behind each rule and the full graph vocabulary, see [the design document](design.md).

## The parts

```mermaid
flowchart LR
  cli["Command line<br/>src/foothold/cli.py"]
  scan["Scan<br/>scan.py"]
  scouts["Input readers<br/>scouts/"]
  iam["IAM evaluation and escalation rules<br/>iam/"]
  store["Relate store writer<br/>store.py, schema.py, links.py"]
  paths["Route finder<br/>paths.py"]
  fixes["Fix templates and verifier<br/>fixes/"]
  diff["Compare two scans<br/>diff.py, review.py"]
  gate["Coding-agent gate<br/>gate.py, gate_adapters.py"]
  serve["MCP server and HTTP API<br/>mcp_server.py, mcp_tools.py, api.py"]
  queries["Named queries, plan, history<br/>queries.py, plan.py, history.py"]

  cli --> scan
  scan --> scouts
  scan --> iam
  scan --> store
  scan --> paths
  cli --> fixes
  fixes -. "rescan each copy" .-> scan
  cli --> diff
  diff --> scan
  gate --> diff
  cli --> serve
  serve --> queries
  cli --> queries
```

`scan.py` calls the scouts for each input, the IAM evaluation and escalation rules, writes every node and relationship to a new Relate store, then runs the route query in `paths.py` and writes each route back as a `Finding`. The fix verifier in `fixes/` applies each candidate edit to a copy of the input folder and calls the scan again, so a fix is judged by a fresh scan, never by deleting edges. `diff.py` compares two scans; the Action, `foothold gate` and the API's edit and patch checks all go through it.

Sources: `src/foothold/cli.py`, `src/foothold/scan.py`, `src/foothold/fixes/verify.py`, `src/foothold/diff.py`, `src/foothold/gate.py`.

## Context

```mermaid
flowchart LR
  eng["Platform or security engineer"]
  judge["Visitor<br/>browser"]
  agent["Coding agent<br/>Claude Code, Codex, Gemini CLI"]
  gh["GitHub<br/>pull requests, code scanning"]
  foothold["Foothold"]
  ghapi["GitHub API<br/>public workflow files"]
  aura[("Neo4j Aura<br/>fleet counts")]
  llm["Model provider<br/>Anthropic or Sarvam"]
  render["Render<br/>web app and query service"]

  eng --> foothold
  agent --> foothold
  gh --> foothold
  judge --> render
  render --> foothold
  foothold -. "foothold repo only" .-> ghapi
  foothold -. "foothold fleet only" .-> aura
  foothold -. "fix --agent only" .-> llm
```

`scan`, `diff`, `fix` and `gate` make no network call. Three optional commands do: `foothold repo` and the API's `--repo-scan` read public workflow files from api.github.com, `foothold fleet` writes aggregate counts to Neo4j, and `foothold fix --agent` asks a model to choose between fixes the verifier already tested.

Sources: `src/foothold/repo_scan.py`, `src/foothold/fleet.py`, `src/foothold/agent.py`.

## A pull request check, step by step

```mermaid
sequenceDiagram
  participant PR as Pull request
  participant A as Foothold Action<br/>action.yml
  participant D as foothold diff
  participant S as Scan
  participant R as Relate store
  participant V as Fix verifier

  PR->>A: pull_request event
  A->>A: check out the base commit next to the head
  A->>D: compare base and head input folders
  D->>S: scan base inputs
  S->>R: write base store
  D->>S: scan head inputs
  S->>R: write head store
  D->>D: match findings by foothold and crown jewel
  D->>V: test fixes for each opened route on the head inputs
  V->>S: rescan each edited copy
  D-->>A: Markdown and JSON report
  A->>PR: one comment with Mermaid routes and the best tested patch
  A->>PR: SARIF to code scanning when sarif is true
  A-->>PR: fail when a route opens or an intended flow breaks
```

Sources: `action.yml`, `src/foothold/diff.py`, `src/foothold/fixes/verify.py`, `src/foothold/sarif.py`.

## Graph model

The core of the store: the attack layers, the scan's results and the evidence behind every fact. The full list (20 labels and about 35 relationship types) is in [the design document](design.md#4-graph-model-relate).

```mermaid
erDiagram
  Identity ||--o{ Credential : HOLDS
  Credential }o--o{ Principal : AUTHENTICATES_AS
  Identity }o--o{ Job : CAN_RUN_CODE_IN
  Job }o--o{ Principal : ASSUMES_VIA_OIDC
  Principal }o--o{ Principal : CAN_ESCALATE_TO
  Principal }o--o{ Resource : ALLOWED
  Agent }o--o{ McpServer : CONNECTS_TO
  McpServer }o--o{ Credential : HOLDS
  Finding }o--|| Identity : STARTS_AT
  Finding }o--|| Resource : REACHES
  Finding }o--o{ Evidence : CITES
  Fix }o--o{ Finding : CLOSES
  Fix }o--o{ IntendedFlow : BREAKS
  Plan ||--o{ Fix : INCLUDES
  Evidence }o--|| SourceFile : IN_FILE
```

Every label has a uniqueness constraint on `key`. A route is one Cypher quantified path pattern over the attack relationships, from `(:Identity {foothold: true})` to `(:Resource {crown_jewel: true})`, `ACYCLIC` and at most 12 hops.

Sources: `src/foothold/schema.py`, `src/foothold/store.py`, `src/foothold/paths.py`, `src/foothold/links.py`.

## Deployment

```mermaid
flowchart LR
  push["Push to main<br/>GitHub"]
  subgraph render["Render · render.yaml"]
    direction TB
    demo["foothold-demo<br/>static site, scripts/build_site.sh"]
    subgraph query["foothold-query · deploy/query"]
      direction TB
      caddy["Caddy<br/>one public port"]
      acme["relate serve --read-only<br/>stores/acme.rl"]
      repos["relate serve --read-only<br/>stores/repos.rl"]
      api["foothold api<br/>/api/v1, /foothold/mcp"]
      dog["Watchdog<br/>watchdog.py"]
    end
  end
  fleet["fleet workflow<br/>.github/workflows/fleet.yml"]
  aura[("Neo4j Aura")]
  dns["foothold.pallabdas.me<br/>CNAME"]

  push --> demo
  push --> query
  push --> fleet
  fleet --> aura
  fleet -. "deploy hook" .-> demo
  aura -. "fleet.html at build" .-> demo
  dns --> demo
  demo -. "browser queries" .-> caddy
  caddy --> acme
  caddy --> repos
  caddy --> api
  dog -. "restarts" .-> acme
  dog -. "restarts" .-> repos
```

The static site holds the web app, the offline viewer at `/report.html`, the live query page at `/query.html` and, when the build has Neo4j credentials, the fleet page. The query service runs two read-only `relate serve` processes and `foothold api` behind Caddy. A statement gets at most 10 seconds and 12 hops, and the watchdog restarts a `relate serve` that grows past its memory limit while the rest keeps answering. Details: [the deployment guide](operations/deployment.md).

Sources: `render.yaml`, `deploy/query/Dockerfile`, `deploy/query/Caddyfile`, `deploy/query/start.sh`, `deploy/query/watchdog.py`, `scripts/build_site.sh`, `.github/workflows/fleet.yml`.
