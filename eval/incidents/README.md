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

## oidc-trust-no-subject: UNC6426's GitHub-to-AWS trust with no `sub` condition (2025 to 2026)

The same UNC6426 chain, seen from the AWS trust policy. The CSA note says the role's
trust policy named the GitHub OIDC provider "but lacked an adequately scoped `sub`
condition"; a policy that checks only `aud` accepts a token from a workflow in any
GitHub repository. The role (reported as `Github-Actions-CloudFormation`) could create
CloudFormation stacks, and the actor deployed a stack with `CAPABILITY_NAMED_IAM` whose
only resource was a new role with `AdministratorAccess`, reaching full AWS admin in
under 72 hours from the stolen token.
Sources: [The Hacker News](https://thehackernews.com/2026/03/unc6426-exploits-nx-npm-supply-chain.html),
[CSA research note](https://labs.cloudsecurityalliance.org/research/csa-research-note-oidc-trust-chain-abuse-cloud-takeover-2026/).

The AWS side is a reconstruction from those public reports, not the victim's files: the
reports give no policy JSON. Every name here is fictional. The trust checks `aud` only;
the deploy role can pass one CloudFormation service role, `example-cfn-service`, which
holds the IAM permissions the stack used (the CSA note says the role lacked
`iam:CreateRole` itself and the stack ran with CloudFormation's own service role; the
`iam:PassRole` grant that makes that possible is our assumption). Two footholds reach
the customer exports:

| Real step | Foothold relationship |
|---|---|
| Any GitHub user runs a workflow in a repository they own and presents its OIDC token | `(github:anyone)-[:ASSUMES_VIA_OIDC]->(Principal)` (trust scout TR-001) |
| Or: the stolen token pushes to the org's own deploy repository | `(Identity)-[:HOLDS]->(Credential)-[:CAN_RUN_CODE_IN]->(Job)-[:ASSUMES_VIA_OIDC]->(Principal)` |
| `cloudformation:CreateStack` with `iam:PassRole` on the stack service role | `(Principal)-[:CAN_ESCALATE_TO {technique: cloudformation-001}]->(Principal)` |
| The stack service role can attach any managed policy to any role | `(Principal)-[:CAN_ESCALATE_TO {technique: iam-009}]->(Account administrator)` |
| The administrator reads customer exports | `(Principal)-[:ALLOWED]->(Resource)` |

Tested fixes, for the route from any GitHub user: pinning the trust's `sub` to
`repo:example/platform:environment:production`, the subject of the intended deploy job,
is accepted. Removing `cloudformation:CreateStack` or `iam:PassRole` from the deploy
role, or `iam:AttachRolePolicy` from the service role, also closes the route but is
rejected because it breaks the deploy flows. The route from the stolen token stays
reported with no accepted fix: the token can push to the branch the pinned subject
trusts, so only a change to the service role closes it, such as a permissions boundary
on the roles stacks create or an `iam:PolicyARN` condition on `iam:AttachRolePolicy`.
Foothold has no template for those and could not verify them (see below), so it
proposes none. Not visible to Foothold: the stealer, the Nord Stream secret extraction
that The Hacker News reports, and a stack creating a brand-new role and assuming it
(the catalog has no `iam:CreateRole` technique). The admin hop rests on the service
role being able to attach `AdministratorAccess` to itself, the same permission the
stack used.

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
