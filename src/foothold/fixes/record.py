"""Write fix results into a scan store as (:Fix)-[:TESTED]->(:Finding)."""

from __future__ import annotations

from pathlib import Path

import relate

from foothold import links
from foothold.fixes.verify import FixPlan, FixResult
from foothold.scan import input_digest
from foothold.store import query


def store_matches_inputs(db: relate.Database, root: Path) -> bool:
    rows = query(db, "MATCH (s:Scan {key: 'scan'}) RETURN s.input_sha256 AS sha")
    return bool(rows) and rows[0]["sha"] == input_digest(root.resolve())


def _props(plan: FixPlan, r: FixResult, rank: int) -> dict:
    c = r.candidate
    return {
        "template": c.template,
        "candidate": c.id,
        "title": c.title,
        "rationale": c.rationale,
        "needs": c.needs,
        "status": r.status,
        "summary": r.summary(),
        "best": plan.best is r,
        "rank": rank,
        "diff": r.diff,
        "lines_changed": r.lines_changed,
        "routes_before": r.routes_before,
        "routes_after": r.routes_after,
        "also_closed": r.also_closed,
        "opened": r.opened,
        "strengthened": r.strengthened,
        "broken_flows": r.broken_flows,
        "hop": c.hop,
        "error": r.error,
    }


def record_plan(db: relate.Database, plan: FixPlan) -> int:
    """Replace earlier fix results for this finding. Returns the number written."""
    fid = plan.finding.id
    db.execute("MATCH (x:Fix {finding: $id}) DETACH DELETE x", {"id": fid})
    results = list(plan.results)
    if plan.best is not None and plan.best not in results:
        results.insert(0, plan.best)
    for rank, r in enumerate(results, 1):
        db.execute(
            "MATCH (f:Finding {key: $finding}) "
            "MERGE (x:Fix {key: $key}) SET x += $props, x.finding = $finding "
            "MERGE (x)-[t:TESTED]->(f) "
            "SET t.closes = $closes, t.keeps_intended = $keeps, t.broken_flows = $broken, "
            "t.status = $status",
            {
                "finding": fid,
                "key": f"{fid}/{r.candidate.id}",
                "props": _props(plan, r, rank),
                "closes": r.closes,
                "keeps": r.keeps_intended,
                "broken": r.broken_flows,
                "status": r.status,
            },
        )
        closed = ([fid] if r.closes else []) + list(r.also_closed)
        links.link_fix(
            db, f"{fid}/{r.candidate.id}", closed, r.broken_flows, links.patched_files(r.diff)
        )
    return len(results)


def load_fixes(db: relate.Database, finding_id: str) -> list[dict]:
    return query(
        db,
        "MATCH (x:Fix)-[:TESTED]->(:Finding {key: $id}) RETURN x {.*} AS fix ORDER BY x.rank",
        {"id": finding_id},
    )
