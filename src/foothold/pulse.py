"""Pulse: what the team said about access, checked against what the graph shows.

Reads a store written by `foothold meetings link` and asks four questions, each one Cypher
query over the joined graph. No model ranks anything; scores are fixed weights.

- contradiction: a call says a fix is done, and the node it names is still on a reachable route
- unrecorded_acceptance: a call accepts a risk, and no exception in foothold.yml records it,
  so the pull request check still fails on it and nobody owns its expiry
- expiring: an accepted risk whose exception ends within the window (or already has)
- undiscussed: a reachable route that no call has mentioned and nobody has accepted
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Any

from foothold.store import query

CATEGORIES: dict[str, dict[str, str]] = {
    "contradiction": {
        "label": "A call says it is fixed; the graph still has the route",
        "why": "The fix someone reported is not in the configuration that was scanned, or it "
        "does not remove this hop. Rotating a key, for example, keeps the same rights.",
    },
    "unrecorded_acceptance": {
        "label": "A call accepted a risk that no exception records",
        "why": "Without an exception in foothold.yml the decision has no owner, no reason and "
        "no expiry, and the pull request check keeps failing on the route.",
    },
    "expiring": {
        "label": "An accepted risk is close to its expiry",
        "why": "When the exception ends the route fails the check again. Review it before then.",
    },
    "undiscussed": {
        "label": "A reachable route nobody has discussed",
        "why": "No call mentions any hop on this route, and no exception accepts it.",
    },
}
WEIGHT = {"contradiction": 0.9, "unrecorded_acceptance": 0.7, "expiring": 0.4, "undiscussed": 0.5}
SEVERITY_BONUS = {"high": 0.1, "medium": 0.05, "low": 0.0}
OUTSIDE = ("github:anyone", "maintainer:")

Q_CONTRADICTION = (
    "MATCH (m:Meeting)<-[:SAID_IN]-(u:Utterance)-[:CLAIMS_CLOSED]->(n)<-[:STEP]-"
    "(f:Finding {verdict: 'reachable'}) "
    "RETURN u.key AS utterance, n.key AS node, coalesce(n.name, n.key) AS node_name, "
    "f.key AS finding "
    "ORDER BY m.date, u.n, f.key"
)
Q_UNRECORDED = (
    "MATCH (m:Meeting)<-[:SAID_IN]-(u:Utterance {claim: 'accepted'})-[:DISCUSSES]->(f:Finding) "
    "WHERE NOT ()-[:ACCEPTS]->(f) "
    "RETURN u.key AS utterance, f.key AS finding ORDER BY m.date, u.n, f.key"
)
Q_EXPIRING = (
    "MATCH (e:Exception)-[:ACCEPTS]->(f:Finding) "
    "OPTIONAL MATCH (u:Utterance)-[:DISCUSSES]->(f) "
    "RETURN e.key AS exception, e.expires AS expires, e.reason AS reason, "
    "e.approved_by AS approved_by, e.evidence AS evidence, f.key AS finding, "
    "collect(u.key) AS utterances ORDER BY e.expires"
)
Q_UNDISCUSSED = (
    "MATCH (f:Finding) WHERE f.verdict = 'reachable' "
    "AND NOT ()-[:DISCUSSES]->(f) AND NOT ()-[:ACCEPTS]->(f) "
    "RETURN f.key AS finding ORDER BY f.key"
)


def _rid(*parts: str) -> str:
    return "P-" + hashlib.sha1("\x1f".join(parts).encode()).hexdigest()[:6]


def _findings(db) -> dict[str, dict]:
    out = {}
    for r in query(
        db,
        "MATCH (f:Finding) OPTIONAL MATCH (i {key: f.foothold}) OPTIONAL MATCH (j {key: f.jewel}) "
        "RETURN f.key AS id, f.foothold AS fkey, i.name AS foothold, j.name AS jewel, "
        "f.verdict AS verdict, f.path_json AS path",
    ):
        hops = json.loads(r["path"] or "[]")
        route = [hops[0]["src"]["name"]] + [h["dst"]["name"] for h in hops] if hops else []
        out[r["id"]] = {
            "id": r["id"],
            "foothold_key": r["fkey"],
            "foothold": r["foothold"] or r["fkey"],
            "jewel": r["jewel"],
            "verdict": r["verdict"],
            "route": route,
            "evidence": [e for h in hops for e in h.get("evidence", [])],
        }
    return out


def _utterances(db) -> dict[str, dict]:
    return {
        r["key"]: r
        for r in query(
            db,
            "MATCH (u:Utterance)-[:SAID_IN]->(m:Meeting) RETURN u.key AS key, u.speaker AS "
            "speaker, u.start AS start, u.text AS text, m.key AS meeting, m.title AS title, "
            "m.date AS date, m.source AS source",
        )
    }


def _evidence(db, keys: list[str], limit: int = 3) -> list[dict]:
    out = []
    for k in keys[:limit]:
        rows = query(
            db,
            "MATCH (e:Evidence {key: $k}) RETURN e.file AS file, e.line AS line, "
            "e.excerpt AS excerpt",
            {"k": k},
        )
        if rows:
            out.append({"kind": "evidence", **rows[0]})
    return out


def _said(u: dict) -> dict:
    return {
        "kind": "meeting",
        "meeting": u["meeting"],
        "title": u["title"],
        "date": u["date"],
        "utterance": u["key"],
        "start": u["start"],
        "speaker": u["speaker"],
        "text": u["text"],
    }


def _severity(f: dict) -> str:
    return "high" if f["foothold_key"].startswith(OUTSIDE) else "medium"


def _public(f: dict | None) -> dict | None:
    if f is None:
        return None
    return {k: f[k] for k in ("id", "foothold", "jewel", "verdict", "route")}


def risks(db, as_of: str | None = None, window_days: int = 365) -> list[dict]:
    """Every pulse risk, highest score first. as_of defaults to the latest meeting's date, so
    the result depends only on the store."""
    finds = _findings(db)
    utts = _utterances(db)
    if as_of is None:
        dates = [u["date"] for u in utts.values()]
        as_of = max(dates) if dates else dt.date.today().isoformat()
    today = dt.date.fromisoformat(as_of)
    out: list[dict] = []

    by_utt: dict[str, dict] = {}
    for r in query(db, Q_CONTRADICTION):
        g = by_utt.setdefault(r["utterance"], {"nodes": [], "findings": []})
        if r["node_name"] not in g["nodes"]:
            g["nodes"].append(r["node_name"])
        if r["finding"] not in g["findings"]:
            g["findings"].append(r["finding"])
    for ukey, g in by_utt.items():
        u = utts[ukey]
        fs = sorted(
            (finds[f] for f in g["findings"]), key=lambda f: (_severity(f) != "high", f["id"])
        )
        first = fs[0]
        what = ", ".join(g["nodes"])
        out.append(
            {
                "category": "contradiction",
                "severity": "high",
                "title": f"{u['speaker']} said the {what} fix was done; "
                f"{len(fs)} route{'s' if len(fs) != 1 else ''} through it "
                f"{'are' if len(fs) != 1 else 'is'} still reachable",
                "reason": f"On {u['date']} ({u['title']}) {u['speaker']} said it was closed. "
                f"The scan still finds {', '.join(f['id'] for f in fs)} through {what}, "
                f"for example {first['foothold']} to {first['jewel']}.",
                "finding": _public(first),
                "findings": [f["id"] for f in fs],
                "sources": [_said(u)] + _evidence(db, first["evidence"]),
                "cypher": Q_CONTRADICTION,
            }
        )

    by_utt = {}
    for r in query(db, Q_UNRECORDED):
        by_utt.setdefault(r["utterance"], []).append(r["finding"])
    for ukey, fids in by_utt.items():
        u = utts[ukey]
        fs = [finds[f] for f in fids]
        out.append(
            {
                "category": "unrecorded_acceptance",
                "severity": "high" if any(_severity(f) == "high" for f in fs) else "medium",
                "title": f"{u['speaker']} accepted the risk on {', '.join(fids)} in a call; "
                "foothold.yml has no exception for it",
                "reason": f"On {u['date']} ({u['title']}) the risk of {fs[0]['foothold']} "
                f"reaching {', '.join(sorted({f['jewel'] for f in fs}))} was accepted, but no "
                "exception records who approved it or when it ends.",
                "finding": _public(fs[0]),
                "findings": fids,
                "sources": [_said(u)] + _evidence(db, fs[0]["evidence"]),
                "cypher": Q_UNRECORDED,
            }
        )

    for r in query(db, Q_EXPIRING):
        if not r["expires"]:
            continue
        left = (dt.date.fromisoformat(r["expires"]) - today).days
        if left > window_days:
            continue
        f = finds.get(r["finding"])
        sev = "high" if left < 0 else "medium" if left <= 90 else "low"
        when = f"ended {-left} days ago" if left < 0 else f"ends in {left} days"
        sources = [_said(utts[k]) for k in r["utterances"] if k in utts]
        sources += _evidence(db, [r["evidence"]] if r["evidence"] else [])
        for s in sources:
            if s["kind"] == "evidence":
                s["kind"] = "config"
        out.append(
            {
                "category": "expiring",
                "severity": sev,
                "title": f"The accepted risk on {r['finding']} {when} ({r['expires']})",
                "reason": f"Approved by {r['approved_by'] or 'nobody named'}: "
                f"{r['reason'] or 'no reason given'}",
                "finding": _public(f),
                "findings": [r["finding"]],
                "sources": sources,
                "cypher": Q_EXPIRING,
            }
        )

    for r in query(db, Q_UNDISCUSSED):
        f = finds[r["finding"]]
        out.append(
            {
                "category": "undiscussed",
                "severity": _severity(f),
                "title": f"No call has discussed {f['foothold']} reaching {f['jewel']} ({f['id']})",
                "reason": f"The route has {len(f['route']) - 1} hops and none of them was "
                "named in a call. It is not accepted either.",
                "finding": _public(f),
                "findings": [f["id"]],
                "sources": _evidence(db, f["evidence"]),
                "cypher": Q_UNDISCUSSED,
            }
        )

    for r in out:
        r["score"] = round(WEIGHT[r["category"]] + SEVERITY_BONUS[r["severity"]], 2)
        r["id"] = _rid(r["category"], *r["findings"], r["title"])
    order = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda r: (-r["score"], order[r["severity"]], r["id"]))
    return out


def markdown(items: list[dict], store: str) -> str:
    """A review brief: every risk with its sources."""
    lines = [
        "# Foothold pulse",
        "",
        f"{len(items)} risk{'s' if len(items) != 1 else ''} from `{store}`: what the team said "
        "in calls, checked against the scan.",
        "",
    ]
    for cat, meta in CATEGORIES.items():
        group = [r for r in items if r["category"] == cat]
        if not group:
            continue
        lines += [f"## {meta['label']} ({len(group)})", "", meta["why"], ""]
        for r in group:
            lines += [f"### {r['severity'].upper()} {r['title']}", "", r["reason"], ""]
            if r.get("finding") and r["finding"]["route"]:
                lines += [f"Route: {' → '.join(r['finding']['route'])}", ""]
            for s in r["sources"]:
                if s["kind"] == "meeting":
                    lines.append(
                        f"- {s['title']}, {s['date']} {s['start']}, {s['speaker']}: “{s['text']}”"
                    )
                else:
                    lines.append(f"- `{s['file']}:{s['line']}` {s.get('excerpt') or ''}".rstrip())
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def as_json(db, store: str, as_of: str | None = None) -> dict[str, Any]:
    items = risks(db, as_of)
    by_cat: dict[str, int] = {}
    by_sev: dict[str, int] = {}
    for r in items:
        by_cat[r["category"]] = by_cat.get(r["category"], 0) + 1
        by_sev[r["severity"]] = by_sev.get(r["severity"], 0) + 1
    return {
        "store": store,
        "summary": {"total": len(items), "by_category": by_cat, "by_severity": by_sev},
        "categories": CATEGORIES,
        "risks": items,
        "markdown": markdown(items, store),
    }
