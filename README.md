# Foothold

**Does this pull request widen who can reach production data, and which fix keeps the deployment working?**

Foothold joins four layers that are usually checked separately into one [Relate](https://relatedb.ai) graph:

- **Identities**: which developer or machine holds which credential (declared, never read from disk).
- **GitHub Actions**: who can run code in which job, and which AWS role each job assumes through OIDC.
- **AWS IAM**: which principal can escalate to which role, using the [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud) technique catalog.
- **AI agents**: which coding agents start which MCP servers, which credentials those servers hold, and which CI agents an outsider can start.

It then finds every path from a foothold (a laptop, an outside contributor, the maintainer of an unpinned action or MCP server package) to a crown-jewel resource, and shows the source file and line behind every hop.

```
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

```
$ foothold fix fixtures/acme F-5b7793
Result           Candidate                                                         Effect
accepted  best   Let gha-preview pass only lambda-preview-exec to lambda...        closes the path; also closes F-04cdb9, F-b45797, F-f92f3c
accepted         Run acme/web:preview.yml#build on pull_request instead of ...     closes the path; also closes F-b45797
breaks-intended  Stop acme/web:preview.yml#build from requesting an OIDC token     closes the path; breaks preview-exec-role, preview-functions, ...
breaks-intended  Remove iam:PassRole from role gha-preview                         closes the path; breaks preview-exec-role
no-effect        Check out the base branch, not the pull request head, in ...      does not close the path
... (10 candidates in all)
```

In a pull request, `foothold diff` compares the inputs before and after a change. Here a change widens `iam:PassRole` on `gha-preview` back to `*`:

```
$ foothold diff before/ after/ --markdown --fail-on-new      # exits 1
### Foothold: attack path changes

**4 opened**, **0 closed**, 2 changed, 7 unchanged.

| | ID | Foothold | Crown jewel | Verdict | Route |
|---|---|---|---|---|---|
| **opened** | `F-5b7793` | Any GitHub user | acme-prod-customer-data | reachable | Any GitHub user → build → gha-preview → prod-api-exec → acme-prod-customer-data |
| changed | `F-1a552d` | Priya (backend engineer laptop) | acme-prod-customer-data | reachable (routes 1 -> 3) | Priya (backend engineer laptop) → priya-aws-cli → priya → prod-api-exec → acme-prod-customer-data |
...
```

`uv run scripts/demo_diff.sh` reproduces this example: it applies the best tested fix to a copy of the fixture as `before/`, and compares it with the fixture as committed.

Built for the Relate by Neo4j Hackathon 2026. Live demo: [foothold.pallabdas.me](https://foothold.pallabdas.me/) (also [foothold-demo.onrender.com](https://foothold-demo.onrender.com/)), with scan history from Neo4j Aura at [/fleet.html](https://foothold-demo.onrender.com/fleet.html). Design: [docs/design.md](docs/design.md).

## For judges

**No install, start here:** [the 3-minute tour](https://foothold.pallabdas.me/tour) walks through Foothold in six stops, each with a live query and a link to the full page.

| Page | What it shows |
|---|---|
| [Live dashboard](https://foothold.pallabdas.me/dashboard) | Every panel is one Cypher query on the hosted Relate store, in four numbered parts, with the words explained. Ask the graph in plain words. |
| [Briefing](https://foothold.pallabdas.me/briefing) | A one-page security briefing for the Acme example or your repositories, downloadable as Markdown. |
| [Explore routes](https://foothold.pallabdas.me/explore) | Every route in 3D, flat or as a table, with the file and line behind each hop. |
| [Try a pull request](https://foothold.pallabdas.me/try) | Run the pre-merge check on your repositories, an example change or your own edit. |
| [Risk queue](https://foothold.pallabdas.me/queue) | Every open route and repository warning, ranked and filterable, exportable as Markdown or SARIF. |
| [Fix plan](https://foothold.pallabdas.me/plan) and [History](https://foothold.pallabdas.me/history) | The fewest tested fixes, and when each route first appeared across revisions. |
| [Repositories](https://foothold.pallabdas.me/repos) | 44 real public repositories in one graph, and a live scan of any public repository. |
| [Connect an agent](https://foothold.pallabdas.me/agents) | The pre-edit hook for coding agents, tried live, and the graph over MCP. |
| [Node pages](https://foothold.pallabdas.me/node) | Everything the graph knows about one node: neighbours, routes through it, evidence. |
| [Evaluation](https://foothold.pallabdas.me/evaluation) | Measured results, the graph against a flat list, fixes rehearsed in a transaction, query speed. |
| [Cypher console](https://foothold.pallabdas.me/console) | Any read-only Cypher on either store. MCP endpoint `https://foothold-query.onrender.com/mcp`. |

**60 seconds on your machine** (needs [uv](https://docs.astral.sh/uv/); no account, token or API key; Relate pinned to 1.5.0):

```bash
git clone https://github.com/PDGamerSG/foothold && cd foothold && uv sync
uv run foothold scan fixtures/acme --out scans/acme.rl     # build the graph
uv run foothold why scans/acme.rl F-5b7793                 # one route, file and line on every hop
uv run foothold choke stores/acme.rl                       # where the routes converge
uv run foothold fix fixtures/acme --plan                   # the fewest tested patches, verified together
```

## How Foothold uses Relate

| | |
|---|---|
| **Mode** | Embedded. The Python package `relate-db` (pinned to 1.5.0) writes each scan into one `.rl` file. For the demo, `relate serve --read-only` serves the committed file over Relate's HTTP Query API and MCP. |
| **Why this mode** | Foothold runs where a pull request is checked: a CI job, a laptop, a coding agent's pre-tool hook. An embedded store needs no server, network or credential, and the result is a file: it can be committed, hashed, compared with the base branch's scan, attached to a pull request and opened read-only by any MCP client. The same file, served read-only, is what the hosted dashboard queries. |
| **What the graph models** | Who or what can start an attack and how it gets to production data, across four layers. Identities `HOLDS` credentials that `AUTHENTICATES_AS` AWS principals or `CAN_PUSH_TO` repos; jobs `ASSUMES_VIA_OIDC` roles; derived attack edges `CAN_RUN_CODE_IN`, `CAN_ESCALATE_TO` and `ALLOWED`; AI agents `CAN_INSTRUCT`, `RUNS_IN` and `CONNECTS_TO`. The scan's results are part of the graph too: each `Finding` `STARTS_AT` a foothold, `REACHES` a crown jewel and has ordered `STEP`s; each tested `Fix` `CLOSES` findings or `BREAKS` an `IntendedFlow`; every fact is `EVIDENCED_BY` an `Evidence` node `IN_FILE` a `SourceFile`. 20 labels and about 35 relationship types, from a closed vocabulary (`src/foothold/schema.py`). |
| **Where the data lives** | [`stores/acme.rl`](stores/acme.rl): the committed Acme scan (215 nodes, 733 relationships). [`stores/acme-history.rl`](stores/acme-history.rl): an append-only store of findings across revisions. A read-only copy of `acme.rl` on Render (`deploy/query`). Neo4j Aura holds only aggregate counts per project and revision (`foothold fleet`); scan details stay in the `.rl` file. |

Relate features Foothold relies on:

| Feature | Where | Why |
|---|---|---|
| Quantified path patterns with `ACYCLIC` and bounded `{1,12}` | `src/foothold/paths.py`, `src/foothold/queries.py` | One query walks every layer from foothold to crown jewel |
| `SHORTEST k` | `queries.py` (`ranked-routes`) | The three shortest routes between a foothold and a crown jewel |
| `COUNT { }`, `EXISTS { }`, `COLLECT { }` subqueries | `plan.py`, `history.py`, `mcp_tools.py`, `cli.py` | Answers stay one statement, which Relate's read-only MCP tool accepts (no `CALL { }`) |
| Uniqueness constraints on every label's `key` | `src/foothold/store.py` | Idempotent writes; one node per thing |
| Read-only open (`relate.Database(path, read_only=True)`) | `store.py` | Queries never rewrite the committed file or change its hash |
| `relate serve --read-only` with timeouts and a hop limit | `deploy/query` | The hosted store behind the dashboard, the Cypher console and the MCP endpoint |
| Relationships as results (`Finding`, `Fix`, `Plan`, `Evidence`) | `src/foothold/store.py` | Choke points, fix coverage, broken flows and evidence hotspots are single traversals |
| Transactions with rollback (`begin_transaction`, `rollback_transaction`) | `src/foothold/rehearse.py` | `foothold rehearse` deletes each fix's cut on a copy of the store, recounts every route, and rolls back |
| A cut as a filter inside the route pattern (`r.id IN $cut`) | `web/src/pages/dashboard/WhatIfCut.tsx` | The dashboard's what-if panel recounts routes without a write, on the read-only hosted store |

## Quick start

Requires [uv](https://docs.astral.sh/uv/). No AWS account, GitHub token or API key is needed. Relate (`relate-db`) is pinned to 1.5.0.

```bash
git clone https://github.com/PDGamerSG/foothold && cd foothold
uv sync
uv run foothold scan fixtures/acme --out scans/acme.rl
uv run foothold why scans/acme.rl F-5b7793
uv run foothold fix fixtures/acme F-5b7793 --patch scans/best.patch
uv run foothold fix fixtures/acme --all
uv run foothold fix fixtures/acme --plan --patch-dir scans/plan   # fewest patches for every path, proven together
uv run foothold view stores/acme.rl -o scans/acme.html   # open scans/acme.html in a browser
```

`fixtures/acme` is a fictional company: two repos, five workflows, one repository MCP configuration, an IAM export and a resource inventory. Every name and account number in it is made up.

**Scope and safe use.** Foothold reads exported configuration files and reports configured reachability with file and line evidence, checked before merge. It makes no call to AWS or GitHub during `scan`, `diff`, `fix` or `gate`, runs nothing against a live system, and contains no exploit code. Every fixture, including the incident replays, is fictional.

## See it

**How it works:** [foothold.pallabdas.me/how-it-works](https://foothold.pallabdas.me/how-it-works) explains Foothold in five steps on the Acme scan, in plain words: read the config files, join them into one graph, find every route to the data, test fixes on a copy, and check every pull request. The same graph is drawn at each step, lit up for what that step does, with the command that runs it.

**Live dashboard:** [foothold.pallabdas.me/dashboard](https://foothold.pallabdas.me/dashboard) runs one Cypher query per panel against the hosted read-only Acme store when it opens: the store's size, every foothold against every crown jewel, choke points, the facts that carry most routes, tested fixes, fixes rejected for breaking an intended flow, blast radius and who can reach a chosen crown jewel, techniques, evidence files and undecided hops. Each panel shows its query and the time Relate took to answer it, and falls back to the committed scan when the endpoint is down. At the top, **Ask the graph** takes a question in plain words ("Who can reach db-password?", "How does any GitHub user get to the customer data?"), matches it to one of the named queries with the names it mentions as parameters, and runs it live; no language model is involved, so the page shows exactly which query answered.

**Repositories:** [foothold.pallabdas.me/repos](https://foothold.pallabdas.me/repos) shows `foothold repo` run on every public repository of the account that has workflows (44, refreshed with `scripts/export_repos.py`): for each, the routes from any GitHub user, action maintainers and CI agents to the secrets, write tokens, cloud roles and runners its jobs hold, drawn as a graph, with the checks and a link to each workflow line at the scanned commit. Any other public repository can be scanned live from the same page through the hosted `foothold api`. The export also writes every repository into one Relate store, [`stores/repos.rl`](stores/repos.rl) (1,500 nodes, 2,603 relationships), where a foothold shared by several repositories is one node: the page's "Across all repositories" panel shows, for example, that the maintainer of `docker/login-action` reaches 12 secrets in 5 repositories, and which secrets any GitHub user reaches first. The hosted endpoint serves that store read-only too, next to Acme: the HTTP Query API at `https://foothold-query.onrender.com/repos/db/neo4j/query/v2` and MCP at `https://foothold-query.onrender.com/repos/mcp`, with the same limits.

**Try a pull request:** [foothold.pallabdas.me/try](https://foothold.pallabdas.me/try) lets you run the Foothold check on six example pull requests against Acme (pin an action, switch a trigger, drop `iam:PassRole`, let the triage bot read customer data, add an MCP server, apply the best tested fix), or on your own edit to any input file. The hosted `foothold api` applies the change to a copy of the inputs, scans it again and says which routes open, close or change and which intended flows break; a change that opens a route or breaks a flow is blocked. When that endpoint does not answer, each example shows the result `foothold diff` recorded for it (`scripts/export_scenarios.py`, checked by `tests/test_export_scenarios.py`).

**Web demo:** [foothold-demo.onrender.com](https://foothold-demo.onrender.com/) is a web app built from the same scan: a landing page that climbs one route pitch by pitch and shows the tested fix cutting it, and a 3D explorer where every node is a hold on its layer's ledge and every relationship a rope. It reads `web/public/data/acme.json`, which `scripts/export_site_data.py` writes from `stores/acme.rl` (rebuilt by `scripts/refresh_store.sh`, checked by `tests/test_export_site_data.py`). The terrain comes from `web/blender/massif.py`. Run it locally with `cd web && npm ci && npm run dev`.

![Foothold web explorer: the massif with five ledges, the route from any GitHub user to customer data as a red rope, the route list and the pitches with file and line evidence](docs/img/web-explorer.png)

`foothold view` writes a scan as one HTML file that needs no server: every path with the evidence for each hop, the best tested fix as a patch, every candidate that was tried, the intended flows a fix must keep, a drawing of the attack graph and the named Cypher queries with their results.

Select **Download patch** on an accepted fix to save it as a `.patch` file, including from a viewer opened offline. From the folder you scanned, run `git apply --check` with the downloaded file to check that it still applies.

**Offline viewer:** [foothold-demo.onrender.com/report.html](https://foothold-demo.onrender.com/report.html) is that page for the committed Acme scan (`stores/acme.rl`). `render.yaml` builds it on Render as a static site with `scripts/build_site.sh`, which you can run locally to get the same page.

**Live queries:** [foothold-demo.onrender.com/query.html](https://foothold-demo.onrender.com/query.html) runs the named queries, or any Cypher you type, against a hosted read-only copy of the same store and shows the rows. The endpoint behind it is `relate serve` with `--read-only` and no credential ([`deploy/query`](deploy/query)): every write fails, and a statement gets at most 10 seconds and 12 hops. A statement that grows its `relate serve` past 160 MiB is stopped by a watchdog before the 512 MB instance runs out of memory; that `relate serve` starts again within a second while the rest of the service keeps answering. It is also an MCP server; see [Agents](#agents).

![Foothold viewer showing a path from a third-party action maintainer to the production database password](docs/img/viewer.png)

The Overview tab shows which foothold reaches which crown jewel, and the path list filters by name, ID, technique, verdict and crown jewel.

When a scan has tested fixes, Overview also shows a remediation queue. It groups identical patches, ranks those with no manual inputs by how many distinct findings they closed, and links to the findings and patch. Each entry comes from verification on the original inputs. Recheck any combination of patches as one change before applying it.

`foothold fix <dir> --plan` does that recheck. It picks the fewest tested patches that close every path with a greedy cover over the `(:Fix)-[:CLOSES]->(:Finding)` relationships (patches with no manual inputs first), applies all of them to one copy of the inputs and scans again. On Acme: `5 patches close 12 of 13 paths; 0 intended flows broken; verified as one change`. The thirteenth path is Lena's own laptop reaching customer data her work needs (intended flow `lena-reads-customers`); every edit that closes it breaks that flow, so the plan lists it as having no fix instead of recommending one, and `foothold.yml` records it as [accepted risk](#accepted-risk) until 2027-06-30. The plan is recorded as `(:Plan)-[:INCLUDES {order}]->(:Fix)` and `(:Plan)-[:CLOSES]->(:Finding)`, and Overview shows it first with a **Download plan.patch** button. `--patch-dir DIR` writes one patch per step (apply in order) and `plan.patch` with all of them.

![Foothold viewer overview: a table of footholds against crown jewels, each cell a verdict](docs/img/viewer-overview.png)

The Graph tab draws every relationship on a route from a foothold to a crown jewel, one column per layer (identity, CI, cloud, data). Heavier outlines carry more routes. Selecting a path highlights its route; **Show best fix** marks the hop the best tested fix cuts and lists the other paths it closes; selecting a node lists the paths through it. The drawing is inline SVG with no library and no network.

![Foothold viewer graph: the route from an MCP package maintainer through a developer agent server to the customer bucket highlighted, with the hop the best fix cuts marked](docs/img/viewer-graph.png)

The Queries tab shows each named Cypher query from `foothold query --list`, its text, and its result on this store, with the command that reruns it.

![Foothold viewer queries: the choke-point query, its Cypher and its result table](docs/img/viewer-queries.png)

### Rehearse fixes in a transaction

`foothold fix` proves a fix by editing a copy of the input files and scanning again. `foothold rehearse` runs a second, graph-only check next to it: on a temporary copy of the store it opens a Relate transaction for each tested fix, deletes the relationships the fix cuts, counts every route from a foothold to a crown jewel again, and rolls back. Then it compares the findings each cut closes with the findings the rescan closed.

```bash
uv run foothold rehearse stores/acme.rl            # 23 fixes, each rolled back; stores/acme.rl unchanged
uv run foothold rehearse stores/acme.rl --disagreements -v
```

On Acme the two agree on 10 of 23 fixes. The other 13 show why Foothold does not prove fixes by deleting edges. Scoping `iam:PassRole` removes several escalations, not only the hop it names, so the rescan closes four findings that the single-edge cut leaves open. Three fixes the rescan rejects as `no-effect` (checking out the base branch, passing the title through `env`, narrowing the OIDC subject) would look like fixes if only their hop were deleted. The [live dashboard](https://foothold.pallabdas.me/dashboard) has the same idea as a what-if panel: pick facts to cut and Relate recounts the routes with the cut as a filter inside the pattern, on the read-only store.

### Scan any public repository

Without IAM exports or declared identities, Foothold still answers the CI half of the question for one repository: who can make which job run their code, and what that job holds. `foothold repo` fetches the workflow files at the head of the default branch (only from `api.github.com`; `GITHUB_TOKEN` raises the rate limit) or reads a local checkout with `--path`, and builds a Relate graph whose crown jewels are the repository secrets a job reads, a `GITHUB_TOKEN` with write scopes, cloud roles it assumes through OIDC (the cloud side is not scanned, so that hop is `unknown`) and self-hosted runners. Footholds are any GitHub user, the maintainer of each third-party action used by tag, and AI agents anyone can instruct. The catalog's named queries (choke points, exposure, who can reach) run on that graph unchanged.

```bash
uv run foothold repo PDGamerSG/rocketride-server       # outsider routes through workflow_run checkouts
uv run foothold repo my-org/my-repo --path ../my-repo  # a local checkout, no network
```

It also lists checks with file and line: an outsider can run code in a job (with a note that GitHub blocks `pull_request_target` by default in public repositories since 2026-12-02 unless an Actions policy allows it), an outsider-started job holds secrets, a token, a cloud role or a runner, third-party actions used by tag, actions with a known compromise (tj-actions/changed-files, reviewdog/action-setup, aquasecurity/trivy-action), `curl | sh` in `run:`, self-hosted runners in a public repository, `secrets: inherit` or `toJSON(secrets)`, and jobs with no `permissions:` block.

## History across revisions

A scan store holds one scan. `foothold history add` copies a scan's findings into a second, append-only store under a revision name, and after each add derives when every finding was first seen, closed and reopened:

```bash
uv run foothold history add scans/acme.rl --into scans/history.rl --revision "$(git rev-parse --short HEAD)"
uv run foothold history show stores/acme-history.rl                       # revisions: open paths, first seen, closed
uv run foothold history show stores/acme-history.rl --finding F-fb6a4f    # first seen, closed, reopened events
uv run foothold view stores/acme.rl --history stores/acme-history.rl -o scans/acme.html
```

The history store has its own small schema: `(:Scan {key: REV, at, open})-[:OBSERVED {verdict, signature, hop_count}]->(:Finding)`, `(:Scan)-[:NEXT]->(:Scan)` in time order, and `(:Finding)-[:FIRST_SEEN_IN|CLOSED_IN|REOPENED_IN]->(:Scan)`. Adding a revision again replaces what it observed. "Which revision opened the most paths" is one traversal:

```bash
uv run foothold query stores/acme-history.rl \
  "MATCH (s:Scan)<-[:FIRST_SEEN_IN]-(f:Finding) RETURN s.key AS revision, count(f) AS opened ORDER BY opened DESC"
```

[`stores/acme-history.rl`](stores/acme-history.rl) is built by `scripts/build_history.sh`, which checks out every commit that changed `fixtures/acme` into a temporary worktree, scans it with the current code and adds it (a commit the current code cannot scan is skipped with a note). With `--history`, the viewer shows "first seen in REV" on each path and a line of open paths per revision on the Overview tab.

## Inspect the graph with Relate

A finished scan is committed at [`stores/acme.rl`](stores/acme.rl), a single-file Relate store. Evidence, techniques, intended flows, routes and fix results are relationships in it, so most questions are one Cypher pattern. `foothold query` runs them with no other install:

```bash
uv run foothold query stores/acme.rl --list                # the named queries and what each answers
uv run foothold choke stores/acme.rl                       # nodes the most routes pass through
uv run foothold blast stores/acme.rl sam-github            # everything one stolen token reaches, with tested fixes
uv run foothold reach stores/acme.rl acme-prod-customer-data --format markdown   # who can reach this data
uv run foothold query stores/acme.rl --name evidence-hotspots                    # input files behind the most paths
uv run foothold query stores/acme.rl --name exposure                             # footholds ranked by crown jewels, routes and fixes
```

`foothold choke` puts the preview job and its role first: 12 of the 23 routes from a foothold to a crown jewel pass through `build` and `gha-preview`. Any read-only Cypher works too; the store is opened read-only, so writes are refused:

```bash
uv run foothold query stores/acme.rl \
  "MATCH (x:Fix {status: 'accepted'})-[:CLOSES]->(f:Finding)
   RETURN x.title AS fix, count(DISTINCT f) AS paths_closed ORDER BY paths_closed DESC LIMIT 5"
```

Every named query is bounded, uses `ACYCLIC` routes and no `CALL { }` subquery, so it also runs through Relate's read-only MCP tool. Optionally, the [`relate` CLI](https://relatedb.ai/docs/get-started/install/) reads the same file:

```bash
DO_NOT_TRACK=1 relate --database stores/acme.rl --read-only --mode table \
  "MATCH (f:Finding {key: 'F-5b7793'})-[s:STEP]->(n) RETURN s.order, labels(n)[0], coalesce(n.name, n.key) ORDER BY s.order"
```

## Access review

`foothold reach <store> --all` lists, for every crown jewel, each identity, credential, agent, job and principal with a route to it: its shortest route (reachable before unknown), hop count, verdict, and the file and line behind the first hop. The header names the store by SHA-256, its scan time and the scan scope, so a saved review traces back to one scan.

```bash
uv run foothold reach stores/acme.rl --all --format markdown -o scans/access-review.md
uv run foothold reach stores/acme.rl --all --format csv -o scans/access-review.csv
```

Use it as evidence for periodic access reviews, for example those PCI DSS v4.0.1 asks for in requirements 7.2.4 and 7.2.5 (check the requirement text in the standard). Unlike a list of IAM grants, it includes access through laptops, CI jobs, agents and escalation, each with its route.

**ATT&CK tags.** Each hop carries the [MITRE ATT&CK](https://attack.mitre.org/) technique it corresponds to, shown by `why`, in the viewer and as `mitre-attack/T…` tags on SARIF results: T1677 Poisoned Pipeline Execution (running code in a job through a trigger or a push), T1195.001 Compromise Software Dependencies and Development Tools (an unpinned action or MCP package), T1552.001 Credentials In Files, T1078.004 Cloud Accounts, T1548.005 Temporary Elevated Cloud Access (role assumption and escalation into another role), T1098.003 Additional Cloud Roles (escalation by changing one's own permissions), T1530 Data from Cloud Storage and T1555.006 Cloud Secrets Management Stores. Hops that depend on a model following injected text get no tag.

## Guardrail policies

`foothold check` turns rules a team agrees on into graph questions. A policy is one read-only Cypher statement whose rows are violations; it passes when the statement returns nothing. Nine built-in policies ship with Foothold, each mapped to the OWASP Top 10 CI/CD Security Risks or the OWASP Top 10 for LLM applications where one fits:

| Policy | Severity | Fails when |
|---|---|---|
| `outsider-reaches-data` | high | any GitHub user or a third-party maintainer has a reachable route to a crown jewel (accepted risks excluded) |
| `outsider-code-in-cloud-job` | high | a job that outsiders can run code in also assumes a cloud role through OIDC |
| `agent-on-route` | high | an AI agent is a step on a route to a crown jewel |
| `intended-flow-broken` | high | an intended flow in `foothold.yml` does not work in the scanned configuration |
| `accepted-risk-lapsed` | high | an accepted risk is past its date or its route changed |
| `third-party-code-unpinned` | medium | third-party code (an action, an MCP package, an image) runs by a tag its maintainer can move |
| `laptop-becomes-admin` | medium | a developer laptop has a route to account administrator |
| `route-without-tested-fix` | medium | an open route has no tested fix that keeps every intended flow, and no accepted risk |
| `undecided-route` | low | a route depends on a hop Foothold could not decide |

A team adds its own under `policies:` in `foothold.yml`, or in a separate file passed with `--policy`. [`examples/policies.yml`](examples/policies.yml) holds three for Acme, for example "no job a `pull_request_target` event starts reaches a crown jewel", written as a bounded path query from `Workflow` through `Job` to any crown jewel:

```bash
uv run foothold check stores/acme.rl                                   # the built-in policies
uv run foothold check stores/acme.rl --policy examples/policies.yml    # plus the team's own
uv run foothold check fixtures/acme --fail-on medium --sarif scans/policies.sarif
```

Each policy returns a `subject` column and optionally `target`, `detail`, `finding` and `evidence` (an `Evidence` key, printed as file and line and used as the SARIF location). Statements that write, or use `CALL`, are refused when the file is read, and the store is opened read-only in any case. A policy with a Cypher error is reported as `error` without stopping the others. `--fail-on` sets the lowest severity that makes the command exit 1 (default `high`). The GitHub Action runs the same check on the head commit with `policies: true` (plus `policy-files` and `policies-fail-on`) and appends the result to the pull request comment; the MCP server offers it as the `check_policies` tool; and the [live dashboard](https://foothold.pallabdas.me/dashboard) runs every built-in policy on the hosted store in its Guardrails panel.

## Commands

| Command | What it does |
|---|---|
| `foothold scan <dir> [--out store.rl]` | Read the inputs, build the graph, find paths, write one Relate store |
| `foothold paths <store> [--to text] [--json]` | List paths, one per foothold and crown jewel |
| `foothold paths <store> --sarif out.sarif [--uri-base dir/]` | Write paths as SARIF 2.1.0 for GitHub code scanning |
| `foothold why <store> <finding-id>` | Show every hop with its source evidence |
| `foothold query <store> --list \| --name NAME [--param k=v] \| "<cypher>"` | Run a named or raw read-only Cypher query |
| `foothold check <store-or-dir> [--policy file.yml] [--only ID] [--fail-on high\|medium\|low\|never] [--sarif f] [--markdown]` | Check guardrail policies, each a read-only Cypher query whose rows are violations |
| `foothold choke <store> [--edges]` | Nodes (or single facts) that the most routes pass through |
| `foothold blast <store> <name-or-key>` | Everything one identity, credential, job or role reaches, with tested fixes per crown jewel |
| `foothold reach <store> <jewel> [--format table\|markdown\|csv]` | Who and what can reach one crown jewel |
| `foothold reach <store> --all [--format markdown\|csv] [-o file]` | Access review: every crown jewel, everyone with a route, with route and first-hop evidence |
| `foothold diff <base> <head> [--markdown] [--fail-on-new] [--fail-on-scope-loss]` | Paths a change opens, closes or reroutes, and intended flows it breaks. Each side is a store or an input folder |
| `foothold fix <dir> <finding-id> [--patch file]` | Test candidate fixes on copies of the inputs and report the best tested fix |
| `foothold fix <dir> --all` | Best tested fix for every path |
| `foothold fix <dir> --plan [--patch-dir DIR]` | The fewest tested patches that close every path, applied together and verified as one change |
| `foothold rehearse <store> [--disagreements] [-v] [--json]` | Rehearse each tested fix's cut in a Relate transaction on a copy of the store, roll back, and compare with the rescan |
| `foothold repo <owner/name> [--path DIR] [--json]` | Scan one public GitHub repository's workflows: routes from any GitHub user, action maintainers and CI agents to the secrets, write tokens, cloud roles and self-hosted runners its jobs hold, with checks and file:line evidence |
| `foothold fix <dir> <finding-id> --agent [--provider claude\|sarvam]` | Let a model choose between the tested fixes and explain why (see below) |
| `foothold import terraform <plan.json> --account ID [--over authz.json] -o authz.json` | IAM from Terraform JSON output, optionally applied to an existing export |
| `foothold import aws <file.json>... --account ID -o resources.json` | Resources that run as a role, from saved AWS CLI output |
| `foothold view <store> [-o page.html] [--history h.rl] [--live explore.html]` | Write the scan as one self-contained HTML page |
| `foothold explore <store> --endpoint URL [--viewer URL] [-o explore.html]` | Write a page that runs the named queries, or any Cypher, against a hosted read-only `relate serve` endpoint |
| `foothold history add <store> --into h.rl --revision REV [--at TIME]` | Record one scan as a revision in an append-only history store |
| `foothold history show <h.rl> [--finding ID] [--json]` | Open paths per revision, or when one finding was first seen, closed and reopened |
| `foothold mcp <store> [--input dir] [--print-config]` | Serve Foothold's read-only tools (paths, evidence, choke points, fixes, edit check) over MCP |
| `foothold fleet publish <store> --project ALIAS --revision REV [--dry-run]` | Publish aggregate scan counts to Neo4j or preview the payload offline |
| `foothold fleet list [--project ALIAS]` | Read the latest published summaries as JSON |
| `foothold fleet page [--project ALIAS] [--from list.json] [-o fleet.html]` | Write published summaries as one static HTML page |
| `foothold serve <store>` | Serve a scan read-only over MCP (tools `read_cypher` and `get_schema` only) |
| `foothold api <store> [--input dir] [--history h.rl] [--port N] [--origin URL] [--allow-host H] [--repo-scan]` | Serve a scan read-only as a JSON HTTP API (paths, evidence, fixes, choke points, reach, plan, named queries, access review, history; with `--input`, edit and patch checks) and Foothold's MCP tools at `/foothold/mcp` |
| `foothold gate <dir> [--print-config]` | Check a coding agent's edit before it is made, as a Claude Code `PreToolUse` hook |

## Pull request check (GitHub Action)

The repository is also a composite action. On each pull request it compares the Foothold inputs at the base commit and at the head, writes the change to the job summary, keeps one pull request comment up to date, and fails when a path opens or gets stronger, or an intended flow breaks. Run `foothold diff before/ after/ --json --markdown-out review.md` to produce both report formats from one comparison locally.

```yaml
name: foothold
on: pull_request
permissions:
  contents: read
  pull-requests: write      # for the comment
  security-events: write    # only with sarif: true
jobs:
  attack-paths:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: PDGamerSG/foothold@<commit-sha>   # pin a full commit SHA
        with:
          input: infra/foothold      # folder with foothold.yml
          sarif: true                # also upload paths to code scanning
          fail-on-scope-loss: true
```

| Input | Default | Meaning |
|---|---|---|
| `input` | `.` | Folder with `foothold.yml`, relative to the repository root |
| `base-ref` | pull request base | Commit to compare against |
| `fail-on-new` | `true` | Fail on new or stronger paths and broken intended flows |
| `fail-on-scope-loss` | `false` | Fail when the head loses part of the scan scope |
| `comment` | `true` | Post or update one pull request comment |
| `report-artifact` | empty | Upload the Markdown and JSON reports as a workflow artifact with this name |
| `suggest-fixes` | `true` | Test fixes for each opened path on the pull request's inputs and put the best tested patch in the comment |
| `store-artifact` | empty | Upload the head commit's Relate store (`foothold.rl`) and its viewer page (`foothold.html`) as an artifact with this name |
| `sarif` | `false` | Upload the head's paths to code scanning |

The comment draws each opened path (up to five) as a Mermaid diagram, which GitHub renders, and, with `suggest-fixes`, adds the best fix tested on the pull request's own inputs as a `diff` block, or the list of what was tried when no fix keeps every intended flow. `foothold diff <base> <head-folder> --markdown --suggest-fixes` writes the same comment locally.

Outputs: `opened`, `broken-flows`, `report` (path to the Markdown), and `json-report` (path to the JSON). An optional report artifact is uploaded before the regression gate runs, so it remains available when the gate fails. Reports can contain infrastructure names and identifiers. Use workflow artifact access and retention settings appropriate for your inputs. Comments on pull requests from forks are skipped, because their token is read-only. For a private repository, keep the checkout's credentials so the action can fetch the base commit. This repository runs the action on its own fixture: [`.github/workflows/foothold.yml`](.github/workflows/foothold.yml).

The report identifies lost scope even when paths disappear. Scope records the loaded identity and AWS sources, AWS inventory kinds, repositories with workflow files, and declared crown-jewel actions. Enable `fail-on-scope-loss` in the action or pass `--fail-on-scope-loss` to `foothold diff` to require review of a narrower scan. Re-scan both inputs when comparing older stores without this metadata. Intentional scope changes can be reviewed using the Markdown or JSON report.

## Terraform

Foothold can check a Terraform change before it is applied. `foothold import terraform` reads `terraform show -json` output (a plan or state) and writes the IAM part as `aws/authz.json`. With `--over`, it applies the plan to an existing export: created and updated users, groups, roles and policies replace the entries with the same ARN, and deleted ones are removed. The result is the account the pull request would leave behind.

```bash
terraform plan -out plan.out && terraform show -json plan.out > plan.json
cp -r infra/foothold /tmp/after
uv run foothold import terraform plan.json --account 111122223333 \
  --over infra/foothold/aws/authz.json -o /tmp/after/aws/authz.json
uv run foothold diff infra/foothold /tmp/after --markdown --fail-on-new
```

Terraform does not know some values until apply, such as the ARN of a policy created in the same plan. Foothold works those out from the configuration's references and the planned names. A policy document that is still unknown is left out and listed as a note, never guessed. Each converted entry keeps its `TerraformAddress`, so evidence lines in `authz.json` lead back to the resource.

Resources that run as a role go to `aws/resources.json` beside it: Lambda functions, EC2 instances and launch templates (through their instance profile), Glue dev endpoints, SageMaker notebook instances, CloudFormation stacks with a service role, CodeBuild projects, Step Functions state machines, App Runner services, Batch job definitions and enabled job queues, Bedrock AgentCore code interpreters, runtimes and browsers, and Cognito identity pools. CodeDeploy deployment groups are not read from Terraform, because their targets are chosen by instance tags at deploy time; use `foothold import aws` for them. With `--over`, they replace the base inventory's items with the same ARN, kind by kind. An instance ID AWS has not assigned yet gets a stand-in ARN, listed in the notes.

## GitHub code scanning

`foothold paths <store> --sarif foothold.sarif` writes one SARIF result per path. Each result points at the line the best tested fix changes (or the first hop with a source line), and carries the whole route as a code flow, one step per hop, so the Security tab can walk it. `--uri-base` prefixes file paths when the Foothold inputs live in a subfolder of the repository.

```bash
uv run foothold paths stores/acme.rl --sarif foothold.sarif --uri-base fixtures/acme/
```

The output validates against the OASIS SARIF 2.1.0 schema. Paths with an undecided hop use a separate warning rule (`FH002`), so they can be filtered apart from confirmed ones (`FH001`).

## Fleet summaries with Neo4j Aura

A central Neo4j database can track scan results from multiple projects and revisions. Each snapshot contains a project alias and revision you provide, plus counts of findings, accepted fixes and intended flow verdicts. The original scan, evidence, resource names and patches stay in the local Relate store. Use `--dry-run` to see the exact payload before sharing it.

```bash
uv run foothold fleet publish stores/acme.rl --project acme-demo --revision demo-v1 --dry-run
```

For remote commands, install the optional driver with `uv sync --extra fleet`. Set `NEO4J_URI` to your Aura `neo4j+s://` URI, and supply `NEO4J_USERNAME` and `NEO4J_PASSWORD` as environment variables. `NEO4J_DATABASE` defaults to `neo4j`.

Run `fleet init` once with a database account that can create constraints. Subsequent publishes need write access to the fleet graph, and listing needs read access.

```bash
uv run --extra fleet foothold fleet init
uv run --extra fleet foothold fleet publish stores/acme.rl --project acme-demo --revision demo-v1
uv run --extra fleet foothold fleet list --project acme-demo
```

Publishing the same project and revision again updates its counts in place.

`foothold fleet page -o fleet.html` writes the summaries as one static page: the latest counts and a trend for each project, and a row per revision. `--from` reads a saved `fleet list` output instead of Neo4j.

This repository publishes its own Acme scan after every push to `main` ([`.github/workflows/fleet.yml`](.github/workflows/fleet.yml)), with the repository secrets `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD`. If `RENDER_DEPLOY_HOOK` is also set, the workflow then rebuilds the demo site. When the site's build has the `NEO4J_*` variables, it adds the fleet page at `/fleet.html`. The live one is [foothold-demo.onrender.com/fleet.html](https://foothold-demo.onrender.com/fleet.html). Read-only credentials are enough for that build. To see the project and scan nodes in Aura Query, run:

```cypher
MATCH (p:FootholdProject)-[:HAS_FOOTHOLD_SNAPSHOT]->(s:FootholdSnapshot)
RETURN p, s LIMIT 50
```

## AI agents

Coding agents are footholds too. Foothold reads the MCP configuration that starts each agent's tools and joins it to the identity, CI and AWS layers, so "a package maintainer can read customer data through a developer's agent" is a path with evidence like any other.

```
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
| AG-002 CI agent an outsider can start | `anthropics/claude-code-action` with `allowed_non_write_users: "*"`, `allowed_bots: "*"` or `allow_fork_prs: "true"`; `openai/codex-action` with `allow-users: "*"`; `google-github-actions/run-gemini-cli` (no author check of its own) — on `issues`, `issue_comment`, `pull_request_target` or `pull_request_review_comment` in a public repo | any GitHub user → agent → job → OIDC role → … | `unknown` |
| AG-003 Untrusted reader and a credential on one agent | an agent that starts a server listed in [`mcp_capabilities.json`](src/foothold/data/mcp_capabilities.json) as reading text anyone can write (GitHub issues, web pages, error events) and a server that holds a credential | any GitHub user → agent → MCP server → credential → … | `unknown` |

Foothold reports what an agent is configured to reach. Whether a model follows injected text cannot be decided from files, so those paths are `unknown`, marked "model-dependent" in the viewer and SARIF rule `FH003`, and reported as their own finding next to any exact path between the same foothold and crown jewel. An MCP server that is not in the catalogue writes no edge and leaves a scan note "capability of MCP server X is not known". Fix templates: remove the credential's `env` entry from the server, pin the package to an exact version, and remove the input that opens a CI agent to outsiders (the existing OIDC template also offers dropping `id-token: write`). `foothold gate` treats agent configuration files and files under `agents/` as inputs, so a coding agent that adds a credential-holding, unpinned server to `.mcp.json` is denied.

## Agents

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

Foothold's own tools (paths, evidence, tested fixes, choke points, reach, and the edit and patch checks against the Acme fixture) answer on the same host at `https://foothold-query.onrender.com/foothold/mcp`, and as JSON under `https://foothold-query.onrender.com/api/v1` (see [HTTP API](#http-api)):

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

```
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

## HTTP API

`foothold api` answers the same questions as the CLI over HTTP, as JSON, from one scan store opened read-only (needs `uv sync --extra api`, which includes the MCP package). Every endpoint runs a fixed, bounded query; there is no raw Cypher endpoint (use `foothold serve --http` for that). The store never changes while the server runs, so GET answers carry a strong `ETag` and are cached.

```bash
uv run foothold api stores/acme.rl --history stores/acme-history.rl --port 8000
curl -s localhost:8000/api/v1/paths?verdict=reachable
curl -s localhost:8000/api/v1/paths/F-5b7793          # every hop with file and line evidence
curl -s localhost:8000/api/v1/openapi.json             # OpenAPI 3.1 description
```

| Endpoint | Answers |
|---|---|
| `GET /api/v1` | Version, store SHA-256 and every endpoint |
| `GET /api/v1/scan` | Scan metadata, scope and counts (findings by verdict, footholds, crown jewels, fixes tested) |
| `GET /api/v1/paths?to=&verdict=` | Attack paths, one per foothold and crown jewel |
| `GET /api/v1/paths/{id}` | Every hop of one path: verdict, ATT&CK technique, file, line and excerpt |
| `GET /api/v1/paths/{id}/fixes` | Fixes tested on a copy of the inputs: what each closes and breaks, and its patch |
| `GET /api/v1/choke-points?limit=&by=nodes\|edges` | Nodes or single facts that the most routes pass through |
| `GET /api/v1/blast-radius?node=` | Everything one identity, credential, job or role reaches |
| `GET /api/v1/who-can-reach?jewel=` | Everything with a route to one crown jewel |
| `GET /api/v1/plan` | The verified remediation plan, with its combined patch |
| `GET /api/v1/graph` | Every node and relationship on a route, by layer |
| `GET /api/v1/report` | Everything the offline viewer shows, as one document |
| `GET /api/v1/queries`, `GET /api/v1/queries/{name}?param=` | The named Cypher queries, each with a ready-to-run example URL, and their results |
| `GET /api/v1/access-review?format=json\|csv\|markdown` | The access review from `foothold reach --all` |
| `GET /api/v1/history`, `GET /api/v1/history/{id}` | Open paths per revision; when one path was first seen, closed and reopened (with `--history`) |
| `GET /api/v1/inputs`, `GET /api/v1/inputs/{path}` | The input files the scan reads, and one file's text (with `--input`) |
| `POST /api/v1/check-edit` | `{"file_path", "new_content"}` or `{"file_path", "old_string", "new_string"}`: would this edit open a path or break an intended flow? (with `--input`) |
| `POST /api/v1/check-patch` | `{"patch"}`: a unified diff with `a/` and `b/` prefixes, paths relative to the input folder. Which paths it opens, strengthens and closes, and which flows it breaks (with `--input`) |
| `GET /api/v1/repos`, `POST /api/v1/scan-repo` | `{"repo": "owner/name"}`: scan the workflows of one public GitHub repository (with `--repo-scan`; see below) |

**Checking a change over HTTP.** Started with `--input`, the API checks a proposed edit or patch the way `foothold gate` checks a coding agent's edit: it applies the change to a copy of the inputs, scans both and compares them. The inputs are never changed, and checks run one at a time (a busy server answers 503). The decision is `deny` (opens or strengthens a path, or breaks an intended flow), `ask` (changes accepted-risk exceptions, or leaves inputs the scan cannot read) or `none`, with every path the change opens, strengthens or closes:

```bash
uv run foothold api stores/acme.rl --input fixtures/acme --port 8000
curl -s localhost:8000/api/v1/plan | jq -r .patch > plan.patch
jq -Rs '{patch: .}' plan.patch | curl -s localhost:8000/api/v1/check-patch \
  -H 'Content-Type: application/json' -d @- | jq '{decision, closed: [.closed[].id]}'
```

**Foothold's MCP tools over HTTP.** The same server answers MCP (streamable HTTP, stateless) at `/foothold/mcp` with the tools of `foothold mcp`, except `run_cypher`, whose query is not bounded. With `--input`, `check_edit` takes only paths relative to the input folder:

```bash
claude mcp add --transport http foothold-local http://127.0.0.1:8000/foothold/mcp
```

**Scanning a public repository.** With `--repo-scan`, `POST /api/v1/scan-repo` fetches one public repository's `.github/workflows` from api.github.com and scans them; `GET /api/v1/repos` lists the repositories passed with `--featured-repo` (or `FOOTHOLD_FEATURED_REPOS`). This is the only part of Foothold that uses the network, so it is off by default. It reads only public workflow files and reports configured reachability with file and line evidence; it runs nothing against the repository. Each client may start 5 scans a minute and the server 60 an hour (429 with `Retry-After` past that), results are cached for ten minutes per repository, and scans run one at a time with the edit checks. An optional `GITHUB_TOKEN` in the server's environment raises GitHub's rate limit; it is never returned or logged.

Errors are JSON (`{"error": {"code": "not_found", "message": "..."}}`) with a 4xx status. Browsers on other origins get CORS headers only for the origins passed with `--origin`. The server answers only the Host names `127.0.0.1` and `localhost` unless `--allow-host` adds more, so a web page cannot reach a local server through DNS rebinding.

## Evaluation

On BishopFox's [IAM Vulnerable](https://github.com/BishopFox/iam-vulnerable), held out
from development: 25 of 28 default-deployment escalation scenarios found on the first
run, 0 false alarms on the 5 tool tests built to cause them. The first run also showed
two Foothold bugs; after fixing them, 26 of 28, and 27 of 28 once date conditions were
supported. With the service inventories added later, 5 of the 7 scenarios that need
an optional module are found and the other 2 are reported as unknown. Details, misses and how to rerun it:
[eval/README.md](eval/README.md).

- **Independent check:** a plain depth-first search over the stored relationships, sharing no code with the Relate path query, finds the same 13 (foothold, crown jewel) pairs and the same 23 routes on `stores/acme.rl` ([scripts/run_oracle.py](scripts/run_oracle.py)).
- **Scale:** on a synthetic 10,000-principal account the Relate path query takes 142 ms and a full scan 74 s; testing fixes for one finding takes about half an hour, because each candidate is a full rescan ([eval/README.md](eval/README.md#scale)).
- **Public workflow census:** of 448 public repositories with a GitHub Actions job that assumes an AWS role through OIDC, 10 let an outsider run code in that job; 228 reference a third-party action other than `aws-actions/*` by tag in it. Aggregate numbers only; method and limits in [eval/README.md](eval/README.md#public-workflow-census).
- **Incident replays:** five fictional inputs with the configuration shape of tj-actions/changed-files, the UNC6426 chain, a Pwn Request, a coding agent started by issue text, and the postmark-mcp takeover. Each route is found with evidence on every hop and has an accepted tested fix ([eval/incidents/README.md](eval/incidents/README.md)).

## Inputs

| File | Contents |
|---|---|
| `foothold.yml` | Repos, crown jewels, intended flows |
| `identities.yml` | Declared identities and the credentials they hold (kind and scope only) |
| `repos/<name>/.github/workflows/*.yml` | GitHub Actions workflows |
| `aws/authz.json` | Output of `aws iam get-account-authorization-details` |
| `aws/resources.json` | Resources that run as a role (see below), S3 buckets, secrets |
| `repos/<name>/.mcp.json` and other agent configs | MCP servers that coding agents start (see [AI agents](#ai-agents)) |
| `aws/resource-policies.json` (optional) | S3 bucket and Secrets Manager resource policies, by resource ARN (see below) |
| `aws/scps.json` (optional) | Service control policies that apply to the account, outermost first (see below) |

### Resource policies

Who can read a bucket or a secret also depends on its own policy. `aws/resource-policies.json` maps a resource ARN to its policy document; `foothold import aws` writes it from saved `aws s3api get-bucket-policy` and `aws secretsmanager get-resource-policy` output (`--policies-out`, default next to `-o`). For a bucket policy, which carries no bucket name, the bucket is read from the statements' `Resource`.

Inside one account the evaluation follows [AWS's rules](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic_policy-eval-denyallow.html): access is allowed when the identity policy or the resource policy allows it and no policy denies it. A grant that names a role ARN is still limited by the role's permissions boundary; one that names a user ARN or a role session ARN is not. Each `ALLOWED` edge records `granted_by` (`identity policy`, `resource policy` or both) and cites the statements on either side. A `Deny` in a bucket policy removes the edge; an unsupported condition key makes it `unknown`; principals of other accounts are listed in the scan notes, not modelled. The fix template "Remove `<principal>` from the bucket policy statement" edits the resource policy and is verified like every other fix.

### Service control policies

`aws/scps.json` lists the organization's service control policies that apply to the scanned account, outermost first: the root, each organizational unit on the path, then the account. Each entry is a level, `{"target": "Root r-ab12", "policies": [...]}`, and each policy is a policy document or the saved output of `aws organizations describe-policy --policy-id p-…` as is (its `Policy.Content` string is parsed). Include `FullAWSAccess` where it is attached; a level with no Allow for an action blocks it, as in AWS.

As in [AWS's SCP evaluation](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps_evaluation.html), an action must be allowed at every level and denied at none. The filter applies to every principal of the account, on top of identity policies, permissions boundaries and resource-policy grants, and to what the account administrator node can read. An SCP that denies `iam:PassRole` for every role but `lambda-preview-exec` removes the Acme preview path; an allow-list without `lambda:*` removes the Lambda escalation techniques. SCPs do not restrict an organization's management account or service-linked roles; Foothold does not tell those apart and says so in the scan notes. A deleted `scps.json` is lost scan scope, so `diff --fail-on-scope-loss` reports it.

### Accepted risk

Some paths are known and accepted for a while: access the business needs and has reviewed. Declare them as exceptions in `foothold.yml`:

```yaml
exceptions:
  - finding: F-1df10a
    reason: Lena's data work needs these reads; her laptop has disk encryption and device management.
    approved_by: data-platform-leads
    expires: "2027-06-30"
```

- While an exception is active (on or before `expires`, judged on `as_of` when set, otherwise today), `foothold diff --fail-on-new`, the Action and `foothold gate` do not fail for that finding. The report lists it as "accepted until DATE (reason)", `why` and the viewer show it, and SARIF marks the result as suppressed (`accepted`), so code scanning shows it as dismissed.
- An expired exception fails the check with "exception for F-… expired on DATE", even when nothing else changed, until someone renews or removes it.
- An exception stays tied to the route it was approved for. When the best route between the same foothold and crown jewel changes, the report says "the route changed since the exception was approved" and the check fails.
- An exception whose finding is not in the scan is listed as unused. Exceptions a change adds, renews or removes are listed for the reviewer.
- `foothold gate` honours only the exceptions already in the inputs, and asks a person when a coding agent's edit adds or changes one, so an agent cannot accept its own risk.

The store records each one as `(:Exception {reason, approved_by, expires, state})-[:ACCEPTS {signature}]->(:Finding)`.

### GitHub OIDC subject format

Repositories created, renamed or transferred on github.com after 2026-07-15, and older ones that opted in, present an immutable OIDC subject, `repo:OWNER@OWNER-ID/REPO@REPO-ID:ref:refs/heads/main` instead of `repo:OWNER/REPO:ref:refs/heads/main`. A trust policy written for one format does not match the other. Declare the format per repo in `foothold.yml`:

```yaml
repos:
  - full_name: acme/web
    path: repos/acme-web
    oidc_subject: immutable     # legacy (default) or immutable
    owner_id: 123456            # numeric IDs, required for immutable
    repo_id: 456789             # (gh api repos/acme/web --jq '.owner.id, .id')
```

With `immutable`, every subject Foothold builds for the repo's jobs (branch, pull request and environment) carries both IDs, and the trust-policy check runs against that subject. A wildcard pattern such as `repo:acme*` matches either format, exactly as AWS would.

### Deployment environments

Environment protection rules are repository settings, not files, so declare them in `foothold.yml` next to the repo:

```yaml
repos:
  - full_name: acme/api
    path: repos/acme-api
    environments:
      production:
        reviewers: [release-managers]   # required reviewers
        branches: [main]                # deployment branch policy
```

A branch policy stops runs from other refs, including every `pull_request` run. Required reviewers make the hop `unknown`, because Foothold cannot predict an approval. Without a declaration, an environment protects nothing.

### Self-hosted runners

A job on a self-hosted runner runs on a machine that keeps its own credentials. Declare the runner on the machine's identity, and Foothold links every job whose `runs-on` labels it has to that machine:

```yaml
identities:
  - id: build-box
    kind: machine
    name: Self-hosted build box
    runner:
      labels: [linux, build]      # self-hosted is implied
      repos: [acme/api]           # optional; default: every repo in foothold.yml
    credentials:
      - id: box-keys
        kind: aws-access-key
        authenticates_as: arn:aws:iam::111122223333:user/ci-legacy
```

On a public repo, a `pull_request` job on that runner lets any GitHub user run code on the machine. A job on a self-hosted runner that no identity declares is listed in the scan notes.

### AWS resources

Some escalations act through a resource that already exists: change a Lambda
function's code, send a command to an instance, update a CloudFormation stack. The
attacker then acts as the role that resource runs as. List those resources in
`aws/resources.json`, one key per kind:

| Key | Techniques | Role field |
|---|---|---|
| `lambda_functions` | `lambda-003` to `lambda-005` | `role` |
| `ec2_instances` | `ec2-002`, `ssm-001`, `ssm-002`, `ec2instanceconnect-003` | `instance_profile` (name or ARN) or `role` |
| `ec2_launch_templates` | `ec2-005` | `instance_profile` or `role` |
| `glue_dev_endpoints` | `glue-002` | `role` |
| `sagemaker_notebooks` | `sagemaker-004`, `sagemaker-005` | `role` |
| `cloudformation_stacks` | `cloudformation-002` | `role` |
| `codebuild_projects` | `codebuild-002`, `codebuild-003` | `role` |
| `state_machines` | `stepfunctions-002` | `role` |
| `ecs_tasks` | `ecs-006` | `role` (the task role) |
| `apprunner_services` | `apprunner-002` | `role` (the instance role) |
| `batch_job_definitions` | `batch-002` | `role` (the job role) |
| `codedeploy_deployment_groups` | `codedeploy-001` | `instance_profile` or `role` of the instances it deploys to |
| `bedrock_code_interpreters` | `bedrock-002` | `role` (the execution role) |
| `bedrock_agent_runtimes` | `bedrock-004` | `role` |
| `bedrock_browsers` | `bedrock-007` | `role` (the execution role) |
| `cognito_identity_pools` | `cognitoidentity-001` | none: the technique binds a role of the attacker's choosing |

Every item needs an `arn`; `name` is optional. An instance profile is resolved to its
role through `InstanceProfileList` in `authz.json`.

Two kinds act on more than one resource. `batch:SubmitJob` must be allowed on the job
definition and on an enabled job queue, listed under `batch_job_queues` (items with an
`arn`); without that key the hop is `unknown`. A CodeDeploy deployment also registers
a revision of the group's `application` and reads its `deployment_config` (default
`CodeDeployDefault.OneAtATime`), so those actions are checked on those ARNs.

```json
{
  "ec2_instances": [
    {
      "arn": "arn:aws:ec2:us-east-1:111122223333:instance/i-0abc",
      "name": "web",
      "instance_profile": "web-profile",
      "ssm_managed": true
    }
  ],
  "glue_dev_endpoints": []
}
```

A key that is missing means "not collected": its techniques are listed as not
checked in the scan notes. An empty list means "collected, none found". A few
techniques depend on a fact IAM cannot show. Set it on the item when you know it:

| Field | Techniques | Meaning |
|---|---|---|
| `ssm_managed` | `ssm-001`, `ssm-002` | The SSM agent on the instance is registered |
| `ssh_open` | `ec2instanceconnect-003` | The attacker can reach the instance over SSH |
| `exec_enabled` | `ecs-006` | ECS Exec is enabled on the task |
| `iam_inbound_auth` | `bedrock-004` | The runtime accepts IAM-signed calls (no JWT authorizer) |
| `allow_unauthenticated` | `cognitoidentity-001` | The identity pool allows unauthenticated identities |

`true` keeps the path, `false` drops it, and a missing field makes it `unknown`.

#### From the AWS CLI

`foothold import aws` writes these keys from the output of read-only AWS CLI
commands. Foothold does not call AWS: run the commands with your own credentials and
pass the saved files in any order. Each file is recognised by its keys.

```bash
aws lambda list-functions > functions.json
aws ec2 describe-instances > instances.json
aws ssm describe-instance-information > ssm.json
aws cloudformation describe-stacks > stacks.json
aws glue get-dev-endpoints > glue.json
aws ec2 describe-launch-template-versions --versions '$Default' > templates.json
aws s3api list-buckets > buckets.json
aws secretsmanager list-secrets > secrets.json
aws resourcegroupstaggingapi get-resources > tags.json
aws codebuild batch-get-projects --names $(aws codebuild list-projects --query projects --output text) > codebuild.json
aws batch describe-job-definitions --status ACTIVE > jobdefs.json
aws batch describe-job-queues > queues.json
foothold import aws *.json --account 111122223333 -o aws/resources.json
```

SageMaker notebooks, Step Functions state machines and App Runner services need the
`describe-` command for each one, because the `list-` commands leave out the role.
Bedrock AgentCore needs `aws bedrock-agentcore-control get-code-interpreter`,
`get-agent-runtime` or `get-browser` for each resource, and identity pools need
`aws cognito-identity describe-identity-pool` for each pool. For CodeDeploy, save
`aws deploy batch-get-deployment-groups` together with `aws ec2 describe-instances`:
each EC2 deployment group is matched to the instances its tag filters and Auto
Scaling groups select, and gets one item per instance profile. ECS tasks need both
`aws ecs describe-tasks` and `aws ecs describe-task-definition` for each definition
they use: a task runs as the task role its definition names, unless the task overrides
it, and `enableExecuteCommand` becomes `exec_enabled`. With
`describe-instance-information`, `ssm_managed` is set on every imported instance;
without it, SSM techniques on those instances stay `unknown`. Kinds in the input
replace the same keys in the output file; other keys are kept.

A launch template takes the instance profile of its default version.
`describe-launch-templates` has no profile, so use the `describe-launch-template-versions`
command above. Buckets and secrets get their tags from `list-secrets` and from
`get-resources`, matched by ARN. `list-secrets` gives each secret's full ARN, with the
six-character suffix AWS adds; a crown jewel must use that same ARN to name the secret.

## Verdicts

Every hop and path is `reachable`, `unknown` or `unreachable`. When Foothold cannot evaluate something exactly (an IAM condition key it does not support, an OIDC subject it cannot pin down), the result is `unknown`. It never guesses.

Time conditions (`aws:CurrentTime`, `aws:EpochTime`, `aws:TokenIssueTime`) are evaluated at the time of the scan. Set `as_of` in `foothold.yml` to evaluate them at a fixed moment instead, so a scan of the same input gives the same answer later:

```yaml
as_of: "2026-12-01T00:00:00Z"
```

## Development

```bash
uv sync --all-extras
uv run ruff check .
uv run pytest -q
```

`stores/acme.rl` is built from `fixtures/acme` by the current code. After changing the
scanner, the rules or the fixture, rebuild it with `uv run scripts/refresh_store.sh`;
a test fails while the committed store is stale.

## License

Apache-2.0. Escalation technique metadata comes from [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud) (Apache-2.0, Datadog Security Labs). The evaluation data in `eval/iam-vulnerable` is converted from BishopFox's [IAM Vulnerable](https://github.com/BishopFox/iam-vulnerable) (MIT). See [NOTICE](NOTICE).
