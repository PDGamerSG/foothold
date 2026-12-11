# Evaluation

Three questions, from `docs/design.md` section 11. The labels are never written by the
code that writes the rules.

## 1. Cloud layer: BishopFox IAM Vulnerable

[IAM Vulnerable](https://github.com/BishopFox/iam-vulnerable) (MIT, commit `0f29866`) is
a Terraform playground with 31 labelled privilege-escalation scenarios and 9 tool tests
(5 cases that look risky but are not, 4 that are risky but easy to miss). Foothold was
not developed against it.

- `scripts/convert_iam_vulnerable.py` turns the Terraform into the
  `get-account-authorization-details` shape Foothold reads, without an AWS account. It
  reads the two default modules and the optional Lambda, EC2, Glue, SageMaker and
  CloudFormation modules, and writes the resources that run as a role to
  `resources.json`. The output is in `iam-vulnerable/aws/`.
- `iam-vulnerable/labels.yml` is written by hand from BishopFox's README table and
  tool-test files. A scenario counts as found when Foothold reports a chain to the
  account administrator from the scenario's role or its user.
- `scripts/run_eval.py` scans the input into a Relate store and scores it. The chain
  for each scenario comes from one Cypher query over `CAN_ESCALATE_TO` edges.

```bash
uv run python scripts/run_eval.py --out eval/iam-vulnerable/RESULTS.md
```

### Results

| Run | Escalations found (default deployment) | Unknown | Missed | False alarms (of 5) |
| --- | --- | --- | --- | --- |
| First run, before any change | 25 of 28 | 1 | 2 | 0 |
| After the two fixes below | 26 of 28 | 1 | 1 | 0 |
| After adding date conditions | 27 of 28 | 0 | 1 | 0 |

| Run | Scenarios that need an optional module (7) | Found | Unknown | Missed |
| --- | --- | --- | --- | --- |
| First run (Lambda inventory only) | | 1 | 0 | 6 |
| After adding service inventories | | 5 | 2 | 0 |

Full table: [RESULTS.md](iam-vulnerable/RESULTS.md).

The first run found two bugs in Foothold. Both were fixed, so the second row is no
longer a held-out number:

1. **A role could "escalate itself" with user-only actions.** `iam:AttachUserPolicy`,
   `iam:PutUserPolicy` and `iam:AddUserToGroup` on `*` counted as a self-escalation
   for a role, which is wrong (a role cannot join a group or hold a user policy). The
   scenario totals did not change, because each scenario's user is a real path, but
   the chains shown for 4 scenarios were wrong, and the same bug would raise false
   alarms on real accounts. Self-escalation now checks the principal type.
2. **Same-account trust was too strict.** When a role's trust policy names the
   caller's own ARN, AWS needs no identity-policy Allow for `sts:AssumeRole`. Foothold
   required one, so it missed the `STS-AssumeRole` chain
   (starting role, intermediate role, ending role). It now accepts the trust policy on
   its own, except when the trust policy names the whole account, when a permissions
   boundary applies, or when the caller's policies deny the action.

What is left:

- **privesc2 (`iam:SetDefaultPolicyVersion`), missed, correctly.** The pathfinding.cloud
  catalog has no technique for it, so Foothold now checks it as its own
  (`foothold-iam-001`): a principal that can set the default version of a policy
  attached to it, when another version of that policy grants everything. The
  scenario's Terraform creates only one version of the policy, and its own comment
  says it is not exploitable until someone adds another. Foothold finds no path in
  the account as deployed, and `tests/test_policy_versions.py` shows it finds one
  once an older admin version exists.
- **fn3 and fp5, settled after the first run.** Both hinge on a `DateGreaterThan` /
  `DateLessThan` condition on `aws:TokenIssueTime`, which the first run did not
  evaluate, so both came out unknown. Foothold now evaluates requests at the scan
  time (or `as_of` in `foothold.yml`) and treats a role's session as freshly issued,
  since an attacker can always get a new one. fn3 (issued after 2020) is found and
  fp5 (issued before 2020) is clean. This row is not held out either.
- **The two SSM scenarios, unknown.** `ssm:SendCommand` and `ssm:StartSession` only
  work when the SSM agent on the instance is registered. That is not in the
  Terraform, so the inventory leaves `ssm_managed` unset and Foothold reports the
  path as unknown, with the reason on the edge.

The second table is not held out either. The first run missed the six scenarios
that need EC2, Glue, SageMaker or CloudFormation resources, because Foothold read
only a Lambda inventory and listed the other techniques as "not checked". Foothold
then gained inventories for those services (see "AWS resources" in [docs/CONFIGURATION.md](../docs/CONFIGURATION.md#aws-resources)) and
the converter learned to write them. The rules for these techniques did not change.

Known over-approximation, not visible in this data set: `iam:AddUserToGroup` counts as
an escalation when the user can join any group, without checking that some group
grants more.

## 2. Joined graph against separate layers

The input-layer comparison runs Foothold five times on copies of the fictional Acme
fixture. Each reduced scan withholds one input layer and holds the rest of the fixture
fixed. The runner matches findings by their stable foothold and crown-jewel ID.

```bash
uv run --locked python scripts/run_cross_layer_eval.py
```

| Acme scan | Reachable | Unknown | Full-input findings retained |
|---|---:|---:|---:|
| All inputs | 12 | 1 | 13 of 13 |
| Without declared identities | 4 | 1 | 5 of 13 |
| Without workflow inputs | 5 | 0 | 5 of 13 |
| Without IAM authorization and inventory | 0 | 0 | 0 of 13 |
| Without AI agent configuration | 11 | 1 | 12 of 13 |

All thirteen full-input findings crossed three or more layers, and seven passed
through a GitHub Actions job. The unknown finding is the CI agent route, which depends
on a model following injected text and is never reported as reachable. "Without
workflow inputs" also drops the repositories' MCP configuration, which lives in the
same folders. The differences measure Foothold's dependence on each input in this
development fixture. The reduced scans still had access to the remaining inputs. The
experiment gives no cross-layer recall estimate for real organizations or comparison
against another tool's ability to flag individual problems.

Before the AI agent layer was added (commit `473604e`), the same fixture gave 10
findings, with 4, 4 and 0 retained in the three reduced scans.

## Independent check of the path engine

Foothold finds routes with one Cypher quantified path pattern inside Relate.
`scripts/run_oracle.py` checks it with a second implementation that shares no code
with that query: it reads the flat list of attack relationships from the store, builds
an adjacency list in Python and enumerates every simple path of at most 12 hops from
each foothold to each crown jewel with a depth-first search, skipping `unreachable`
edges. On `stores/acme.rl` both give the same 13 (foothold, crown jewel) pairs and the
same route count for every pair, 23 routes in all. `tests/test_oracle.py` keeps it so.

```bash
uv run python scripts/run_oracle.py
```

## Incident replays

Six small fictional inputs reproduce the configuration shape of documented incidents:
tj-actions/changed-files, the UNC6426 chain after the Nx compromise (twice: from the
stolen token, and through the AWS role whose OIDC trust had no `sub` condition), a
`pull_request_target` Pwn Request, a coding agent in GitHub Actions started by issue
text, and the postmark-mcp package takeover. Foothold finds each route with file and
line evidence on every hop and has an accepted tested fix for each. The mapping from
each real step to a Foothold relationship, sources, and what Foothold would not have
seen: [incidents/README.md](incidents/README.md).

Backtest on real files: `foothold repo --ref` on three real repositories at commits from before the tj-actions/changed-files compromise finds the route from the tag owner to the job's secrets in two and misses the reported target, coinbase/agentkit, whose leaked token came from a repository setting ([backtests/README.md](backtests/README.md)).

## Scale

`scripts/bench_scale.py` writes a seeded, fictional account and times Foothold on it:
two thirds roles and one third users, each with a small inline policy; one Lambda
service role per 50 principals (every tenth may read the crown-jewel bucket); 1 in 50
principals may create and invoke Lambda functions and pass roles (its statement's
`Resource` includes `*`, as in many real accounts, so it can pass any Lambda service
role); 1 in 100 may assume another role; 50 declared developers; 20 workflows that
assume deploy roles through OIDC.

```bash
uv run python scripts/bench_scale.py --principals 1000 5000 10000
```

Apple M1 Max (10 cores, 64 GB), macOS 27.2, Python 3.13, Relate 1.5.0, one process:

| Principals | Nodes | Relationships | Findings | Routes | Scan (s) | Store (KB) | Path query (ms) | Fix one finding (s) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 1,459 | 4,617 | 25 | 250 | 2.1 | 2,176 | 15 | 43.2 |
| 5,000 | 5,692 | 44,211 | 26 | 1,260 | 20.2 | 18,792 | 69 | 583.9 |
| 10,000 | 10,947 | 164,169 | 25 | 2,500 | 73.9 | 65,356 | 142 | 2,005.1 |

The Relate path query stays well under a second. The scan grows faster than the
account, mostly in the escalation rules (every Lambda-capable principal against every
Lambda service role). `fix` is the slow part: each candidate is verified by a full
rescan of a copy of the inputs, so its time is the scan time times the number of
candidates; on a 10,000-principal account one finding takes about half an hour. Before
this benchmark, the principal-access rules compared every principal with every other
one; pruning targets that cannot match (no Allow for the action on any resource, or a
trust policy that names neither the caller, the account nor `*`) cut the 1,000-principal
scan from 23.1 s to 2.1 s with identical findings and escalation edges, and left the
IAM Vulnerable results byte-identical.

## Public workflow census

How often can a GitHub Actions job that holds an AWS OIDC token be started with outside
input? `scripts/census.py fetch` took the public repositories behind the first 1,000
code-search results for workflow files that use `aws-actions/configure-aws-credentials`
and mention `id-token` (search on 2026-12-08), saved only their
`.github/workflows/*.yml`, and `scripts/census.py count` ran Foothold's GitHub Actions
scout alone on each repository, offline. Only aggregate numbers are reported; no
repository is named here or in the code.

| Measure | Repositories |
|---|---:|
| Public repositories read (4,085 workflow files) | 495 |
| Could not be parsed | 7 |
| With a job that requests an OIDC token and assumes an AWS role | 448 |
| ... where an outsider can run code in such a job (`pull_request_target` or `workflow_run` with the pull request's code, or untrusted text expanded in `run:`) | 10 (2.2%) |
| ... where such a job takes artifacts of a run a fork controls (`unknown`) | 1 |
| ... where such a job references a third-party action by tag, not commit SHA | 371 (83%) |
| ... the same, not counting `aws-actions/*` itself | 228 (51%) |
| ... where such a job runs a coding agent an outsider can start | 0 |

Limits. Code search returns at most 1,000 files per query in its own relevance order,
so this is a convenience sample, not a random one. Only workflow files were read: no
IAM, so these are first hops into a job holding a token, not complete paths to data;
and no repository settings, so deployment-environment rules and fork-approval settings
that may stop a run are not seen. A tag reference is a path only for whoever controls
that action's tags.

## A flat scanner against the graph

zizmor is a widely used linter for GitHub Actions. It reads one workflow file at a time and
reports every weakness it sees. Foothold asks a different question: does the weakness lie on a
route from someone outside to a credential? `scripts/compare_flat_scanner.py` ran zizmor
1.33.1 (offline, default persona) on the 46 repositories behind `/repos`, each at the commit
Foothold scanned, and placed every zizmor finding by where it sits in Foothold's graph.
Results are in `eval/flat-scanner.json`.

| Measure | Count |
|---|---:|
| zizmor findings | 1,381 (757 high) |
| ... in a job that Foothold puts on a route to a credential | 263 (193 high) |
| ... in a file with a route, but in another job | 551 |
| ... in a file with no route at all | 567 |
| Foothold routes (11 of the 46 repositories have any) | 181 |
| ... where zizmor reports nothing in any job on the route | 2 |

Read it as a triage order, not as a score. Most of zizmor's findings are real weaknesses, and
none of them is dismissed here. The graph says which 19% to fix first: the 263 in a job that
holds a token or secret someone outside can reach. The other way round, zizmor reported
nothing in the jobs of two routes: both run `docker/login-action@v2` and
`docker/build-push-action@v4` by tag in a job that reads `secrets.DATABASE_URL`.

By audit, the share on a route varies: 183 of 697 `unpinned-uses`, 19 of 53
`template-injection`, 31 of 265 `artipacked`, and none of 20 `dangerous-triggers`. Foothold
found no route through those 20 workflows: a `pull_request_target` or `workflow_run` trigger
that does not run the outsider's code is not a path by itself.

Limits. zizmor ran offline, so its online audits (`known-vulnerable-actions`,
`impostor-commit`, `ref-confusion` and others) are not in the count. Findings are matched by
workflow file and job; a finding outside any job is counted by file. The 46 repositories are
one account's, so this is a worked example, not a sample.

## 3. Fixes

For every Acme finding, `foothold fix --all` tested candidate edits by rescanning the
edited inputs. 12 of the 13 findings have a best fix with status `accepted`: it closes
the path and keeps all 8 intended flows working. Two of them need a combined fix of two
edits. The thirteenth (`F-1df10a`) is Lena's own laptop reaching the customer bucket.
Her work needs that access (intended flow `lena-reads-customers`), so every edit that
closes the path is rejected as breaking an intended flow, and Foothold reports the path
without recommending a fix.

```bash
uv run foothold fix --all fixtures/acme --store stores/acme.rl
```
