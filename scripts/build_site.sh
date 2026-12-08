#!/usr/bin/env bash
# Build the public demo: the web app at /, the offline viewer for the committed Acme
# scan at /report.html, a page that runs Cypher against the hosted read-only endpoint
# at /explore.html and, when Neo4j settings are present, the fleet page.
# Used by render.yaml; run it locally the same way to preview the site.
set -euo pipefail

py="${PYTHON:-python3}"
out="${1:-site}"
# The read-only query endpoint from deploy/query (the foothold-query service).
query_url="${FOOTHOLD_QUERY_URL:-https://foothold-query.onrender.com}"
mkdir -p "$out"
"$py" -m foothold view stores/acme.rl --history stores/acme-history.rl --live explore.html \
  -o "$out/report.html"
"$py" -m foothold explore stores/acme.rl --endpoint "$query_url" --viewer ./report.html \
  -o "$out/explore.html"

if ! command -v npm >/dev/null 2>&1; then
  echo "npm is required to build the web app (web/)" >&2
  exit 1
fi
(cd web && npm ci --no-audit --no-fund && npm run build)
cp -R web/dist/. "$out/"

if [[ -n "${NEO4J_URI:-}" ]]; then
  # A Neo4j outage must not take the site down with it.
  "$py" -m foothold fleet page -o "$out/fleet.html" || echo "fleet page skipped" >&2
fi
