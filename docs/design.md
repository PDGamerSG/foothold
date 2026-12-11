# Foothold design

Status: as built. First written 2026-12-01, updated 2026-12-08. Built for the Relate by Neo4j Hackathon 2026.

## 1. The question Foothold answers

A platform engineer reviews a pull request that changes a GitHub Actions workflow or an AWS IAM policy. Foothold answers two questions before merge:

1. **Does this change widen who can reach production data?** List every new path from a developer or an untrusted trigger to a crown-jewel resource, with the source evidence for every hop.
2. **Which fix closes the new path and still lets the real deployment work?** Test candidate fixes on copies of the inputs and accept only the ones that close the path *and* keep every declared intended flow.

Each layer already has its own scanner. Secret scanners see laptops, workflow linters see CI, IAM analyzers see AWS. None of them joins the layers, so a path that crosses all three stays invisible. Foothold joins them in one Relate graph.

## 2. Scope

### In scope (v1)

| Layer | Input | Notes |
|---|---|---|
| Identities | `identities.yml`: declared developers and machines, the credentials they hold (kind and scope only), which AWS profile or role each credential maps to, and the AI agents each one runs | Declared, not discovered. No secret values are read or stored. |
| AI agents | MCP configuration files in each repo (`.mcp.json`, `.cursor/mcp.json`, `.gemini/settings.json`, `.kiro/settings/mcp.json`, `.amazonq/mcp.json`, `.vscode/mcp.json`) and optional user-level copies under the input folder | Environment values are compared with declared credentials, never stored |
| CI | GitHub Actions workflow YAML in each repo | Triggers, job permissions, `uses:` refs, secrets, environments, OIDC role assumption through `aws-actions/configure-aws-credentials` |
| Cloud | AWS `get-account-authorization-details` JSON, plus `resources.json` (resources that run as a role: Lambda, EC2, Glue, SageMaker, CloudFormation, CodeBuild, Step Functions, ECS, App Runner, Batch, CodeDeploy, Bedrock AgentCore; Cognito identity pools; S3 buckets with tags) | One account. IAM comes from the authorization-details JSON, or from `terraform show -json` through `foothold import terraform`. Resources can come from saved AWS CLI output through `foothold import aws`. |
| Intent | `foothold.yml`: crown jewels and intended flows | Every declared identity in `identities.yml` is a foothold, as are any GitHub user (for public repos) and the maintainer of each unpinned third-party action. Intended flows are what must keep working after a fix |

### Out of scope (v1)

Live credential discovery on laptops, live AWS API calls, resource control policies, multi-account, GCP, Azure, Kubernetes, exploit execution, automatic PRs, hosted backend. The optional fleet summaries (section 10) go to a Neo4j database the user runs, and carry counts only.

## 3. Verdicts are three-valued

Every derived fact and every path carries a verdict:

- `reachable`: every hop is supported by evaluated evidence.
- `unknown`: some hop depends on context Foothold does not evaluate (an IAM condition it does not understand, a permission boundary it cannot resolve, a dynamic `uses:` ref). The unknown hop is named.
- `unreachable`: no path exists under the evaluated model.

Foothold never upgrades `unknown` to `reachable` or `unreachable`. This is how it refuses to guess.

## 4. Graph model (Relate)

One scan writes one Relate store. Committed demo scans are single `.rl` files. Labels and relationship types are a closed set (`src/foothold/schema.py`); every label has a uniqueness constraint on `key`.

### Nodes

