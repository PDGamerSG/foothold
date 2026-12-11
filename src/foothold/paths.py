"""Attack paths from footholds to crown jewels, computed inside the Relate store."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from types import MappingProxyType
from typing import ClassVar

import relate

from foothold import links, queries, schema
from foothold.model import Verdict, combine_verdicts
from foothold.store import query
from foothold.vocab import LAYER_OF

MAX_HOPS = 12

_PATH_QUERY = (
    "MATCH p = ACYCLIC (s:Identity {foothold: true})-[:"
    + "|".join(schema.ATTACK_RELATIONSHIPS)
    + "]->{1,%d}(t:Resource {crown_jewel: true}) "
    "RETURN [n IN nodes(p) | {key: n.key, label: labels(n)[0], "
    "name: coalesce(n.name, n.key)}] AS nodes, "
    "[r IN relationships(p) | {id: r.id, type: type(r), verdict: r.verdict, "
    "evidence: r.evidence, technique: r.technique, technique_name: r.technique_name, "
    "detail: coalesce(r.detail, r.via, r.action, ''), "
    "discriminator: coalesce(r.discriminator, '')}] AS rels"
)


@dataclass
class Hop:
    id: str
    type: str
    src: dict
    dst: dict
    verdict: Verdict
    evidence: list[str]
    technique: str | None = None
    technique_name: str | None = None
    detail: str = ""
    discriminator: str = ""  # which rule wrote the edge, for example unpinned:<uses>


@dataclass
class Finding:
    id: str
    foothold: dict
    jewel: dict
    verdict: Verdict
    hops: list[Hop]
    alternatives: int = 0
    layers: list[str] = field(default_factory=list)
    model_dependent: bool = False  # a hop depends on an agent following injected text
    # Every route for this (foothold, crown jewel) pair, as its edge IDs -> verdict, so a diff can
    # tell an added or replaced route from the same routes. Set by find_paths and
    # attach_routes. Kept out of the dataclass fields so stores and JSON output stay as
    # they were; empty when the findings were loaded without their routes.
    routes: ClassVar[Mapping[str, str]] = MappingProxyType({})

    @property
    def signature(self) -> str:
        """Identity of the exact route, used to compare scans."""
        return route_signature(self.hops)

    def to_props(self) -> dict:
        return {
            "foothold": self.foothold["key"],
            "jewel": self.jewel["key"],
            "verdict": self.verdict,
            "hop_count": len(self.hops),
            "alternatives": self.alternatives,
            "layers": self.layers,
            "signature": self.signature,
            "path_json": json.dumps([asdict(h) for h in self.hops]),
            "model_dependent": self.model_dependent,
        }


def route_signature(hops: list[Hop]) -> str:
    return " > ".join([hops[0].src["key"]] + [h.dst["key"] for h in hops])


def route_key(hops: list[Hop]) -> str:
    """Identity of a route by its edges. Edge IDs hash type, ends and rule, so they are
    stable across scans, and two routes through the same nodes by different rules differ."""
    return " ".join(h.id for h in hops)


def finding_id(foothold: str, jewel: str, model_dependent: bool = False) -> str:
    text = f"{foothold}|{jewel}" + ("|model-dependent" if model_dependent else "")
    return "F-" + hashlib.sha1(text.encode()).hexdigest()[:6]


def _rank(verdict: Verdict) -> int:
    return {"reachable": 0, "unknown": 1, "unreachable": 2}[verdict]


def _layers(nodes: list[dict]) -> list[str]:
    out: list[str] = []
    for n in nodes:
        layer = LAYER_OF.get(n["label"])
        if layer and layer not in out:
            out.append(layer)
    return out


def find_paths(db: relate.Database, max_hops: int = MAX_HOPS) -> list[Finding]:
    """Best path per (foothold, crown jewel) pair, with the count of other routes.

    Routes through a hop that depends on a model following injected text are grouped
    into their own finding for the pair, so the exact routes are judged, reported and
    fixed on their own.
    """
    rows = query(db, _PATH_QUERY % max_hops)
    grouped: dict[tuple[str, str, bool], list[tuple]] = {}
    for row in rows:
        nodes, rels = row["nodes"], row["rels"]
        hops = [
            Hop(
                id=r["id"],
                type=r["type"],
                src=nodes[i],
                dst=nodes[i + 1],
                verdict=r["verdict"] or "reachable",
                evidence=list(r["evidence"] or []),
                technique=r.get("technique"),
                technique_name=r.get("technique_name"),
                detail=r.get("detail") or "",
                discriminator=r.get("discriminator") or "",
            )
            for i, r in enumerate(rels)
        ]
        verdict = combine_verdicts(*(h.verdict for h in hops))
        if verdict == "unreachable":
            continue
        model = any(h.type in schema.MODEL_DEPENDENT for h in hops)
        key = (nodes[0]["key"], nodes[-1]["key"], model)
        grouped.setdefault(key, []).append((verdict, hops, nodes))

    findings = []
    for (foothold, jewel, model), routes in grouped.items():
        routes.sort(key=lambda r: (_rank(r[0]), len(r[1]), [h.dst["key"] for h in r[1]]))
        verdict, hops, nodes = routes[0]
        finding = Finding(
            id=finding_id(foothold, jewel, model),
            foothold=nodes[0],
            jewel=nodes[-1],
            verdict=verdict,
            hops=hops,
            alternatives=len(routes) - 1,
            layers=_layers(nodes),
            model_dependent=model,
        )
        all_routes: dict[str, str] = {}
        for v, h, _ in routes:
            all_routes.setdefault(route_key(h), v)
        finding.routes = MappingProxyType(all_routes)
        findings.append(finding)
    findings.sort(key=lambda f: (_rank(f.verdict), -len(f.layers), len(f.hops), f.id))
    return findings


def attach_routes(db: relate.Database, findings: list[Finding]) -> None:
    """Give findings loaded from a store their full route lists, from the store's graph."""
    by_id = {f.id: f.routes for f in find_paths(db)}
    for f in findings:
        f.routes = by_id.get(f.id, MappingProxyType({}))


