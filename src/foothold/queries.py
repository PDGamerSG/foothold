"""Named Cypher queries over a scan store.

Each query is one Cypher statement that a reader can copy into any Relate client.
Every variable-length pattern is bounded, starts at a keyed node and is ACYCLIC (a route
never passes through the same node twice), and no query uses
a `CALL { }` subquery, so all of them run through Relate's read-only MCP tool as well.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import relate

from foothold import schema
from foothold.store import query

A = "|".join(schema.ATTACK_RELATIONSHIPS)
MAX_HOPS = 12

ROUTES = (
    f"MATCH p = ACYCLIC (s:Identity {{foothold: true}})-[:{A}]->{{1,{MAX_HOPS}}}"
    "(t:Resource {crown_jewel: true}) "
    "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') "
)


@dataclass(frozen=True)
class NamedQuery:
    name: str
    question: str
    cypher: str
    params: tuple[str, ...] = ()


_QUERIES = [
    NamedQuery(
        "choke-points",
        "Which nodes do the most routes pass through?",
        ROUTES + "UNWIND nodes(p)[1..-1] AS n WITH n, count(DISTINCT p) AS routes "
        "RETURN labels(n)[0] AS kind, coalesce(n.name, n.key) AS node, n.key AS key, routes "
        "ORDER BY routes DESC, node LIMIT 15",
    ),
    NamedQuery(
        "choke-edges",
        "Which single facts carry the most routes?",
        ROUTES + "UNWIND relationships(p) AS r WITH r, count(DISTINCT p) AS routes "
        "RETURN type(r) AS type, coalesce(startNode(r).name, startNode(r).key) AS src, "
        "coalesce(endNode(r).name, endNode(r).key) AS dst, r.id AS edge, routes "
        "ORDER BY routes DESC, type, src, dst LIMIT 15",
    ),
    NamedQuery(
        "blast-radius",
        "If this identity, credential, job or role is compromised, what does it reach?",
        f"MATCH (a {{key: $key}}) MATCH p = ACYCLIC (a)-[:{A}]->{{1,{MAX_HOPS}}}(n) "
        "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') "
        "RETURN labels(n)[0] AS kind, coalesce(n.name, n.key) AS node, n.key AS key, "
        "coalesce(n.crown_jewel, false) AS crown_jewel, min(length(p)) AS hops "
        "ORDER BY crown_jewel DESC, hops, node",
        ("key",),
    ),
    NamedQuery(
        "who-can-reach",
        "Who and what can reach this crown jewel?",
        f"MATCH (t:Resource {{key: $jewel}}) MATCH p = ACYCLIC (n)-[:{A}]->{{1,{MAX_HOPS}}}(t) "
        "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') "
        "RETURN labels(n)[0] AS kind, coalesce(n.name, n.key) AS node, n.key AS key, "
        "min(length(p)) AS hops, count(DISTINCT p) AS routes ORDER BY hops, node",
        ("jewel",),
    ),
    NamedQuery(
        "ranked-routes",
        "What are the three shortest routes from this foothold to this crown jewel?",
        f"MATCH p = SHORTEST 3 (s:Identity {{key: $foothold}})-[:{A}]->{{1,{MAX_HOPS}}}"
        "(t:Resource {key: $jewel}) "
        "RETURN [n IN nodes(p) | coalesce(n.name, n.key)] AS route, length(p) AS hops",
        ("foothold", "jewel"),
    ),
    NamedQuery(
        "fix-coverage",
        "Which tested patch closes the most paths?",
        "MATCH (x:Fix {status: 'accepted'})-[:CLOSES]->(f:Finding) "
        "RETURN x.candidate AS candidate, x.title AS fix, count(DISTINCT f) AS paths_closed, "
        "collect(DISTINCT f.key) AS findings ORDER BY paths_closed DESC, candidate",
    ),
    NamedQuery(
        "fixes-that-break",
        "Which fixes close a path but break access the business needs?",
        "MATCH (x:Fix)-[:CLOSES]->(f:Finding) MATCH (x)-[:BREAKS]->(i:IntendedFlow) "
        "RETURN x.title AS fix, collect(DISTINCT f.key) AS closes, "
        "collect(DISTINCT i.key) AS breaks ORDER BY fix",
    ),
    NamedQuery(
        "evidence-hotspots",
        "Which source files support the most paths?",
        "MATCH (sf:SourceFile)<-[:IN_FILE]-(:Evidence)<-[:CITES]-(f:Finding) "
        "RETURN sf.key AS file, count(DISTINCT f) AS findings ORDER BY findings DESC, file",
    ),
    NamedQuery(
        "technique-exposure",
        "Which escalation techniques appear on paths, and who can use them?",
        "MATCH (t:Technique) RETURN t.key AS technique, t.name AS name, "
        "COUNT { (t)<-[:USES_TECHNIQUE]-(:Finding) } AS findings, "
        "COUNT { (t)<-[:CAN_USE]-(:Principal) } AS principals "
        "ORDER BY findings DESC, technique",
    ),
    NamedQuery(
        "undecided-hops",
        "Which hops are unknown, and why?",
        f"MATCH (a)-[r:{A}]->(b) WHERE r.verdict = 'unknown' "
        "RETURN type(r) AS type, coalesce(a.name, a.key) AS src, coalesce(b.name, b.key) AS dst, "
        "coalesce(r.detail, r.via, '') AS why ORDER BY type, src, dst",
    ),
    NamedQuery(
        "exposure",
        "Which footholds reach the most crown jewels, by how many routes, and are they fixed?",
        "MATCH (f:Finding)-[:STARTS_AT]->(s:Identity) MATCH (f)-[:REACHES]->(t:Resource) "
        "WITH s, count(DISTINCT t) AS jewels, count(f) AS paths, min(f.hop_count) AS shortest, "
        "sum(CASE WHEN f.verdict = 'reachable' THEN 1 ELSE 0 END) AS reachable, collect(f) AS fs "
        "RETURN s.name AS foothold, s.key AS key, jewels AS crown_jewels, paths, reachable, "
        "shortest AS shortest_hops, "
        f"COUNT {{ MATCH p = ACYCLIC (s)-[:{A}]->{{1,{MAX_HOPS}}}(:Resource {{crown_jewel: true}}) "
        "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') } AS routes, "
        "size([f IN fs WHERE EXISTS { MATCH (:Fix {status: 'accepted'})-[:CLOSES]->(f) }]) "
        "AS with_tested_fix, "
        "size([f IN fs WHERE EXISTS { MATCH (:Exception)-[:ACCEPTS]->(f) }]) AS accepted_risk "
        "ORDER BY crown_jewels DESC, reachable DESC, routes DESC, shortest_hops, foothold",
    ),
    NamedQuery(
        "search-evidence",
        "Which paths rest on evidence that mentions this text?",
        "MATCH (e:Evidence) WHERE toLower(e.excerpt) CONTAINS toLower($text) "
        "MATCH (f:Finding)-[:CITES]->(e)-[:IN_FILE]->(sf:SourceFile) "
        "RETURN f.key AS finding, sf.key AS file, e.line AS line, e.excerpt AS excerpt "
        "ORDER BY finding, file, line",
        ("text",),
    ),
    NamedQuery(
        "lethal-trifecta",
        "Which agents read text anyone can write, hold a credential and can send data out?",
        "MATCH (a:Agent)-[:CONNECTS_TO]->(r:McpServer {reads_untrusted: true}) "
        "MATCH (a)-[:CONNECTS_TO]->(o:McpServer {sends_out: true}) "
        "MATCH (a)-[:CONNECTS_TO]->(h:McpServer)-[:HOLDS]->(c:Credential) "
        f"OPTIONAL MATCH p = ACYCLIC (c)-[:{A}]->{{1,{MAX_HOPS}}}"
        "(t:Resource {crown_jewel: true}) "
        "WHERE none(x IN relationships(p) WHERE x.verdict = 'unreachable') "
        "RETURN a.name AS agent, a.key AS key, collect(DISTINCT r.name) AS reads_untrusted, "
        "collect(DISTINCT o.name) AS sends_out, collect(DISTINCT h.name) AS holds_credential, "
        "collect(DISTINCT t.name) AS crown_jewels ORDER BY agent",
    ),
]

CATALOG: dict[str, NamedQuery] = {q.name: q for q in _QUERIES}


def run(db: relate.Database, name: str, **params: Any) -> list[dict]:
    """Run a named query. KeyError for an unknown name, TypeError for a missing parameter."""
    q = CATALOG[name]
    missing = [p for p in q.params if p not in params]
    if missing:
        raise TypeError(f"query {name} needs parameter(s): {', '.join(missing)}")
    return query(db, q.cypher, {p: params[p] for p in q.params})


def resolve_node(db: relate.Database, text: str, labels: tuple[str, ...] = ()) -> list[dict]:
    """Nodes whose key is text, else whose name matches text case-insensitively."""
    where = " AND (" + " OR ".join(f"n:{schema.check_label(lb)}" for lb in labels) + ")"
    where = where if labels else ""
    rows = query(
        db,
        f"MATCH (n {{key: $t}}) WHERE true{where} "
        "RETURN n.key AS key, labels(n)[0] AS kind, coalesce(n.name, n.key) AS name",
        {"t": text},
    )
    if rows:
        return rows
    return query(
        db,
        f"MATCH (n) WHERE toLower(n.name) = toLower($t){where} "
        "RETURN n.key AS key, labels(n)[0] AS kind, coalesce(n.name, n.key) AS name "
        "ORDER BY key",
        {"t": text},
    )


def store_route_counts(db: relate.Database) -> None:
    """Set routes_through on every node that lies inside a route, as choke-points counts it."""
    db.execute("MATCH (n) WHERE n.routes_through IS NOT NULL REMOVE n.routes_through")
    db.execute(
        ROUTES + "UNWIND nodes(p)[1..-1] AS n WITH n, count(DISTINCT p) AS routes "
        "SET n.routes_through = routes"
    )


def plain(value: Any) -> Any:
    """A JSON-ready copy of a query value: nodes, relationships and paths become maps."""
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    if hasattr(value, "nodes") and hasattr(value, "relationships"):
        return {
            "nodes": [plain(n) for n in value.nodes],
            "relationships": [plain(r) for r in value.relationships],
        }
    if hasattr(value, "labels") and hasattr(value, "properties"):
        return {"labels": list(value.labels), **plain(dict(value.properties))}
    if hasattr(value, "type") and hasattr(value, "properties"):
        return {"type": value.type, **plain(dict(value.properties))}
    return str(value)
