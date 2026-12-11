"""Findings across revisions, in a second, append-only Relate store.

A scan store is rebuilt on every scan, so it cannot remember. `foothold history add`
copies one scan's findings into a history store under a revision name:

    (:Scan {key: REV, at, input_sha256, open})
    (:Finding {key, foothold, jewel, foothold_name, jewel_name})
    (:Scan)-[:OBSERVED {verdict, signature, hop_count}]->(:Finding)
    (:Scan)-[:NEXT]->(:Scan)                    in `at` order

and after every add it derives, for each finding, when it was first seen, each
revision that closed it (the first later scan that does not observe it) and each
revision that reopened it:

    (:Finding)-[:FIRST_SEEN_IN]->(:Scan)
    (:Finding)-[:CLOSED_IN]->(:Scan)
    (:Finding)-[:REOPENED_IN]->(:Scan)

Adding a revision again replaces what that revision observed, so it is idempotent.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import relate

from foothold.paths import load_findings
from foothold.store import open_store, query

# The history store's own closed vocabulary.
LABELS: tuple[str, ...] = ("Scan", "Finding")
RELATIONSHIPS: tuple[str, ...] = ("OBSERVED", "NEXT", "FIRST_SEEN_IN", "CLOSED_IN", "REOPENED_IN")
DERIVED: tuple[str, ...] = ("NEXT", "FIRST_SEEN_IN", "CLOSED_IN", "REOPENED_IN")
EVENT = {"FIRST_SEEN_IN": "first seen", "CLOSED_IN": "closed", "REOPENED_IN": "reopened"}


def _utc(at: str) -> str:
    moment = datetime.fromisoformat(at.replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError(f"time needs a time zone: {at}")
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def add(scan: str | Path, into: str | Path, revision: str, at: str | None = None) -> dict:
    """Record one scan's findings as `revision`. Returns node and relationship counts."""
    with open_store(scan, readonly=True) as db:
        rows = query(db, "MATCH (s:Scan {key: 'scan'}) RETURN s {.*} AS s")
        if not rows:
            raise ValueError(f"{scan} holds no Foothold scan")
        meta = rows[0]["s"]
        findings = load_findings(db)
    when = _utc(at or meta.get("scanned_at") or datetime.now(UTC).isoformat())
    Path(into).parent.mkdir(parents=True, exist_ok=True)
    with open_store(into) as db:
        for label in LABELS:
            db.execute(
                f"CREATE CONSTRAINT history_{label.lower()}_key IF NOT EXISTS "
                f"FOR (n:{label}) REQUIRE n.key IS UNIQUE"
            )
        db.execute(
            "MERGE (s:Scan {key: $rev}) SET s.at = $at, s.input_sha256 = $sha",
            {"rev": revision, "at": when, "sha": meta.get("input_sha256", "")},
        )
        db.execute("MATCH (:Scan {key: $rev})-[o:OBSERVED]->() DELETE o", {"rev": revision})
        db.execute(
            "MATCH (s:Scan {key: $rev}) UNWIND $rows AS r "
            "MERGE (f:Finding {key: r.id}) "
            "SET f.foothold = r.foothold, f.jewel = r.jewel, "
            "f.foothold_name = r.foothold_name, f.jewel_name = r.jewel_name "
            "MERGE (s)-[o:OBSERVED]->(f) "
            "SET o.verdict = r.verdict, o.signature = r.signature, o.hop_count = r.hops",
            {
                "rev": revision,
                "rows": [
                    {
                        "id": f.id,
                        "foothold": f.foothold["key"],
                        "jewel": f.jewel["key"],
                        "foothold_name": f.foothold.get("name") or f.foothold["key"],
                        "jewel_name": f.jewel.get("name") or f.jewel["key"],
                        "verdict": f.verdict,
                        "signature": f.signature,
                        "hops": len(f.hops),
                    }
                    for f in findings
                ],
            },
        )
        db.execute("MATCH (f:Finding) WHERE NOT EXISTS { (f)<-[:OBSERVED]-() } DETACH DELETE f")
        _derive(db)
        return {"nodes": db.node_count(), "relationships": db.relationship_count()}


