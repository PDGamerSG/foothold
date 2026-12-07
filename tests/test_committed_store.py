"""The committed demo store must match what the current code builds from the fixture.

When this fails, run `uv run scripts/refresh_store.sh` and commit stores/acme.rl.
"""

from dataclasses import asdict
from pathlib import Path

from foothold.paths import load_findings
from foothold.scan import run_scan
from foothold.store import open_store, query

STORE = Path(__file__).resolve().parents[1] / "stores" / "acme.rl"


def _snapshot(path):
    with open_store(path, readonly=True) as db:
        scope = query(db, "MATCH (s:Scan {key: 'scan'}) RETURN s.scope AS scope")
        return [asdict(f) for f in load_findings(db)], scope[0]["scope"] if scope else None


def test_committed_store_matches_a_fresh_scan(acme, tmp_path):
    fresh = tmp_path / "acme.rl"
    run_scan(acme, fresh)
    assert _snapshot(STORE) == _snapshot(fresh), (
        "stores/acme.rl is stale: run `uv run scripts/refresh_store.sh`"
    )


def test_committed_store_has_an_accepted_fix_for_every_path():
    with open_store(STORE, readonly=True) as db:
        keys = query(db, "MATCH (f:Finding) RETURN f.key AS k ORDER BY k")
        best = query(
            db,
            "MATCH (x:Fix {best: true})-[t:TESTED]->(f:Finding) "
            "RETURN f.key AS k, t.status AS s, t.keeps_intended AS keeps ORDER BY k",
        )
    # F-1df10a: Lena's own access, which every candidate fix breaks (see test_fixes.py).
    assert [b["k"] for b in best] == [k["k"] for k in keys if k["k"] != "F-1df10a"]
    assert {b["s"] for b in best} == {"accepted"}
    assert all(b["keeps"] for b in best)
