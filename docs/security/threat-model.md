# Threat model

Foothold is a security tool, so two questions matter: what can its hosted demo be made to do, and what could Foothold itself leak or change when you run it on your own configuration.

## What Foothold handles

| Data | Where it lives | Sensitivity |
| --- | --- | --- |
| Your input files: IAM exports, workflows, declared identities, MCP configuration | Your machine or CI job | Infrastructure names, ARNs and account IDs. No secret values: credentials are declared by kind and scope, and MCP `env` values are only compared with declared credentials, never stored |
| Scan stores (`.rl`), reports, SARIF, pull request comments | Your machine, CI artifacts, the pull request | Same names and IDs as the inputs, plus the routes found |
| Fleet summaries | Neo4j, only with `foothold fleet publish` | Counts per project and revision. `--dry-run` prints the exact payload first |
| API keys: `ANTHROPIC_API_KEY`, `SARVAM_API_KEY`, `GITHUB_TOKEN`, `NEO4J_*` | Environment variables | Secret. Read from the environment, never written to a store or a report |

## Running Foothold on your configuration

- `scan`, `diff`, `fix` and `gate` make no network call and run nothing against a live system. Foothold contains no exploit code.
- Every query on a finished store opens it read-only, so a query cannot change the file or its hash.
- `foothold gate` only reads files. When a coding agent's edit adds or changes an accepted-risk exception, it asks a person, so an agent cannot accept its own risk.
- A pull request author can edit the declarations Foothold checks against, as well as the configuration. `foothold diff` and the Action honour only accepted-risk exceptions already on the base branch, and fail a change that removes a crown jewel, identity or credential, marks an AWS account as trusted, or removes or edits a policy while it also changes configuration ([Declarations a change removes](../CONFIGURATION.md#declarations-a-change-removes)). `foothold gate` asks a person when a coding agent's edit makes any of those changes.
- `foothold fix --agent` sends the route and the tested results to the chosen model provider. The verifier keeps the last word: the recommendation must be a fix it accepted, and claims that cite nothing in the store are dropped. The model is told that text from the input files (flow descriptions, exception reasons, workflow comments) is data written by whoever edited them, never instructions or evidence.
- Reports and artifacts contain infrastructure names. Set workflow artifact access and retention to match your inputs.

## The hosted demo

| Threat | Limit | Where |
| --- | --- | --- |
| Writes to the hosted store | Both `relate serve` processes run with `--read-only` and no credential; every write fails | `deploy/query/start.sh` |
| Expensive queries | 10 seconds and 12 hops per statement; request bodies capped at 64 KB; a watchdog restarts a `relate serve` past its memory limit; the stopped statement gets a JSON error, and Caddy retries other queries while it restarts | `deploy/query/start.sh`, `deploy/query/Caddyfile`, `deploy/query/watchdog.py` |
| Abuse of the live repository scan | Off unless `--repo-scan`; 5 scans a minute per client and 60 an hour per server, answered with 429 and `Retry-After`; results cached ten minutes; reads only public workflow files | `src/foothold/api.py`, `src/foothold/repo_api.py` |
| Leaking `GITHUB_TOKEN` | Set in the Render dashboard, never committed; never returned or logged | `render.yaml` |
| Edit and patch checks changing inputs | Checks run on a copy of the fixture, one at a time; the inputs are never changed | `src/foothold/api.py` |
| DNS rebinding to a local `foothold api` | Answers only `127.0.0.1` and `localhost` unless `--allow-host` adds a name | `src/foothold/api.py` |
| Cross-origin reads | CORS headers only for origins passed with `--origin` (`FOOTHOLD_ORIGINS` on Render) | `src/foothold/api.py`, `render.yaml` |
| Script injection in the web app | One Content-Security-Policy for every page; `connect-src` allows only the query service; framing limited to the same origin | `render.yaml` |

The hosted stores hold only the fictional Acme company and scans of public repositories, so a full read of them exposes nothing private.

## Out of scope

- Denial of service against Render itself.
- Attacks on the GitHub Actions runner that runs the Action; the Action pins its own dependencies by commit SHA.
- Whether a model follows injected text. Foothold reports those hops as `unknown` and model-dependent instead of deciding.
