"""The functions behind `foothold mcp`: security questions over a scan store.

Each function takes an open read-only Relate database first and returns plain,
JSON-ready data. `check_edit` instead takes the input folder, because it scans a copy
of the inputs with the edit applied, the way `foothold gate` does.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import relate

from foothold import queries
from foothold.paths import evidence_for, load_findings
from foothold.store import query
from foothold.vocab import VIEW_VERB, verb


def _name(node: dict) -> str:
    if node.get("label") == "Job":
        return node["key"].replace(".github/workflows/", "")
    return str(node.get("name") or node["key"])


def _route(f) -> list[str]:
    return [_name(f.hops[0].src)] + [_name(h.dst) for h in f.hops]


def _finding(db: relate.Database, finding_id: str):
    found = next((f for f in load_findings(db) if f.id == finding_id), None)
    if found is None:
        known = ", ".join(f.id for f in load_findings(db))
        raise ValueError(f"no finding {finding_id} in this store; known: {known}")
    return found


def _resolve(db: relate.Database, text: str, labels: tuple[str, ...] = ()) -> dict:
    matches = queries.resolve_node(db, text, labels)
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ValueError(f"no node with key or name {text!r}")
    keys = ", ".join(m["key"] for m in matches)
    raise ValueError(f"{text!r} matches {len(matches)} nodes; give one key: {keys}")


def list_paths(db: relate.Database, to: str = "") -> list[dict]:
    """Every finding, optionally only those whose crown-jewel ARN contains `to`."""
    return [
        {
            "id": f.id,
            "verdict": f.verdict,
            "foothold": _name(f.foothold),
            "jewel": _name(f.jewel),
            "route": _route(f),
            "hops": len(f.hops),
            "other_routes": f.alternatives,
            "model_dependent": f.model_dependent,
        }
        for f in load_findings(db)
        if to in f.jewel["key"]
    ]


def explain_path(db: relate.Database, finding_id: str) -> dict:
    """Every hop of a finding's best route with the file, line and text behind it."""
    f = _finding(db, finding_id)
    evidence = evidence_for(db, sorted({k for h in f.hops for k in h.evidence}))
    hops = []
    for i, h in enumerate(f.hops, 1):
        hops.append(
            {
                "step": i,
                "from": _name(h.src),
                "type": h.type,
                "verb": verb(VIEW_VERB, h.type),
                "to": _name(h.dst),
                "verdict": h.verdict,
                "technique": h.technique,
                "technique_name": h.technique_name,
                "detail": h.detail,
                "edge": h.id,
                "evidence": [
                    {
                        "file": evidence[k]["file"],
                        "line": evidence[k]["line"],
                        "excerpt": evidence[k]["excerpt"],
                    }
                    for k in h.evidence
                    if k in evidence
                ],
            }
        )
    return {
        "id": f.id,
        "verdict": f.verdict,
        "foothold": _name(f.foothold),
        "jewel": _name(f.jewel),
        "layers": f.layers,
        "other_routes": f.alternatives,
        "model_dependent": f.model_dependent,
        "hops": hops,
    }


def choke_points(db: relate.Database, limit: int = 10) -> list[dict]:
    """Nodes that the most routes from a foothold to a crown jewel pass through."""
    return queries.run(db, "choke-points")[: max(limit, 0)]


def blast_radius(db: relate.Database, node: str) -> dict:
    """Everything one identity, credential, job or role reaches (crown jewels first)."""
    start = _resolve(db, node)
    return {
        "start": start,
        "reach": queries.plain(queries.run(db, "blast-radius", key=start["key"])),
    }


def who_can_reach(db: relate.Database, jewel: str) -> dict:
    """Every identity, credential, job and role with a route to one crown jewel."""
    target = _resolve(db, jewel, ("Resource",))
    return {"jewel": target, "reach": queries.run(db, "who-can-reach", jewel=target["key"])}


def tested_fixes(db: relate.Database, finding_id: str) -> list[dict]:
    """Fixes tested against a finding: what each closed and broke, and its patch."""
    _finding(db, finding_id)
    rows = query(
        db,
        "MATCH (x:Fix)-[:TESTED]->(:Finding {key: $id}) "
        "RETURN x.candidate AS candidate, x.title AS title, x.status AS status, "
        "x.best AS best, x.rank AS rank, x.needs AS needs, x.lines_changed AS lines_changed, "
        "x.diff AS patch, "
        "COLLECT { MATCH (x)-[:CLOSES]->(f:Finding) RETURN f.key ORDER BY f.key } AS closes, "
        "COLLECT { MATCH (x)-[:BREAKS]->(i:IntendedFlow) RETURN i.key ORDER BY i.key } AS breaks "
        "ORDER BY rank",
        {"id": finding_id},
    )
    return [{k: v for k, v in r.items() if k != "rank"} for r in rows]


def check_policies(db: relate.Database, only: str = "") -> dict:
    """Foothold's built-in guardrail policies on the store: which pass, which fail, and
    the rows that break each failing one."""
    from foothold import policies

    chosen = policies.select([], [only] if only else None)
    results = policies.run(db, chosen)
    return {
        "summary": policies.summary(results),
        "policies": [r.as_dict() for r in results],
    }


def pulse(db: relate.Database, category: str = "") -> dict:
    """Where the team's security calls and the scan disagree (a store from `foothold meetings
    link`): contradicted fixes, unrecorded acceptances, expiring exceptions, undiscussed
    routes."""
    from foothold import pulse as pulse_mod

    if not query(db, "MATCH (m:Meeting) RETURN m.key AS k LIMIT 1"):
        return {"risks": [], "note": "this store has no meetings; see `foothold meetings link`"}
    items = pulse_mod.risks(db)
    if category:
        items = [r for r in items if r["category"] == category]
    return {"risks": items, "categories": pulse_mod.CATEGORIES}


def run_cypher(db: relate.Database, cypher: str) -> list[dict]:
    """Rows of any read-only Cypher query. The store is open read-only, so writes fail."""
    return queries.plain(query(db, cypher))


def check_edit(root: str | Path, file_path: str, new_content: str) -> dict[str, Any]:
    """Would writing new_content to file_path open a path or break an intended flow?"""
    from foothold.gate import check

    path = Path(file_path)
    if not path.is_absolute():
        path = Path(root).resolve() / path
    result = check(
        root,
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(path), "content": new_content},
        },
    )
    d = result.diff
    return {
        "decision": result.decision,
        "reason": result.reason,
        "opened": sorted(c.id for c in d.regressions) if d else [],
        "broken_flows": sorted(c.id for c in d.broken_flows) if d else [],
    }


def check_patch(root: str | Path, patch: str) -> dict[str, Any]:
    """Would applying this unified diff (paths relative to the input folder) open a path
    or break an intended flow? Also lists the paths it closes."""
    from foothold.gate import PatchError, check_patch

    try:
        result = check_patch(root, patch)
    except PatchError as exc:
        return {"decision": "error", "reason": str(exc), "opened": [], "closed": []}
    d = result.diff
    return {
        "decision": result.decision,
        "reason": result.reason,
        "opened": sorted(c.id for c in d.regressions) if d else [],
        "closed": sorted(c.id for c in d.closed) if d else [],
        "broken_flows": sorted(c.id for c in d.broken_flows) if d else [],
    }
