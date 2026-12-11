# HTTP API

The hosted copy runs at `https://foothold-query.onrender.com/api/v1` on the committed Acme store. The same server also answers Foothold's MCP tools; see [AI agents](../agents.md#connect-agents-to-a-scan).

`foothold api` answers the same questions as the CLI over HTTP, as JSON, from one scan store opened read-only (needs `uv sync --extra api`, which includes the MCP package). Every endpoint runs a fixed, bounded query; there is no raw Cypher endpoint (use `foothold serve --http` for that). The store never changes while the server runs, so GET answers carry a strong `ETag` and are cached.

```bash
uv run foothold api stores/acme.rl --history stores/acme-history.rl --port 8000
curl -s localhost:8000/api/v1/paths?verdict=reachable
curl -s localhost:8000/api/v1/paths/F-5b7793          # every hop with file and line evidence
curl -s localhost:8000/api/v1/openapi.json             # OpenAPI 3.1 description
```

| Endpoint | Answers |
|---|---|
| `GET /api/v1` | Version, store SHA-256 and every endpoint |
| `GET /api/v1/scan` | Scan metadata, scope and counts (findings by verdict, footholds, crown jewels, fixes tested) |
| `GET /api/v1/paths?to=&verdict=` | Attack paths, one per foothold and crown jewel |
| `GET /api/v1/paths/{id}` | Every hop of one path: verdict, ATT&CK technique, file, line and excerpt |
| `GET /api/v1/paths/{id}/fixes` | Fixes tested on a copy of the inputs: what each closes and breaks, and its patch |
| `GET /api/v1/choke-points?limit=&by=nodes\|edges` | Nodes or single facts that the most routes pass through |
| `GET /api/v1/blast-radius?node=` | Everything one identity, credential, job or role reaches |
| `GET /api/v1/who-can-reach?jewel=` | Everything with a route to one crown jewel |
| `GET /api/v1/plan` | The verified remediation plan, with its combined patch |
| `GET /api/v1/graph` | Every node and relationship on a route, by layer |
| `GET /api/v1/report` | Everything the offline viewer shows, as one document |
| `GET /api/v1/queries`, `GET /api/v1/queries/{name}?param=` | The named Cypher queries, each with a ready-to-run example URL, and their results |
| `GET /api/v1/access-review?format=json\|csv\|markdown` | The access review from `foothold reach --all` |
| `GET /api/v1/history`, `GET /api/v1/history/{id}` | Open paths per revision; when one path was first seen, closed and reopened (with `--history`) |
| `GET /api/v1/inputs`, `GET /api/v1/inputs/{path}` | The input files the scan reads, and one file's text (with `--input`) |
| `POST /api/v1/check-edit` | `{"file_path", "new_content"}` or `{"file_path", "old_string", "new_string"}`: would this edit open a path or break an intended flow? (with `--input`) |
| `POST /api/v1/check-patch` | `{"patch"}`: a unified diff with `a/` and `b/` prefixes, paths relative to the input folder. Which paths it opens, strengthens and closes, and which flows it breaks (with `--input`) |
| `GET /api/v1/repos`, `POST /api/v1/scan-repo` | `{"repo": "owner/name"}`: scan the workflows of one public GitHub repository (with `--repo-scan`; see below) |

**Checking a change over HTTP.** Started with `--input`, the API checks a proposed edit or patch the way `foothold gate` checks a coding agent's edit: it applies the change to a copy of the inputs, scans both and compares them. The inputs are never changed, and checks run one at a time (a busy server answers 503). The decision is `deny` (opens or strengthens a path, or breaks an intended flow), `ask` (changes accepted-risk exceptions, or leaves inputs the scan cannot read) or `none`, with every path the change opens, strengthens or closes:

```bash
uv run foothold api stores/acme.rl --input fixtures/acme --port 8000
curl -s localhost:8000/api/v1/plan | jq -r .patch > plan.patch
jq -Rs '{patch: .}' plan.patch | curl -s localhost:8000/api/v1/check-patch \
  -H 'Content-Type: application/json' -d @- | jq '{decision, closed: [.closed[].id]}'
```

**Foothold's MCP tools over HTTP.** The same server answers MCP (streamable HTTP, stateless) at `/foothold/mcp` with the tools of `foothold mcp`, except `run_cypher`, whose query is not bounded. With `--input`, `check_edit` takes only paths relative to the input folder:

```bash
claude mcp add --transport http foothold-local http://127.0.0.1:8000/foothold/mcp
```

**Scanning a public repository.** With `--repo-scan`, `POST /api/v1/scan-repo` fetches one public repository's `.github/workflows` from api.github.com and scans them; `GET /api/v1/repos` lists the repositories passed with `--featured-repo` (or `FOOTHOLD_FEATURED_REPOS`). This is the only part of `foothold api` that uses the network, so it is off by default. It reads only public workflow files and reports configured reachability with file and line evidence; it runs nothing against the repository. Each client may start 5 scans a minute and the server 60 an hour (429 with `Retry-After` past that), results are cached for ten minutes per repository, and scans run one at a time with the edit checks. An optional `GITHUB_TOKEN` in the server's environment raises GitHub's rate limit; it is never returned or logged.

Errors are JSON (`{"error": {"code": "not_found", "message": "..."}}`) with a 4xx status. Browsers on other origins get CORS headers only for the origins passed with `--origin`. The server answers only the Host names `127.0.0.1` and `localhost` unless `--allow-host` adds more, so a web page cannot reach a local server through DNS rebinding.
