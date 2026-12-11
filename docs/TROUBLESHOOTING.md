# Troubleshooting

| Problem | Cause | Fix |
| --- | --- | --- |
| `uv: command not found` | uv is not installed | Install it from [docs.astral.sh/uv](https://docs.astral.sh/uv/), then run `uv sync` again |
| `the MCP server needs the optional extra: uv sync --extra mcp` | Optional extras are not installed by `uv sync` | Run `uv sync --extra mcp`, `--extra api`, `--extra agent` or `--extra fleet` for the command you need, or `uv sync --all-extras` |
| `no store at ... (run foothold scan first)` | The store path does not exist | Run `uv run foothold scan <input-dir> --out <store>.rl` first, or use the committed `stores/acme.rl` |
| `tests/test_committed_store.py` fails | `stores/acme.rl` no longer matches what the current code builds from `fixtures/acme` | Run `uv run scripts/refresh_store.sh` and commit `stores/acme.rl` |
| A hop or route is `unknown` | Foothold met something it cannot evaluate exactly: an unsupported IAM condition key, an environment with required reviewers, a missing `aws/resources.json` key, a cloud role in `foothold repo` | Read the scan notes and the hop's evidence. Add the missing input (for example the resource inventory), or declare the fact in `foothold.yml`. See [Configuration](CONFIGURATION.md) |
| A technique is listed as "not checked" | Its resource kind is missing from `aws/resources.json` | Add the key, even as an empty list once collected. See [AWS resources](CONFIGURATION.md#aws-resources) |
| A time condition gives a different answer later | Time conditions are evaluated at scan time | Set `as_of` in `foothold.yml`. See [Fixed scan time](CONFIGURATION.md#fixed-scan-time) |
| The pull request check fails on an exception | The exception expired, or the route changed since it was approved | Renew or remove the exception in `foothold.yml`. See [Accepted risk](CONFIGURATION.md#accepted-risk) |
| The Action posts no comment | The pull request comes from a fork, whose token is read-only | Expected. The job summary still has the report |
| The Action cannot fetch the base commit in a private repository | The checkout dropped its credentials | Keep the checkout's credentials for private repositories (see [GitHub Action](pull-request-check.md#github-action)) |
| `foothold gate --agent cursor` or `--agent copilot` refuses to run | Their edit-tool arguments are not documented | Use Claude Code, Codex or Gemini CLI |
| `foothold gate` asks the user instead of deciding | The edited inputs cannot be scanned, for example invalid JSON | Fix the file; the gate decides once the inputs scan |
| `foothold repo` or `POST /api/v1/scan-repo` is rate-limited | GitHub's unauthenticated limit, or the hosted service's 5 scans a minute per client and 60 an hour | Set `GITHUB_TOKEN` (a fine-grained token with no permissions is enough), or wait for `Retry-After` |
| `foothold api` answers 503 | A check is already running; checks run one at a time | Retry after it finishes |
| `foothold api` refuses requests by Host name | It answers only `127.0.0.1` and `localhost` by default | Add the host with `--allow-host` |
| A browser on another origin gets no CORS headers | Only origins passed with `--origin` get them | Start `foothold api` with `--origin https://your.site` |
| A dashboard panel shows the committed scan instead of a live answer | The hosted query service is asleep, restarting or out of memory | Reload after a minute. The dashboard keeps working on the committed data |
| A hosted Cypher statement is stopped | It ran past 10 seconds, 12 hops, or the memory limit | Add a `LIMIT`, bound the path length, or run it locally with `foothold query` |
| `scripts/verify.sh` stops at the Docker step | Docker is not installed or not running | Start Docker, or run `SKIP_DOCKER=1 scripts/verify.sh` |
| `scripts/verify.sh` stops at "Published results reproduce" | The committed store or site data is stale | Run `uv run scripts/refresh_store.sh` and `uv run python scripts/export_site_data.py`, then commit the changes |
| `npm ci` fails in `web/` | Node older than 24 | Use Node 24, the version CI and Render use |
| `foothold fleet` says to check `NEO4J_USERNAME` and `NEO4J_PASSWORD` | Wrong credentials | Set the Aura credentials; `NEO4J_DATABASE` defaults to `neo4j` |
