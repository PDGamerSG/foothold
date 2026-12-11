# Pull request check

Foothold checks a change before it merges in three ways: the GitHub Action on every pull request, a Terraform plan before it is applied, and SARIF results in GitHub code scanning. `foothold diff` is the comparison behind all three.

## Compare two revisions

In a pull request, `foothold diff` compares the inputs before and after a change. Here a change widens `iam:PassRole` on `gha-preview` back to `*`:

```text
$ foothold diff before/ after/ --markdown --fail-on-new      # exits 1
### Foothold: attack path changes

**4 opened**, **0 closed**, 2 changed, 7 unchanged.

| | ID | Foothold | Crown jewel | Verdict | Route |
|---|---|---|---|---|---|
| **opened** | `F-5b7793` | Any GitHub user | acme-prod-customer-data | reachable | Any GitHub user → build → gha-preview → prod-api-exec → acme-prod-customer-data |
| changed | `F-1a552d` | Priya (backend engineer laptop) | acme-prod-customer-data | reachable (routes 1 -> 3; 2 new route(s)) | Priya (backend engineer laptop) → priya-aws-cli → priya → prod-api-exec → acme-prod-customer-data |
...
```

`uv run scripts/demo_diff.sh` reproduces this example: it applies the best tested fix to a copy of the fixture as `before/`, and compares it with the fixture as committed. The change opens four paths and gives Priya two new routes on each of two paths she already had; new routes on an existing path fail the check too, even when the route count stays the same.

## GitHub Action

The repository is also a composite action. On each pull request it compares the Foothold inputs at the base commit and at the head, writes the change to the job summary, keeps one pull request comment up to date, and fails when a path opens or gets stronger (a stronger verdict, or a route the base did not have), or an intended flow breaks. Run `foothold diff before/ after/ --json --markdown-out review.md` to produce both report formats from one comparison locally.

```yaml
name: foothold
on: pull_request
permissions:
  contents: read
  pull-requests: write      # for the comment
  security-events: write    # only with sarif: true
jobs:
  attack-paths:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: PDGamerSG/foothold@<commit-sha>   # pin a full commit SHA
        with:
          input: infra/foothold      # folder with foothold.yml
          sarif: true                # also upload paths to code scanning
          fail-on-scope-loss: true
```

| Input | Default | Meaning |
|---|---|---|
| `input` | `.` | Folder with `foothold.yml`, relative to the repository root |
| `base-ref` | pull request base | Commit to compare against |
| `fail-on-new` | `true` | Fail on new or stronger paths and broken intended flows |
| `fail-on-scope-loss` | `false` | Fail when the head loses part of the scan scope |
| `comment` | `true` | Post or update one pull request comment |
| `report-artifact` | empty | Upload the Markdown and JSON reports as a workflow artifact with this name |
| `suggest-fixes` | `true` | Test fixes for each opened path on the pull request's inputs and put the best tested patch in the comment |
| `token` | `github.token` | Used only to fetch the base commit when the checkout kept no credentials (`persist-credentials: false`); passed to that one `git fetch`, never written to disk |
| `history-store` | empty | A history store in the repository (`foothold history add`). Paths the pull request opens that the history saw closed are named as reopened |
| `store-artifact` | empty | Upload the head commit's Relate store (`foothold.rl`) and its viewer page (`foothold.html`) as an artifact with this name |
| `sarif` | `false` | Upload the head's paths to code scanning |
| `policies` | `false` | Check guardrail policies on the head commit with `foothold check` (built-in, plus `policies:` in `foothold.yml`) and add the result to the comment |
| `policy-files` | empty | Extra policy files, space-separated |
| `policies-fail-on` | `high` | Fail when a policy at or above this severity fails (`high`, `medium`, `low`, `never`) |

The comment draws each opened path (up to five) as a Mermaid diagram, which GitHub renders, and, with `suggest-fixes`, adds the best fix tested on the pull request's own inputs as a `diff` block, or the list of what was tried when no fix keeps every intended flow. `foothold diff <base> <head-folder> --markdown --suggest-fixes` writes the same comment locally.

Outputs: `opened`, `broken-flows`, `report` (path to the Markdown), and `json-report` (path to the JSON). An optional report artifact is uploaded before the regression gate runs, so it remains available when the gate fails. Reports can contain infrastructure names and identifiers. Use workflow artifact access and retention settings appropriate for your inputs. Comments on pull requests from forks are skipped, because their token is read-only. The base commit is not fetched at all when the checkout already has it (`fetch-depth: 0`). Otherwise the action fetches it with `token` for that one command, so a private repository works with `persist-credentials: false` and `contents: read`. This repository runs the action on its own fixture: [`.github/workflows/foothold.yml`](../.github/workflows/foothold.yml).

The report identifies lost scope even when paths disappear. Scope records the loaded identity and AWS sources, AWS inventory kinds, repositories with workflow files, and declared crown-jewel actions. Enable `fail-on-scope-loss` in the action or pass `--fail-on-scope-loss` to `foothold diff` to require review of a narrower scan. Re-scan both inputs when comparing older stores without this metadata. Intentional scope changes can be reviewed using the Markdown or JSON report.

## Check a Terraform plan

Foothold can check a Terraform change before it is applied. `foothold import terraform` reads `terraform show -json` output (a plan or state) and writes the IAM part as `aws/authz.json`. With `--over`, it applies the plan to an existing export: created and updated users, groups, roles and policies replace the entries with the same ARN, and deleted ones are removed. The result is the account the pull request would leave behind.

```bash
terraform plan -out plan.out && terraform show -json plan.out > plan.json
cp -r infra/foothold /tmp/after
uv run foothold import terraform plan.json --account 111122223333 \
  --over infra/foothold/aws/authz.json -o /tmp/after/aws/authz.json
uv run foothold diff infra/foothold /tmp/after --markdown --fail-on-new
```

Terraform does not know some values until apply, such as the ARN of a policy created in the same plan. Foothold works those out from the configuration's references and the planned names. A policy document that is still unknown is left out and listed as a note, never guessed. Each converted entry keeps its `TerraformAddress`, so evidence lines in `authz.json` lead back to the resource.

Resources that run as a role go to `aws/resources.json` beside it: Lambda functions, EC2 instances and launch templates (through their instance profile), Glue dev endpoints, SageMaker notebook instances, CloudFormation stacks with a service role, CodeBuild projects, Step Functions state machines, App Runner services, Batch job definitions and enabled job queues, Bedrock AgentCore code interpreters, runtimes and browsers, and Cognito identity pools. CodeDeploy deployment groups are not read from Terraform, because their targets are chosen by instance tags at deploy time; use `foothold import aws` for them. With `--over`, they replace the base inventory's items with the same ARN, kind by kind. An instance ID AWS has not assigned yet gets a stand-in ARN, listed in the notes.

## GitHub code scanning

`foothold paths <store> --sarif foothold.sarif` writes one SARIF result per path. Each result points at the line the best tested fix changes (or the first hop with a source line), and carries the whole route as a code flow, one step per hop, so the Security tab can walk it. `--uri-base` prefixes file paths when the Foothold inputs live in a subfolder of the repository.

```bash
uv run foothold paths stores/acme.rl --sarif foothold.sarif --uri-base fixtures/acme/
```

The output validates against the OASIS SARIF 2.1.0 schema. Paths with an undecided hop use a separate warning rule (`FH002`), so they can be filtered apart from confirmed ones (`FH001`).
