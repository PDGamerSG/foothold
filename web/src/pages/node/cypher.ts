// The node pages' Cypher. Every statement is bounded (LIMIT, or a fixed slice per group) and avoids CALL {}, which
// relate-db 1.5 does not have. Columns match the committed-scan fallbacks in lib/node.ts.
import type { Database } from "@/lib/live";

/** How a node is named in a row: its name, a fix's title, file:line for evidence, "foothold → crown jewel" for a
 *  route, else its key. */
const NAME = (v: string) => `coalesce(${v}.name, ${v}.title,
    CASE WHEN ${v}.file IS NOT NULL THEN ${v}.file + ':' + toString(${v}.line) END,
    CASE WHEN ${v}:Finding THEN COLLECT { MATCH (${v})-[:STARTS_AT]->(s) RETURN coalesce(s.name, s.key) }[0]
      + ' → ' + COLLECT { MATCH (${v})-[:REACHES]->(j) RETURN coalesce(j.name, j.key) }[0] END,
    ${v}.key)`;

/** Every keyed node, filtered by label and text, most relationships first. */
export const LIST_CYPHER = `MATCH (n)
WHERE n.key IS NOT NULL
  AND ($label = '' OR $label IN labels(n))
  AND ($q = '' OR toLower(n.key) CONTAINS $q
       OR toLower(coalesce(n.name, n.title, n.file, '')) CONTAINS $q)
WITH n, COUNT { (n)--() } AS relationships
RETURN labels(n)[0] AS label, ${NAME("n")} AS name, n.key AS key, relationships
ORDER BY relationships DESC, key
LIMIT 60`;

/** How many keyed nodes of each kind the graph holds. */
export const LABELS_CYPHER = `MATCH (n)
WHERE n.key IS NOT NULL
RETURN labels(n)[0] AS label, count(*) AS nodes
ORDER BY nodes DESC, label`;

/** One node: its labels, every property, its display name, and how many relationships run out of it and into it. */
export const HEADER_CYPHER = `MATCH (n {key: $key})
RETURN labels(n) AS labels, properties(n) AS props, ${NAME("n")} AS name,
  COUNT { (n)--() } AS relationships,
  COUNT { (n)-->() } AS outgoing,
  COUNT { (n)<--() } AS incoming
LIMIT 1`;

/** Is the key in a graph at all (the other store, when this one lacks it)? */
export const EXISTS_CYPHER = `MATCH (n {key: $key})
RETURN labels(n)[0] AS label, ${NAME("n")} AS name
LIMIT 1`;

/** The node's relationships grouped by type and direction, at most $per_type neighbours per group. */
export const GROUPS_CYPHER = `MATCH (n {key: $key})-[r]-(m)
WITH type(r) AS type, startNode(r) = n AS out,
  [m.key, labels(m)[0], ${NAME("m")}, r.verdict] AS neighbour
WITH type, out, count(*) AS total, collect(neighbour) AS neighbours
RETURN type, out, total, neighbours[..$per_type] AS neighbours
ORDER BY total DESC, type`;

const ACME_ROUTES = `MATCH (f:Finding)-[:STARTS_AT]->(s), (f)-[:REACHES]->(j)
WHERE f.key = $key OR s.key = $key OR j.key = $key
   OR EXISTS { (f)-[:STEP]->({key: $key}) }
RETURN f.key AS route, f.verdict AS verdict, f.hop_count AS hops,
  coalesce(f.alternatives, 0) AS other_paths, null AS repo,
  coalesce(s.name, s.key) AS foothold, s.key AS foothold_key,
  coalesce(j.name, j.key) AS jewel, j.key AS jewel_key
ORDER BY verdict, hops, route
LIMIT 50`;

