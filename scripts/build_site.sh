#!/usr/bin/env bash
# Build the public demo: the web app at /, the offline viewer for the committed Acme
# scan at /report.html, a page that runs Cypher against the hosted read-only endpoint
# at /query.html and, when Neo4j settings are present, the fleet page.
# Used by render.yaml; run it locally the same way to preview the site.
set -euo pipefail

py="${PYTHON:-python3}"
out="${1:-site}"
# The read-only query endpoint from deploy/query (the foothold-query service).
query_url="${FOOTHOLD_QUERY_URL:-https://foothold-query.onrender.com}"
mkdir -p "$out"
"$py" -m foothold view stores/acme.rl --history stores/acme-history.rl --live query.html \
  -o "$out/report.html"
"$py" -m foothold explore stores/acme.rl --endpoint "$query_url" --viewer ./report.html \
  -o "$out/query.html"

if ! command -v npm >/dev/null 2>&1; then
  echo "npm is required to build the web app (web/)" >&2
  exit 1
fi
(cd web && npm ci --no-audit --no-fund && npm run build)
cp -R web/dist/. "$out/"

fleet_placeholder() {
  # Served under a strict CSP (inline style only, no script): keep it plain HTML.
  cat > "$out/fleet.html" <<'HTML'
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fleet summaries - Foothold</title>
<style>body{margin:0;min-height:100vh;display:grid;place-content:center;gap:1rem;padding:2rem;background:#0b0d10;color:#c9cdd2;font:16px/1.5 system-ui,sans-serif}h1{margin:0;color:#fff;font-size:1.5rem}a{color:#ff5b23}</style>
</head><body><main><h1>Fleet summaries are not available on this build.</h1>
<p><a href="/">Back to the demo</a> &middot; <a href="/report.html">Open the Acme report</a></p></main></body></html>
HTML
}

if [[ -n "${NEO4J_URI:-}" ]]; then
  # A Neo4j outage must not take the site down with it.
  "$py" -m foothold fleet page -o "$out/fleet.html" || { echo "fleet page skipped" >&2; fleet_placeholder; }
else
  fleet_placeholder
fi
