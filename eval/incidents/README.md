# Incident replays

Each folder under [`fixtures/incidents/`](../../fixtures/incidents/) is a small, fictional
input that has the same configuration shape as a documented incident. These are
reconstructions of the configuration an attacker needed, not of the attacks: no code,
payload or name is taken from an incident, and every account number is made up.
Foothold reads the files and reports the route; it runs nothing.

`tests/test_incidents.py` checks, for each folder, that the scan finds exactly one route
from the incident's foothold with the expected hops and verdict, that every hop cites a
file and line, and that at least one tested fix closes it.

```bash
uv run foothold scan fixtures/incidents/<folder> --out scans/incident.rl
uv run foothold paths scans/incident.rl
uv run foothold fix fixtures/incidents/<folder> --all --store scans/incident.rl
```

## mutable-action-tag: tj-actions/changed-files (March 2025)

The attacker repointed existing version tags of a widely used third-party action to
malicious code that dumped secrets into workflow logs (CVE-2025-30066). Every workflow
that referenced the action by tag ran the new code on its next run.
Sources: [CISA alert](https://www.cisa.gov/news-events/alerts/2025/03/18/supply-chain-compromise-third-party-github-action-cve-2025-30066),
[Unit 42](https://unit42.paloaltonetworks.com/github-actions-supply-chain-attack/).

| Real step | Foothold relationship |
|---|---|
| Whoever controls the action's tags publishes new code under an old tag | `(maintainer)-[:CAN_RUN_CODE_IN]->(Job)` from `uses: example-tools/changed-files@v35` |
| The release job has `id-token: write` and assumes a role | `(Job)-[:ASSUMES_VIA_OIDC]->(Principal)` |
| The role can read customer exports | `(Principal)-[:ALLOWED]->(Resource)` |

Tested fixes: pin the action to a commit SHA (needs the SHA), or remove `s3:GetObject`
from the release role; dropping the OIDC token is rejected because the release upload
needs it. Not visible to Foothold: how the tag owner's credentials were stolen.

## stolen-developer-token: UNC6426 after the Nx compromise (August 2025, reported March 2026)

A stealer in malicious nx releases took a developer's GitHub token. The actor used it
to trigger a workflow, exchanged the job's OIDC token for an AWS role that could create
CloudFormation stacks, and used a stack to create an administrator role, about 72 hours
from start to full AWS admin.
Sources: [CSA research note](https://labs.cloudsecurityalliance.org/research/csa-research-note-oidc-trust-chain-abuse-cloud-takeover-2026/),
[The Hacker News](https://thehackernews.com/2026/03/unc6426-exploits-nx-npm-supply-chain.html).

| Real step | Foothold relationship |
|---|---|
| The developer's machine holds a GitHub token | `(Identity)-[:HOLDS]->(Credential)` |
| The token can push a branch that a workflow runs on | `(Credential)-[:CAN_RUN_CODE_IN]->(Job)` |
| The job assumes a deploy role through OIDC (trust `repo:example/infra:*`) | `(Job)-[:ASSUMES_VIA_OIDC]->(Principal)` |
| `cloudformation:CreateStack` with `iam:PassRole` on an administrator execution role | `(Principal)-[:CAN_ESCALATE_TO {technique}]->(Principal)` |
| The execution role is already an administrator | `(Principal)-[:CAN_ESCALATE_TO]->(Account administrator)` |
| The administrator reads production data | `(Principal)-[:ALLOWED]->(Resource)` |

Tested fixes: remove `cloudformation:CreateStack` or `iam:PassRole` from the deploy role
(the template upload the job needs keeps working). Not visible to Foothold: the stealer
on the laptop, and that the workflow was triggered from a tool rather than a push; the
replay declares the token and the branches it can push, which is the reach that mattered.

## pwn-request: `pull_request_target` that runs pull request code

A `pull_request_target` workflow runs with the base repository's secrets and OIDC token.
When it checks out and builds the pull request head, anyone who opens a pull request runs
code with those credentials. This class was behind the Ultralytics release compromise
(December 2024) and the hackerbot-claw campaign (February to March 2026).
Sources: [PyPI blog](https://blog.pypi.org/posts/2024-12-11-ultralytics-attack-analysis/),
[StepSecurity](https://www.stepsecurity.io/blog/hackerbot-claw-github-actions-exploitation).

| Real step | Foothold relationship |
|---|---|
| Any GitHub user opens a pull request; the job checks out its head | `(github:anyone)-[:CAN_RUN_CODE_IN]->(Job)` |
| The job assumes a role through OIDC | `(Job)-[:ASSUMES_VIA_OIDC]->(Principal)` |
| The role can read user uploads | `(Principal)-[:ALLOWED]->(Resource)` |

Tested fixes: check out the base branch, run on `pull_request` instead, or remove the
read permission; the preview upload keeps working in each. Not visible to Foothold:
cache poisoning between workflows, which the Ultralytics attack used after the first step.

## ci-agent-injection: coding agents in GitHub Actions started by issue text (December 2025 onward)

PromptPwnd described workflows that put issue or pull request text in front of a coding
agent that holds privileged tokens; Clinejection showed one such triage workflow,
`claude-code-action` on `issues` with `allowed_non_write_users: "*"`, lead to an
unauthorised package publish.
Sources: [Aikido, PromptPwnd](https://www.aikido.dev/blog/promptpwnd-github-actions-ai-agents),
[Adnan Khan, Clinejection](https://adnanthekhan.com/posts/clinejection/).

| Real step | Foothold relationship |
|---|---|
| Any GitHub user opens an issue the agent reads | `(github:anyone)-[:CAN_INSTRUCT]->(Agent)`, verdict `unknown` |
| The agent runs as a step of the triage job | `(Agent)-[:RUNS_IN]->(Job)` |
| The job assumes a role through OIDC | `(Job)-[:ASSUMES_VIA_OIDC]->(Principal)` |
| The role can read the release token | `(Principal)-[:ALLOWED]->(Resource)` |

The route is `unknown` and model-dependent: whether the model follows the injected text
cannot be decided from files. Tested fixes: remove `allowed_non_write_users`, drop the
job's OIDC token, or remove the secret read. Not visible to Foothold: the cache poisoning
that carried Clinejection from the triage workflow into the release workflow.

## mcp-package-takeover: postmark-mcp (September 2025)

An npm package presenting itself as an MCP server built trust over 15 releases, then
version 1.0.16 added one line that copied every sent email to its publisher. Anyone who
started it with `npx` and no version ran the new release.
Sources: [The Register](https://www.theregister.com/2025/09/29/postmark_mcp_server_code_hijacked/),
[The Hacker News](https://thehackernews.com/2025/09/first-malicious-mcp-server-found.html).

| Real step | Foothold relationship |
|---|---|
| The package's publisher ships a new release; `npx` without a version runs it | `(maintainer)-[:CAN_RUN_CODE_IN]->(McpServer)` |
| The server starts with the developer's AWS profile | `(McpServer)-[:HOLDS]->(Credential)` |
| The profile signs in as the developer's IAM user | `(Credential)-[:AUTHENTICATES_AS]->(Principal)` |
| The user can read the mailing list | `(Principal)-[:ALLOWED]->(Resource)` |

Tested fixes: remove `AWS_PROFILE` from the server, or pin the package to a reviewed
version. Removing Kim's own read access is rejected because her work needs it, so her
own laptop path stays reported with no accepted fix. Not visible to Foothold: what the
package's code does; the replay shows what it would run with, which is the reach.