| Label | Key | Main properties |
|---|---|---|
| `Scan` | `'scan'` (one per store) | `input`, `input_sha256`, `foothold_version`, `scanned_at`, `as_of`, `scope` |
| `Identity` | declared id, `github:anyone`, or `maintainer:<action>` | `name`, `kind`, `foothold` |
| `Credential` | declared id | `kind`, `scope`, `fingerprint` |
| `Repo` | `owner/name` | `full_name`, `visibility`, `default_branch` |
| `Workflow` | `owner/name:.github/workflows/file.yml` | `name`, `path`, `triggers` |
| `Job` | `<workflow>#<job>` | `name`, `workflow`, `environment`, `id_token`, `runs_untrusted_code`, `called_by` |
| `Action` | `owner/action@ref` | `name`, `ref`, `pinned` |
| `Principal` | ARN (or `admin:<account>` for "account administrator") | `arn`, `name`, `type`, `in_account`, `has_boundary` |
| `Policy` | ARN or inline policy id | `arn`, `name`, `managed` |
| `Resource` | ARN | `name`, `service`, `tags`, `crown_jewel`, `jewel_reason`, `jewel_actions`, `jewel_evidence` |
| `Technique` | pathfinding.cloud id | `name`, `category`, `summary`, `recommendation`, `url` |
| `IntendedFlow` | id from `foothold.yml` | `description`, `source`, `action`, `resource`, `evidence`, `verdict`, `via` |
| `Evidence` | hash of file, pointer and excerpt | `file`, `pointer`, `line`, `excerpt` |
| `SourceFile` | path relative to the input folder | |
| `Finding` | `F-` plus a hash of foothold and crown jewel | `foothold`, `jewel`, `verdict`, `hop_count`, `alternatives`, `layers`, `signature`, `path_json` |
| `Agent` | `agent:<identity>:<id>`, `agent:repo:<repo>:<file>` or `agent:ci:<job>:<action>` | `name`, `product`, `surface`, `evidence` |
| `McpServer` | `mcp:<scope>:<owner>:<file>#<name>` | `name`, `transport`, `command`, `package`, `pinned`, `scope`, `file`, `pointer` |
| `Fix` | `<finding>/<candidate>` | `candidate`, `title`, `status`, `rank`, `best`, `diff`, `lines_changed`, `needs`, `also_closed`, `broken_flows` |
| `Exception` | `exception:<finding>` | `finding`, `reason`, `approved_by`, `expires`, `state` (active or expired on the scan date) |
| `Plan` | `'plan'` | `steps`, `closed`, `remaining`, `broken_flows`, `opened`, `dropped`, `verified`, `patch`, `lines_changed` |

### Relationships

Observed facts, written by scouts. Each has an `id`, a `verdict` and `evidence: [Evidence.key]`.

- `(:Identity)-[:HOLDS]->(:Credential)`
- `(:Credential)-[:AUTHENTICATES_AS]->(:Principal)`
- `(:Credential)-[:CAN_PUSH_TO {branches}]->(:Repo)`
- `(:Repo)-[:HAS_WORKFLOW]->(:Workflow)-[:HAS_JOB]->(:Job)`
- `(:Job)-[:USES]->(:Action)`
- `(:Job)-[:ASSUMES_VIA_OIDC {subjects}]->(:Principal)` when the role's trust policy accepts the job's OIDC subject
- `(:Job)-[:RUNS_ON]->(:Identity)` for a self-hosted runner machine declared in `identities.yml`
- `(:Principal)-[:MEMBER_OF]->(:Principal)` for user to group
- `(:Principal)-[:ATTACHED]->(:Policy)`
- `(:Resource)-[:RUNS_AS]->(:Principal)` for resources that run as a role
- `(:Principal)-[:ALLOWED {action}]->(:Resource)` for data actions on crown jewels

Derived attack edges, written by the rule engine:

- `(:Identity|Credential)-[:CAN_RUN_CODE_IN {via}]->(:Job)`: an outsider through an untrusted trigger, a maintainer through an unpinned action, or a developer through a push to a branch that runs a workflow. On a public repo, a fork pull request on a self-hosted runner also gives `github:anyone` this edge to the runner machine's `Identity`
- `(:Principal)-[:CAN_ESCALATE_TO {technique, technique_name, detail}]->(:Principal)`. Role assumption is an escalation with technique `sts-001`.

