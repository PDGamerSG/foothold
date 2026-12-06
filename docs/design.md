# Foothold design

Status: v1, as built. First written 2026-12-01, updated 2026-12-06. Built for the Relate by Neo4j Hackathon 2026.

## 1. The question Foothold answers

A platform engineer reviews a pull request that changes a GitHub Actions workflow or an AWS IAM policy. Foothold answers two questions before merge:

1. **Does this change widen who can reach production data?** List every new path from a developer or an untrusted trigger to a crown-jewel resource, with the source evidence for every hop.
2. **Which fix closes the new path and still lets the real deployment work?** Test candidate fixes on copies of the inputs and accept only the ones that close the path *and* keep every declared intended flow.

Each layer already has its own scanner. Secret scanners see laptops, workflow linters see CI, IAM analyzers see AWS. None of them joins the layers, so a path that crosses all three stays invisible. Foothold joins them in one Relate graph.

## 2. Scope

### In scope (v1)

| Layer | Input | Notes |
|---|---|---|
| Identities | `identities.yml`: declared developers and machines, the credentials they hold (kind and scope only) and which AWS profile or role each credential maps to | Declared, not discovered. No secret values are read or stored. |
| CI | GitHub Actions workflow YAML in each repo | Triggers, job permissions, `uses:` refs, secrets, environments, OIDC role assumption through `aws-actions/configure-aws-credentials` |
| Cloud | AWS `get-account-authorization-details` JSON, plus `resources.json` (resources that run as a role: Lambda, EC2, Glue, SageMaker, CloudFormation, CodeBuild, Step Functions, ECS, App Runner, Batch, CodeDeploy, Bedrock AgentCore; Cognito identity pools; S3 buckets with tags) | One account. IAM comes from the authorization-details JSON, or from `terraform show -json` through `foothold import terraform`. Resources can come from saved AWS CLI output through `foothold import aws`. |
| Intent | `foothold.yml`: crown jewels, footholds (who counts as an attacker start) and intended flows | Intended flows are what must keep working after a fix |

### Out of scope (v1)

Live credential discovery on laptops, live AWS API calls, SCPs, multi-account, GCP, Azure, Kubernetes, exploit execution, automatic PRs, hosted backend. The optional fleet summaries (section 10) go to a Neo4j database the user runs, and carry counts only.

## 3. Verdicts are three-valued

Every derived fact and every path carries a verdict:

- `reachable`: every hop is supported by evaluated evidence.
- `unknown`: some hop depends on context Foothold does not evaluate (an IAM condition it does not understand, a permission boundary it cannot resolve, a dynamic `uses:` ref). The unknown hop is named.
- `unreachable`: no path exists under the evaluated model.

Foothold never upgrades `unknown` to `reachable` or `unreachable`. This is how it refuses to guess.

## 4. Graph model (Relate)

One scan writes one Relate store. Committed demo scans are single `.rl` files.

### Nodes

| Label | Key | Main properties |
|---|---|---|
| `Identity` | `id` | `kind` (developer, machine), `name` |
| `Credential` | `id` | `kind` (aws-profile, github-token, npm-token), `scope`, `fingerprint` |
| `Repo` | `full_name` | `default_branch` |
| `Workflow` | `id` (`repo:path`) | `name`, `triggers` |
| `Job` | `id` (`workflow#job`) | `permissions`, `environment`, `runs_untrusted_code` |
| `Action` | `ref` | `owner`, `name`, `version`, `pinned` |
| `Principal` | `arn` | `type` (user, role, group), `name`, `is_admin` |
| `Policy` | `arn` or `id` | `name`, `managed` |
| `Resource` | `arn` | `type`, `tags`, `crown_jewel` |
| `Service` | `name` | AWS service principal, for example `lambda.amazonaws.com` |
| `Evidence` | `id` | `file`, `line`, `pointer` (JSON pointer or YAML path), `excerpt`, `sha256` |
| `Technique` | `id` | `name`, `category`, `source` (for example a pathfinding.cloud ID) |
| `Finding` | `id` | `verdict`, `summary`, `first_seen_scan` |

