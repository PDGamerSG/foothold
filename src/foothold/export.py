"""Write a scan's graph for other graph tools: `foothold export`.

- `opengraph`: BloodHound OpenGraph JSON, to load the attack graph into BloodHound next to
  Active Directory, Azure or GitHub data. Kinds carry an `FH_` prefix; every node also has the
  kind `FH_Base`, and footholds and crown jewels a third kind. Node ids are a hash of label and
  key, because OpenGraph ids cannot contain colons; the Foothold key stays in `key`.
- `graphml`: GraphML for Gephi, yEd, Cytoscape or NetworkX.
- `cypher`: a Cypher script of MERGE statements that loads the graph into Neo4j (or Aura, or
  another Relate store) with the same labels, keys and relationship types.

By default the export holds the attack graph: every node and relationship a route can walk,
with each relationship's verdict and its evidence as `file:line` text. `scope="all"` adds the
scan's results (findings, fixes, evidence nodes, intended flows) as well.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from xml.etree import ElementTree as ET

from foothold import schema
from foothold.store import query

ATTACK = set(schema.ATTACK_RELATIONSHIPS)
RESULT_LABELS = {"Finding", "Fix", "Plan", "Evidence", "SourceFile", "Scan", "Exception"}
FORMATS = ("opengraph", "graphml", "cypher")


def _rows(db, scope: str) -> tuple[list[dict], list[dict]]:
    nodes = query(db, "MATCH (n) RETURN labels(n)[0] AS label, properties(n) AS props")
    rels = query(
        db,
        "MATCH (a)-[r]->(b) RETURN type(r) AS type, properties(r) AS props, "
        "labels(a)[0] AS src_label, a.key AS src, labels(b)[0] AS dst_label, b.key AS dst",
    )
    evidence = {
        r["key"]: f"{r['file']}:{r['line']}" if r.get("line") else r["file"]
        for r in query(db, "MATCH (e:Evidence) RETURN e.key AS key, e.file AS file, e.line AS line")
    }
    if scope != "all":
        rels = [r for r in rels if r["type"] in ATTACK]
        used = {(r["src_label"], r["src"]) for r in rels} | {
            (r["dst_label"], r["dst"]) for r in rels
        }
        nodes = [
            n
            for n in nodes
            if (n["label"], n["props"].get("key")) in used
            or n["props"].get("foothold")
            or n["props"].get("crown_jewel")
        ]
        nodes = [n for n in nodes if n["label"] not in RESULT_LABELS]
    for r in rels:
        props = dict(r["props"] or {})
        ev = props.get("evidence")
        if isinstance(ev, list):
            props["evidence"] = [evidence.get(k, k) for k in ev]
        r["props"] = props
    nodes.sort(key=lambda n: (n["label"], str(n["props"].get("key"))))
    rels.sort(key=lambda r: (r["type"], str(r["src"]), str(r["dst"]), str(r["props"].get("id"))))
    return nodes, rels


def _flat(props: dict) -> dict[str, Any]:
    """Primitive values and homogeneous lists of primitives only; others become JSON text."""
    out: dict[str, Any] = {}
    for k, v in props.items():
        name = re.sub(r"[^a-z0-9_]", "_", str(k).lower())
        if v is None:
            continue
        if isinstance(v, (str, int, float, bool)):
            out[name] = v
        elif isinstance(v, list) and v and all(isinstance(x, (str, int, float, bool)) for x in v):
            kinds = {type(x) for x in v}
            out[name] = v if len(kinds) == 1 else [str(x) for x in v]
        elif isinstance(v, list) and not v:
            continue
        else:
            out[name] = json.dumps(v, sort_keys=True, default=str)
    return out


def node_id(label: str, key: str) -> str:
    return "FH-" + hashlib.sha256(f"{label}\x00{key}".encode()).hexdigest()[:20]


def _pascal(rel: str) -> str:
    return "FH_" + "".join(w.capitalize() for w in rel.lower().split("_"))


def opengraph(db, scope: str = "attack") -> dict:
    nodes, rels = _rows(db, scope)
    out_nodes = []
    for n in nodes:
        props = _flat(n["props"])
        props.pop("objectid", None)
        kinds = [f"FH_{n['label']}", "FH_Base"]
        if n["props"].get("foothold"):
            kinds.append("FH_Foothold")
        elif n["props"].get("crown_jewel"):
            kinds.append("FH_CrownJewel")
        props.setdefault("name", str(n["props"].get("name") or n["props"].get("key")))
        out_nodes.append(
            {"id": node_id(n["label"], n["props"]["key"]), "kinds": kinds, "properties": props}
        )
    out_edges = [
        {
            "kind": _pascal(r["type"]),
            "start": {"match_by": "id", "value": node_id(r["src_label"], r["src"])},
            "end": {"match_by": "id", "value": node_id(r["dst_label"], r["dst"])},
            "properties": {"verdict": "reachable", **_flat(r["props"])},
        }
        for r in rels
    ]
    return {
        "metadata": {"source_kind": "FH_Base"},
        "graph": {"nodes": out_nodes, "edges": out_edges},
    }


def graphml(db, scope: str = "attack") -> str:
    nodes, rels = _rows(db, scope)
    root = ET.Element("graphml", xmlns="http://graphml.graphdrawing.org/xmlns")
    keys: dict[tuple[str, str], str] = {}

    def key_for(domain: str, name: str, value: Any) -> str:
        if (domain, name) not in keys:
            kid = f"{domain[0]}{len(keys)}"
            kind = (
                "boolean"
                if isinstance(value, bool)
                else (
                    "double"
                    if isinstance(value, float)
                    else "long"
                    if isinstance(value, int)
                    else "string"
                )
            )
            ET.SubElement(
                root, "key", id=kid, attrib={"for": domain, "attr.name": name, "attr.type": kind}
            )
            keys[(domain, name)] = kid
        return keys[(domain, name)]

    flat_nodes = [(n, {"label": n["label"], **_flat(n["props"])}) for n in nodes]
    flat_rels = [(r, {"type": r["type"], **_flat(r["props"])}) for r in rels]
    for _, props in flat_nodes:
        for k, v in props.items():
            key_for("node", k, v if not isinstance(v, list) else "")
    for _, props in flat_rels:
        for k, v in props.items():
            key_for("edge", k, v if not isinstance(v, list) else "")
    graph = ET.SubElement(root, "graph", id="foothold", edgedefault="directed")

    def data(el: ET.Element, domain: str, props: dict) -> None:
        for k, v in props.items():
            d = ET.SubElement(el, "data", key=keys[(domain, k)])
            if isinstance(v, list):
                d.text = "; ".join(str(x) for x in v)
            elif isinstance(v, bool):
                d.text = "true" if v else "false"
            else:
                d.text = str(v)

    for n, props in flat_nodes:
        el = ET.SubElement(graph, "node", id=node_id(n["label"], n["props"]["key"]))
        data(el, "node", props)
    for i, (r, props) in enumerate(flat_rels):
        el = ET.SubElement(
            graph,
            "edge",
            id=f"e{i}",
            source=node_id(r["src_label"], r["src"]),
            target=node_id(r["dst_label"], r["dst"]),
        )
        data(el, "edge", props)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _literal(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_literal(x) for x in v) + "]"
    text = str(v).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
    return f"'{text}'"


def _map(props: dict) -> str:
    return "{" + ", ".join(f"`{k}`: {_literal(v)}" for k, v in props.items()) + "}"


def cypher(db, scope: str = "attack") -> str:
    nodes, rels = _rows(db, scope)
    lines = [
        "// Foothold scan graph, written by `foothold export --format cypher`.",
        "// Every statement MERGEs on (label, key), so running the script twice changes nothing.",
    ]
    labels = sorted({n["label"] for n in nodes})
    for label in labels:
        schema.check_label(label)
        lines.append(
            f"CREATE CONSTRAINT foothold_{label.lower()}_key IF NOT EXISTS "
            f"FOR (n:{label}) REQUIRE n.key IS UNIQUE;"
        )
    for n in nodes:
        props = _flat(n["props"])
        key = props.pop("key")
        lines.append(f"MERGE (n:{n['label']} {{key: {_literal(key)}}}) SET n += {_map(props)};")
    for r in rels:
        schema.check_relationship(r["type"])
        props = _flat(r["props"])
        rid = props.get("id") or f"{r['src']}>{r['dst']}"
        props["id"] = rid
        lines.append(
            f"MATCH (a:{r['src_label']} {{key: {_literal(r['src'])}}}), "
            f"(b:{r['dst_label']} {{key: {_literal(r['dst'])}}}) "
            f"MERGE (a)-[r:{r['type']} {{id: {_literal(rid)}}}]->(b) SET r += {_map(props)};"
        )
    return "\n".join(lines) + "\n"


def export(db, fmt: str, scope: str = "attack") -> str:
    if fmt == "opengraph":
        return json.dumps(opengraph(db, scope), indent=1) + "\n"
    if fmt == "graphml":
        return graphml(db, scope)
    if fmt == "cypher":
        return cypher(db, scope)
    raise ValueError(f"format must be one of {', '.join(FORMATS)}")