`HOLDS`, `AUTHENTICATES_AS`, `CAN_RUN_CODE_IN`, `RUNS_ON`, `ASSUMES_VIA_OIDC`, `CAN_ASSUME`, `CAN_ESCALATE_TO`, `ALLOWED`, `CAN_INSTRUCT`, `RUNS_IN` and `CONNECTS_TO` are the attack relationships. Paths are found with one Cypher quantified path pattern over them, from `(:Identity {foothold: true})` to `(:Resource {crown_jewel: true})`, at most 12 hops.

Connected context, written after the scan so the store answers by traversal (`src/foothold/links.py`):

| Relationship | From and to | Meaning |
|---|---|---|
| `IN_FILE` | Evidence to SourceFile | the file an evidence line is in |
| `EVIDENCED_BY {edge}` | any node to Evidence | the evidence behind a fact that starts at the node; `edge` is the fact's `id` |
| `CAN_USE {edge}` | Principal to Technique | an escalation technique the principal can use |
| `FLOW_FROM` | IntendedFlow to Job or Principal | where the intended flow starts |
| `EXPECTS` | IntendedFlow to Resource | the resource the flow needs, when it is a node |
| `READ` | Scan to SourceFile | the input files the scan read |
| `OBSERVED` | Scan to Finding | findings of this scan |
| `STARTS_AT`, `REACHES` | Finding to Identity, Finding to Resource | the foothold and the crown jewel |
| `STEP {order, edge, type}` | Finding to each node of its best route | the route as relationships, in order |
| `CITES` | Finding to Evidence | every evidence line on the best route |
| `USES_TECHNIQUE` | Finding to Technique | escalation techniques on the best route |
| `TESTED {closes, keeps_intended, broken_flows, status}` | Fix to Finding | the finding the fix was tested against |
| `CLOSES` | Fix to Finding | every finding the tested edit removed |
| `BREAKS` | Fix to IntendedFlow | intended flows the edit stopped |
| `EDITS` | Fix to SourceFile | files the patch changes |
| `INCLUDES {order}` | Plan to Fix | the tested patches in the remediation plan, in order |
| `ACCEPTS {signature}` | Exception to Finding | an accepted risk from `foothold.yml`, with the route the scan saw |
| `CLOSES` | Plan to Finding | findings the plan closed when all its patches were applied together |

No node in a finished scan is left without a relationship, so questions such as "which source file supports the most paths" or "which tested patch closes the most paths" are one pattern each.

### AI agent layer

Labels `Agent {product, surface}` and `McpServer {name, transport, command, package, pinned, scope}`; relationships `(:Identity)-[:RUNS_AGENT]->(:Agent)` (not an attack step), `(:Agent)-[:CONNECTS_TO]->(:McpServer)`, `(:McpServer)-[:HOLDS]->(:Credential)`, `(:Identity)-[:CAN_RUN_CODE_IN]->(:McpServer)` for an unpinned package's maintainer, `(:Agent)-[:RUNS_IN]->(:Job)` for a CI agent, and `(:Identity)-[:CAN_INSTRUCT]->(:Agent)`. `CAN_INSTRUCT`, `RUNS_IN` and `CONNECTS_TO` are attack relationships. Agents and MCP servers are the `agent` layer, between identity and CI.

Three rules, each resting on a public source:

