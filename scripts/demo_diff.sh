#!/usr/bin/env bash
# Reproduce the pull request example in the README.
#
# "before" is the Acme fixture with the best tested fix for F-5b7793 applied
# (gha-preview may pass only lambda-preview-exec). "after" is the fixture as
# committed, where gha-preview may pass any role: the change a careless pull
# request would make. Foothold reports the paths it opens and exits 1.
set -euo pipefail

py="${PYTHON:-python3}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

cp -R fixtures/acme "$tmp/before"
"$py" -m foothold fix fixtures/acme F-5b7793 --patch "$tmp/best.patch" > /dev/null
git -C "$tmp/before" apply "$tmp/best.patch"

status=0
"$py" -m foothold diff "$tmp/before" fixtures/acme "${@:---markdown}" --fail-on-new || status=$?
echo "foothold diff exited with $status" >&2
exit "$status"
