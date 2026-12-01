# Foothold

**Does this pull request widen who can reach production data, and which fix keeps the deployment working?**

Foothold joins three layers that are usually checked separately into one [Relate](https://relatedb.ai) graph:

- **Identities**: which developer or machine holds which credential (declared, never read from disk).
- **GitHub Actions**: who can run code in which job, and which AWS role each job assumes through OIDC.
- **AWS IAM**: which principal can escalate to which role, using the [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud) technique catalog.

It then finds every path from a foothold (a laptop, an outside contributor, the maintainer of an unpinned action) to a crown-jewel resource, and shows the source file and line behind every hop.

```
F-5b7793 REACHABLE: Any GitHub user reaches acme-prod-customer-data in 4 hops across identity, ci, cloud, data

1. Any GitHub user  --runs code in-->  acme/web:preview.yml#build
   evidence repos/acme-web/.github/workflows/preview.yml:16
     pull_request_target checks out the pull request head
2. acme/web:preview.yml#build  --assumes via OIDC-->  gha-preview
   evidence aws/authz.json:169
     role gha-preview trust policy: ... StringLike token.actions.githubusercontent.com:sub = repo:acme/web:*
3. gha-preview  --escalates to-->  prod-api-exec  [lambda-001: iam:PassRole + lambda:CreateFunction + lambda:InvokeFunction]
4. prod-api-exec  --can read-->  acme-prod-customer-data
```

Status: under active development for the Relate by Neo4j Hackathon 2026. Design: [docs/design.md](docs/design.md).

## Quick start

Requires [uv](https://docs.astral.sh/uv/). No AWS account, GitHub token or API key is needed.

```bash
git clone https://github.com/PDGamerSG/foothold && cd foothold
uv sync
uv run foothold scan fixtures/acme --out scans/acme.rl
uv run foothold why scans/acme.rl F-5b7793
```

`fixtures/acme` is a fictional company: two repos, four workflows, an IAM export and a resource inventory. Every name and account number in it is made up.

## Inspect the graph with Relate

A finished scan is committed at [`stores/acme.rl`](stores/acme.rl), a single-file Relate store. Query it with the `relate` CLI ([install](https://relatedb.ai/docs/get-started/install/)):

```bash
relate --database stores/acme.rl --read-only --mode table \
  "MATCH (f:Finding) RETURN f.key, f.foothold, f.jewel, f.hop_count ORDER BY f.key"
```

```bash
relate --database stores/acme.rl --read-only --mode table \
  "MATCH p = (:Identity {key: 'github:anyone'})-[:CAN_RUN_CODE_IN|ASSUMES_VIA_OIDC|CAN_ESCALATE_TO|ALLOWED]->{1,6}(r:Resource {crown_jewel: true})
   RETURN [n IN nodes(p) | coalesce(n.name, n.key)] AS route"
```

## Commands

| Command | What it does |
|---|---|
| `foothold scan <dir> [--out store.rl]` | Read the inputs, build the graph, find paths, write one Relate store |
| `foothold paths <store> [--to text] [--json]` | List paths, one per foothold and crown jewel |
| `foothold why <store> <finding-id>` | Show every hop with its source evidence |

## Inputs

| File | Contents |
|---|---|
| `foothold.yml` | Repos, crown jewels, intended flows |
| `identities.yml` | Declared identities and the credentials they hold (kind and scope only) |
| `repos/<name>/.github/workflows/*.yml` | GitHub Actions workflows |
| `aws/authz.json` | Output of `aws iam get-account-authorization-details` |
| `aws/resources.json` | Lambda functions with their roles, S3 buckets, secrets |

## Verdicts

Every hop and path is `reachable`, `unknown` or `unreachable`. When Foothold cannot evaluate something exactly (an IAM condition key it does not support, an OIDC subject it cannot pin down), the result is `unknown`. It never guesses.

## License

Apache-2.0. Escalation technique metadata comes from [pathfinding.cloud](https://github.com/DataDog/pathfinding.cloud) (Apache-2.0, Datadog Security Labs); see [NOTICE](NOTICE).
