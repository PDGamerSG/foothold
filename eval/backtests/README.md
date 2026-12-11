# Backtest: real repositories before the tj-actions/changed-files compromise

The [incident replays](../incidents/README.md) are fictional inputs with the shape of an
incident. This backtest runs `foothold repo --ref` on the real workflow files of real public
repositories, at commits from before the attack, and asks one question: did Foothold report a
route from whoever controls the tags of `tj-actions/changed-files` to what the job held?

## The incident

On 2025-03-14 and 2025-03-15 the version tags of `tj-actions/changed-files` (v1 through
v45.0.7) pointed at commit `0e58ed8`, whose code printed the runner's secrets into the
workflow log ([CVE-2025-30066](https://nvd.nist.gov/vuln/detail/CVE-2025-30066), published
2025-03-15; [CISA alert](https://www.cisa.gov/news-events/alerts/2025/03/18/supply-chain-compromise-third-party-github-action-cve-2025-30066)).
Every workflow that used the action by tag ran that code on its next run. Palo Alto Networks
[Unit 42](https://unit42.paloaltonetworks.com/github-actions-supply-chain-attack/) traced it
back to `reviewdog/action-setup@v1`, whose tag was repointed to a malicious commit on
2025-03-11, and found that the first target was `coinbase/agentkit`: its changelog workflow
ran the malicious version on 2025-03-14 at 15:10 UTC and leaked a `GITHUB_TOKEN` with write
access to the repository; Coinbase removed the workflow at 16:37 UTC. Unit 42's timeline has
all tags of `tj-actions/changed-files` moved at 16:57 UTC the same day.

## Method

For each repository: take the last commit on its default branch before 2025-03-14 (GitHub
commits API, `until=2025-03-14T00:00:00Z`), scan it with `foothold repo <repo> --ref <sha>`,
then scan the head of the default branch today. Foothold's node for the tag owner is
`Maintainer of tj-actions/changed-files`. `scripts/run_backtests.py` does both scans and
writes [`tj-actions.json`](tj-actions.json): the steps that use the action, every route from
that node (the crown jewels it reaches and three full routes with their file:line evidence),
and the checks on the jobs that run it.

```bash
GITHUB_TOKEN=$(gh auth token) uv run python scripts/run_backtests.py
uv run foothold repo griptape-ai/griptape --ref e34903a2b4ab9f7ca2d9e18f080c8de347d68760
```

The script needs the network (only `api.github.com`) and, in practice, a `GITHUB_TOKEN`: each
scan makes one request per workflow file, and the unauthenticated limit is 60 requests an
hour. The pre-incident scans read fixed commits, so they give the same answer on every run;
the "today" scans follow the default branch and will change. The committed JSON was made on
2026-12-11 with Foothold 0.1.0.

Two of the three repositories were picked from commits that bumped `tj-actions/changed-files`
between 2025-03-14 and 2025-03-20 (GitHub commit search). Twenty repositories were taken by
hand from the first 100 results and scanned at their last commit before 2025-03-14: 4 had a
route from the tag owner to a secret, 3 more to a write token only, 12 had none, and
`NPLinker/nplinker` could not be scanned (a tab in a workflow file makes it invalid YAML, and
Foothold stops with a parser error). griptape and GSA are two of the four. `coinbase/agentkit` was added because Unit 42 names
it, whatever the result.

## Results

| Repository | Commit before (date) | Uses | Routes from the tag owner before | Today (commit, date) | Routes today |
|---|---|---|---:|---|---:|
| [coinbase/agentkit](https://github.com/coinbase/agentkit) | `89de6bbde3654edb1dc9a14a73efdef678b06f3e` (2025-03-13 23:01 UTC) | `@v39`, 4 steps in `changelog.yml` | 0 | `0d52c8da0e55` (2026-12-07): action no longer used | 0 |
| [griptape-ai/griptape](https://github.com/griptape-ai/griptape) | `e34903a2b4ab9f7ca2d9e18f080c8de347d68760` (2025-03-13 23:36 UTC) | `@v45`, `docs-integration-tests.yml:154` | 95, all `reachable` | `c0b37bfa851d` (2026-12-10): `@v47` at line 150 | 97 |
| [GSA/inventory-app](https://github.com/GSA/inventory-app) | `0cc034cb6643ccd67a2fcc4e0df35db856676791` (2025-03-11 15:10 UTC) | `@v45`, `update_publishers.yml:23` and `:58` | 2, both `reachable` | `4d0a624e970c` (2026-12-09): `@v47` at lines 26 and 59 | 2 |

### griptape-ai/griptape: found

The `test` job of `.github/workflows/docs-integration-tests.yml` runs on every push to
`main` and reads 95 distinct repository secrets: most in its job-level `env` (lines 19 to
127: cloud keys, model API keys, database passwords), three in a service container's `env`,
and the personal access token `GH_RELEASE_PAT` at line 170. It calls
`tj-actions/changed-files@v45` at line 154.
Foothold reported 95 routes, one per secret, each two hops and `reachable`. The first, with
its verdict, route and the evidence of each hop as `--json` gives them:

```
reachable  Maintainer of tj-actions/changed-files -> docs-integration-tests.yml#test -> secret GH_RELEASE_PAT
  .github/workflows/docs-integration-tests.yml:154 tj-actions/changed-files@v45 is used by tag, not a commit SHA
  .github/workflows/docs-integration-tests.yml:12 uses secrets.GH_RELEASE_PAT
```

Checks on that job: `unpinned-action` (medium) at line 154, `known-compromised-action` (high)
at line 154, `no-permissions` (low) at line 12. Today the job uses `@v47` at line 150 and has
gained `contents: write` and `pull-requests: write` (line 14), so the route is still open and
reaches two more crown jewels: 97 routes, the first now
`Maintainer of tj-actions/changed-files -> docs-integration-tests.yml#test -> GITHUB_TOKEN contents: write`.

### GSA/inventory-app: found

`.github/workflows/update_publishers.yml` has two jobs, `update-publishers-staging` (line 12)
and `update-publishers-production` (line 45), started by `workflow_dispatch` or when the
`deploy` workflow completes. Each runs `tj-actions/changed-files@v45` (lines 23 and 58), then
passes `secrets.CF_SERVICE_USER` and `secrets.CF_SERVICE_AUTH` to `cloud-gov/cg-cli-tools`.
Foothold reported two findings, one per secret, each counting 2 routes (one through each
job); each finding shows one of them, here the production job:

```
reachable  Maintainer of tj-actions/changed-files -> update_publishers.yml#update-publishers-production -> secret CF_SERVICE_AUTH
  .github/workflows/update_publishers.yml:58 tj-actions/changed-files@v45 is used by tag, not a commit SHA
  .github/workflows/update_publishers.yml:45 uses secrets.CF_SERVICE_AUTH
reachable  Maintainer of tj-actions/changed-files -> update_publishers.yml#update-publishers-production -> secret CF_SERVICE_USER
  .github/workflows/update_publishers.yml:58 tj-actions/changed-files@v45 is used by tag, not a commit SHA
  .github/workflows/update_publishers.yml:45 uses secrets.CF_SERVICE_USER
```

Today both jobs use `@v47` (lines 26 and 59) and the same two findings come back, citing lines
59 and 46.

### coinbase/agentkit: not found as a route

The commit before the attack has `.github/workflows/changelog.yml` (added 2025-03-07,
`5e01c2d`), triggered by `pull_request`, with `tj-actions/changed-files@v39` at lines 29, 37,
45 and 100. Its two jobs read no secret and set no `permissions:` block. Unit 42 reports that
the workflow ran with write-all permissions, which comes from the repository's default
workflow permissions, a setting that is not in the files. Foothold drew the edge
`Maintainer of tj-actions/changed-files -> changelog.yml#check-changelog-python` (and the
TypeScript job) but found no crown jewel behind it, so it reported **no route**. What it did
report, on that job:

- `unpinned-action` (medium) at lines 29, 37, 45 and 100: `tj-actions/changed-files@v39: whoever controls the tag runs code here`
- `no-permissions` (low) at lines 6 and 74: `the GITHUB_TOKEN gets the repository default, which may be write-all`

This is a miss for the route engine on the one repository known to have been hit: the token
Unit 42 says leaked is exactly the one Foothold cannot see. Today the changelog workflow is
gone (removed in `ecfa576`, 2025-03-14 16:37 UTC, pull request #570) and no workflow on the
default branch uses `tj-actions/changed-files`, so there is nothing to flag.

## What this does and does not show

- **Foothold flags standing exposure, not the attack.** It cannot know that a tag will be
  moved. The route says that whoever controls the tag `v45` runs code in a job that holds
  these secrets. That was true before 2025-03-14 and stayed true after; the route did not
  change on the day of the attack and does not change when the maintainer publishes a clean
  `v47`. In two of the three repositories the route is still open today, because `@v47` is
  still a tag.
- **The `known-compromised-action` check is hindsight.** Its list of compromised actions
  (`COMPROMISED` in `src/foothold/repo_scan.py`) was written after the incident, so its high
  finding on these old commits is not something Foothold could have said in March 2025. It
  also fires on any ref of the action, including today's `@v47`. The pre-incident signal is
  the `unpinned-action` check and the route, which need no knowledge of the incident.
- **No claim that secrets leaked.** For griptape and GSA the Actions API lists no run of the
  workflow created between 2025-03-14 and 2025-03-16 (queried 2026-12-11; old runs can be
  deleted, so this proves nothing either way). Foothold reports what the files make possible;
  whether anyone used it is not in the files.
- **Things the files do not show:** the repository's default `GITHUB_TOKEN` permissions (the
  agentkit miss), deployment-environment protection rules (GSA's jobs use the `staging` and
  `production` environments, whose secrets a required reviewer could hold back), and whether a
  secret is still valid.
- **Evidence lines.** The first hop cites the `uses:` line exactly. The second hop
  (`uses secrets.X`) cites the line where the job starts, not the line where the secret is
  read (griptape line 12, where `GH_RELEASE_PAT` is read at line 170).
- **The fix.** The accepted fix for this route is to pin the action to a full commit SHA, so a
  moved tag changes nothing until someone reviews the new commit. `foothold repo` names the
  problem (`unpinned-action`) but does not propose or test edits. The full scan's
  `foothold fix` has a `pin-action` template (`src/foothold/fixes/templates.py`) that it
  tested on the fictional [tj-actions replay](../incidents/README.md#mutable-action-tag-tj-actionschanged-files-march-2025);
  it was not run on these repositories, which have no `foothold.yml`.
- Three repositories are anecdotes, not a rate. They were chosen knowing the outcome
  (two of them because they had a route), so they show that the route is found on real files
  and what it looks like, not how often Foothold would catch such an exposure.
