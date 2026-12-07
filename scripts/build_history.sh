#!/usr/bin/env bash
# Build the demo history store: every commit that changed fixtures/acme, scanned with
# the current code and added in commit order. A commit the current code cannot scan
# is skipped with a note. Writes stores/acme-history.rl (or the path given).
set -euo pipefail

py="${PYTHON:-python3}"
out="${1:-stores/acme-history.rl}"
tmp="$(mktemp -d)"
cleanup() {
  rm -rf "$tmp"
  git worktree prune
}
trap cleanup EXIT

mkdir -p "$(dirname "$out")"
rm -f "$out"
for sha in $(git log --reverse --format=%H -- fixtures/acme); do
  rev="$(git rev-parse --short=7 "$sha")"
  at="$(git show -s --format=%cI "$sha")"
  wt="$tmp/$rev"
  git worktree add --quiet --detach "$wt" "$sha"
  if "$py" -m foothold scan "$wt/fixtures/acme" --out "$tmp/$rev.rl" > /dev/null 2>&1; then
    "$py" -m foothold history add "$tmp/$rev.rl" --into "$out" --revision "$rev" --at "$at" > /dev/null
    echo "added $rev ($at)"
  else
    echo "note: skipped $rev ($at): the current code cannot scan that fixture" >&2
  fi
  git worktree remove --force "$wt"
done
echo "wrote $out"
