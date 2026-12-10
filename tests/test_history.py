import json
import shutil

import pytest
from conftest import ROOT

from foothold import history
from foothold.cli import main
from foothold.scan import run_scan
from foothold.store import open_store, query

PASS_ROLE = '"lambda:InvokeFunction",\n                  "iam:PassRole"\n'
NO_PASS_ROLE = '"lambda:InvokeFunction"\n'
CLOSED_BY_FIX = {"F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"}


@pytest.fixture(scope="module")
def scans(tmp_path_factory):
    """Three scans: the fixture, a fixed copy (four paths closed), the fixture again."""
    tmp = tmp_path_factory.mktemp("history")
    acme = ROOT / "fixtures" / "acme"
    fixed = tmp / "fixed"
    shutil.copytree(acme, fixed)
    authz = fixed / "aws" / "authz.json"
    authz.write_text(authz.read_text().replace(PASS_ROLE, NO_PASS_ROLE))
    out = {}
    for name, root in (("r1", acme), ("r2", fixed), ("r3", acme)):
        out[name] = tmp / f"{name}.rl"
        run_scan(root, out[name])
    return out


@pytest.fixture
def store(scans, tmp_path):
    path = tmp_path / "history.rl"
    for i, rev in enumerate(("r1", "r2", "r3"), 1):
        history.add(scans[rev], path, rev, at=f"2026-12-0{i}T10:00:00Z")
    return path


def test_a_closed_and_reopened_finding_has_three_events(store):
    with open_store(store, readonly=True) as db:
        events = history.timeline(db, "F-5b7793")
    assert [(e["event"], e["revision"]) for e in events] == [
        ("first seen", "r1"),
        ("closed", "r2"),
        ("reopened", "r3"),
    ]


def test_adding_the_same_revision_twice_changes_nothing(store, scans):
    def counts():
        with open_store(store, readonly=True) as db:
            return db.node_count(), db.relationship_count()

    before = counts()
    history.add(scans["r2"], store, "r2", at="2026-12-02T10:00:00Z")
    assert counts() == before


def test_revisions_are_chained_in_time_order(store, scans):
    # Added out of order, a revision still takes its place by time.
    history.add(scans["r1"], store, "r0", at="2026-11-30T10:00:00Z")
    with open_store(store, readonly=True) as db:
        chain = query(
            db,
            "MATCH (x:Scan)-[:NEXT]->(y:Scan) RETURN x.key AS a, y.key AS b ORDER BY x.at",
        )
        revs = history.revisions(db)
    assert [(r["a"], r["b"]) for r in chain] == [("r0", "r1"), ("r1", "r2"), ("r2", "r3")]
    assert [r["open"] for r in revs] == [13, 13, 9, 13]


def test_which_revision_opened_the_most_paths_is_one_traversal(store):
    with open_store(store, readonly=True) as db:
        rows = query(
            db,
            "MATCH (s:Scan)<-[:FIRST_SEEN_IN]-(f:Finding) "
            "RETURN s.key AS rev, count(f) AS opened ORDER BY opened DESC",
        )
    assert rows == [{"rev": "r1", "opened": 13}]


def test_history_show_prints_the_finding_events_in_order(store, capsys):
    assert main(["history", "show", str(store), "--finding", "F-5b7793"]) == 0
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    events = [ln for ln in lines if ln.lstrip().startswith(("first seen", "closed", "reopened"))]
    assert [e.split()[0] for e in events] == ["first", "closed", "reopened"]
    assert "r1" in events[0] and "r2" in events[1] and "r3" in events[2]


def test_history_show_lists_revisions_as_json(store, capsys):
    assert main(["history", "show", str(store), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [r["revision"] for r in data["revisions"]] == ["r1", "r2", "r3"]
    assert data["revisions"][1]["closed"] == sorted(CLOSED_BY_FIX)


def test_history_add_command_and_viewer(scans, tmp_path, capsys):
    path = tmp_path / "h.rl"
    for i, rev in enumerate(("r1", "r2"), 1):
        args = ["history", "add", str(scans[rev]), "--into", str(path), "--revision", rev]
        assert main([*args, "--at", f"2026-12-0{i}T00:00:00Z"]) == 0
    from foothold.view import collect

    with open_store(scans["r1"], readonly=True) as db, open_store(path, readonly=True) as h:
        data = collect(db, history_db=h)
    assert [r["revision"] for r in data["history"]["revisions"]] == ["r1", "r2"]
    assert data["history"]["first_seen"]["F-5b7793"] == "r1"


def test_diff_with_history_names_the_paths_a_change_reopens(scans, tmp_path, capsys):
    path = tmp_path / "history.rl"
    history.add(scans["r1"], path, "r1", at="2026-12-01T10:00:00Z")
    history.add(scans["r2"], path, "r2", at="2026-12-02T10:00:00Z")
    # The change undoes the fix: base is the fixed scan, head the original.
    args = ["diff", str(scans["r2"]), str(scans["r1"]), "--history", str(path)]
    assert main([*args, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert {r["id"] for r in out["reopened"]} == CLOSED_BY_FIX
    r = next(r for r in out["reopened"] if r["id"] == "F-5b7793")
    assert (r["first_seen"], r["closed_in"], r["reopened_before"]) == ("r1", "r2", 0)
    assert main([*args, "--markdown"]) == 0
    md = capsys.readouterr().out
    assert "**Paths this change reopens**" in md
    assert "`F-5b7793` (Any GitHub user → acme-prod-customer-data) was closed in `r2`" in md
    assert "| **opened** | `F-5b7793` |" in md and "reachable, reopened" in md


def test_diff_history_ignores_paths_never_closed(scans, tmp_path, capsys):
    path = tmp_path / "history.rl"
    history.add(scans["r1"], path, "r1", at="2026-12-01T10:00:00Z")
    args = ["diff", str(scans["r2"]), str(scans["r1"]), "--history", str(path), "--json"]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["reopened"] == []
    assert main(["diff", str(scans["r2"]), str(scans["r1"]), "--history", "nope.rl"]) == 2
