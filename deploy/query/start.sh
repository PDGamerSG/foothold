#!/usr/bin/env bash
# Serve the committed stores read-only, behind Caddy on $PORT: Relate's HTTP Query API
# and MCP on the Acme store and, under /repos, on the account's repositories
# (stores/repos.rl); and Foothold's own JSON API and MCP tools (foothold api) on Acme.
#
# No credential: the stores hold the fictional Acme fixture and scans of public
# repositories, and every write fails. Each statement gets at most 10 seconds, 12 hops
# (the length Foothold's own queries use) and 64 MiB per value, and each relate serve
# admits at most 128 MiB of concurrent query workspace. Relate's limits do not bound every statement's memory (an
# undirected variable-length match can grow past a gigabyte within the timeout), so
# relate serve runs under keep: when the instance runs out of memory the kernel stops
# a relate serve first (oom_score_adj 1000), and keep starts it again while Caddy and
# foothold api stay up.
# LOAD CSV stays off (relate reads no file without RELATE_LOAD_CSV_DIR).
# foothold api checks edits and patches against a read-only copy of the fixture, one at
# a time, and never writes to it.
# FOOTHOLD_ORIGINS lists the browser origins both APIs answer; FOOTHOLD_HOSTS the public
# Host names foothold api answers (Caddy passes the client's Host header on).
set -euo pipefail

store="${FOOTHOLD_STORE:-/srv/foothold/acme.rl}"
history="${FOOTHOLD_HISTORY:-/srv/foothold/acme-history.rl}"
repos="${FOOTHOLD_REPOS_STORE:-/srv/foothold/repos.rl}"
input="${FOOTHOLD_INPUT:-/srv/foothold/input}"
origins=()
for o in ${FOOTHOLD_ORIGINS:-https://foothold-demo.onrender.com}; do
  origins+=(--origin "$o")
done
hosts=()
for h in ${FOOTHOLD_HOSTS:-foothold-query.onrender.com}; do
  hosts+=(--allow-host "$h")
done

export DO_NOT_TRACK=1
unset RELATE_LOAD_CSV_DIR
trap 'trap - TERM INT; kill 0 2>/dev/null; exit 0' TERM INT

# Run a command again whenever it stops, first among the processes the kernel stops
# when the instance runs out of memory.
keep() {
  while true; do
    (echo 1000 2>/dev/null >/proc/self/oom_score_adj || true; exec "$@") || true
    echo "foothold-query: $1 stopped; starting it again" >&2
    sleep 1
  done
}

limits=(--query-timeout-secs 10 --query-timeout-max-secs 10
  --max-traversal-depth 12 --expression-memory-limit 64mb
  --concurrent-logical-workspace-limit 128mb --max-connections 64)
keep relate serve --database "$store" --read-only \
  --host 127.0.0.1 --http 7474 --mcp 7475 \
  --auth none "${origins[@]}" "${limits[@]}" &
keep relate serve --database "$repos" --read-only \
  --host 127.0.0.1 --http 7477 --mcp 7478 \
  --auth none "${origins[@]}" "${limits[@]}" &
# --repo-scan: POST /api/v1/scan-repo fetches a public repository's workflows from
# api.github.com (rate limited, cached); GITHUB_TOKEN and FOOTHOLD_FEATURED_REPOS come
# from the service's environment.
foothold api "$store" --history "$history" --input "$input" --repo-scan \
  --host 127.0.0.1 --port 7476 "${origins[@]}" "${hosts[@]}" &
caddy run --config /etc/foothold/Caddyfile --adapter caddyfile &

# Stop the container when Caddy or foothold api stops, so Render restarts it.
wait -n
exit 1
