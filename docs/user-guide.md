# User guide

Foothold has two kinds of pages. The web app at [foothold.pallabdas.me](https://foothold.pallabdas.me/) has a left sidebar with every page; most of them query the hosted read-only Relate store when they open. The offline viewer is one HTML file that `foothold view` writes from a scan, with no server.

Every page below reads the fictional Acme example unless it says otherwise. The table lists the pages to open first; the sections after it describe each one.

| Page | What it shows |
|---|---|
| [2-minute demo](https://foothold.pallabdas.me/demo) | A self-playing, captioned walkthrough of the whole workflow, built from the committed scan. `?record=1` fills the window and starts on its own, for a screen capture; the workflow section below it lists the setup steps with their commands |
| [Roadmap](https://foothold.pallabdas.me/roadmap) | What is shipped, each item linked to the page that shows it, and what comes next |
| [3-minute tour](https://foothold.pallabdas.me/tour) | Foothold in six stops, each linking to the full page; four of them query the hosted service live |
| [Live dashboard](https://foothold.pallabdas.me/dashboard) | Every panel is one Cypher query on the hosted Relate store, in four numbered parts, with the words explained. Ask the graph in plain words |
| [Briefing](https://foothold.pallabdas.me/briefing) | A one-page security briefing for the Acme example or your repositories, downloadable as Markdown |
| [Explore routes](https://foothold.pallabdas.me/explore) | Every route in 3D, flat or as a table, with the file and line behind each hop |
| [Try a pull request](https://foothold.pallabdas.me/try) | Run the pre-merge check on your repositories, an example change or your own edit |
| [Risk queue](https://foothold.pallabdas.me/queue) | Every open route and repository warning, ranked and filterable, exportable as Markdown or SARIF |
| [Fix plan](https://foothold.pallabdas.me/plan) and [History](https://foothold.pallabdas.me/history) | Tested fixes picked greedily, and when each route first appeared across revisions |
| [Repositories](https://foothold.pallabdas.me/repos) | 46 real public repositories in one graph, and a live scan of any public repository |
| [Connect an agent](https://foothold.pallabdas.me/agents) | The pre-edit hook for coding agents, tried live, and the graph over MCP |
| [Node pages](https://foothold.pallabdas.me/node) | Everything the graph knows about one node: neighbours, routes through it, evidence |
| [Evaluation](https://foothold.pallabdas.me/evaluation) | Measured results, the graph against a flat list, fixes rehearsed in a transaction, query speed |
| [Cypher console](https://foothold.pallabdas.me/console) | Any read-only Cypher on either store |

## Web app pages

**How it works:** [foothold.pallabdas.me/how-it-works](https://foothold.pallabdas.me/how-it-works) explains Foothold in five steps on the Acme scan, in plain words: read the config files, join them into one graph, find every route to the data, test fixes on a copy, and check every pull request. The same graph is drawn at each step, lit up for what that step does, with the command that runs it.

**Live dashboard:** [foothold.pallabdas.me/dashboard](https://foothold.pallabdas.me/dashboard) runs one Cypher query per panel against the hosted read-only Acme store when it opens: the store's size, every foothold against every crown jewel, choke points, the facts that carry most routes, tested fixes, fixes rejected for breaking an intended flow, blast radius and who can reach a chosen crown jewel, techniques, evidence files, undecided hops and the built-in guardrail policies (Guardrails). Each panel shows its query and the time Relate took to answer it, and falls back to the committed scan when the endpoint is down. At the top, **Ask the graph** takes a question in plain words ("Who can reach db-password?", "How does any GitHub user get to the customer data?"), matches it to one of the named queries with the names it mentions as parameters, and runs it live; no language model is involved, so the page shows exactly which query answered.

**Repositories:** [foothold.pallabdas.me/repos](https://foothold.pallabdas.me/repos) shows `foothold repo` run on every public repository of the account that has workflows (46, refreshed with `scripts/export_repos.py`): for each, the routes from any GitHub user, action maintainers and CI agents to the secrets, write tokens, cloud roles and runners its jobs hold, drawn as a graph, with the checks and a link to each workflow line at the scanned commit. Any other public repository can be scanned live from the same page through the hosted `foothold api`. The export also writes every repository into one Relate store, [`stores/repos.rl`](../stores/repos.rl) (1,569 nodes, 2,726 relationships), where a foothold shared by several repositories is one node: the page's "Across all repositories" panel shows, for example, that the maintainer of `docker/login-action` reaches 12 secrets in 5 repositories, and which secrets outsiders reach first. The hosted endpoint serves that store read-only too, next to Acme: the HTTP Query API at `https://foothold-query.onrender.com/repos/db/neo4j/query/v2` and MCP at `https://foothold-query.onrender.com/repos/mcp`, with the same limits.

**Try a pull request:** [foothold.pallabdas.me/try](https://foothold.pallabdas.me/try) lets you run the Foothold check on six example pull requests against Acme (pin an action, switch a trigger, drop `iam:PassRole`, let the triage bot read customer data, add an MCP server, apply the best tested fix), or on your own edit to any input file. The hosted `foothold api` applies the change to a copy of the inputs, scans it again and says which routes open, close or change and which intended flows break; a change that opens a route or breaks a flow is blocked. When that endpoint does not answer, each example shows the result `foothold diff` recorded for it (`scripts/export_scenarios.py`, checked by `tests/test_export_scenarios.py`).

**Web demo:** [foothold.pallabdas.me](https://foothold.pallabdas.me/) is a web app built from the same scan: a landing page that climbs one route pitch by pitch and shows the tested fix cutting it, and a 3D explorer where every node is a hold on its layer's ledge and every relationship a rope. It reads `web/public/data/acme.json`, which `scripts/export_site_data.py` writes from `stores/acme.rl` (rebuilt by `scripts/refresh_store.sh`, checked by `tests/test_export_site_data.py`). The terrain comes from `web/blender/massif.py`. Run it locally with `cd web && npm ci && npm run dev`.

![Explore routes in the flat view: the route list on the left, every node of the Acme graph by layer in the middle, and the route, fix and intended-flow counts on the right](images/explore.png)

`foothold view` writes a scan as one HTML file that needs no server: every path with the evidence for each hop, the best tested fix as a patch, every candidate that was tried, the intended flows a fix must keep, a drawing of the attack graph and the named Cypher queries with their results.

Select **Download patch** on an accepted fix to save it as a `.patch` file, including from a viewer opened offline. From the folder you scanned, run `git apply --check` with the downloaded file to check that it still applies.

**Offline viewer:** [foothold.pallabdas.me/report.html](https://foothold.pallabdas.me/report.html) is that page for the committed Acme scan (`stores/acme.rl`). `render.yaml` builds it on Render as a static site with `scripts/build_site.sh`, which you can run locally to get the same page.

**Live queries:** [foothold.pallabdas.me/query.html](https://foothold.pallabdas.me/query.html) runs the named queries, or any Cypher you type, against a hosted read-only copy of the same store and shows the rows. The endpoint behind it is `relate serve` with `--read-only` and no credential ([`deploy/query`](../deploy/query)): every write fails, and a statement gets at most 10 seconds and 12 hops. A statement that grows its `relate serve` past 160 MiB is stopped by a watchdog before the 512 MB instance runs out of memory; that `relate serve` starts again within a second while the rest of the service keeps answering. It is also an MCP server; see [Agents](agents.md#connect-agents-to-a-scan).

## Offline viewer

![Foothold viewer showing a path from a third-party action maintainer to the production database password](images/viewer.png)

The Overview tab shows which foothold reaches which crown jewel, and the path list filters by name, ID, technique, verdict and crown jewel.

When a scan has tested fixes, Overview also shows a remediation queue. It groups identical patches, ranks those with no manual inputs by how many distinct findings they closed, and links to the findings and patch. Each entry comes from verification on the original inputs. Recheck any combination of patches as one change before applying it.

`foothold fix <dir> --plan` does that recheck. It picks tested patches that close every path with a greedy cover (small, not always the smallest possible) over the `(:Fix)-[:CLOSES]->(:Finding)` relationships (patches with no manual inputs first), applies all of them to one copy of the inputs and scans again. On Acme: `5 patches close 12 of 13 paths; 0 intended flows broken; verified as one change`. The thirteenth path is Lena's own laptop reaching customer data her work needs (intended flow `lena-reads-customers`); every edit that closes it breaks that flow, so the plan lists it as having no fix instead of recommending one, and `foothold.yml` records it as [accepted risk](CONFIGURATION.md#accepted-risk) until 2027-06-30. The plan is recorded as `(:Plan)-[:INCLUDES {order}]->(:Fix)` and `(:Plan)-[:CLOSES]->(:Finding)`, and Overview shows it first with a **Download plan.patch** button. `--patch-dir DIR` writes one patch per step (apply in order) and `plan.patch` with all of them.

![Foothold viewer overview: a table of footholds against crown jewels, each cell a verdict](images/viewer-overview.png)

The Graph tab draws every relationship on a route from a foothold to a crown jewel, one column per layer (identity, CI, cloud, data). Heavier outlines carry more routes. Selecting a path highlights its route; **Show best fix** marks the hop the best tested fix cuts and lists the other paths it closes; selecting a node lists the paths through it. The drawing is inline SVG with no library and no network.

![Foothold viewer graph: the route from an MCP package maintainer through a developer agent server to the customer bucket highlighted, with the hop the best fix cuts marked](images/viewer-graph.png)

The Queries tab shows each named Cypher query from `foothold query --list`, its text, and its result on this store, with the command that reruns it.

![Foothold viewer queries: the choke-point query, its Cypher and its result table](images/viewer-queries.png)
