"""Render a scan store as one self-contained HTML page.

The page needs no server and no network: the data is embedded as JSON and drawn by
a small script. Every string from the inputs is inserted as text, never as markup.
"""

from __future__ import annotations

import hashlib
import json
from importlib import resources

import relate

from foothold import queries
from foothold.flows import load_flows
from foothold.paths import evidence_for, load_findings
from foothold.store import query
from foothold.vocab import ATTACK_NAMES, LAYER_OF, LAYER_ORDER, VIEW_VERB, attack_ids_for, verb


def _node(node: dict) -> dict:
    return {
        "key": node["key"],
        "name": node.get("name") or node["key"],
        "label": node.get("label", ""),
        "layer": LAYER_OF.get(node.get("label", ""), "cloud"),
    }


def _remediations(db: relate.Database, findings: set[str]) -> list[dict]:
    """Group recorded verification results by the exact patch they tested."""
    rows = query(
        db,
        "MATCH (x:Fix)-[t:TESTED]->(f:Finding) "
        "WHERE x.status = 'accepted' AND t.status = 'accepted' AND t.closes AND t.keeps_intended "
        "AND x.diff <> '' "
        "RETURN f.key AS finding, x.candidate AS candidate, x.title AS title, x.diff AS patch, "
        "x.lines_changed AS lines_changed, x.needs AS needs, x.also_closed AS also_closed "
        "ORDER BY f.key, x.rank, x.candidate",
    )
    by_patch: dict[str, list[dict]] = {}
    for row in rows:
        if row["finding"] in findings:
            by_patch.setdefault(row["patch"], []).append(row)

    queue = []
    for patch, proofs in by_patch.items():
        first = proofs[0]
        closed = {proof["finding"] for proof in proofs}
        needs = set()
        for proof in proofs:
            closed.update(proof["also_closed"] or [])
            needs.update(proof["needs"] or [])
        queue.append(
            {
                "id": "patch-" + hashlib.sha256(patch.encode()).hexdigest()[:12],
                "title": first["title"],
                "source_finding": first["finding"],
                "candidate": first["candidate"],
                "lines_changed": first["lines_changed"],
                "closed": sorted(closed & findings),
                "needs": sorted(needs),
            }
        )
    return sorted(
        queue, key=lambda x: (bool(x["needs"]), -len(x["closed"]), x["lines_changed"], x["id"])
    )


_GRAPH_QUERY = (
    queries.ROUTES + "UNWIND relationships(p) AS r WITH DISTINCT r "
    "WITH r, startNode(r) AS a, endNode(r) AS b "
    "RETURN r.id AS id, type(r) AS type, coalesce(r.verdict, 'reachable') AS verdict, "
    "a.key AS src, b.key AS dst, labels(a)[0] AS src_label, labels(b)[0] AS dst_label, "
    "coalesce(a.name, a.key) AS src_name, coalesce(b.name, b.key) AS dst_name, "
    "coalesce(a.routes_through, 0) AS src_routes, coalesce(b.routes_through, 0) AS dst_routes, "
    "coalesce(a.foothold, false) AS src_foothold, coalesce(b.crown_jewel, false) AS dst_jewel "
    "ORDER BY id"
)


def _graph(db: relate.Database, findings: list) -> dict:
    """Every relationship on a route from a foothold to a crown jewel, and its nodes."""
    nodes: dict[str, dict] = {}
    edges = []
    for r in query(db, _GRAPH_QUERY):
        for side in ("src", "dst"):
            key, label = r[side], r[f"{side}_label"]
            node = nodes.setdefault(
                key,
                {
                    "key": key,
                    "label": label,
                    "name": r[f"{side}_name"],
                    "layer": LAYER_OF.get(label, "cloud"),
                    "routes": r[f"{side}_routes"],
                    "foothold": False,
                    "crown_jewel": False,
                },
            )
            if side == "src" and r["src_foothold"]:
                node["foothold"] = True
            if side == "dst" and r["dst_jewel"]:
                node["crown_jewel"] = True
        edges.append(
            {
                "id": r["id"],
                "src": r["src"],
                "dst": r["dst"],
                "type": r["type"],
                "verb": verb(VIEW_VERB, r["type"]),
                "verdict": r["verdict"],
            }
        )
    # Footholds and crown jewels are route ends, so count the routes that start or end there.
    for f in findings:
        for end in (f.foothold["key"], f.jewel["key"]):
            if end in nodes and (nodes[end]["foothold"] or nodes[end]["crown_jewel"]):
                nodes[end]["routes"] += f.alternatives + 1
    present = {n["layer"] for n in nodes.values()}
    return {
        "layers": [layer for layer in LAYER_ORDER if layer in present],
        "nodes": sorted(nodes.values(), key=lambda n: n["key"]),
        "edges": edges,
    }


def _value(v: object) -> str | int | float:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, int | float):
        return v
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return "" if v is None else str(v)


def sample_params(findings: list) -> dict[str, str]:
    """Parameter values for the named queries, taken from the first finding."""
    if not findings:
        return {}
    first = findings[0]
    return {
        "key": first.foothold["key"],
        "foothold": first.foothold["key"],
        "jewel": first.jewel["key"],
        "text": "PassRole",
    }


def _queries(db: relate.Database, findings: list) -> list[dict]:
    """Each named query with its result on this store, at most 25 rows."""
    sample = sample_params(findings)
    out = []
    for q in queries.CATALOG.values():
        if q.name == "search-evidence" or any(p not in sample for p in q.params):
            continue
        params = {p: sample[p] for p in q.params}
        result = db.execute(q.cypher, params)
        rows, columns = list(result.data), list(result.columns)
        out.append(
            {
                "name": q.name,
                "question": q.question,
                "cypher": q.cypher,
                "params": params,
                "columns": columns,
                "rows": [[_value(r[c]) for c in columns] for r in rows[:25]],
                "total": len(rows),
            }
        )
    return out


