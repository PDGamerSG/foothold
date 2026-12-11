# Foothold

A pre-merge check that finds every route from a foothold to production data across developer identities, GitHub Actions, AWS IAM and AI agents in one Relate graph, and proves each fix by rescanning an edited copy.

- Pallab Das (@pallab4586das)
- Hydra Of Malice (@mr-aditya30112003)

Live link: [foothold.pallabdas.me](https://foothold.pallabdas.me/)

<p align="center">
  <img src="docs/images/hero.png" width="760"
       alt="The Foothold landing page: the headline 'Every breach starts with a foothold.', a short description, buttons for the 3-minute tour and the live dashboard, and the counts 13 routes to production data, 12 of 13 closed by 5 tested patches, 0 intended flows broken">
</p>

Judges: [JUDGING.md](JUDGING.md) maps each judging area to a command and the result to expect, and `scripts/verify.sh` runs every CI check in one command.

Foothold answers one question before a pull request merges: **does this change widen who can reach production data, and which fix keeps the deployment working?** It joins four things that are usually checked separately (the credentials developers and machines hold, GitHub Actions workflows, AWS IAM, and the AI coding agents a team runs) into one [Relate](https://relatedb.ai) graph. It finds every route from a foothold, such as a laptop, an outside contributor or the maintainer of an unpinned action, to a crown-jewel resource, and shows the file and line behind every hop. Then it tests fixes on a copy of the configuration and keeps only the ones that close the route without breaking the access the business needs. It is for platform and security engineers who review infrastructure changes, and it was built for the Relate by Neo4j Hackathon 2026.

This repository holds the `foothold` command-line tool (Python, `src/foothold`), a composite GitHub Action that runs the check on every pull request (`action.yml`), a fictional example company to scan (`fixtures/acme`) with its finished scan committed as a Relate store (`stores/acme.rl`), the web app behind the live link (`web/`), the read-only query service that the web app calls (`deploy/query`), and the evaluation against public benchmarks (`eval/`).

## Use case

A pull request that edits a workflow, an IAM policy or an agent's MCP configuration is reviewed one file at a time, but attackers walk chains: a contributor runs code in a workflow, the workflow assumes an AWS role through OIDC, the role can pass a stronger role to Lambda, and that role reads the customer data. Each setting looks fine on its own. Foothold answers, before merge, **does this change open such a chain, and which fix closes it without breaking the deployment?**

The relationships that matter, and what connects to what:

- **People and machines to credentials:** an `Identity` (a developer laptop, a CI runner, an outside contributor, an action maintainer) `HOLDS` a `Credential`, which `AUTHENTICATES_AS` an AWS principal or `CAN_PUSH_TO` a repository.
- **Code to CI jobs:** a foothold `CAN_RUN_CODE_IN` a workflow `Job` (for example through `pull_request_target` or an unpinned third-party action).
- **CI jobs to cloud:** a `Job` `ASSUMES_VIA_OIDC` an IAM role whose trust policy lets it in.
- **Cloud to cloud:** a principal `CAN_ESCALATE_TO` a stronger one (from the pathfinding.cloud technique catalogue) and is `ALLOWED` to read a crown-jewel resource.
- **AI agents:** anyone who `CAN_INSTRUCT` an agent (issue text, a pull request), the agent `RUNS_IN` a job and `CONNECTS_TO` MCP servers.
- **Results and proof:** each `Finding` `STARTS_AT` a foothold, `REACHES` a crown jewel and has ordered `STEP`s; each tested `Fix` `CLOSES` findings or `BREAKS` an `IntendedFlow`; every fact is `EVIDENCED_BY` an `Evidence` node `IN_FILE` a `SourceFile`.

A route exists only when these hops join up across layers, so the answer is a graph traversal, not a list of separate warnings.

## How it uses Relate

- **Mode: single file.** The Python package `relate-db` (pinned to 1.5.0) is embedded in the `foothold` command and writes each scan into one `.rl` file. For the hosted demo, `relate serve --read-only` serves the same committed files over Relate's HTTP Query API and MCP.
- **Why this mode:** Foothold runs where a pull request is checked: a CI job, a laptop, a coding agent's pre-edit hook. An embedded store needs no server, network or credential. In-memory would lose the result when the job ends, so nobody could inspect or compare it. A single file, unlike a directory, is one artifact: it can be committed, hashed, compared with the base branch's scan, attached to a pull request and opened read-only by any MCP client. The hosted dashboard queries that same file.
- **What the graph models:** who or what can start an attack and how it gets to production data, across four layers (identities, GitHub Actions, AWS IAM, AI agents), plus the scan's own results (findings, steps, tested fixes, broken intended flows, evidence and source files). 20 labels and about 35 relationship types, from a closed vocabulary in `src/foothold/schema.py`. See [Use case](#use-case) for what connects to what.

Relate features Foothold relies on:

| Feature | Where | Why |
| --- | --- | --- |
| Quantified path patterns with `ACYCLIC` and bounded `{1,12}` | `src/foothold/paths.py`, `src/foothold/queries.py` | One query walks every layer from foothold to crown jewel |
| `SHORTEST k` | `queries.py` (`ranked-routes`) | The three shortest routes between a foothold and a crown jewel |
| `COUNT { }`, `EXISTS { }`, `COLLECT { }` subqueries | `plan.py`, `history.py`, `mcp_tools.py`, `cli.py` | Answers stay one statement, which Relate's read-only MCP tool accepts (no `CALL { }`) |
| Uniqueness constraints on every label's `key` | `src/foothold/store.py` | Idempotent writes; one node per thing |
| Read-only open (`relate.Database(path, read_only=True)`) | `store.py` | Queries never rewrite the committed file or change its hash |
| `relate serve --read-only` with timeouts and a hop limit | `deploy/query` | The hosted store behind the dashboard, the Cypher console and the MCP endpoint |
| Relationships as results (`Finding`, `Fix`, `Plan`, `Evidence`) | `src/foothold/store.py` | Choke points, fix coverage, broken flows and evidence hotspots are single traversals |
| Transactions with rollback (`begin_transaction`, `rollback_transaction`) | `src/foothold/rehearse.py` | `foothold rehearse` deletes each fix's cut on a copy of the store, recounts every route, and rolls back |
| A cut as a filter inside the route pattern (`r.id IN $cut`) | `web/src/pages/dashboard/WhatIfCut.tsx` | The dashboard's what-if panel recounts routes without a write, on the read-only hosted store |


## Setup and run

You need [uv](https://docs.astral.sh/uv/) and git. uv installs Python 3.11 or later if it is missing. No AWS account, GitHub token or API key is needed: everything below runs on the fictional Acme fixture. If a step fails, see [the troubleshooting guide](docs/TROUBLESHOOTING.md).

```bash
git clone https://github.com/PDGamerSG/foothold && cd foothold
uv sync
uv run foothold scan fixtures/acme --out scans/acme.rl
uv run foothold why scans/acme.rl F-5b7793
uv run foothold fix fixtures/acme F-5b7793 --patch scans/best.patch
uv run foothold fix fixtures/acme --all
uv run foothold fix fixtures/acme --plan --patch-dir scans/plan   # a greedy set of patches for every path, proven together
uv run foothold view stores/acme.rl -o scans/acme.html   # open scans/acme.html in a browser
```

`fixtures/acme` is a fictional company: two repos, five workflows, one repository MCP configuration, an IAM export and a resource inventory. Every name and account number in it is made up. To scan your own setup, write the input files described in [the configuration guide](docs/CONFIGURATION.md). No environment variable is needed for the commands above; `.env.example` lists the optional ones. To add the check to your pull requests, see [the pull request check](docs/pull-request-check.md).

The web app needs Node 24:

```bash
cd web
npm ci
npm run dev        # http://localhost:5173
```

**Scope and safe use.** Foothold reads exported configuration files and reports configured reachability with file and line evidence, checked before merge. It makes no call to AWS or GitHub during `scan`, `diff`, `fix` or `gate`, runs nothing against a live system, and contains no exploit code. Every fixture, including the incident replays, is fictional.

## Where the data lives

Every store is a single Relate file, committed in [`stores/`](stores/). Open any of them read-only with `uv run foothold query <file> "<cypher>"` or `relate serve --read-only <file>`.

| File | What it holds | Nodes | Relationships |
| --- | --- | --- | --- |
| [`stores/acme.rl`](stores/acme.rl) | The finished scan of the fictional Acme company (`fixtures/acme`): identities, workflows, IAM, agents, findings, tested fixes, the plan and evidence | 217 | 737 |
| [`stores/acme-history.rl`](stores/acme-history.rl) | Append-only history of Acme findings across scan revisions | 19 | 87 |
| [`stores/acme-meetings.rl`](stores/acme-meetings.rl) | The Acme scan plus two security call transcripts linked to the jobs, roles and people they name (Pulse) | 232 | 803 |
| [`stores/repos.rl`](stores/repos.rl) | Workflow scans of 46 real public repositories joined in one graph | 1,569 | 2,726 |

Try it on a fresh clone:

```bash
uv run foothold query stores/acme.rl "MATCH (f:Finding)-[:REACHES]->(c) RETURN f.key AS finding, c.name AS crown_jewel LIMIT 5"
uv run foothold why stores/acme.rl F-5b7793
```

Rebuild them from the committed inputs with `uv run scripts/refresh_store.sh`; a test fails while a committed store is stale. New scans you run go to `scans/` (ignored by git). The hosted read-only copies on Render (`deploy/query`) serve `acme.rl` and `repos.rl`; Neo4j Aura holds only aggregate counts per project and revision (`foothold fleet`), never scan details.

## Features

| Feature | What it does |
| --- | --- |
| Routes with evidence | Lists every route from a foothold to a crown jewel across identities, CI, AI agents, AWS and data, with the source file and line behind each hop. Also finds who a role's trust policy lets in without any of your workflows: any GitHub user, another repository of the organization, another AWS account or any AWS principal |
| Tested fixes and a plan | Applies each candidate fix to a copy of the input files and scans again from scratch. A fix counts only if it closes the route and every declared intended flow still works. The plan picks tested patches greedily (the one that closes the most routes first) until they close every route and verifies them as one change: on the example, 5 patches close 12 of 13 routes and break no intended flow |
| Pull request check | Compares the base and head of a pull request, comments with each opened route drawn as a diagram and the best tested fix, and fails the check when a route opens. A change cannot accept its own risk or quietly drop a crown jewel or identity |
| AI agent coverage | Reads the MCP configuration coding agents start, names the lethal trifecta (untrusted reader, credential and a way out on one agent), flags CI agents run without guard rails, and stops a coding agent's edit before it opens a route (`foothold gate` for Claude Code, Codex and Gemini CLI) |
| Any public repository | Scans one public repository's workflows for routes from any GitHub user, action maintainer or image publisher to the secrets, tokens, cloud roles, runners and published packages its jobs hold, joins jobs through shared caches, pushes and runners, and lists 15 single-file workflow checks |
| Graph questions | Choke points, blast radius, who can reach a resource, an access review and any read-only Cypher, from the command line, a live dashboard, an HTTP API or MCP. Exports the attack graph for BloodHound (OpenGraph), Gephi or yEd (GraphML), or Neo4j and Aura (an idempotent Cypher script) |
| History | Records each scan as a revision and shows when every route was first seen, closed and reopened. A pull request that reopens a closed route says so |
| Security calls and Pulse | Links call transcripts (Hindi, English or code-mixed Hinglish, transcribed with Sarvam) to the jobs, roles, credentials and people they name. Pulse then checks what was said against the scan: a fix someone called done that the graph still routes through, a risk accepted in a call that no exception records, an exception close to its expiry, and routes nobody has discussed. Each answer is one Cypher query, with the quote and the file and line behind it. Any answer or briefing can be read aloud in 11 Indian languages |
| Guardrail policies | Checks rules a team agrees on, each a read-only Cypher query whose rows are violations: ten built in, more in `foothold.yml` (`foothold check`, the Action and the dashboard) |

## For judges

**No install, start here:** [the 2-minute demo](https://foothold.pallabdas.me/demo) plays the whole workflow on its own, with captions, from the real scan. Then [the 3-minute tour](https://foothold.pallabdas.me/tour) walks through Foothold in six stops, each linking to the full page; four of them query the hosted service live.

| Page | What it shows |
| --- | --- |
| [Live dashboard](https://foothold.pallabdas.me/dashboard) | Every panel is one Cypher query on the hosted Relate store, in four numbered parts, with the words explained. Ask the graph in plain words. |
| [Pulse](https://foothold.pallabdas.me/pulse) and [Meetings](https://foothold.pallabdas.me/meetings) | Two Acme security calls in Hinglish, linked to the graph. Pulse shows where the calls and the scan disagree, as a downloadable brief. |
| [Briefing](https://foothold.pallabdas.me/briefing) | A one-page security briefing for the Acme example or your repositories, downloadable as Markdown. |
| [Explore routes](https://foothold.pallabdas.me/explore) | Every route in 3D, flat or as a table, with the file and line behind each hop. |
| [Try a pull request](https://foothold.pallabdas.me/try) | Run the pre-merge check on your repositories, an example change or your own edit. |
| [Risk queue](https://foothold.pallabdas.me/queue) | Every open route and repository warning, ranked and filterable, exportable as Markdown or SARIF. |
| [Fix plan](https://foothold.pallabdas.me/plan) and [History](https://foothold.pallabdas.me/history) | Tested fixes picked greedily, and when each route first appeared across revisions. |
| [Repositories](https://foothold.pallabdas.me/repos) | 46 real public repositories in one graph, and a live scan of any public repository. |
| [Connect an agent](https://foothold.pallabdas.me/agents) | The pre-edit hook for coding agents, tried live, and the graph over MCP. |
| [Node pages](https://foothold.pallabdas.me/node) | Everything the graph knows about one node: neighbours, routes through it, evidence. |
| [Evaluation](https://foothold.pallabdas.me/evaluation) | Measured results, the graph against a flat list, fixes rehearsed in a transaction, query speed. |
| [Cypher console](https://foothold.pallabdas.me/console) | Any read-only Cypher on either store. MCP endpoint `https://foothold-query.onrender.com/mcp`. |
| [Roadmap](https://foothold.pallabdas.me/roadmap) | What is shipped, each item linked to the page that shows it, and what comes next. |

**60 seconds on your machine** (needs [uv](https://docs.astral.sh/uv/); no account, token or API key; Relate pinned to 1.5.0):

```bash
git clone https://github.com/PDGamerSG/foothold && cd foothold && uv sync
uv run foothold scan fixtures/acme --out scans/acme.rl     # build the graph
uv run foothold why scans/acme.rl F-5b7793                 # one route, file and line on every hop
uv run foothold choke stores/acme.rl                       # where the routes converge
uv run foothold fix fixtures/acme --plan                   # a greedy set of tested patches, verified together
```

## How it works

Foothold reads exported configuration files, joins them into one Relate graph, finds every route to the data, tests fixes on copies, and checks each pull request against the base branch.

```mermaid
flowchart TB
  inputs["Configuration files<br/>foothold.yml, identities.yml, workflows, aws/authz.json, .mcp.json"]
  subgraph cli["Foothold command line · src/foothold"]
    direction LR
    scouts["Read the inputs<br/>scouts/"] --> rules["Derive attack edges<br/>iam/rules.py, scouts/github.py"] --> paths["Find every route<br/>paths.py"]
    paths --> fixes["Test fixes on copies<br/>fixes/verify.py"]
  end
  store[("Relate store<br/>stores/acme.rl")]
  pr["Pull request check<br/>action.yml, foothold diff"]
  agent["Coding agent<br/>foothold gate, foothold mcp"]
  subgraph hosted["Hosted demo · Render"]
    direction LR
    web["Web app<br/>web/"] --> query["Read-only Relate and API<br/>deploy/query"]
  end
  aura[("Neo4j Aura<br/>counts per revision")]

  inputs --> scouts
  paths --> store
  fixes --> store
  pr --> cli
  agent --> cli
  store --> query
  store -.-> aura
```

The scouts read each input file: declared identities and their credentials, workflow triggers and permissions, the IAM export and the MCP servers each agent starts. The rules turn those facts into attack edges (who can run code in a job, which role a job assumes through OIDC, which principal can escalate to which role) and write every node and edge into one Relate store, with an `Evidence` node for each file and line. One bounded Relate path query then walks from every foothold to every crown jewel. For each route, the fix verifier edits a copy of the inputs, scans it again and records which routes close and which intended flows break. The pull request check and the coding-agent gate run the same scan on the base and the proposed change and compare them. The committed store is served read-only on Render for the web app, and only aggregate counts go to Neo4j Aura. [The architecture notes](docs/ARCHITECTURE.md) have the component diagram, the request flow, the graph model and the deployment.

### An example route

```text
F-5b7793 REACHABLE: Any GitHub user reaches acme-prod-customer-data in 4 hops across identity, ci, cloud, data

1. Any GitHub user  --runs code in-->  acme/web:preview.yml#build
   evidence repos/acme-web/.github/workflows/preview.yml:16
     pull_request_target checks out the pull request head
2. acme/web:preview.yml#build  --assumes via OIDC-->  gha-preview
   evidence aws/authz.json:199
     role gha-preview trust policy: ... StringLike token.actions.githubusercontent.com:sub = repo:acme/web:*
3. gha-preview  --escalates to-->  prod-api-exec  [lambda-001: iam:PassRole + lambda:CreateFunction + lambda:InvokeFunction]
4. prod-api-exec  --can read-->  acme-prod-customer-data
```

Then it tests fixes. Each candidate is a real edit to a copy of the input files, scanned again from scratch. A fix counts only if it closes the path and every intended flow in `foothold.yml` still works:

```text
$ foothold fix fixtures/acme F-5b7793
Result           Candidate                                                         Effect
accepted  best   Let gha-preview pass only lambda-preview-exec to lambda...        closes the path; also closes F-04cdb9, F-b45797, F-f92f3c
accepted         Run acme/web:preview.yml#build on pull_request instead of ...     closes the path; also closes F-b45797
breaks-intended  Stop acme/web:preview.yml#build from requesting an OIDC token     closes the path; breaks preview-exec-role, preview-functions, ...
breaks-intended  Remove iam:PassRole from role gha-preview                         closes the path; breaks preview-exec-role
no-effect        Check out the base branch, not the pull request head, in ...      does not close the path
... (11 candidates in all)
```

In a pull request, `foothold diff` compares the inputs before and after a change. Here a change widens `iam:PassRole` on `gha-preview` back to `*`:

```text
$ foothold diff before/ after/ --markdown --fail-on-new      # exits 1
### Foothold: attack path changes

**4 opened**, **0 closed**, 2 changed, 7 unchanged.

| | ID | Foothold | Crown jewel | Verdict | Route |
|---|---|---|---|---|---|
| **opened** | `F-5b7793` | Any GitHub user | acme-prod-customer-data | reachable | Any GitHub user → build → gha-preview → prod-api-exec → acme-prod-customer-data |
| changed | `F-1a552d` | Priya (backend engineer laptop) | acme-prod-customer-data | reachable (routes 1 -> 3; 2 new route(s)) | Priya (backend engineer laptop) → priya-aws-cli → priya → prod-api-exec → acme-prod-customer-data |
...
```

`uv run scripts/demo_diff.sh` reproduces this example: it applies the best tested fix to a copy of the fixture as `before/`, and compares it with the fixture as committed. The change opens four paths and gives Priya two new routes on each of two paths she already had; new routes on an existing path fail the check too, even when the route count stays the same.

Every hop and route is `reachable`, `unknown` or `unreachable`. When Foothold cannot evaluate something exactly (an IAM condition key it does not support, an OIDC subject it cannot pin down), the answer is `unknown`. It never guesses.

## Screenshots

Taken from the live site at 1440 × 900 in headless Chromium, light theme, on 2026-12-11. The offline viewer's screenshots are in the [user guide](docs/user-guide.md#offline-viewer).

<p align="center">
  <img src="docs/images/dashboard.png" width="860"
       alt="The live dashboard: the sidebar with every page, the headline 'The Acme graph, queried live.', the endpoint it queries, the words used on the page explained, and the Ask the graph box">
  <br><em>Live dashboard: every panel is one Cypher query on the hosted read-only Relate store.</em>
</p>

<table>
  <tr>
    <td width="50%"><img src="docs/images/try.png"
         alt="Try a pull request: the headline 'Would this change let someone reach production data?', tabs for your repositories, example pull requests and your own edit, and scanned repositories with their route counts"></td>
    <td width="50%"><img src="docs/images/repos.png"
         alt="Repositories: 46 repositories scanned, 181 routes to what a job holds, 1 route from any GitHub user, 5 high checks, and the footholds shared across repositories"></td>
  </tr>
  <tr>
    <td><em>Try a pull request: run the check on a real repository, an example change or your own edit.</em></td>
    <td><em>Repositories: 46 public repositories in one graph, with the footholds they share.</em></td>
  </tr>
</table>

## Results

On BishopFox's [IAM Vulnerable](https://github.com/BishopFox/iam-vulnerable), held out from development: 25 of 28 default-deployment escalation scenarios found on the first run, 0 false alarms on the 5 tool tests built to cause them. The first run also showed two Foothold bugs; after fixing them, 26 of 28, and 27 of 28 once date conditions were supported. With the service inventories added later, 5 of the 7 scenarios that need an optional module are found and the other 2 are reported as unknown. Details, misses and how to rerun it: [eval/README.md](eval/README.md).

- **Against a flat scanner:** on the same 46 repositories, zizmor reports 1,381 findings; 263 of them (193 high) sit in a job Foothold puts on a route to a credential. That is the order to fix them in ([eval/README.md](eval/README.md#a-flat-scanner-against-the-graph), `scripts/compare_flat_scanner.py`).
- **Independent check:** a plain depth-first search over the stored relationships, sharing no code with the Relate path query, finds the same 13 (foothold, crown jewel) pairs and the same 23 routes on `stores/acme.rl` ([scripts/run_oracle.py](scripts/run_oracle.py)).
- **Scale:** on a synthetic 10,000-principal account the Relate path query takes 142 ms and a full scan 74 s; testing fixes for one finding takes about half an hour, because each candidate is a full rescan ([eval/README.md](eval/README.md#scale)).
- **Public workflow census:** of 448 public repositories with a GitHub Actions job that assumes an AWS role through OIDC, 10 let an outsider run code in that job; 228 reference a third-party action other than `aws-actions/*` by tag in it. Aggregate numbers only; method and limits in [eval/README.md](eval/README.md#public-workflow-census).
- **Incident replays:** six fictional inputs with the configuration shape of tj-actions/changed-files, the UNC6426 chain (from the stolen token, and through its OIDC trust with no `sub` condition), a Pwn Request, a coding agent started by issue text, and the postmark-mcp takeover. Each route is found with evidence on every hop and has an accepted tested fix ([eval/incidents/README.md](eval/incidents/README.md)).
- **Backtest on real files:** scanned at commits from before the tj-actions/changed-files compromise, griptape-ai/griptape and GSA/inventory-app show a route from the action's tag owner to the job's secrets; coinbase/agentkit, the reported first target, shows the tagged action but no route, because its leaked write token came from a repository setting ([eval/backtests/README.md](eval/backtests/README.md)).

## Tech stack

| Component | Purpose | License |
| --- | --- | --- |
| Python 3.11 or later, [uv](https://docs.astral.sh/uv/) | The `foothold` command line and its dependency lock (`uv.lock`) | PSF, MIT or Apache-2.0 |
| [Relate](https://relatedb.ai) (`relate-db` 1.5.0) | Embedded graph store for every scan; `relate serve` for the hosted read-only copy | Apache-2.0 |
| PyYAML, Rich | Reading the YAML inputs; terminal tables | MIT |
| MCP Python SDK (optional, `mcp` extra) | Foothold's own MCP tools | MIT |
| Starlette, Uvicorn (optional, `api` extra) | The JSON HTTP API (`foothold api`) | BSD-3-Clause |
| Anthropic Python SDK (optional, `agent` extra) | `foothold fix --agent`: a model chooses between tested fixes | Apache-2.0 |
| Neo4j Python driver, Neo4j Aura (optional, `fleet` extra) | Aggregate scan counts per project and revision | Apache-2.0 |
| React 19, Vite, TypeScript, Tailwind CSS, Base UI | The web app in `web/` | MIT |
| three.js, React Three Fiber | The 3D route explorer | MIT |
| Mona Sans, Monaspace Neon | Web app typefaces, bundled through Fontsource | OFL-1.1 |
| Caddy | The one public port of the query service (`deploy/query/Caddyfile`) | Apache-2.0 |
| Render | Hosts the static web app and the query service (`render.yaml`) | Hosted service |
| [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud) | AWS privilege-escalation technique catalogue (`src/foothold/data`) | Apache-2.0 |

## Checks and deployment

### Checks

Run every check with one command: `scripts/verify.sh` (`SKIP_DOCKER=1` skips the image check). Or one at a time:

```bash
uv sync --locked --all-extras
uv run ruff check .
uv run pytest -q
uv run python scripts/run_oracle.py
uv run python scripts/export_site_data.py && git diff --exit-code web/public/data/
cd web && npm ci && npm run typecheck && npm test && npm run build && cd ..
docker build -f deploy/query/Dockerfile -t foothold-query . && scripts/check_query_image.sh foothold-query
```

`.github/workflows/ci.yml` runs each of these on every push to `main` and every pull request: job `test` runs ruff and pytest, `web` the typecheck, unit tests and build, `reproduce` the oracle and the site data comparison, and `docker` builds the query service image, starts it with `.env.example` and queries the Acme store. `.github/workflows/foothold.yml` runs Foothold's own Action on the Acme fixture. Dependabot (`.github/dependabot.yml`) opens weekly update pull requests for uv, npm, Actions and Docker, with `relate-db` held at its pin. `stores/acme.rl` is built from `fixtures/acme` by the current code: after changing the scanner, the rules or the fixture, rebuild it with `uv run scripts/refresh_store.sh`; a test fails while the committed store is stale.

### Deploy

The live site runs on Render from `render.yaml`, which defines two services. Each rebuilds when a push to `main` changes a file in its `buildFilter`. `foothold-demo` is a static site built by `scripts/build_site.sh`: the web app at `/`, the offline viewer at `/report.html` and, when the `NEO4J_*` variables are set, the fleet page at `/fleet.html`. It is served at foothold.pallabdas.me through a CNAME to foothold-demo.onrender.com. `foothold-query` is a Docker service (`deploy/query/Dockerfile`) that serves `stores/acme.rl` and `stores/repos.rl` read-only, plus `foothold api`, behind Caddy. Details and settings: [the deployment guide](docs/operations/deployment.md).

## Repository map

| Path | What it holds |
| --- | --- |
| `src/foothold/` | The command line (`cli.py`), the scan (`scan.py`), the Relate store (`store.py`, `schema.py`), the path query (`paths.py`), named queries, diff, plan, history, gate, API and MCP server |
| `src/foothold/scouts/` | Readers for each input: identities, GitHub workflows, AWS, AI agent configuration, intent |
| `src/foothold/iam/` | IAM evaluation: policies, trust policies, resource policies, service control policies, escalation rules |
| `src/foothold/fixes/` | Fix templates, edits on copies of the inputs, and the verifier that rescans them |
| `src/foothold/importers/` | `foothold import terraform` and `foothold import aws` |
| `src/foothold/data/` | The technique catalogue and the MCP server capability list |
| `fixtures/acme/`, `fixtures/incidents/` | The fictional example company and the incident replays |
| `stores/` | Committed Relate stores: the Acme scan, its history and the 46 scanned repositories |
| `web/` | The web app at the live link (React, Vite, three.js) and its Blender terrain script |
| `deploy/query/` | The hosted read-only query service: Dockerfile, Caddyfile, start script, memory watchdog |
| `scripts/` | `verify.sh` (every CI check in one command), `check_query_image.sh`, store rebuilds, site data exports, the site build, evaluation runners, the independent oracle |
| `eval/` | Evaluation method and results: IAM Vulnerable, scale, public workflow census, incident replays |
| `tests/` | The pytest suite |
| `action.yml` | The composite GitHub Action |
| `.github/` | CI, the Action on its own fixture, fleet publishing, and the Dependabot config |
| `JUDGING.md` | The judge guide |
| `.env.example` | Every environment variable Foothold reads, all optional |
| `render.yaml` | The Render Blueprint for both hosted services |
| `docs/` | The documentation listed below |

## Documentation

- [Judge guide](JUDGING.md): each judging area mapped to a command, a file and the expected result.
- [Architecture](docs/ARCHITECTURE.md): the parts, the outside services, a pull request check step by step, the graph model and the deployment.
- [Design](docs/design.md): the question, the scope, the IAM evaluation, the rules and the fix verification, as built.
- [User guide](docs/user-guide.md): each page of the web app and the offline viewer.
- [Command-line guide](docs/cli.md): every command, fixes, rehearsal, repository scans, history, queries, access review and fleet summaries.
- [Pull request check](docs/pull-request-check.md): `foothold diff`, the GitHub Action, Terraform plans and code scanning.
- [AI agents](docs/agents.md): agent configuration as input, MCP servers, the pre-edit gate and the fix agent.
- [HTTP API](docs/api/README.md): every endpoint of `foothold api`.
- [Configuration](docs/CONFIGURATION.md): every input file and environment variable.
- [Troubleshooting](docs/TROUBLESHOOTING.md): setup, scan and deploy problems and their fixes.
- [Deployment](docs/operations/deployment.md): the two Render services and the fleet workflow.
- [Test plan](docs/testing/test-plan.md): what the tests and the evaluation check.
- [Threat model](docs/security/threat-model.md): what the hosted services expose and how they are limited.
- [Glossary](docs/glossary.md): foothold, crown jewel, route, intended flow and the other terms.

## Known limits

- One AWS account per scan. GCP, Azure, Kubernetes and resource control policies are not modelled, and principals of other accounts are listed in the scan notes, not followed.
- Foothold reads exported files only. Identities and their credentials are declared in `identities.yml`; nothing is discovered on a laptop or read from a live account, so a credential nobody declares is not in the graph.
- Some hops are `unknown` by design: IAM condition keys Foothold does not support, environments with required reviewers, and any hop that depends on a model following injected text.
- Testing fixes is slow on large accounts, because every candidate is a full rescan: about half an hour for one finding on a synthetic 10,000-principal account.
- `foothold repo` reads only workflow files. The cloud side is not scanned, so a hop into a cloud role is `unknown`. The hosted live scan allows 5 scans a minute per client and 60 an hour per server.
- `foothold gate` supports Claude Code, Codex and Gemini CLI only. Cursor and Copilot are refused because their edit-tool arguments are not documented, and Codex runs hooks fail-open, so a crashed hook lets the edit through.
- Service control policies do not apply to the management account or to service-linked roles, and Foothold does not tell those apart.
- From Terraform, a policy document that is still unknown at plan time is left out with a note, and CodeDeploy deployment groups are not read.
- The hosted query service is one 512 MB instance: each statement gets at most 10 seconds and 12 hops, and it serves only the fictional Acme store and the public repository scans.
- Relate is pinned to 1.5.0, and `uv.lock` records the hash of every wheel: CI runs `uv sync --locked`, and the GitHub Action installs from the lock with `--require-hashes`. Newer Relate releases are not tested. When the separate `relate` CLI is not 1.5, `foothold serve` and `foothold fix --agent` start it on a temporary copy of the store, because Relate 1.6 migrates older stores when it opens them.

## License

Apache-2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE) and the [third-party notices](THIRD_PARTY_NOTICES.md). Escalation technique metadata comes from [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud) (Apache-2.0, Datadog Security Labs). The evaluation data in `eval/iam-vulnerable` is converted from BishopFox's [IAM Vulnerable](https://github.com/BishopFox/iam-vulnerable) (MIT).
