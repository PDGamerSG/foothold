# Configuration

Foothold reads a folder of input files. Nothing is read from a live account or a laptop: identities are declared, IAM and resources come from saved exports. This page lists every input file, then the environment variables.

`fixtures/acme` is a complete example of every input. Every name and account number in it is made up.

## Input files

| File | Contents |
|---|---|
| `foothold.yml` | Repos, crown jewels, intended flows |
| `identities.yml` | Declared identities and the credentials they hold (kind and scope only) |
| `repos/<name>/.github/workflows/*.yml` | GitHub Actions workflows |
| `aws/authz.json` | Output of `aws iam get-account-authorization-details` |
| `aws/resources.json` | Resources that run as a role (see below), S3 buckets, secrets |
| `repos/<name>/.mcp.json` and other agent configs | MCP servers that coding agents start (see [AI agents](agents.md#agent-configuration-in-the-graph)) |
| `aws/resource-policies.json` (optional) | S3 bucket and Secrets Manager resource policies, by resource ARN (see below) |
| `aws/scps.json` (optional) | Service control policies that apply to the account, outermost first (see below) |

## Resource policies

Who can read a bucket or a secret also depends on its own policy. `aws/resource-policies.json` maps a resource ARN to its policy document; `foothold import aws` writes it from saved `aws s3api get-bucket-policy` and `aws secretsmanager get-resource-policy` output (`--policies-out`, default next to `-o`). For a bucket policy, which carries no bucket name, the bucket is read from the statements' `Resource`.

Inside one account the evaluation follows [AWS's rules](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic_policy-eval-denyallow.html): access is allowed when the identity policy or the resource policy allows it and no policy denies it. A grant that names a role ARN is still limited by the role's permissions boundary; one that names a user ARN or a role session ARN is not. Each `ALLOWED` edge records `granted_by` (`identity policy`, `resource policy` or both) and cites the statements on either side. A `Deny` in a bucket policy removes the edge; an unsupported condition key makes it `unknown`; principals of other accounts are listed in the scan notes, not modelled. The fix template "Remove `<principal>` from the bucket policy statement" edits the resource policy and is verified like every other fix.

## Service control policies

`aws/scps.json` lists the organization's service control policies that apply to the scanned account, outermost first: the root, each organizational unit on the path, then the account. Each entry is a level, `{"target": "Root r-ab12", "policies": [...]}`, and each policy is a policy document or the saved output of `aws organizations describe-policy --policy-id p-…` as is (its `Policy.Content` string is parsed). Include `FullAWSAccess` where it is attached; a level with no Allow for an action blocks it, as in AWS.

As in [AWS's SCP evaluation](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps_evaluation.html), an action must be allowed at every level and denied at none. The filter applies to every principal of the account, on top of identity policies, permissions boundaries and resource-policy grants, and to what the account administrator node can read. An SCP that denies `iam:PassRole` for every role but `lambda-preview-exec` removes the Acme preview path; an allow-list without `lambda:*` removes the Lambda escalation techniques. SCPs do not restrict an organization's management account or service-linked roles; Foothold does not tell those apart and says so in the scan notes. A deleted `scps.json` is lost scan scope, so `diff --fail-on-scope-loss` reports it.

## Accepted risk

Some paths are known and accepted for a while: access the business needs and has reviewed. Declare them as exceptions in `foothold.yml`:

```yaml
exceptions:
  - finding: F-1df10a
    reason: Lena's data work needs these reads; her laptop has disk encryption and device management.
    approved_by: data-platform-leads
    expires: "2027-06-30"
```

- While an exception is active (on or before `expires`, judged on `as_of` when set, otherwise today) and is already on the base branch, `foothold diff --fail-on-new`, the Action and `foothold gate` do not fail for that finding. The report lists it as "accepted until DATE (reason)", `why` and the viewer show it, and SARIF marks the result as suppressed (`accepted`), so code scanning shows it as dismissed.
- An expired exception fails the check with "exception for F-… expired on DATE", even when nothing else changed, until someone renews or removes it.
- An exception stays tied to the route it was approved for. When the best route between the same foothold and crown jewel changes, the report says "the route changed since the exception was approved" and the check fails.
- An exception whose finding is not in the scan is listed as unused.
- A change cannot accept its own risk. `foothold diff` and the Action honour only exceptions already on the base side, on the base side's terms. An exception a change adds or renews is listed for the reviewer and takes effect once it is on the base branch; one it removes stops applying at once. To accept a path a change opens, merge the exception on its own first, where the reviewers of `foothold.yml` see it.
- `foothold gate` honours only the exceptions already in the inputs, and asks a person when a coding agent's edit adds or changes one, so an agent cannot accept its own risk.

The store records each one as `(:Exception {reason, approved_by, expires, state})-[:ACCEPTS {signature}]->(:Finding)`.

## Declarations a change removes

Crown jewels, intended flows, `trusted_accounts` and `policies` in `foothold.yml` and the identities in `identities.yml` are declarations: what Foothold checks the configuration against. Removing a crown jewel or an identity makes routes disappear, marking an AWS account as trusted takes it out of the outsider policies, and removing or editing a policy can silence a guardrail, all without changing any access. So `foothold diff` compares the declarations on both sides of a change:

- Every crown jewel, intended flow, identity, credential, trusted account or policy the change adds, removes or edits is listed under "Declarations changed by this change".
- A path that closes only because its crown jewel or its foothold's identity was removed is shown as "closed by a declaration, not by a fix; access may be unchanged".
- Removing a crown jewel, identity or credential, marking an AWS account as trusted, or removing or editing a policy in the same change as a configuration change (workflows, IAM exports, agent settings) fails `--fail-on-new` and the Action. The routes it hides could be the ones the change opens, so the removal has to land on its own.
- `foothold gate` asks a person when a coding agent's edit makes any of those changes, or adds, removes or edits an intended flow or a trusted account.

## Other accounts you run

A role whose trust policy names another AWS account lets that account in without any of your workflows, so the scan adds the account as a foothold (rule TR-003 in the [command-line guide](cli.md#who-a-trust-policy-lets-in-by-itself)). List your organization's own other accounts in `foothold.yml` so they are not treated as outsiders; each is 12 digits:

```yaml
trusted_accounts:
  - "444455556666"
```

## GitHub OIDC subject format

Repositories created, renamed or transferred on github.com after 2026-07-15, and older ones that opted in, present an immutable OIDC subject, `repo:OWNER@OWNER-ID/REPO@REPO-ID:ref:refs/heads/main` instead of `repo:OWNER/REPO:ref:refs/heads/main`. A trust policy written for one format does not match the other. Declare the format per repo in `foothold.yml`:

```yaml
repos:
  - full_name: acme/web
    path: repos/acme-web
    oidc_subject: immutable     # legacy (default) or immutable
    owner_id: 123456            # numeric IDs, required for immutable
    repo_id: 456789             # (gh api repos/acme/web --jq '.owner.id, .id')
```

With `immutable`, every subject Foothold builds for the repo's jobs (branch, pull request and environment) carries both IDs, and the trust-policy check runs against that subject. A wildcard pattern such as `repo:acme*` matches either format, exactly as AWS would.

## Deployment environments

Environment protection rules are repository settings, not files, so declare them in `foothold.yml` next to the repo:

```yaml
repos:
  - full_name: acme/api
    path: repos/acme-api
    environments:
      production:
        reviewers: [release-managers]   # required reviewers
        branches: [main]                # deployment branch policy
```

A branch policy stops runs from other refs, including every `pull_request` run. Required reviewers make the hop `unknown`, because Foothold cannot predict an approval. Without a declaration, an environment protects nothing.

## Self-hosted runners

A job on a self-hosted runner runs on a machine that keeps its own credentials. Declare the runner on the machine's identity, and Foothold links every job whose `runs-on` labels it has to that machine:

```yaml
identities:
  - id: build-box
    kind: machine
    name: Self-hosted build box
    runner:
      labels: [linux, build]      # self-hosted is implied
      repos: [acme/api]           # optional; default: every repo in foothold.yml
    credentials:
      - id: box-keys
        kind: aws-access-key
        authenticates_as: arn:aws:iam::111122223333:user/ci-legacy
```

On a public repo, a `pull_request` job on that runner lets any GitHub user run code on the machine. A job on a self-hosted runner that no identity declares is listed in the scan notes.

## AWS resources

Some escalations act through a resource that already exists: change a Lambda
function's code, send a command to an instance, update a CloudFormation stack. The
attacker then acts as the role that resource runs as. List those resources in
`aws/resources.json`, one key per kind:

| Key | Techniques | Role field |
|---|---|---|
| `lambda_functions` | `lambda-003` to `lambda-005` | `role` |
| `ec2_instances` | `ec2-002`, `ssm-001`, `ssm-002`, `ec2instanceconnect-003` | `instance_profile` (name or ARN) or `role` |
| `ec2_launch_templates` | `ec2-005` | `instance_profile` or `role` |
| `glue_dev_endpoints` | `glue-002` | `role` |
| `sagemaker_notebooks` | `sagemaker-004`, `sagemaker-005` | `role` |
| `cloudformation_stacks` | `cloudformation-002` | `role` |
| `codebuild_projects` | `codebuild-002`, `codebuild-003` | `role` |
| `state_machines` | `stepfunctions-002` | `role` |
| `ecs_tasks` | `ecs-006` | `role` (the task role) |
| `apprunner_services` | `apprunner-002` | `role` (the instance role) |
| `batch_job_definitions` | `batch-002` | `role` (the job role) |
| `codedeploy_deployment_groups` | `codedeploy-001` | `instance_profile` or `role` of the instances it deploys to |
| `bedrock_code_interpreters` | `bedrock-002` | `role` (the execution role) |
| `bedrock_agent_runtimes` | `bedrock-004` | `role` |
| `bedrock_browsers` | `bedrock-007` | `role` (the execution role) |
| `cognito_identity_pools` | `cognitoidentity-001` | none: the technique binds a role of the attacker's choosing |

Every item needs an `arn`; `name` is optional. An instance profile is resolved to its
role through `InstanceProfileList` in `authz.json`.

Two kinds act on more than one resource. `batch:SubmitJob` must be allowed on the job
definition and on an enabled job queue, listed under `batch_job_queues` (items with an
`arn`); without that key the hop is `unknown`. A CodeDeploy deployment also registers
a revision of the group's `application` and reads its `deployment_config` (default
`CodeDeployDefault.OneAtATime`), so those actions are checked on those ARNs.

```json
{
  "ec2_instances": [
    {
      "arn": "arn:aws:ec2:us-east-1:111122223333:instance/i-0abc",
      "name": "web",
      "instance_profile": "web-profile",
      "ssm_managed": true
    }
  ],
  "glue_dev_endpoints": []
}
```

A key that is missing means "not collected": its techniques are listed as not
checked in the scan notes. An empty list means "collected, none found". A few
techniques depend on a fact IAM cannot show. Set it on the item when you know it:

| Field | Techniques | Meaning |
|---|---|---|
| `ssm_managed` | `ssm-001`, `ssm-002` | The SSM agent on the instance is registered |
| `ssh_open` | `ec2instanceconnect-003` | The attacker can reach the instance over SSH |
| `exec_enabled` | `ecs-006` | ECS Exec is enabled on the task |
| `iam_inbound_auth` | `bedrock-004` | The runtime accepts IAM-signed calls (no JWT authorizer) |
| `allow_unauthenticated` | `cognitoidentity-001` | The identity pool allows unauthenticated identities |

`true` keeps the path, `false` drops it, and a missing field makes it `unknown`.

### From the AWS CLI

`foothold import aws` writes these keys from the output of read-only AWS CLI
commands. Foothold does not call AWS: run the commands with your own credentials and
pass the saved files in any order. Each file is recognised by its keys.

```bash
aws lambda list-functions > functions.json
aws ec2 describe-instances > instances.json
aws ssm describe-instance-information > ssm.json
aws cloudformation describe-stacks > stacks.json
aws glue get-dev-endpoints > glue.json
aws ec2 describe-launch-template-versions --versions '$Default' > templates.json
aws s3api list-buckets > buckets.json
aws secretsmanager list-secrets > secrets.json
aws resourcegroupstaggingapi get-resources > tags.json
aws codebuild batch-get-projects --names $(aws codebuild list-projects --query projects --output text) > codebuild.json
aws batch describe-job-definitions --status ACTIVE > jobdefs.json
aws batch describe-job-queues > queues.json
foothold import aws *.json --account 111122223333 -o aws/resources.json
```

SageMaker notebooks, Step Functions state machines and App Runner services need the
`describe-` command for each one, because the `list-` commands leave out the role.
Bedrock AgentCore needs `aws bedrock-agentcore-control get-code-interpreter`,
`get-agent-runtime` or `get-browser` for each resource, and identity pools need
`aws cognito-identity describe-identity-pool` for each pool. For CodeDeploy, save
`aws deploy batch-get-deployment-groups` together with `aws ec2 describe-instances`:
each EC2 deployment group is matched to the instances its tag filters and Auto
Scaling groups select, and gets one item per instance profile. ECS tasks need both
`aws ecs describe-tasks` and `aws ecs describe-task-definition` for each definition
they use: a task runs as the task role its definition names, unless the task overrides
it, and `enableExecuteCommand` becomes `exec_enabled`. With
`describe-instance-information`, `ssm_managed` is set on every imported instance;
without it, SSM techniques on those instances stay `unknown`. Kinds in the input
replace the same keys in the output file; other keys are kept.

A launch template takes the instance profile of its default version.
`describe-launch-templates` has no profile, so use the `describe-launch-template-versions`
command above. Buckets and secrets get their tags from `list-secrets` and from
`get-resources`, matched by ARN. `list-secrets` gives each secret's full ARN, with the
six-character suffix AWS adds; a crown jewel must use that same ARN to name the secret.

Every hop and path is `reachable`, `unknown` or `unreachable`. When Foothold cannot evaluate something exactly (an IAM condition key it does not support, an OIDC subject it cannot pin down), the result is `unknown`. It never guesses.

## Fixed scan time

Time conditions (`aws:CurrentTime`, `aws:EpochTime`, `aws:TokenIssueTime`) are evaluated at the time of the scan. Set `as_of` in `foothold.yml` to evaluate them at a fixed moment instead, so a scan of the same input gives the same answer later:

```yaml
as_of: "2026-12-01T00:00:00Z"
```

## Environment variables

`scan`, `diff`, `fix`, `gate`, `view` and `query` need no environment variable. The ones below switch on optional parts. [`.env.example`](../.env.example) lists them with safe defaults; copy it to `.env` only for the features you use.

| Variable | Default | Read by | What it does |
|---|---|---|---|
| `GITHUB_TOKEN` | none | `foothold repo`, `foothold api --repo-scan` (`src/foothold/cli.py`), `scripts/export_repos.py` | Raises GitHub's rate limit for public workflow files. A fine-grained token with no permissions is enough. Never returned or logged |
| `FOOTHOLD_FEATURED_REPOS` | none | `foothold api --repo-scan` | Space-separated `owner/name` list that `GET /api/v1/repos` returns, same as `--featured-repo` |
| `ANTHROPIC_API_KEY` | none | `foothold fix --agent` (`--provider claude`) | Lets Claude choose between tested fixes. Needs `uv sync --extra agent` |
| `SARVAM_API_KEY` | none | `foothold fix --agent --provider sarvam` (`src/foothold/agent.py`); `foothold meetings transcribe`, `foothold speak` and the API's `/speak` (`src/foothold/sarvam.py`) | Same, on a Sarvam model; speech-to-text for call recordings; reading answers aloud. Without it `/speak/languages` answers `available: false` |
| `SARVAM_STT_MODEL`, `SARVAM_TTS_MODEL`, `SARVAM_TTS_SPEAKER` | `saaras:v3`, `bulbul:v3`, `shubh` | `src/foothold/sarvam.py` | Sarvam models and voice |
| `NEO4J_URI` | none | `foothold fleet` (`src/foothold/fleet.py`) | Aura `neo4j+s://` URI for fleet summaries. Needs `uv sync --extra fleet` |
| `NEO4J_USERNAME`, `NEO4J_PASSWORD` | none | `foothold fleet` | Credentials for that database. Read-only is enough for `fleet list` and `fleet page` |
| `NEO4J_DATABASE` | `neo4j` | `foothold fleet` | Database name |
| `DO_NOT_TRACK` | set to `1` | `foothold serve`, `foothold mcp`, `foothold api` (`src/foothold/cli.py`) | Foothold sets it itself before it starts Relate, so Relate sends no telemetry |

The hosted demo reads a few more, set in `render.yaml`:

| Variable | Default | Read by | What it does |
|---|---|---|---|
| `FOOTHOLD_ORIGINS` | `https://foothold-demo.onrender.com` | `deploy/query/start.sh` | Browser origins the hosted APIs answer with CORS headers |
| `FOOTHOLD_HOSTS` | `foothold-query.onrender.com` | `deploy/query/start.sh` | Host names `foothold api` answers |
| `FOOTHOLD_STORE`, `FOOTHOLD_HISTORY`, `FOOTHOLD_REPOS_STORE`, `FOOTHOLD_INPUT` | files under `/srv/foothold` | `deploy/query/start.sh` | The stores and the input folder the container serves |
| `FOOTHOLD_RELATE_MAX_MB`, `FOOTHOLD_RELATE_TOTAL_MB` | `160`, `224` | `deploy/query/watchdog.py` | Memory limits at which the watchdog restarts a `relate serve` |
| `FOOTHOLD_QUERY_URL` | `https://foothold-query.onrender.com` | `scripts/build_site.sh` | The query endpoint the static pages call |
| `NODE_VERSION` | `24` | Render static build | Node version for the web app build |
| `RENDER_DEPLOY_HOOK` | none | `.github/workflows/fleet.yml` (repository secret) | Rebuilds the demo site after fleet summaries are published |
