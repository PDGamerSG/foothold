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
then gained inventories for those services (see "AWS resources" in the README) and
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

Five small fictional inputs reproduce the configuration shape of documented incidents:
tj-actions/changed-files, the UNC6426 chain after the Nx compromise, a
`pull_request_target` Pwn Request, a coding agent in GitHub Actions started by issue
text, and the postmark-mcp package takeover. Foothold finds each route with file and
line evidence on every hop and has an accepted tested fix for each. The mapping from
each real step to a Foothold relationship, sources, and what Foothold would not have
seen: [incidents/README.md](incidents/README.md).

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
