"""foothold rehearse: each fix's cut in a Relate transaction, rolled back, against the rescan."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from foothold.cli import main
from foothold.rehearse import rehearse

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "stores" / "acme.rl"


@pytest.fixture(scope="module")
def results():
    rs, unchanged = rehearse(STORE)
    return {r.candidate: r for r in rs}, unchanged


def test_the_committed_store_is_never_changed(results) -> None:
    before = hashlib.sha256(STORE.read_bytes()).hexdigest()
    _, unchanged = rehearse(STORE)
    assert unchanged
    assert hashlib.sha256(STORE.read_bytes()).hexdigest() == before


def test_every_transaction_is_rolled_back(results) -> None:
    rs, _ = results
    assert rs and all(r.rolled_back for r in rs.values())
    assert len({r.routes_before for r in rs.values()}) == 1


def test_pinning_the_action_agrees_with_the_rescan(results) -> None:
    rs, _ = results
    pin = next(r for c, r in rs.items() if c.startswith("pin-action:"))
    assert pin.agrees
    assert pin.graph_closed == ["F-5d572c", "F-66d765"]
    assert pin.routes_after < pin.routes_before


def test_scoping_passrole_changes_more_than_its_hop(results) -> None:
    rs, _ = results
    r = rs["scope-passrole:gha-preview"]
    assert r.graph_closed == []
    assert "F-5b7793" in r.rescan_closed
    assert not r.agrees and not r.overclaims
    assert "changes more than the hop" in r.notes[0]


def test_edge_deletion_would_accept_a_fix_that_does_not_work(results) -> None:
    rs, _ = results
    r = rs["narrow-oidc-sub:gha-preview"]
    assert r.status == "no-effect"
    assert r.overclaims
    assert r.rescan_closed == []


def test_cli_json(capsys) -> None:
    assert main(["rehearse", str(STORE), "--json", "--disagreements"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["unchanged"] is True
    assert out["rehearsals"] and not any(r["agrees"] for r in out["rehearsals"])
