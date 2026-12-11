#!/usr/bin/env bash
# Start the query service image (deploy/query) with .env.example and check that it
# answers: the HTTP Query API counts the 13 Acme findings, and foothold api returns
# the scan. Used by CI (.github/workflows/ci.yml, job docker) and scripts/verify.sh.
#
#   scripts/check_query_image.sh IMAGE [PORT]
set -euo pipefail

image="$1"
port="${2:-8765}"
name="foothold-query-check-$$"
host="Host: foothold-query.onrender.com"

docker run -d --name "$name" --env-file .env.example -p "$port:10000" "$image" > /dev/null
trap 'docker rm -f "$name" > /dev/null 2>&1 || true' EXIT

up=0
for _ in $(seq 1 60); do
  if curl -sf -o /dev/null -H "$host" "http://localhost:$port/api/v1"; then up=1; break; fi
  sleep 2
done
if [ "$up" != 1 ]; then docker logs "$name"; exit 1; fi

findings="$(curl -sf "http://localhost:$port/db/neo4j/query/v2" -H 'Content-Type: application/json' \
  -d '{"statement": "MATCH (f:Finding) RETURN count(f) AS n"}')"
echo "HTTP Query API: $findings"
case "$findings" in
  *'"values":[[13]]'*) ;;
  *) echo "expected 13 findings in the Acme store" >&2; docker logs "$name"; exit 1 ;;
esac

curl -sf -H "$host" "http://localhost:$port/api/v1/paths/F-5b7793" | grep -q '"F-5b7793"' \
  || { echo "foothold api did not return F-5b7793" >&2; docker logs "$name"; exit 1; }
echo "foothold api: /api/v1/paths/F-5b7793 answered"