### Relationships

Observed facts, written by scouts. Every one has `evidence: [Evidence.id]` and a `verdict`.

- `(:Identity)-[:HOLDS]->(:Credential)`
- `(:Credential)-[:AUTHENTICATES_AS]->(:Principal)`
- `(:Credential)-[:CAN_PUSH_TO {branch}]->(:Repo)`
- `(:Repo)-[:HAS_WORKFLOW]->(:Workflow)-[:HAS_JOB]->(:Job)`
- `(:Job)-[:USES]->(:Action)`
- `(:Job)-[:ASSUMES_VIA_OIDC]->(:Principal)` when the role's trust policy accepts the job's OIDC subject
- `(:Principal)-[:MEMBER_OF]->(:Principal)` for user to group
- `(:Principal)-[:CAN_ASSUME]->(:Principal)` when both the caller's policy and the target's trust policy allow it
- `(:Principal)-[:ALLOWED {action}]->(:Resource)` for data actions on crown jewels

Derived attack edges, written by the rule engine. Each cites a `Technique`.

- `(:Principal)-[:CAN_ESCALATE_TO {technique}]->(:Principal)`
- `(:Job)-[:TRIGGERABLE_BY {trigger}]->(:Identity)` (for example any GitHub user, through `pull_request_target`)
- `(:Action)-[:CAN_RUN_IN]->(:Job)` for unpinned third-party actions

Paths are found with Cypher quantified path patterns from footholds to crown jewels.

## 5. IAM evaluation (the hard part)

Supported, following the AWS evaluation order:

1. Explicit `Deny` in any applicable identity policy wins.
2. Otherwise an `Allow` is needed.
3. `Action`, `NotAction`, `Resource`, `NotResource` with `*` and `?` wildcards, case-insensitive action matching.
4. Inline and attached managed policies (default version), user groups.
5. Role trust policies with `Principal` of type `AWS`, `Service` and `Federated`.
6. Condition keys evaluated: `token.actions.githubusercontent.com:sub` and `:aud` with `StringEquals` and `StringLike`, and `iam:PassedToService` with `StringEquals`.
7. Time keys: `aws:CurrentTime`, `aws:EpochTime` and `aws:TokenIssueTime` with the `Date...` and `Numeric...` operators. Requests are evaluated at the scan time, or at `as_of` in `foothold.yml` for a reproducible answer. A role's session counts as freshly issued. A user may call with long-term keys (no token time) or a `GetSessionToken` session; when the two give different answers the result is `unknown`.
8. Non-default managed policy versions are kept for the `iam:SetDefaultPolicyVersion` check (section 6).

Any other condition key makes the statement's effect `unknown`. A permission boundary on a principal makes its allowed set `unknown` unless the boundary is a plain managed policy with no conditions, in which case Foothold intersects it.

## 6. Escalation rules

Rules are driven by the pathfinding.cloud catalog (Apache-2.0, Datadog Security Labs). Each catalog entry gives an ID, a category and the required permissions. Foothold implements one generic check per category:

