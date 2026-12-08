#!/usr/bin/env bash
# Serve the committed Acme store read-only, behind Caddy on $PORT: Relate's HTTP Query
# API and MCP, and Foothold's own JSON API and MCP tools (foothold api).
#
# No credential: the store holds only the fictional Acme fixture and every write fails.
# Each statement gets at most 10 seconds, 12 hops (the length Foothold's own queries
# use) and 64 MiB per value, so one request cannot hold the 512 MB instance.
# LOAD CSV stays off (relate reads no file without RELATE_LOAD_CSV_DIR).
# foothold api checks edits and patches against a read-only copy of the fixture, one at
# a time, and never writes to it.
# FOOTHOLD_ORIGINS lists the browser origins both APIs answer; FOOTHOLD_HOSTS the public
# Host names foothold api answers (Caddy passes the client's Host header on).
set -euo pipefail

store="${FOOTHOLD_STORE:-/srv/foothold/acme.rl}"
history="${FOOTHOLD_HISTORY:-/srv/foothold/acme-history.rl}"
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
trap 'kill $(jobs -p) 2>/dev/null; exit 0' TERM INT
relate serve --database "$store" --read-only \
  --host 127.0.0.1 --http 7474 --mcp 7475 \
  --auth none "${origins[@]}" \
  --query-timeout-secs 10 --query-timeout-max-secs 10 \
  --max-traversal-depth 12 --expression-memory-limit 64mb \
  --concurrent-logical-workspace-limit 256mb --max-connections 64 &
# --repo-scan: POST /api/v1/scan-repo fetches a public repository's workflows from
# api.github.com (rate limited, cached); GITHUB_TOKEN and FOOTHOLD_FEATURED_REPOS come
# from the service's environment.
foothold api "$store" --history "$history" --input "$input" --repo-scan \
  --host 127.0.0.1 --port 7476 "${origins[@]}" "${hosts[@]}" &
caddy run --config /etc/foothold/Caddyfile --adapter caddyfile &

# Stop the container when any process stops, so Render restarts it.
wait -n
exit 1