def _derive(db: relate.Database) -> None:
    """Rebuild NEXT and the first-seen, closed and reopened relationships."""
    for rel in DERIVED:
        db.execute(f"MATCH ()-[r:{rel}]->() DELETE r")
    scans = [r["key"] for r in query(db, "MATCH (s:Scan) RETURN s.key AS key ORDER BY s.at, key")]
    db.execute(
        "UNWIND $pairs AS p MATCH (a:Scan {key: p[0]}), (b:Scan {key: p[1]}) "
        "MERGE (a)-[:NEXT]->(b)",
        {"pairs": [[a, b] for a, b in zip(scans, scans[1:], strict=False)]},
    )
    seen: dict[str, set[str]] = {s: set() for s in scans}
    for r in query(db, "MATCH (s:Scan)-[:OBSERVED]->(f:Finding) RETURN s.key AS s, f.key AS f"):
        seen[r["s"]].add(r["f"])
    events: dict[str, list[list[str]]] = {rel: [] for rel in EVENT}
    for fid in sorted(set().union(*seen.values())) if seen else []:
        before, ever = False, False
        for s in scans:
            now = fid in seen[s]
            if now and not ever:
                events["FIRST_SEEN_IN"].append([fid, s])
            elif now and not before:
                events["REOPENED_IN"].append([fid, s])
            elif before and not now:
                events["CLOSED_IN"].append([fid, s])
            before, ever = now, ever or now
    for rel, pairs in events.items():
        db.execute(
            f"UNWIND $pairs AS p MATCH (f:Finding {{key: p[0]}}), (s:Scan {{key: p[1]}}) "
            f"MERGE (f)-[:{rel}]->(s)",
            {"pairs": pairs},
        )
    db.execute("MATCH (s:Scan) SET s.open = COUNT { (s)-[:OBSERVED]->() }")


def revisions(db: relate.Database) -> list[dict]:
    """Every revision in time order with what it opened, closed and reopened."""
    return query(
        db,
        "MATCH (s:Scan) RETURN s.key AS revision, s.at AS at, s.open AS open, "
        "COLLECT { MATCH (f:Finding)-[:FIRST_SEEN_IN]->(s) RETURN f.key ORDER BY f.key } "
        "AS opened, "
        "COLLECT { MATCH (f:Finding)-[:CLOSED_IN]->(s) RETURN f.key ORDER BY f.key } AS closed, "
        "COLLECT { MATCH (f:Finding)-[:REOPENED_IN]->(s) RETURN f.key ORDER BY f.key } "
        "AS reopened "
        "ORDER BY s.at, revision",
    )


def timeline(db: relate.Database, finding: str) -> list[dict]:
    """First seen, closed and reopened events of one finding, in time order."""
    rows = query(
        db,
        "MATCH (f:Finding {key: $id})-[r:FIRST_SEEN_IN|CLOSED_IN|REOPENED_IN]->(s:Scan) "
        "RETURN type(r) AS rel, s.key AS revision, s.at AS at ORDER BY s.at, revision",
        {"id": finding},
    )
    return [{"event": EVENT[r["rel"]], "revision": r["revision"], "at": r["at"]} for r in rows]


def reopens(db: relate.Database, ids: list[str]) -> list[dict]:
    """Of these finding IDs, the ones the history saw closed: for each, its foothold and
    crown jewel, the revision it was first seen in, the latest revision that closed it,
    and how often it was reopened before. A change that opens one of them reopens a path
    that was closed once."""
    if not ids:
        return []
    rows = query(
        db,
        "MATCH (f:Finding)-[:CLOSED_IN]->(c:Scan) WHERE f.key IN $ids "
        "MATCH (f)-[:FIRST_SEEN_IN]->(s:Scan) "
        "RETURN f.key AS id, f.foothold_name AS foothold, f.jewel_name AS jewel, "
        "s.key AS first_seen, s.at AS first_at, c.key AS closed_in, c.at AS closed_at, "
        "COUNT { (f)-[:REOPENED_IN]->() } AS reopened_before "
        "ORDER BY id, closed_at DESC, closed_in DESC",
        {"ids": sorted(set(ids))},
    )
    latest: dict[str, dict] = {}
    for r in rows:
        latest.setdefault(r["id"], r)
    return [latest[k] for k in sorted(latest)]


def first_seen(db: relate.Database) -> dict[str, str]:
    rows = query(db, "MATCH (f:Finding)-[:FIRST_SEEN_IN]->(s:Scan) RETURN f.key AS f, s.key AS s")
    return {r["f"]: r["s"] for r in rows}