| Category | Check | Target |
|---|---|---|
| `self-escalation` | Principal is allowed every required action on itself (or a group or policy attached to it) | Principal becomes admin |
| `principal-access` | Principal is allowed every required action on the target principal's ARN; for `sts:AssumeRole` the target trust policy must also allow it, unless the principal can also call `iam:UpdateAssumeRolePolicy` on it | Target principal |
| `new-passrole` | Principal is allowed `iam:PassRole` on the target role and every other required action, and the target role trusts the matching service principal. For `cognitoidentity-001` the role must instead trust `cognito-identity.amazonaws.com` web identities from the unauthenticated identities of a pool in `resources.json`, and the principal must be allowed `cognito-identity:SetIdentityPoolRoles` on that pool | Target role |
| `policy-version` | Principal is allowed `iam:SetDefaultPolicyVersion` on a managed policy attached to it, and a non-default version of that policy grants everything (local technique `foothold-iam-001`; the catalog has none) | Principal becomes admin |
| `existing-passrole` | Principal is allowed the required actions on an existing resource in `resources.json` that already runs as a role. A technique that also needs a fact IAM cannot show (SSM agent registered, SSH reachable, ECS Exec enabled, IAM inbound auth on an AgentCore runtime) is `unknown` unless the item states it. Batch also needs `batch:SubmitJob` on an enabled job queue, and CodeDeploy needs its actions on the group's application and deployment configuration | That role |

A curated list of service principals per technique lives in the code, and `foothold/iam/inventory.py` maps each existing-passrole technique to its `resources.json` key. Techniques with no mapping, or whose key is missing from `resources.json`, are skipped and listed as unsupported in the scan report, never silently ignored.

## 7. CI rules

| Rule | Edge it creates |
|---|---|
| `pull_request_target` or `workflow_run` with a checkout of the PR head | Job is triggerable by any GitHub user and runs their code |
| `${{ github.event.* }}` expansion of attacker-controlled fields inside `run:`, under a trigger that runs with secrets (`pull_request_target`, `workflow_run`, `issue_comment`, `issues`) | Same, via template injection. Under plain `pull_request`, fork code already runs without secrets or an OIDC token, so the expansion gives an outsider nothing new |
| Third-party action pinned to a tag or branch instead of a full SHA | The action's maintainer (or whoever compromises it) runs code in the job |
| OIDC trust with a wildcard `sub` (for example `repo:acme/*` or `repo:acme/api:*`) | Any branch, PR or repo in the wildcard can assume the role |
| `permissions: write-all` or missing `permissions` with a privileged trigger | Job token can push to the repo |
| `runs-on` labels that a self-hosted runner declared in `identities.yml` has | `RUNS_ON` from the job to the runner machine, so code in the job reaches what the machine holds. On a public repo, a `pull_request` job on that runner also gives any GitHub user code execution on the machine |
| Job-level `uses: ./.github/workflows/x.yml` (reusable workflow) | The called workflow's jobs run on the caller's trigger, with at most the caller's permissions, and with the caller's `with:` inputs substituted into checkout refs and `run:` scripts |
| Job-level `uses:` of another repo's reusable workflow pinned to a tag | Same as an unpinned third-party action |
| `workflow_run` after a `pull_request` workflow that checks out the triggering run's head or expands its branch, title or commit message in `run:` | Job is triggerable by any GitHub user and runs their code |
| `workflow_run` after a `pull_request` workflow that downloads that run's artifacts | Same, as `unknown`: whether the job runs or expands the files is not checked |

Deployment environments (`environment:` on a job) are gated by the protection rules declared in `foothold.yml`, since they are repository settings. A deployment branch policy removes a hop when the run's ref cannot match it: a push to another branch, or any `pull_request` run (its ref is the merge ref). Under `pull_request_target`, `workflow_run`, `issue_comment` and `issues`, the ref is the default branch. Required reviewers make the hop `unknown`. An unpinned action's maintainer is not gated: their code runs in every run that is approved.

## 8. Fix verification

A fix is a concrete edit to an input file: a JSON edit to the IAM document, or a line edit to a workflow. Foothold never proves a fix by deleting a graph edge. Every edit checks that the file still holds what it expects before it changes anything.

For each candidate fix:

1. Copy the input folder to a temporary directory and apply the edit there.
2. Re-run every scout on the copy and build a fresh Relate store.
3. Find paths again with the same Relate query. Is the target finding gone (no route left from that foothold to that crown jewel)?
4. Check every intended flow from `foothold.yml`. Is each one that held before still `reachable`?
5. Compare all findings with the same rules used by the pull request gate. Check whether the edit closed other paths, opened new ones or strengthened an existing verdict.
6. Record the result in the scan store as `(:Fix)-[:TESTED {closes, keeps_intended, broken_flows, status}]->(:Finding)`.

