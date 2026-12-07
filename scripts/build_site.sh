#!/usr/bin/env bash
# Build the public demo: the viewer page for the committed Acme scan, and, when
# Neo4j settings are present, a fleet page with the published scan summaries.
# Used by render.yaml; run it locally the same way to preview the site.
set -euo pipefail

py="${PYTHON:-python3}"
out="${1:-site}"
mkdir -p "$out"
"$py" -m foothold view stores/acme.rl --history stores/acme-history.rl -o "$out/index.html"
if [[ -n "${NEO4J_URI:-}" ]]; then
  # A Neo4j outage must not take the viewer down with it.
  "$py" -m foothold fleet page -o "$out/fleet.html" || echo "fleet page skipped" >&2
fi