// In the repositories store a route is foothold -> CI job -> secret or token; the job is not stored on the route,
// so a job's routes are the ones whose foothold runs code in it and whose crown jewel it holds.
const REPOS_ROUTES = `MATCH (f:Finding)-[:STARTS_AT]->(s), (f)-[:REACHES]->(j)
WHERE f.key = $key OR s.key = $key OR j.key = $key
   OR EXISTS { (s)-[:CAN_RUN_CODE_IN]->(:Job {key: $key})-[:ALLOWED|ASSUMES_VIA_OIDC]->(j) }
RETURN f.key AS route, f.verdict AS verdict, f.hop_count AS hops,
  COUNT { (s)-[:CAN_RUN_CODE_IN]->(:Job)-[:ALLOWED|ASSUMES_VIA_OIDC]->(j) } - 1 AS other_paths,
  f.repo AS repo,
  coalesce(s.name, s.key) AS foothold, s.key AS foothold_key,
  coalesce(j.name, j.key) AS jewel, j.key AS jewel_key
ORDER BY verdict, hops, route
LIMIT 50`;

const ACME_REMOVAL = `MATCH (f:Finding)-[:STARTS_AT]->(s), (f)-[:REACHES]->(j)
WITH f, s.key = $key OR j.key = $key AS ends,
  EXISTS { (f)-[:STEP]->({key: $key}) } AS step
RETURN count(f) AS total,
  count(CASE WHEN ends OR step THEN 1 END) AS through,
  count(CASE WHEN ends OR (step AND coalesce(f.alternatives, 0) = 0) THEN 1 END) AS certain`;

const REPOS_REMOVAL = `MATCH (f:Finding)-[:STARTS_AT]->(s), (f)-[:REACHES]->(j)
WITH f, s.key = $key OR j.key = $key AS ends,
  COUNT { (s)-[:CAN_RUN_CODE_IN]->(m:Job)-[:ALLOWED|ASSUMES_VIA_OIDC]->(j)
          WHERE m.key = $key } > 0 AS step,
  COUNT { (s)-[:CAN_RUN_CODE_IN]->(m:Job)-[:ALLOWED|ASSUMES_VIA_OIDC]->(j)
          WHERE m.key <> $key } AS other_ways
RETURN count(f) AS total,
  count(CASE WHEN ends OR step THEN 1 END) AS through,
  count(CASE WHEN ends OR (step AND other_ways = 0) THEN 1 END) AS certain`;

/** Routes that start at, end at or pass through the node (or are the node). */
export const routesCypher = (db: Database) => (db === "repos" ? REPOS_ROUTES : ACME_ROUTES);

/** All routes, the ones through the node, and the ones that would close for certain without it. */
export const removalCypher = (db: Database) => (db === "repos" ? REPOS_REMOVAL : ACME_REMOVAL);

/**
 * The file lines behind the node: its own evidence (with the fact each line backs), the evidence for facts that
 * point at it, and the lines a route cites or a file holds. Each branch is capped; the page sorts the union.
 */
export const EVIDENCE_CYPHER = `MATCH (n {key: $key})-[eb:EVIDENCED_BY]->(e:Evidence)
OPTIONAL MATCH (n)-[x]->(m) WHERE x.id = eb.edge
RETURN DISTINCT e.key AS key, e.file AS file, e.line AS line, e.excerpt AS excerpt,
  type(x) AS fact, true AS out,
  coalesce(m.name, m.key) AS other, labels(m)[0] AS other_label, m.key AS other_key
LIMIT 40
UNION
MATCH (n {key: $key})<-[x]-(m)-[eb:EVIDENCED_BY]->(e:Evidence)
WHERE x.id IS NOT NULL AND eb.edge = x.id
RETURN DISTINCT e.key AS key, e.file AS file, e.line AS line, e.excerpt AS excerpt,
  type(x) AS fact, false AS out,
  coalesce(m.name, m.key) AS other, labels(m)[0] AS other_label, m.key AS other_key
LIMIT 40
UNION
MATCH (n {key: $key})-[:CITES|IN_FILE]-(e:Evidence)
RETURN DISTINCT e.key AS key, e.file AS file, e.line AS line, e.excerpt AS excerpt,
  null AS fact, null AS out, null AS other, null AS other_label, null AS other_key
LIMIT 40`;