A result is `accepted` when it closes the path, keeps every intended flow and introduces no reachability regressions. The other results are `breaks-intended`, `opens-paths` (opens a new path or strengthens an existing one), `partial` (removes some routes), `no-effect` and `error`. The best tested fix is the accepted result with the fewest manual inputs, then the most other paths closed, then the smallest edit.

When several routes reach the same crown jewel, no single edit may close the finding. Foothold then applies the `partial` edit that removes the most routes, generates candidates for the route that is left, and repeats (three steps at most). The steps are verified again together, from the original inputs, as one combined fix.

### Templates

| Template | Hop it cuts | Edit |
|---|---|---|
| `pin-action` | maintainer runs code in a job | `uses: owner/action@<sha> # tag`. The SHA comes from `git ls-remote` with `--resolve-shas`; otherwise a placeholder, listed as a manual input |
| `pr-target-to-pr` | outsider runs code in a job | `pull_request_target` becomes `pull_request` |
| `checkout-base` | outsider runs code in a job | drop the `ref:` that checks out the pull request head |
| `input-to-env` | outsider runs code in a job | move `${{ github.event.* }}` out of `run:` into `env:` (single-line `run:` only) |
| `narrow-oidc-sub` | job assumes a role | trust exactly the OIDC subjects that intended-flow jobs produce |
| `drop-id-token` | job assumes a role | remove `id-token: write` |
| `scope-passrole` | escalation that needs `iam:PassRole` | replace a broad PassRole grant with one limited to the roles (and `iam:PassedToService` values) that intended flows pass |
| `remove-action` | escalation or crown-jewel read | remove one required action from the statements that grant it |
| `detach-admin` | principal that is already administrator | detach the managed policy that grants `*` on `*` |

Templates skip what they cannot edit exactly (a multi-line `run:` block, an action granted through a wildcard, an AWS-managed policy) instead of guessing. Credentials in `identities.yml` are never edited: revoking a laptop key is an operational step, not a code change. An optional agent (section 9) can propose extra candidates. Every candidate goes through the same verifier.

### Intended flows

A flow starts at a job (`owner/repo:.github/workflows/file.yml#job`) or at an IAM principal ARN, and names one action on one resource. An optional `context` map supplies condition keys, for example `iam:PassedToService` for a PassRole flow. A job flow holds if the job has `id-token: write`, its OIDC subjects pass the role's trust policy, and the role is allowed the action.

## 9. The agent

The agent has one job: choose between candidate fixes and explain the choice.

- It reads the graph through Relate's MCP server, served from the store with `--read-only`, so its only graph tools are `read_cypher` and `get_schema`.
- It receives the verifier's results for every candidate and returns a structured decision (JSON schema): which fix to merge, why the others were rejected, and claims with citations.
- It may test up to three edits of its own (`test_json_edit`, `test_line_edit`). They go through the same verifier as every template candidate.
- Its recommendation must be a fix the verifier accepted. Otherwise Foothold keeps the verifier's best tested fix and says so.
- Every claim must cite IDs that exist in the store: evidence keys, relationship ids, finding IDs, intended-flow IDs or fix IDs. Claims that cite nothing real are dropped and counted.
- It runs on the Messages API in a local loop, because its tools (the stdio MCP server and the verifier) run on the user's machine. A refusal, missing credentials or any API error falls back to the rules decision with a note.
- `--provider sarvam` runs the same loop on a Sarvam model through its chat-completions API: tool calls first, then one request for the decision under the same JSON schema. The same checks and fallbacks apply.
- Without `--agent`, Foothold picks the best tested fix deterministically (section 8) and explains it from the verifier's results, citing the edge it cuts and that edge's evidence.

