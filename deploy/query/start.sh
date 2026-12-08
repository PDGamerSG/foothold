#!/usr/bin/env bash
# Serve the committed Acme store read-only, behind Caddy on $PORT.
#
# No credential: the store holds only the fictional Acme fixture and every write fails.
# Each statement gets at most 10 seconds, 12 hops (the length Foothold's own queries
# use) and 64 MiB per value, so one request cannot hold the 512 MB instance.
# LOAD CSV stays off (relate reads no file without RELATE_LOAD_CSV_DIR).
# FOOTHOLD_ORIGINS lists the browser origins the HTTP Query API answers.
set -euo pipefail

store="${FOOTHOLD_STORE:-/srv/foothold/acme.rl}"
origins=()
for o in ${FOOTHOLD_ORIGINS:-https://foothold-demo.onrender.com}; do
  origins+=(--origin "$o")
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
caddy run --config /etc/foothold/Caddyfile --adapter caddyfile &

# Stop the container when either process stops, so Render restarts it.
wait -n
exit 1
