# Deployment

The live demo runs on Render from the Blueprint in `render.yaml`. Both services hold only the fictional Acme fixture and the scans of public repositories.

| Service | Type | What it serves | Rebuilds when |
| --- | --- | --- | --- |
| `foothold-demo` | Static site | The web app at `/`, the offline viewer at `/report.html`, the live query page at `/query.html`, and `/fleet.html` when the build has Neo4j credentials | A push to `main` changes `src/`, `stores/`, `web/`, `scripts/build_site.sh`, `scripts/export_site_data.py`, `pyproject.toml` or `render.yaml` |
| `foothold-query` | Docker, plan `0.5c-512mb` | `relate serve --read-only` on `stores/acme.rl` (HTTP Query API and MCP at `/mcp`), the same on `stores/repos.rl` under `/repos`, and `foothold api` at `/api/v1` and `/foothold/mcp` | A push to `main` changes `deploy/query/`, the stores, `fixtures/acme/`, `src/`, `pyproject.toml`, `uv.lock`, `.dockerignore` or `render.yaml` |

## Static site

The build command is `python3 -m pip install '.[fleet]' && scripts/build_site.sh site`. The script writes the offline viewer from `stores/acme.rl` and `stores/acme-history.rl`, builds the web app with npm (Render's `NODE_VERSION` is `24`), and writes the fleet page when `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD` are set (read-only credentials are enough). Run it locally the same way to preview the site:

```bash
scripts/build_site.sh site
```

Every path is rewritten to `/index.html` after existing files, so deep links such as `/explore` reach the web app. Every page gets the same Content-Security-Policy, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and `X-Frame-Options: SAMEORIGIN`; browser queries may go only to `https://foothold-query.onrender.com`.

## Query service

`deploy/query/Dockerfile` installs Caddy, uv, Python and a pinned `relate` 1.5.0 binary whose signature and checksum it verifies, and fails the build on any mismatch. `deploy/query/start.sh` starts:

- two `relate serve --read-only` processes, one per store, on loopback ports;
- `foothold api` on the Acme store with `--history`, `--input` and `--repo-scan`;
- `watchdog.py`, which restarts a `relate serve` that grows past `FOOTHOLD_RELATE_MAX_MB` (default 160) or a total of `FOOTHOLD_RELATE_TOTAL_MB` (default 224);
- Caddy on the one public port, which routes `/api/` and `/foothold/` to `foothold api`, `/repos/` to the repositories store, `/mcp` to Relate's MCP on Acme and everything else to the HTTP Query API on Acme.

The container stops when Caddy or `foothold api` stops, so Render restarts it. Settings are listed in [Configuration](../CONFIGURATION.md#environment-variables). `GITHUB_TOKEN` is entered in the Render dashboard and never committed.

## Custom domain

`foothold.pallabdas.me` is a CNAME to `foothold-demo.onrender.com`, declared under `domains` in `render.yaml`. Render issues the TLS certificate.

## Fleet workflow

`.github/workflows/fleet.yml` runs after every push to `main`. With the repository secrets `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD`, it publishes aggregate counts for the committed Acme scan to Neo4j, then calls `RENDER_DEPLOY_HOOK`, when set, so the static site rebuilds its fleet page. Without the secrets every step is skipped.

## Updating the data

The site and the service read committed files. After a change to the scanner, the rules or the fixture:

```bash
uv run scripts/refresh_store.sh                 # stores/acme.rl
uv run scripts/build_history.sh                 # stores/acme-history.rl
uv run python scripts/export_site_data.py       # web/public/data/acme.json
GITHUB_TOKEN=$(gh auth token) uv run python scripts/export_repos.py   # stores/repos.rl and the repositories page
```
