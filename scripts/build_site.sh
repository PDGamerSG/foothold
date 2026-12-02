#!/usr/bin/env bash
# Build the public demo: the viewer page for the committed Acme scan.
# Used by render.yaml; run it locally the same way to preview the site.
set -euo pipefail

out="${1:-site}"
mkdir -p "$out"
"${PYTHON:-python3}" -m foothold view stores/acme.rl -o "$out/index.html"
