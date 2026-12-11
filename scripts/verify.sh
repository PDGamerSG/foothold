#!/usr/bin/env bash
# Run every check CI runs (.github/workflows/ci.yml), from a clean checkout, in one
# command:
#
#   scripts/verify.sh
#   SKIP_DOCKER=1 scripts/verify.sh     # without Docker
#
# Needs uv, Node 24 with npm, git and, unless SKIP_DOCKER=1, Docker. No API key,
# account or token: every check runs on the fictional Acme fixture.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

step() { printf '\n==> %s\n' "$*"; }
pass() { printf 'PASS  %s\n' "$*"; }

step "Install locked Python dependencies with every extra"
uv sync --locked --all-extras
pass "install"

step "Lint"
uv run ruff check .
pass "lint"

step "Python tests"
uv run pytest -q
pass "tests"

step "Published results reproduce"
uv run python scripts/run_oracle.py | tail -1
uv run python scripts/export_site_data.py
git diff --exit-code web/public/data/
pass "oracle agrees; web/public/data unchanged"

step "Web app: install, typecheck, unit tests and build"
(cd web && npm ci --no-audit --no-fund && npm run typecheck && npm test && npm run build)
pass "web"

if [ "${SKIP_DOCKER:-0}" != "1" ]; then
  step "Query service image builds and answers"
  docker build -q -f deploy/query/Dockerfile -t foothold-query:verify .
  scripts/check_query_image.sh foothold-query:verify
  pass "docker"
fi

printf '\nAll checks passed.\n'
