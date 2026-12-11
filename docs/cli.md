# Command-line guide

Every command runs with `uv run foothold ...` from a checkout after `uv sync` (see the Quick start in the [README](../README.md#quick-start)). Optional features need extras: `--extra mcp`, `--extra api`, `--extra agent` and `--extra fleet`, or `uv sync --all-extras` for all of them.

## Commands

| Command | What it does |
|---|---|
| `foothold scan <dir> [--out store.rl]` | Read the inputs, build the graph, find paths, write one Relate store |
| `foothold paths <store> [--to text] [--json]` | List paths, one per foothold and crown jewel |
| `foothold paths <store> --sarif out.sarif [--uri-base dir/]` | Write paths as SARIF 2.1.0 for GitHub code scanning |
| `foothold why <store> <finding-id>` | Show every hop with its source evidence |
| `foothold query <store> --list \| --name NAME [--param k=v] \| "<cypher>"` | Run a named or raw read-only Cypher query |
| `foothold export <store> [--format opengraph\|graphml\|cypher] [--all] [-o file]` | Write the attack graph for BloodHound (OpenGraph JSON), Gephi or yEd (GraphML), or Neo4j (a Cypher script) |
| `foothold check <store-or-dir> [--policy file.yml] [--only ID] [--fail-on high\|medium\|low\|never] [--sarif f] [--markdown]` | Check guardrail policies, each a read-only Cypher query whose rows are violations |
| `foothold choke <store> [--edges]` | Nodes (or single facts) that the most routes pass through |
| `foothold blast <store> <name-or-key>` | Everything one identity, credential, job or role reaches, with tested fixes per crown jewel |
| `foothold reach <store> <jewel> [--format table\|markdown\|csv]` | Who and what can reach one crown jewel |
| `foothold reach <store> --all [--format markdown\|csv] [-o file]` | Access review: every crown jewel, everyone with a route, with route and first-hop evidence |
| `foothold diff <base> <head> [--markdown] [--fail-on-new] [--fail-on-scope-loss] [--history STORE]` | Paths a change opens, closes or reroutes, intended flows it breaks, and declarations it changes. Each side is a store or an input folder. With `--history`, opened paths that were closed before are marked reopened |
| `foothold fix <dir> <finding-id> [--patch file]` | Test candidate fixes on copies of the inputs and report the best tested fix |
| `foothold fix <dir> --all` | Best tested fix for every path |
| `foothold fix <dir> --plan [--patch-dir DIR]` | Tested patches picked greedily until they close every path, applied together and verified as one change |
| `foothold rehearse <store> [--disagreements] [-v] [--json]` | Rehearse each tested fix's cut in a Relate transaction on a copy of the store, roll back, and compare with the rescan |
| `foothold repo <owner/name> [--path DIR \| --ref REF] [--no-pin-check] [--json]` | Scan one public GitHub repository's workflows: routes from any GitHub user, action maintainers and CI agents to the secrets, write tokens, cloud roles and self-hosted runners its jobs hold, with checks and file:line evidence |
| `foothold fix <dir> <finding-id> --agent [--provider claude\|sarvam]` | Let a model choose between the tested fixes and explain why (see below) |
| `foothold import terraform <plan.json> --account ID [--over authz.json] -o authz.json` | IAM from Terraform JSON output, optionally applied to an existing export |
| `foothold import aws <file.json>... --account ID -o resources.json` | Resources that run as a role, from saved AWS CLI output |
| `foothold view <store> [-o page.html] [--history h.rl] [--live explore.html]` | Write the scan as one self-contained HTML page |
| `foothold explore <store> --endpoint URL [--viewer URL] [-o explore.html]` | Write a page that runs the named queries, or any Cypher, against a hosted read-only `relate serve` endpoint |
| `foothold history add <store> --into h.rl --revision REV [--at TIME]` | Record one scan as a revision in an append-only history store |
| `foothold history show <h.rl> [--finding ID] [--json]` | Open paths per revision, or when one finding was first seen, closed and reopened |
| `foothold meetings link <store> <folder> --out <store>` | Add security call transcripts to a copy of a scan's store, each sentence linked to the nodes it names |
| `foothold meetings show <store> <folder> [--json]` | Each sentence, what it names and what it claims |
| `foothold meetings transcribe <clips...> --title T --date D [-o out.json]` | Write a transcript from recorded clips with Sarvam speech-to-text |
| `foothold pulse <store> [--category C] [--markdown \| --json]` | Where the calls and the scan disagree: contradicted fixes, unrecorded acceptances, expiring exceptions, undiscussed routes |
| `foothold speak <text> [--language hi-IN] [-o out.mp3]` | Read text aloud in one of 11 Indian languages with Sarvam |
| `foothold mcp <store> [--input dir] [--print-config]` | Serve Foothold's read-only tools (paths, evidence, choke points, fixes, edit check) over MCP |
| `foothold fleet publish <store> --project ALIAS --revision REV [--dry-run]` | Publish aggregate scan counts to Neo4j or preview the payload offline |
| `foothold fleet list [--project ALIAS]` | Read the latest published summaries as JSON |
| `foothold fleet page [--project ALIAS] [--from list.json] [-o fleet.html]` | Write published summaries as one static HTML page |
| `foothold serve <store>` | Serve a scan read-only over MCP (tools `read_cypher` and `get_schema` only) |
| `foothold api <store> [--input dir] [--history h.rl] [--port N] [--origin URL] [--allow-host H] [--repo-scan]` | Serve a scan read-only as a JSON HTTP API (paths, evidence, fixes, choke points, reach, plan, named queries, access review, history; with `--input`, edit and patch checks) and Foothold's MCP tools at `/foothold/mcp` |
| `foothold gate <dir> [--print-config]` | Check a coding agent's edit before it is made, as a Claude Code `PreToolUse` hook |

## Test fixes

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

## Rehearse fixes in a transaction

`foothold fix` proves a fix by editing a copy of the input files and scanning again. `foothold rehearse` runs a second, graph-only check next to it: on a temporary copy of the store it opens a Relate transaction for each tested fix, deletes the relationships the fix cuts, counts every route from a foothold to a crown jewel again, and rolls back. Then it compares the findings each cut closes with the findings the rescan closed.

```bash
uv run foothold rehearse stores/acme.rl            # 23 fixes, each rolled back; stores/acme.rl unchanged
uv run foothold rehearse stores/acme.rl --disagreements -v
```

On Acme the two agree on 10 of 24 fixes. The other 14 show why Foothold does not prove fixes by deleting edges. Scoping `iam:PassRole` removes several escalations, not only the hop it names, so the rescan closes four findings that the single-edge cut leaves open. Four fixes the rescan rejects as `no-effect` (checking out the base branch, making `actions/checkout` refuse fork pull request code, passing the title through `env`, narrowing the OIDC subject) would look like fixes if only their hop were deleted. The [live dashboard](https://foothold.pallabdas.me/dashboard) has the same idea as a what-if panel: pick facts to cut and Relate recounts the routes with the cut as a filter inside the pattern, on the read-only store.

## Scan any public repository

Without IAM exports or declared identities, Foothold still answers the CI half of the question for one repository: who can make which job run their code, and what that job holds. `foothold repo` fetches the workflow files at the head of the default branch, or at a commit SHA, tag or branch with `--ref` (only from `api.github.com`; `GITHUB_TOKEN` raises the rate limit), or reads a local checkout with `--path`, and builds a Relate graph whose crown jewels are the repository secrets a job reads, a `GITHUB_TOKEN` with write scopes, cloud roles it assumes through OIDC (the cloud side is not scanned, so that hop is `unknown`) and self-hosted runners. Footholds are any GitHub user, the maintainer of each third-party action used by tag, the publisher of each third-party container image used by tag, and AI agents anyone can instruct. The catalog's named queries (choke points, exposure, who can reach) run on that graph unchanged.

```bash
uv run foothold repo PDGamerSG/rocketride-server       # outsider routes through workflow_run checkouts
uv run foothold repo my-org/my-repo --path ../my-repo  # a local checkout, no network
```

`--ref` takes a full or short commit SHA, a tag or a branch. GitHub resolves it to one commit (an annotated tag is followed to its commit), and every workflow file is read at that commit, so the scan shows the files as they were then. The output keeps the commit that was scanned (`sha` in `--json`, next to `ref` and `default_branch`), and the text output prints its first 12 characters. A ref is checked before any request (letters, digits and `. _ / + -`, no `..`, no leading `-` or `/`); GitHub's answer for a ref that names no commit is reported as `not_found`, a spent rate limit as `rate_limited`, and the whole fetch has the same 15-second budget as a default-branch scan. `--ref` cannot be combined with `--path`. [eval/backtests](../eval/backtests/README.md) uses it to scan real repositories at commits from before the tj-actions/changed-files compromise.

```bash
uv run foothold repo griptape-ai/griptape --ref e34903a2b4ab9f7ca2d9e18f080c8de347d68760 --json
uv run foothold repo my-org/my-repo --ref v2.1.0
```

It also lists checks with file and line: an outsider can run code in a job (with a note that GitHub blocks `pull_request_target` by default in public repositories since 2026-12-02 unless an Actions policy allows it), an outsider-started job holds secrets, a token, a cloud role or a runner, third-party actions used by tag, actions with a known compromise (tj-actions/changed-files, reviewdog/action-setup, aquasecurity/trivy-action), `curl | sh` in `run:`, self-hosted runners in a public repository, `secrets: inherit` or `toJSON(secrets)`, and jobs with no `permissions:` block.

An outsider counts as running code in a job when an outsider-started trigger (`pull_request_target`, `workflow_run`, `issues`, `issue_comment`, `discussion`, `discussion_comment`) checks out the pull request head (`head.sha`, `head.ref`, `merge_commit_sha`, any `refs/pull/` ref or the fork's repository), fetches it in `run:` (`gh pr checkout`, `git fetch ... pull/`), or expands text they wrote inside `run:` or an `actions/github-script` script. When a build command follows the checkout (`npm ci`, `pip install`, `make`, `cargo build` and others), the check names it: that command runs the pull request's own scripts.

**Impostor commits.** A commit pushed to any fork of an action is also served under the action's own name, so `owner/action@<sha>` can run a stranger's code while looking pinned; this was used against `aquasecurity/trivy-action` (March 2026) and `actions-cool/issues-helper` (May 2026). With `GITHUB_TOKEN` set, `foothold repo` checks every third-party action pinned by SHA: the commit must be on the action's default branch, a tag, a branch head, or one of five other branches it compares (release branches first). A commit on none of them is reported as `impostor-commit` (high), and the fork commit's author becomes a foothold with a route to whatever the job holds. A commit GitHub does not know at all is a broken pin, not an impostor, and is not reported. The check reads the actions' history today, so `scripts/run_backtests.py` turns it off; `--no-pin-check` turns it off too. Without a token it is skipped with a note, since each pin costs three to ten API calls.

Single-file checks, named after the [zizmor](https://github.com/zizmorcore/zizmor) and [poutine](https://github.com/boostsecurityio/poutine) audits that find the same weakness (`src/foothold/workflow_rules.py`):

| Check | Severity | What it finds |
|---|---|---|
| `insecure-commands` | high in an outsider-started workflow | `ACTIONS_ALLOW_UNSECURE_COMMANDS` turns `::set-env` and `::add-path` back on |
| `github-env` | high | A job an outsider can start writes to `GITHUB_ENV` or `GITHUB_PATH` |
| `bot-conditions` | high | `github.actor == '...[bot]'` gates an outsider-started job; a bot acting on an outsider's pull request passes it |
| `hardcoded-container-credentials` | high | A registry password written into `container:` or `services:` |
| `unsound-condition` | medium | An `if:` with text outside its one expression (or a block scalar's newline) is always true |
| `unsound-contains` | medium | `contains('a b', github.ref)` matches any substring |
| `artipacked` | medium | A checkout that keeps its token, then an upload of the workspace or `.git` |
| `excessive-permissions` | medium | `permissions: write-all` |
| `secrets-inherit`, `overprovisioned-secrets` | medium | Every secret handed to a called workflow, or loaded with `toJSON(secrets)` |
| `unredacted-secrets` | medium | `fromJSON(secrets.X)` fields, which the runner does not mask |
| `unpinned-image` | medium for `latest` or no tag, else low | A container, service or `docker://` image not pinned by digest |
| `use-trusted-publishing` | low | PyPI, npm, crates.io or RubyGems publishing with a long-lived token |
| `github-app` | medium | A GitHub App token with `owner:` and no `repositories:`, or `skip-token-revoke: true` |
| `debug-enabled` | low | `ACTIONS_STEP_DEBUG` or `ACTIONS_RUNNER_DEBUG` set in the workflow |

**`actions/checkout` refuses fork code.** Since 2026-06-18, `actions/checkout` v7 refuses to check out a fork's pull request under `pull_request_target` or `workflow_run` unless the step sets `allow-unsafe-pr-checkout: true`, and on 2026-07-20 the same guard was backported to v6.1.0, v5.1.0, v4.4.0, v3.7.0 and v2.8.0 ([changelog](https://github.blog/changelog/2026-06-18-safer-pull_request_target-defaults-for-github-actions-checkout/)). Foothold reads the version from the `uses:` ref: a floating major tag from `@v2` up and any release from those versions on refuse fork code, so such a checkout opens no route; an older release or the opt-in does. A commit SHA is matched against the release table in `src/foothold/data/checkout_releases.json` (every tag of `actions/checkout`, read 2026-12-10); a commit that is not in it makes the hop `unknown`. The guard does not cover `issues` or `issue_comment`, and `foothold repo` flags `allow-unsafe-pr-checkout: true` as `dangerous-checkout`. Acme's preview workflow sets the opt-in, which is why its checkout still counts. `foothold fix` tries removing the opt-in (`checkout-guard`) next to checking out the base branch (`checkout-base`).

**Routes between jobs.** The job an outsider runs code in rarely holds the secret worth stealing itself, so `foothold repo` also joins it to the jobs that do, through what they share (`src/foothold/pivots.py`). Each of these hops depends on a repository setting or a cache key that is not in the files, so it is `unknown`:

| Rule | Joins | Because | Check |
|---|---|---|---|
| PV-001 cache | an outsider-run job in the default branch's context (`pull_request_target`, `issues`, `issue_comment`, `workflow_run`, `discussion`) to every job that restores a cache (`actions/cache`, `setup-*` with caching on, `rust-cache`, `setup-uv`, a `type=gha` Docker cache) | the runner's token there can write any default-branch cache entry, which every branch reads | `cache-poisoning` (high) |
| PV-002 push | an outsider-run job with `contents: write` to every job that runs default-branch code | it can push code that the next run executes, unless branch protection stops the token | `outsider-can-push` (high) |
| PV-003 runner | a self-hosted runner to every job on the same labels | a runner that is not ephemeral keeps what an earlier job left | |
| PV-004 fork pull request | any GitHub user to a `pull_request` job on a self-hosted runner | a fork's code runs on the runner once a first-time contributor is approved | `pr-runs-on-self-hosted` (high) |

A job that publishes (`pypa/gh-action-pypi-publish`, `twine upload`, `uv publish`, `npm publish`, `cargo publish`, `gem push`, `docker push` or `docker/build-push-action` with `push: true`) adds a crown jewel, the packages it publishes, since every downstream user installs them.

## Security calls and Pulse

Teams decide a lot about access in calls, and those decisions rarely reach the configuration. `foothold meetings` reads call transcripts and links each sentence to the scanned nodes it names: people (by first name), credentials, jobs (`preview job`, `preview.yml`), roles, crown jewels (`db-password`, `customer data`), agents, MCP servers and finding ids. It reads what each sentence claims, in English or code-mixed Hinglish: `closed` ("hata diya", "fix ho gaya", "rotate kar diye"), `planned` ("next sprint mein fix karenge", "hata do") or `accepted` ("risk accept kar lete hain"). `link` writes the scan plus the calls into a new store:

```bash
uv run foothold meetings link stores/acme.rl fixtures/acme/meetings --out stores/acme-meetings.rl
uv run foothold meetings show stores/acme.rl fixtures/acme/meetings   # each sentence and what it names
uv run foothold pulse stores/acme-meetings.rl                        # exits 1 when a risk is high
uv run foothold pulse stores/acme-meetings.rl --markdown > pulse.md  # a review brief with quotes and file:line
```

The new nodes and relationships are `(:Meeting)<-[:SAID_IN]-(:Utterance)`, `(:Utterance)-[:SPOKEN_BY]->(:Identity)`, `-[:MENTIONS]->` any scanned node, `-[:CLAIMS_CLOSED]->` the hop a sentence says was fixed, and `-[:DISCUSSES]->(:Finding)` for every route whose hops the sentence names. None of them is an attack relationship, so the routes are the same as in the plain scan. Pulse asks four questions, each one Cypher query (`src/foothold/pulse.py`); no model ranks anything:

| Category | Question | Acme |
|---|---|---|
| `contradiction` | A sentence says a hop was fixed, and a reachable route still runs through it | Priya said the gha-preview PassRole fix was done (4 routes still open); the build box keys were rotated, which keeps the same rights (2 routes) |
| `unrecorded_acceptance` | A call accepted a route's risk and no exception in `foothold.yml` records it | Lena accepted the changed-files maintainer routes in the incident drill |
| `expiring` | An exception ends within a year of the latest call (`--as-of` to change the date) | Lena's exception ends 2027-06-30 |
| `undiscussed` | A reachable route that no call mentions and nobody accepted | Priya's own laptop routes |

A transcript is JSON: `{"title", "date", "language", "attendees", "audio", "utterances": [{"speaker", "start", "text"}]}`. `foothold meetings transcribe clip1.wav clip2.wav --speaker Arjun --speaker Priya --title ... --date ...` writes one from recorded clips (at most 30 seconds each) with Sarvam's speech-to-text in code-mixed mode, which keeps identifiers such as `gha-preview` in English. It needs `SARVAM_API_KEY`.

`foothold speak "text" --language ta-IN -o answer.mp3` translates English text and reads it aloud with Sarvam (11 languages: `en-IN`, `hi-IN`, `bn-IN`, `ta-IN`, `te-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `gu-IN`, `pa-IN`, `od-IN`). The HTTP API offers the same as `POST /api/v1/speak`; the web app's Listen buttons use it. Audio is returned, never stored.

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

**A pull request that reopens a closed path says so.** `foothold diff --history STORE` (the Action's `history-store` input) looks up every path the change opens in the history store. A path the history saw closed is marked "reopened" in the table and listed with the revision that closed it and the revision it was first seen in:

```text
**Paths this change reopens**

- `F-5b7793` (Any GitHub user → acme-prod-customer-data) was closed in `r2` (2026-12-02T10:00:00+00:00), first seen in `r1`
```

The dashboard's **Ask the graph** answers questions about time ("When did Lena's laptop first reach the customer data?", "Which paths keep coming back?") from the same history store, exported with the site. The hosted endpoint serves the scan store only, so those answers are marked as recorded, not live.

[`stores/acme-history.rl`](../stores/acme-history.rl) is built by `scripts/build_history.sh`, which checks out every commit that changed `fixtures/acme` into a temporary worktree, scans it with the current code and adds it (a commit the current code cannot scan is skipped with a note). With `--history`, the viewer shows "first seen in REV" on each path and a line of open paths per revision on the Overview tab.

## Inspect the graph with Relate

A finished scan is committed at [`stores/acme.rl`](../stores/acme.rl), a single-file Relate store. Evidence, techniques, intended flows, routes and fix results are relationships in it, so most questions are one Cypher pattern. `foothold query` runs them with no other install:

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

## Who a trust policy lets in by itself

The GitHub layer asks whether a role trusts each scanned job's OIDC token. A trust policy can also let people in without any of your workflows, so the scan adds them as footholds (`src/foothold/scouts/trust.py`), using the same trust evaluation with a request an outsider controls:

| Rule | Trust policy | Foothold | Verdict |
|---|---|---|---|
| TR-001 | Accepts a GitHub OIDC token with no `sub` condition, or one any owner matches (including `repo:org*` without the slash, which an owner named `org-anything` matches) | Any GitHub user: anyone can create a repository and run a workflow there | `reachable` |
| TR-002 | Accepts a token from any repository of the organization (`repo:org/*`) | Anyone who can push a workflow to a repository the scan does not cover | `unknown` (an organization setting) |
| TR-003 | Names another AWS account or a principal in one | That account; `trusted_accounts:` in `foothold.yml` marks your own other accounts | `reachable`, or `unknown` with `sts:ExternalId` |
| TR-004 | `"Principal": "*"` or `{"AWS": "*"}` | Any AWS account, unless `aws:PrincipalOrgID`, `aws:PrincipalOrgPaths` or a fixed `aws:PrincipalAccount` keeps outsiders out | from the conditions |

`foothold fix` tests a fix for each: trust only the OIDC subjects the intended flows need (`narrow-oidc-sub`), remove the outside account from the trust policy (`remove-trust-account`), or trust only this account's principals instead of `*` (`trust-own-account`). [`fixtures/trust`](../fixtures/trust) is a fictional company with one role of each kind, plus two that keep outsiders out (an organization condition and an exact branch subject):

```bash
uv run foothold scan fixtures/trust --out scans/trust.rl && uv run foothold paths scans/trust.rl
uv run foothold fix fixtures/trust --all
```

## Export the graph

`foothold export` writes a scan's attack graph for other graph tools, with each relationship's verdict and its evidence as `file:line` text:

```bash
uv run foothold export stores/acme.rl -o scans/acme-opengraph.json                  # BloodHound OpenGraph
uv run foothold export stores/acme.rl --format graphml -o scans/acme.graphml        # Gephi, yEd, NetworkX
uv run foothold export stores/acme.rl --format cypher -o scans/acme.cypher          # Neo4j, Aura or Relate
```

- **`opengraph`** follows [BloodHound OpenGraph](https://bloodhound.specterops.io/opengraph/overview)'s ingest format, so Foothold's routes sit next to Active Directory, Azure or GitHub data in BloodHound. Node kinds are `FH_<Label>`, every node also has `FH_Base`, and footholds and crown jewels get `FH_Foothold` or `FH_CrownJewel`; relationship kinds are PascalCase (`FH_CanRunCodeIn`, `FH_AssumesViaOidc`). OpenGraph ids cannot contain colons, so a node's id is a hash of its label and key, and the Foothold key stays in `key`.
- **`graphml`** carries every property as a typed GraphML attribute.
- **`cypher`** is a script of `MERGE` statements on `(label, key)` with a uniqueness constraint per label, so running it twice changes nothing; `tests/test_export.py` loads it into a fresh Relate store and checks the counts.

`--all` adds the scan's results (findings, tested fixes, evidence, intended flows) to the attack graph.

## Access review

`foothold reach <store> --all` lists, for every crown jewel, each identity, credential, agent, job and principal with a route to it: its shortest route (reachable before unknown), hop count, verdict, and the file and line behind the first hop. The header names the store by SHA-256, its scan time and the scan scope, so a saved review traces back to one scan.

```bash
uv run foothold reach stores/acme.rl --all --format markdown -o scans/access-review.md
uv run foothold reach stores/acme.rl --all --format csv -o scans/access-review.csv
```

Use it as evidence for periodic access reviews, for example those PCI DSS v4.0.1 asks for in requirements 7.2.4 and 7.2.5 (check the requirement text in the standard). Unlike a list of IAM grants, it includes access through laptops, CI jobs, agents and escalation, each with its route.

**ATT&CK tags.** Each hop carries the [MITRE ATT&CK](https://attack.mitre.org/) technique it corresponds to, shown by `why`, in the viewer and as `mitre-attack/T…` tags on SARIF results: T1677 Poisoned Pipeline Execution (running code in a job through a trigger or a push), T1195.001 Compromise Software Dependencies and Development Tools (an unpinned action or MCP package), T1552.001 Credentials In Files, T1078.004 Cloud Accounts, T1548.005 Temporary Elevated Cloud Access (role assumption and escalation into another role), T1098.003 Additional Cloud Roles (escalation by changing one's own permissions), T1530 Data from Cloud Storage and T1555.006 Cloud Secrets Management Stores. Hops that depend on a model following injected text get no tag.

## Guardrail policies

`foothold check` turns rules a team agrees on into graph questions. A policy is one read-only Cypher statement whose rows are violations; it passes when the statement returns nothing. Ten built-in policies ship with Foothold, each mapped to the OWASP Top 10 CI/CD Security Risks or the OWASP Top 10 for LLM applications where one fits:

| Policy | Severity | Fails when |
|---|---|---|
| `outsider-reaches-data` | high | any GitHub user or a third-party maintainer has a reachable route to a crown jewel (accepted risks excluded) |
| `outsider-code-in-cloud-job` | high | a job that outsiders can run code in also assumes a cloud role through OIDC |
| `agent-on-route` | high | an AI agent is a step on a route to a crown jewel |
| `agent-lethal-trifecta` | high | one AI agent reads text anyone can write, holds a credential and can send data out (see [AI agents](agents.md)) |
| `intended-flow-broken` | high | an intended flow in `foothold.yml` does not work in the scanned configuration |
| `accepted-risk-lapsed` | high | an accepted risk is past its date or its route changed |
| `third-party-code-unpinned` | medium | third-party code (an action, an MCP package, an image) runs by a tag its maintainer can move |
| `laptop-becomes-admin` | medium | a developer laptop has a route to account administrator |
| `route-without-tested-fix` | medium | an open route has no tested fix that keeps every intended flow, and no accepted risk |
| `undecided-route` | low | a route depends on a hop Foothold could not decide |

A team adds its own under `policies:` in `foothold.yml`, or in a separate file passed with `--policy`. [`examples/policies.yml`](../examples/policies.yml) holds three for Acme, for example "no job a `pull_request_target` event starts reaches a crown jewel", written as a bounded path query from `Workflow` through `Job` to any crown jewel:

```bash
uv run foothold check stores/acme.rl                                   # the built-in policies
uv run foothold check stores/acme.rl --policy examples/policies.yml    # plus the team's own
uv run foothold check fixtures/acme --fail-on medium --sarif scans/policies.sarif
```

Each policy returns a `subject` column and optionally `target`, `detail`, `finding` and `evidence` (an `Evidence` key, printed as file and line and used as the SARIF location). Statements that write, or use `CALL`, are refused when the file is read, and the store is opened read-only in any case. A policy with a Cypher error is reported as `error` without stopping the others. `--fail-on` sets the lowest severity that makes the command exit 1 (default `high`). The GitHub Action runs the same check on the head commit with `policies: true` (plus `policy-files` and `policies-fail-on`) and appends the result to the pull request comment; the MCP server offers it as the `check_policies` tool; and the [live dashboard](https://foothold.pallabdas.me/dashboard) runs every built-in policy on the hosted store in its Guardrails panel.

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

This repository publishes its own Acme scan after every push to `main` ([`.github/workflows/fleet.yml`](../.github/workflows/fleet.yml)), with the repository secrets `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD`. If `RENDER_DEPLOY_HOOK` is also set, the workflow then rebuilds the demo site. When the site's build has the `NEO4J_*` variables, it adds the fleet page at `/fleet.html`. The live one is [foothold.pallabdas.me/fleet.html](https://foothold.pallabdas.me/fleet.html). Read-only credentials are enough for that build. To see the project and scan nodes in Aura Query, run:

```cypher
MATCH (p:FootholdProject)-[:HAS_FOOTHOLD_SNAPSHOT]->(s:FootholdSnapshot)
RETURN p, s LIMIT 50
```

## Verdicts

Every hop and path is `reachable`, `unknown` or `unreachable`. When Foothold cannot evaluate something exactly (an IAM condition key it does not support, an OIDC subject it cannot pin down), the result is `unknown`. It never guesses.

Time conditions (`aws:CurrentTime`, `aws:EpochTime`, `aws:TokenIssueTime`) are evaluated at the time of the scan. Set `as_of` in `foothold.yml` to evaluate them at a fixed moment instead, so a scan of the same input gives the same answer later:

```yaml
as_of: "2026-12-01T00:00:00Z"
```