def write_findings(db: relate.Database, findings: list[Finding]) -> None:
    db.execute("MATCH (f:Finding) DETACH DELETE f")
    for f in findings:
        db.execute(
            "MERGE (f:Finding {key: $key}) SET f += $props "
            "WITH f MATCH (s:Identity {key: $foothold}) MERGE (f)-[:STARTS_AT]->(s) "
            "WITH f MATCH (t:Resource {key: $jewel}) MERGE (f)-[:REACHES]->(t)",
            {
                "key": f.id,
                "props": f.to_props(),
                "foothold": f.foothold["key"],
                "jewel": f.jewel["key"],
            },
        )
        links.link_finding(db, f)
    links.link_exceptions(db)
    queries.store_route_counts(db)


def load_findings(db: relate.Database) -> list[Finding]:
    rows = query(
        db,
        "MATCH (f:Finding)-[:STARTS_AT]->(s), (f)-[:REACHES]->(t) "
        "RETURN f.key AS id, f.verdict AS verdict, f.alternatives AS alt, f.layers AS layers, "
        "coalesce(f.model_dependent, false) AS model, "
        "f.path_json AS path, {key: s.key, label: 'Identity', name: s.name} AS s, "
        "{key: t.key, label: 'Resource', name: t.name} AS t",
    )
    out = []
    for r in rows:
        hops = [Hop(**h) for h in json.loads(r["path"])]
        out.append(
            Finding(
                r["id"], r["s"], r["t"], r["verdict"], hops, r["alt"], list(r["layers"]), r["model"]
            )
        )
    out.sort(key=lambda f: (_rank(f.verdict), -len(f.layers), len(f.hops), f.id))
    return out


def evidence_for(db: relate.Database, keys: list[str]) -> dict[str, dict]:
    if not keys:
        return {}
    rows = query(
        db,
        "MATCH (e:Evidence) WHERE e.key IN $keys "
        "RETURN e.key AS key, e.file AS file, e.line AS line, e.excerpt AS excerpt",
        {"keys": keys},
    )
    return {r["key"]: r for r in rows}