def _plan(db: relate.Database) -> dict | None:
    """The recorded remediation plan, if `fix --plan` ran on this store."""
    rows = query(db, "MATCH (p:Plan {key: 'plan'}) RETURN p {.*} AS p")
    if not rows:
        return None
    p = rows[0]["p"]
    steps = query(
        db,
        "MATCH (:Plan {key: 'plan'})-[i:INCLUDES]->(x:Fix) "
        "RETURN i.order AS order, x.candidate AS candidate, x.title AS title, "
        "x.needs AS needs, x.lines_changed AS lines_changed ORDER BY order",
    )
    return {
        "steps": steps,
        "closed": p.get("closed") or [],
        "remaining": p.get("remaining") or [],
        "uncovered": p.get("uncovered") or [],
        "broken_flows": p.get("broken_flows") or [],
        "opened": p.get("opened") or [],
        "verified": bool(p.get("verified")),
        "lines_changed": p.get("lines_changed", 0),
        "patch": p.get("patch", ""),
    }


def _history(hdb: relate.Database) -> dict:
    from foothold import history

    revs = history.revisions(hdb)
    return {
        "revisions": [
            {
                "revision": r["revision"],
                "at": r["at"],
                "open": r["open"],
                "opened": len(r["opened"]),
                "closed": len(r["closed"]),
            }
            for r in revs
        ],
        "first_seen": history.first_seen(hdb),
    }


def collect(db: relate.Database, history_db: relate.Database | None = None) -> dict:
    """Everything the page shows, as plain JSON-ready data."""
    scan = query(db, "MATCH (s:Scan {key: 'scan'}) RETURN s {.*} AS s")
    findings = load_findings(db)
    ev_keys = sorted({k for f in findings for h in f.hops for k in h.evidence})
    flows = load_flows(db)
    flow_ev = query(db, "MATCH (f:IntendedFlow) RETURN f.key AS id, f.evidence AS ev")
    ev_keys += [r["ev"] for r in flow_ev if r["ev"]]
    evidence = evidence_for(db, ev_keys)

    decisions = {
        r["id"]: json.loads(r["json"])
        for r in query(
            db,
            "MATCH (f:Finding) WHERE f.decision_json IS NOT NULL "
            "RETURN f.key AS id, f.decision_json AS json",
        )
    }
    fixes: dict[str, list[dict]] = {}
    for r in query(db, "MATCH (x:Fix) RETURN x {.*} AS x ORDER BY x.finding, x.rank"):
        x = r["x"]
        fixes.setdefault(x["finding"], []).append(
            {
                k: x.get(k)
                for k in (
                    "candidate",
                    "title",
                    "rationale",
                    "status",
                    "summary",
                    "best",
                    "chosen",
                    "diff",
                    "lines_changed",
                    "routes_before",
                    "routes_after",
                    "also_closed",
                    "broken_flows",
                    "needs",
                    "error",
                    "hop",
                )
            }
        )

    exceptions = {
        r["x"]["finding"]: {k: r["x"].get(k) for k in ("state", "expires", "reason", "approved_by")}
        for r in query(db, "MATCH (x:Exception) RETURN x {.*} AS x")
    }
    out_findings = []
    for f in findings:
        hops = [
            {
                "id": h.id,
                "type": h.type,
                "verb": verb(VIEW_VERB, h.type),
                "src": _node(h.src),
                "dst": _node(h.dst),
                "verdict": h.verdict,
                "technique": h.technique,
                "technique_name": h.technique_name,
                "detail": h.detail,
                "evidence": h.evidence,
                "attack": [{"id": t, "name": ATTACK_NAMES[t]} for t in attack_ids_for(h)],
            }
            for h in f.hops
        ]
        out_findings.append(
            {
                "id": f.id,
                "verdict": f.verdict,
                "foothold": _node(f.hops[0].src),
                "jewel": _node(f.hops[-1].dst),
                "layers": f.layers,
                "model_dependent": f.model_dependent,
                "alternatives": f.alternatives,
                "hops": hops,
                "fixes": fixes.get(f.id, []),
                "decision": decisions.get(f.id),
                "exception": exceptions.get(f.id),
            }
        )
    by_id = {r["id"]: r["ev"] for r in flow_ev}
    return {
        "scan": scan[0]["s"] if scan else {},
        "findings": out_findings,
        "remediations": _remediations(db, {f.id for f in findings}),
        "plan": _plan(db),
        "flows": [{**v, "evidence": by_id.get(k)} for k, v in sorted(flows.items())],
        "evidence": evidence,
        "graph": _graph(db, findings),
        "queries": _queries(db, findings),
        "history": _history(history_db) if history_db is not None else None,
    }


def render(
    db: relate.Database,
    store: str = "<store>",
    history_db: relate.Database | None = None,
    live: str | None = None,
) -> str:
    """The viewer page. `live` links the Queries tab to a page that runs them live."""
    payload = collect(db, history_db) if history_db is not None else collect(db)
    data = {**payload, "store": store, "live": live}
    blob = json.dumps(data, sort_keys=True).replace("</", "<\\/")
    template = resources.files("foothold.data").joinpath("view.html").read_text()
    title = f"Foothold: {data['scan'].get('input', 'scan')}"
    head, tail = template.split("/*__DATA__*/null")
    return head.replace("__TITLE__", _escape(title)) + blob + tail


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