1. **AG-001 Unpinned MCP server package.** A server started with `npx`, `bunx`, `uvx` or `pipx run` and a package without an exact version runs whatever its maintainer publishes next, with the server's environment. Source: an MCP package that turned malicious in a later release ([The Register, postmark-mcp](https://www.theregister.com/2025/09/29/postmark_mcp_server_code_hijacked/)); stdio servers inherit the developer's environment, including cloud credentials ([Wiz](https://wiz.io/blog/amazon-q-vulnerability)). Verdict `reachable`, as for an unpinned action.
2. **AG-002 CI agent an outsider can start.** `anthropics/claude-code-action` runs only for users with write access unless `allowed_non_write_users`, `allowed_bots` or `allow_fork_prs` opens it ([security docs](https://github.com/anthropics/claude-code-action/blob/main/docs/security.md)); `openai/codex-action` likewise unless `allow-users` is `*` ([README](https://github.com/openai/codex-action)); `google-github-actions/run-gemini-cli` has no author check of its own ([README](https://github.com/google-github-actions/run-gemini-cli)). On `issues`, `issue_comment`, `pull_request_target` or `pull_request_review_comment` in a public repo, any GitHub user can put text in front of the agent ([Aikido, PromptPwnd](https://www.aikido.dev/blog/promptpwnd-github-actions-ai-agents)). A workflow `if:` that checks `author_association` counts as a gate for run-gemini-cli.
3. **AG-003 Untrusted reader and a credential on one agent.** An agent that starts a server whose tools return text anyone can write, and a server that holds a credential, has the "lethal trifecta" shape ([Simon Willison](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/); [Invariant Labs, GitHub MCP](https://invariantlabs.ai/blog/mcp-github-vulnerability)). Which servers read untrusted text comes from a small cited catalogue, `src/foothold/data/mcp_capabilities.json`; an uncatalogued server writes no edge and leaves a scan note.

Whether a model follows injected text cannot be decided from files, so `CAN_INSTRUCT` is always `unknown`. A route through it is grouped into its own finding (its ID hashes the foothold, the crown jewel and "model-dependent"), with `model_dependent: true`, so fixes for the exact routes between the same foothold and crown jewel are judged on those routes alone. SARIF reports these findings under rule `FH003`.

Credentials: an MCP server's `env` entry `AWS_PROFILE` matches the declared credential with that `aws_profile`, held by an identity whose agent starts the server; a literal `AWS_ACCESS_KEY_ID` matches the declared `aws-access-key` credential with that `key_id`. Values are compared, never stored.

### History store

A scan store is rebuilt on every scan, so history goes in a second store with its own closed vocabulary (`src/foothold/history.py`): `(:Scan {key: REV, at, input_sha256, open})`, `(:Finding {key, foothold, jewel})`, `(:Scan)-[:OBSERVED {verdict, signature, hop_count}]->(:Finding)`, and, rebuilt after every `history add`, `(:Scan)-[:NEXT]->(:Scan)` in `at` order, `(:Finding)-[:FIRST_SEEN_IN]->(:Scan)`, `(:Finding)-[:CLOSED_IN]->(:Scan)` for each first later scan that no longer observes it, and `(:Finding)-[:REOPENED_IN]->(:Scan)`. Adding a revision again replaces its observations, so the store is the same however often a revision is added. `diff --history` looks up the findings a change opens: one with a `CLOSED_IN` relationship is reported as reopened, with its latest closing revision and its first-seen revision.

### ATT&CK tags

`vocab.attack_ids` maps a hop to MITRE ATT&CK Enterprise techniques (IDs and names checked on attack.mitre.org): `CAN_RUN_CODE_IN` through an untrusted trigger, an artifact, a push or a fork pull request on a self-hosted runner is T1677; through an unpinned action or MCP package, T1195.001; `HOLDS`, T1552.001; `AUTHENTICATES_AS`, T1078.004; `ASSUMES_VIA_OIDC`, `CAN_ASSUME` and escalations into another principal, T1548.005; escalations by changing one's own permissions (self-escalation and policy-version techniques), T1098.003; `ALLOWED` on S3, T1530, and on Secrets Manager, T1555.006. Each relationship stores the `discriminator` of the rule that wrote it, so the tag follows the rule, not the wording.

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

9. Resource policies (`aws/resource-policies.json`, S3 buckets and Secrets Manager secrets) for access to crown jewels. Inside one account an Allow in the identity policy or the resource policy is enough and an explicit Deny in either wins. A resource-policy grant naming a role ARN is still limited by the role's permissions boundary; a grant naming a user ARN or a role session ARN is not ([AWS evaluation logic](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic_policy-eval-denyallow.html)). A grant to the account root delegates to identity policies and adds nothing. Principals of other accounts are noted, not modelled. An administrator's edge is not limited, because an administrator can rewrite the resource policy.

10. Service control policies (`aws/scps.json`), as levels from the root to the account: an action must be allowed by some SCP at every level and denied by none ([AWS Organizations, SCP evaluation](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps_evaluation.html)). The filter applies after identity policies and boundaries, to resource-policy grants for principals of the account, and to the administrator node's crown-jewel access. The management account and service-linked roles, which SCPs do not restrict, are not told apart; the scan notes say so.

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
| `runs-on` labels that a self-hosted runner declared in `identities.yml` has | `RUNS_ON` from the job to the runner machine, so code in the job reaches what the machine holds. On a public repo, a `pull_request` job on that runner also gives any GitHub user code execution on the machine |
| Job-level `uses: ./.github/workflows/x.yml` (reusable workflow) | The called workflow's jobs run on the caller's trigger, with at most the caller's permissions, and with the caller's `with:` inputs substituted into checkout refs and `run:` scripts |
| Job-level `uses:` of another repo's reusable workflow pinned to a tag | Same as an unpinned third-party action |
| `workflow_run` after a `pull_request` workflow that checks out the triggering run's head or expands its branch, title or commit message in `run:` | Job is triggerable by any GitHub user and runs their code |
| `workflow_run` after a `pull_request` workflow that downloads that run's artifacts | Same, as `unknown`: whether the job runs or expands the files is not checked |

**OIDC subjects.** GitHub's subject claim is `repo:OWNER/REPO:environment:NAME` for a job with an environment, `repo:OWNER/REPO:pull_request` for pull request events, and `repo:OWNER/REPO:ref:refs/heads/BRANCH` otherwise ([GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc)). Repositories created, renamed or transferred after 2026-07-15 use the immutable format, and older ones keep the old format unless they opt in at organization or repository level (not available on GitHub Enterprise Server). In the immutable format, "owner_id and repo_id are always included in the repo segment": `repo:OWNER@OWNER-ID/REPO@REPO-ID:...`, with `@` as the separator because it cannot appear in GitHub user or repository names ([GitHub OIDC reference](https://docs.github.com/en/actions/reference/security/oidc); [Microsoft Learn migration note](https://learn.microsoft.com/entra/workload-id/workload-identities-github-immutable-subjects)). The examples show the `ref` context; Foothold applies the same repository segment to the environment and pull request contexts. The format is declared per repo (`oidc_subject`, `owner_id`, `repo_id` in `foothold.yml`); only the subject Foothold builds changes, and trust-policy matching is the same.

**pull_request_target.** Since 2025-12-08 the workflow file and checkout commit of a `pull_request_target` run always come from the default branch, and environment branch rules see the default branch; for `pull_request`, `pull_request_review` and `pull_request_review_comment` they see `refs/pull/<number>/merge` ([GitHub changelog, 2025-11-07](https://github.blog/changelog/2025-11-07-actions-pull_request_target-and-environment-branch-protections-changes/)). So a `pull_request_target` job runs an outsider's code only when it explicitly checks out the pull request head, and a branch policy such as `[main]` never admits a `pull_request` run.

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

**Accepted risk.** `exceptions:` in `foothold.yml` name a finding, a reason, who approved it and an expiry date. `diff` honours only exceptions on both sides of the change, on the base side's terms, judged on the base side's scan date (`as_of` or today): an active exception removes its finding from the regressions; an expired one is a failure; when the best route changed, it no longer applies and is a failure; one whose finding is absent is unused. An exception the change adds or renews is pending: it is listed for review and takes effect once it is on the base side, so a change cannot accept the paths it opens. One the change removes stops applying at once.

**Declarations.** When both sides of `diff` are input folders, `declarations.compare` lists the crown jewels, intended flows, identities and credentials the change adds, removes or edits, and which other input files changed. A closed finding whose crown jewel or foothold identity was removed is reported as closed by a declaration. Removing a crown jewel, identity or credential together with a configuration change is a failure, because the removal could hide the routes the change opens. `gate` asks a person for any such removal and for any intended-flow edit. `gate` judges an edit with the exceptions of the unedited inputs only and asks a person when the edit changes the exceptions, so an agent cannot accept its own risk. SARIF reports an accepted finding with an `external`, `accepted` suppression.

**Remediation plan.** `fix --plan` chooses from the recorded results: a greedy cover over `(:Fix {status: 'accepted'})-[:CLOSES]->(:Finding)` takes the patch that closes the most findings not yet covered (ties: fewer changed lines, then id), first among patches with no manual inputs, then among those that need one. The chosen candidates are generated again from the inputs by the same templates, applied in order to one copy, and the copy is scanned once. Only that scan decides what the plan closes, opens or breaks; a candidate whose edits no longer apply after the earlier ones is dropped and reported. The result is stored as `(:Plan {key: 'plan'})-[:INCLUDES {order}]->(:Fix)` and `(:Plan)-[:CLOSES]->(:Finding)`.

### Templates

| Template | Hop it cuts | Edit |
|---|---|---|
| `pin-action` | maintainer runs code in a job | `uses: owner/action@<sha> # tag`. The SHA comes from `git ls-remote` with `--resolve-shas`; otherwise a placeholder, listed as a manual input |
| `pr-target-to-pr` | outsider runs code in a job | `pull_request_target` becomes `pull_request` |
| `checkout-base` | outsider runs code in a job | drop the `ref:` that checks out the pull request head (and `allow-unsafe-pr-checkout`) |
| `checkout-guard` | outsider runs code in a job | drop `allow-unsafe-pr-checkout: true`, so `actions/checkout` v7 or a backported release refuses fork code |
| `input-to-env` | outsider runs code in a job | move `${{ github.event.* }}` out of `run:` into `env:` (single-line `run:` only) |
| `narrow-oidc-sub` | job assumes a role | trust exactly the OIDC subjects that intended-flow jobs produce |
| `drop-id-token` | job assumes a role | remove `id-token: write` |
| `scope-passrole` | escalation that needs `iam:PassRole` | replace a broad PassRole grant with one limited to the roles (and `iam:PassedToService` values) that intended flows pass |
| `remove-action` | escalation or crown-jewel read | remove one required action from the statements that grant it |
| `detach-admin` | principal that is already administrator | detach the managed policy that grants `*` on `*` |
| `remove-policy-principal` | crown-jewel read granted by a resource policy | take the principal out of the resource-policy statement (or drop the statement when it names no one else) |
| `remove-mcp-env` | MCP server holds a credential (or an agent with an untrusted reader starts it) | remove the `env` entry that names the credential |
| `pin-mcp` | maintainer runs code in an MCP server | pin the package to an exact version (placeholder, listed as a manual input) |
| `agent-gate` | outsider can instruct a CI agent | remove the input that opens the agent to users without write access |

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

```text
foothold scan   <input-dir> [--out scan.rl]          build the graph
foothold paths  <scan.rl> [--to <crown-jewel>]       list paths with verdicts
foothold paths  <scan.rl> --sarif out.sarif          paths for GitHub code scanning
foothold why    <scan.rl> <finding-id>               evidence for every hop
foothold diff   <base> <head> [--fail-on-new]        paths opened or closed by a change (store or input folder)
                [--fail-on-scope-loss] [--markdown-out f]
foothold fix    <input-dir> <finding-id>             test candidate fixes, report the best
foothold fix    <input-dir> --all [--store scan.rl]  best tested fix for every path
foothold fix    <input-dir> --plan [--patch-dir d]   greedy set of tested patches for every path, verified together
foothold query  <scan.rl> --list | --name N | CYPHER  named or raw read-only Cypher
foothold choke  <scan.rl> [--edges]                  where the routes converge
foothold blast  <scan.rl> <node>                     what one identity, credential, job or role reaches
foothold reach  <scan.rl> <crown-jewel>              who and what can reach one crown jewel
foothold serve  <scan.rl> [--print-config]           read-only MCP for agents
foothold mcp    <scan.rl> [--input dir]              Foothold's own read-only MCP tools
foothold gate   <input-dir> [--agent A] [--print-config]   pre-tool hook (claude, codex, gemini): deny agent edits that open a path
foothold view   <scan.rl> [-o page.html]             one self-contained HTML page
foothold history add <scan.rl> --into h.rl --revision REV   record a revision
foothold history show <h.rl> [--finding ID]          paths across revisions
foothold import terraform <plan.json> -o authz.json  IAM from Terraform JSON output
foothold import aws <file.json>... -o resources.json  resources from saved AWS CLI output
foothold fleet  init | publish <scan.rl> | list | page   aggregate counts to Neo4j (optional)
```

**Edit gate.** `gate` puts the diff in a coding agent's loop. A Claude Code `PreToolUse` hook passes each proposed `Edit`, `MultiEdit` or `Write`; when it touches an input, the gate copies only the files a scan reads (keeping their layout, so repo paths outside the input folder still resolve), applies the edit to the copy, and diffs the two scans. Regressions and broken intended flows deny the edit with the routes as the reason; inputs the edited copy cannot scan make it ask the user. Anything else gets no decision, so the agent's own permission rules stay in charge.

**Other coding agents.** `gate --agent codex|gemini` turns each product's pre-tool event into the file changes it is about to make and runs the same check: Codex `PreToolUse` for `apply_patch` (the patch in `tool_input.command`, parsed by the grammar in the Codex repository, `codex-rs/core/assets/tools/apply_patch.lark`; every file in the patch is applied to the copy), and Gemini CLI `BeforeTool` for `write_file` and `replace`. Codex has no "ask", so an edit that needs a person is denied with that reason. Cursor and Copilot are refused until their edit-tool arguments are documented.

**Scan scope.** Each scan records what it loaded: the identity file, the IAM export, each inventory kind, the repos with workflows, and every declared crown-jewel action. A finding that disappears because its input disappeared is not a fix, so `diff` lists lost scope, and `--fail-on-scope-loss` makes lost or uncomparable scope fail the check.

**Remediation queue.** The viewer groups recorded `accepted` results by their exact patch and ranks them: no manual inputs first, then most distinct findings closed, then smallest edit. Each entry was verified on its own; a combination is a new change and needs a new check.

**Fleet summaries.** `foothold fleet publish` sends one snapshot per project and revision to Neo4j (for example Aura): finding, fix and flow counts. Evidence, names and patches stay in the local Relate store. `--dry-run` prints the payload without connecting. `foothold fleet page` renders the published snapshots as a static HTML page; the demo site builds it after CI publishes each commit on `main`.

## 11. Evaluation

Ground truth is never written by the same process that writes the rules.

1. **Cloud layer:** BishopFox IAM Vulnerable scenarios, converted once into authorization-details JSON and held out from development. Metric: escalation paths found out of the labelled set, false alarms, unknowns.
2. **Joined against separate:** the Acme fixture scanned with all inputs and again with each input layer withheld (identities, workflows, IAM, AI agent configuration). Metric: full-input findings that survive. This is a development-set measurement; there is no held-out cross-layer set.
3. **Fixes:** for every finding in the fixtures, whether a tested fix exists that closes it with zero intended flows broken. A finding whose every closing edit breaks an intended flow is reported as having no fix.
4. **Independent check:** a depth-first search in Python over the stored attack relationships, sharing no code with the Relate path query, must find the same (foothold, crown jewel) pairs and the same number of routes per pair.
5. **Incident replays:** fictional inputs with the configuration shape of documented incidents (six replays, two of them steps of the UNC6426 chain); each route must be found with evidence on every hop and have an accepted tested fix.

Results and method: `eval/README.md`.
