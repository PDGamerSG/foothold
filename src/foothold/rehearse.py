"""Rehearse each tested fix inside a Relate transaction, and compare with the rescan.

`foothold fix` proves a fix by editing a copy of the input files and scanning again. That proof
stays the one Foothold trusts. A rehearsal is a second, independent check that needs only the
graph: on a copy of the store it opens a transaction, deletes the relationships the fix cuts
(the hops recorded in `Fix.hop`), counts every route from a foothold to a crown jewel again, and
rolls the transaction back. The findings whose foothold no longer reaches their crown jewel are
the ones the cut closes in the graph.

Where the two disagree, the rescan is right, and the rehearsal shows why Foothold does not prove
fixes by deleting edges: an edit can change more than the hop it names (scoping iam:PassRole
removes several escalations), and an edit can fail to remove the fact it targets at all (checking
out the base branch leaves the title injection in place).
"""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import relate

from foothold.queries import MAX_HOPS, A
from foothold.store import query

ROUTE_COUNT = (
    f"MATCH p = ACYCLIC (s:Identity {{foothold: true}})-[:{A}]->{{1,{MAX_HOPS}}}"
    "(t:Resource {crown_jewel: true}) "
    "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') "
    "RETURN s.key AS foothold, t.key AS jewel, count(DISTINCT p) AS routes"
)
CUT = "MATCH ()-[r]->() WHERE r.id IN $cut DELETE r"
FINDINGS = (
    "MATCH (f:Finding)-[:STARTS_AT]->(s) MATCH (f)-[:REACHES]->(t) "
    "RETURN f.key AS id, s.key AS foothold, t.key AS jewel"
)
FIXES = (
    "MATCH (x:Fix) WHERE x.hop IS NOT NULL AND x.hop <> '' "
    "RETURN x.candidate AS candidate, x.title AS title, x.hop AS hop, x.status AS status, "
    "COLLECT { MATCH (x)-[:CLOSES]->(f:Finding) RETURN f.key } AS closes "
    "ORDER BY candidate"
)
EDGE = "MATCH (a)-[r]->(b) WHERE r.id IN $cut RETURN r.id AS id, a.name AS src, b.name AS dst"


@dataclass
class Rehearsal:
    candidate: str
    title: str
    status: str
    cut: list[str]
    cut_names: list[str]
    routes_before: int
    routes_after: int
    graph_closed: list[str]
    rescan_closed: list[str]
    rolled_back: bool
    notes: list[str] = field(default_factory=list)

    @property
    def agrees(self) -> bool:
        return set(self.graph_closed) == set(self.rescan_closed)

    @property
    def overclaims(self) -> bool:
        """Deleting the hop closes a finding that the rescan keeps open."""
        return bool(set(self.graph_closed) - set(self.rescan_closed))

    def as_dict(self) -> dict:
        return {**self.__dict__, "agrees": self.agrees, "overclaims": self.overclaims}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _routes(db: relate.Database) -> dict[tuple[str, str], int]:
    return {(r["foothold"], r["jewel"]): r["routes"] for r in query(db, ROUTE_COUNT)}


def rehearse_store(db: relate.Database) -> list[Rehearsal]:
    """Rehearse every fix with a recorded hop on a writable store, rolling back each time."""
    if not db.supports_transactions():
        raise RuntimeError("this Relate build does not support transactions")
    findings = query(db, FINDINGS)
    before = _routes(db)
    total_before = sum(before.values())
    rels_before = db.relationship_count()

    merged: dict[str, dict] = {}
    for row in query(db, FIXES):
        m = merged.setdefault(
            row["candidate"],
            {"title": row["title"], "hop": row["hop"], "status": row["status"], "closes": set()},
        )
        m["closes"].update(row["closes"] or [])
        if row["status"] == "accepted":  # a candidate tested on several findings keeps its best
            m["status"] = "accepted"

    out = []
    for candidate, m in merged.items():
        cut = [h for h in m["hop"].split(",") if h]
        names = [f"{e['src']} -> {e['dst']}" for e in query(db, EDGE, {"cut": cut})]
        db.begin_transaction()
        try:
            db.execute(CUT, {"cut": cut})
            after = _routes(db)
        finally:
            db.rollback_transaction()
        rolled_back = db.relationship_count() == rels_before
        closed = sorted(
            f["id"]
            for f in findings
            if before.get((f["foothold"], f["jewel"]), 0) > 0
            and after.get((f["foothold"], f["jewel"]), 0) == 0
        )
        r = Rehearsal(
            candidate=candidate,
            title=m["title"],
            status=m["status"],
            cut=cut,
            cut_names=names,
            routes_before=total_before,
            routes_after=sum(after.values()),
            graph_closed=closed,
            rescan_closed=sorted(m["closes"]),
            rolled_back=rolled_back,
        )
        if not r.agrees:
            extra = sorted(set(r.rescan_closed) - set(r.graph_closed))
            over = sorted(set(r.graph_closed) - set(r.rescan_closed))
            if extra:
                r.notes.append(
                    "the rescan also closes " + ", ".join(extra) + ": the edit changes more than "
                    "the hop it names"
                )
            if over:
                r.notes.append(
                    "deleting the hop would close " + ", ".join(over) + ", but the rescan keeps "
                    "it: the edit does not remove that fact, or the route comes back another way"
                )
        out.append(r)
    return out


def rehearse(store: str | Path) -> tuple[list[Rehearsal], bool]:
    """Rehearse on a temporary copy of `store`. Returns the rehearsals and whether the original
    file is byte for byte unchanged afterwards (it is never opened for writing)."""
    store = Path(store)
    digest = _sha256(store)
    with tempfile.TemporaryDirectory(prefix="foothold-rehearse-") as tmp:
        copy = Path(tmp) / store.name
        shutil.copy2(store, copy)
        db = relate.Database(str(copy))
        try:
            results = rehearse_store(db)
        finally:
            db.close()
    return results, _sha256(store) == digest
