# Foothold design

Status: v1 design, 2026-12-01. Built for the Relate by Neo4j Hackathon 2026.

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
| Cloud | AWS `get-account-authorization-details` JSON, plus `resources.json` (Lambda functions, EC2 instance profiles, S3 buckets with tags) | One account. One policy input format. |
| Intent | `foothold.yml`: crown jewels, footholds (who counts as an attacker start) and intended flows | Intended flows are what must keep working after a fix |

### Out of scope (v1)

Live credential discovery on laptops, Terraform input, SCPs, multi-account, GCP, Azure, Kubernetes, exploit execution, automatic PRs, hosted backend.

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

Any other condition key makes the statement's effect `unknown`. A permission boundary on a principal makes its allowed set `unknown` unless the boundary is a plain managed policy with no conditions, in which case Foothold intersects it.

## 6. Escalation rules

Rules are driven by the pathfinding.cloud catalog (Apache-2.0, Datadog Security Labs). Each catalog entry gives an ID, a category and the required permissions. Foothold implements one generic check per category:

| Category | Check | Target |
|---|---|---|
| `self-escalation` | Principal is allowed every required action on itself (or a group or policy attached to it) | Principal becomes admin |
| `principal-access` | Principal is allowed every required action on the target principal's ARN; for `sts:AssumeRole` the target trust policy must also allow it, unless the principal can also call `iam:UpdateAssumeRolePolicy` on it | Target principal |
| `new-passrole` | Principal is allowed `iam:PassRole` on the target role and every other required action, and the target role trusts the matching service principal | Target role |
| `existing-passrole` | Principal is allowed the required actions on an existing resource in `resources.json` that already runs as a role | That role |

A curated list of service principals per technique lives in the code. Techniques with no mapping are skipped and listed as unsupported in the scan report, never silently ignored.

## 7. CI rules

| Rule | Edge it creates |
|---|---|
| `pull_request_target` or `workflow_run` with a checkout of the PR head | Job is triggerable by any GitHub user and runs their code |
| `${{ github.event.* }}` expansion of attacker-controlled fields inside `run:` | Same, via template injection |
| Third-party action pinned to a tag or branch instead of a full SHA | The action's maintainer (or whoever compromises it) runs code in the job |
| OIDC trust with a wildcard `sub` (for example `repo:acme/*` or `repo:acme/api:*`) | Any branch, PR or repo in the wildcard can assume the role |
| `permissions: write-all` or missing `permissions` with a privileged trigger | Job token can push to the repo |

## 8. Fix verification

A fix is a concrete edit to an input file: a JSON patch to the IAM document, or a YAML edit to a workflow. Foothold never proves a fix by deleting a graph edge.

For each candidate fix:

1. Copy the input folder to a temporary directory and apply the edit there.
2. Re-run every scout on the copy and build a fresh store.
3. Check the target path: is it now `unreachable`?
4. Check every intended flow from `foothold.yml`: is each one still `reachable`?
5. Record the result in the main store as `(:Fix)-[:TESTED {closes, keeps_intended, broken_flows}]->(:Finding)`.

The report calls the best result the **best tested fix**, not the minimal fix.

Candidate fixes come from templates per rule (pin an action to its SHA, narrow an OIDC `sub` to `repo:org/name:ref:refs/heads/main`, scope `iam:PassRole` to one role with `iam:PassedToService`, remove an action from a statement). An optional agent (section 9) can propose extra candidates. Every candidate goes through the same verifier.

## 9. The agent

The agent has one job: choose between candidate fixes and explain the choice.

- It reads the graph through Relate's MCP server, served from the store with `--read-only`, so it has no write tool.
- It receives the verifier's results for every candidate and writes a short decision: which fix to merge, why the others were rejected, and which evidence supports it. Every claim must cite an edge or evidence ID; claims that cite nothing are dropped.
- It may propose up to three extra candidates. They are verified like any other.
- Without an API key, Foothold picks the best tested fix deterministically (closes the path, keeps every intended flow, smallest edit) and prints a template explanation.

## 10. Command-line interface

```
foothold scan   <input-dir> [--out scan.rl]          build the graph
foothold paths  <scan.rl> [--to <crown-jewel>]       list paths with verdicts
foothold why    <scan.rl> <finding-id>               evidence for every hop
foothold diff   <base.rl> <head.rl>                  paths opened or closed by a change
foothold fix    <input-dir> <finding-id>             test candidate fixes, report the best
foothold serve  <scan.rl>                            read-only MCP for agents
```

## 11. Evaluation

Ground truth is never written by the same process that writes the rules.

1. **Cloud layer:** BishopFox IAM Vulnerable scenarios, converted once into authorization-details JSON and held out from development. Metric: escalation paths found out of the labelled set, false alarms, unknowns.
2. **Joined against separate:** the same held-out cross-layer cases run through each layer's check on its own and through the joined graph. Metric: cross-layer paths found only by the joined graph.
3. **Fixes:** for every finding in the fixtures, whether a tested fix exists that closes it with zero intended flows broken.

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
