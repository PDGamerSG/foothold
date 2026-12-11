from conftest import ROOT

from foothold import plan
from foothold.cli import main
from foothold.store import open_store, query

STORE = ROOT / "stores" / "acme.rl"


def test_the_plan_needs_fewer_patches_than_findings():
    with open_store(STORE, readonly=True) as db:
        steps = plan.choose(db)
    assert 0 < len(steps) < 12
    assert len(set(steps)) == len(steps)


def test_patches_without_manual_inputs_come_first():
    with open_store(STORE, readonly=True) as db:
        steps, needs = plan.choose_with_needs(db)
    flags = [bool(needs.get(s)) for s in steps]
    assert flags == sorted(flags)


def test_the_plan_is_verified_as_one_change(acme):
    with open_store(STORE, readonly=True) as db:
        steps = plan.choose(db)
        closes = plan.closes_of(db)
    expect = sorted({f for s in steps for f in closes[s]})
    result = plan.verify(acme, steps, expect=expect)
    assert result.remaining == []
    assert result.uncovered == ["F-1df10a"]
    assert result.broken_flows == []
    assert result.opened == []
    assert result.dropped == []
    assert result.patch.startswith("--- ")
    assert len(result.closed) == 12
    # One step pins an action to a SHA nobody has resolved yet: verified, but not ready.
    assert result.verified and result.pending and not result.ready
    assert result.to_dict()["ready"] is False
    assert result.to_dict()["pending"] == result.pending


def test_the_committed_store_holds_the_verified_plan():
    with open_store(STORE, readonly=True) as db:
        rows = query(
            db,
            "MATCH (p:Plan {key: 'plan'})-[i:INCLUDES]->(x:Fix) "
            "RETURN i.order AS o, x.candidate AS c ORDER BY o",
        )
        closed = query(db, "MATCH (:Plan)-[:CLOSES]->(f:Finding) RETURN count(f) AS n")
        steps = plan.choose(db)
    assert [r["c"] for r in rows] == steps
    assert closed[0]["n"] == 12


def test_fix_plan_writes_one_patch_per_step_and_the_whole_plan(acme, tmp_path, capsys):
    out = tmp_path / "patches"
    store = tmp_path / "acme.rl"
    assert main(["scan", str(acme), "--out", str(store)]) == 0
    assert main(["fix", str(acme), "--plan", "--store", str(store), "--patch-dir", str(out)]) == 0
    text = capsys.readouterr().out
    assert "close 12 of 13 paths" in text and "verified as one change" in text
    files = sorted(p.name for p in out.iterdir())
    assert "plan.patch" in files and len(files) >= 3
    with open_store(store, readonly=True) as db:
        assert query(db, "MATCH (p:Plan) RETURN count(p) AS n")[0]["n"] == 1
