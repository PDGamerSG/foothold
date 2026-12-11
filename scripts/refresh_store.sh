#!/usr/bin/env bash
# Rebuild the committed demo store from the Acme fixture: scan, record the tested
# fixes for every path, then the verified remediation plan. Run it after any change
# to the scanner, the rules or the fixture; tests/test_committed_store.py fails
# when the store is stale.
set -euo pipefail

store="${1:-stores/acme.rl}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

"${PYTHON:-python3}" -m foothold scan fixtures/acme --out "$tmp/acme.rl" > /dev/null
"${PYTHON:-python3}" -m foothold fix fixtures/acme --all --store "$tmp/acme.rl" > /dev/null
"${PYTHON:-python3}" -m foothold fix fixtures/acme --plan --store "$tmp/acme.rl" > /dev/null
mkdir -p "$(dirname "$store")"
mv "$tmp/acme.rl" "$store"
echo "wrote $store"
if [[ "$store" == "stores/acme.rl" ]]; then
  # The same scan with the Acme security calls linked in, for `foothold pulse`.
  "${PYTHON:-python3}" -m foothold meetings link stores/acme.rl fixtures/acme/meetings \
    --out stores/acme-meetings.rl > /dev/null
  echo "wrote stores/acme-meetings.rl"
  "${PYTHON:-python3}" scripts/export_site_data.py
fi