## 10. Command-line interface

```
foothold scan   <input-dir> [--out scan.rl]          build the graph
foothold paths  <scan.rl> [--to <crown-jewel>]       list paths with verdicts
foothold paths  <scan.rl> --sarif out.sarif          paths for GitHub code scanning
foothold why    <scan.rl> <finding-id>               evidence for every hop
foothold diff   <base> <head> [--fail-on-new]        paths opened or closed by a change (store or input folder)
                [--fail-on-scope-loss] [--markdown-out f]
foothold fix    <input-dir> <finding-id>             test candidate fixes, report the best
foothold fix    <input-dir> --all [--store scan.rl]  best tested fix for every path
foothold serve  <scan.rl> [--print-config]           read-only MCP for agents
foothold gate   <input-dir> [--print-config]         PreToolUse hook: deny agent edits that open a path
foothold view   <scan.rl> [-o page.html]             one self-contained HTML page
foothold import terraform <plan.json> -o authz.json  IAM from Terraform JSON output
foothold import aws <file.json>... -o resources.json  resources from saved AWS CLI output
foothold fleet  init | publish <scan.rl> | list | page   aggregate counts to Neo4j (optional)
```

**Edit gate.** `gate` puts the diff in a coding agent's loop. A Claude Code `PreToolUse` hook passes each proposed `Edit`, `MultiEdit` or `Write`; when it touches an input, the gate copies only the files a scan reads (keeping their layout, so repo paths outside the input folder still resolve), applies the edit to the copy, and diffs the two scans. Regressions and broken intended flows deny the edit with the routes as the reason; inputs the edited copy cannot scan make it ask the user. Anything else gets no decision, so the agent's own permission rules stay in charge.

**Scan scope.** Each scan records what it loaded: the identity file, the IAM export, each inventory kind, the repos with workflows, and every declared crown-jewel action. A finding that disappears because its input disappeared is not a fix, so `diff` lists lost scope, and `--fail-on-scope-loss` makes lost or uncomparable scope fail the check.

**Remediation queue.** The viewer groups recorded `accepted` results by their exact patch and ranks them: no manual inputs first, then most distinct findings closed, then smallest edit. Each entry was verified on its own; a combination is a new change and needs a new check.

**Fleet summaries.** `foothold fleet publish` sends one snapshot per project and revision to Neo4j (for example Aura): finding, fix and flow counts. Evidence, names and patches stay in the local Relate store. `--dry-run` prints the payload without connecting. `foothold fleet page` renders the published snapshots as a static HTML page; the demo site builds it after CI publishes each commit on `main`.

## 11. Evaluation

Ground truth is never written by the same process that writes the rules.

1. **Cloud layer:** BishopFox IAM Vulnerable scenarios, converted once into authorization-details JSON and held out from development. Metric: escalation paths found out of the labelled set, false alarms, unknowns.
2. **Joined against separate:** the Acme fixture scanned with all inputs and again with each input layer withheld (identities, workflows, IAM). Metric: full-input findings that survive. This is a development-set measurement; there is no held-out cross-layer set.
3. **Fixes:** for every finding in the fixtures, whether a tested fix exists that closes it with zero intended flows broken.

Results and method: `eval/README.md`.

## 12. Milestones

| Day | Milestone |
|---|---|
| Dec 2 | Graph schema, store writer, fixture company, IAM parser |
| Dec 3 | **Checkpoint:** one end-to-end finding from the fixture inputs, with evidence on every hop |
| Dec 4–5 | IAM evaluation and escalation rules, CI rules, path engine, `paths` and `why` |
| Dec 6–7 | `diff`, fix verifier, `fix` |
| Dec 8 | Agent, MCP serve, held-out evaluation |
| Dec 9 | Viewer, README, clean-clone test |
| Dec 10 | Freeze, demo video |
| Dec 11 | Submit (before 6 PM Pacific) |
