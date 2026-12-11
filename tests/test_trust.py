"""Outside footholds from role trust policies (scouts/trust.py), on the Globex fixture."""

from __future__ import annotations

from pathlib import Path

import pytest

from foothold.config import ConfigError, load_config
from foothold.fixes.verify import plan_fixes
from foothold.paths import load_findings
from foothold.scan import run_scan
from foothold.store import open_store

ROOT = Path(__file__).resolve().parent.parent
TRUST = ROOT / "fixtures" / "trust"


@pytest.fixture(scope="module")
def store(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("trust") / "trust.rl"
    run_scan(TRUST, out)
    return out


@pytest.fixture(scope="module")
def findings(store):
    with open_store(store, readonly=True) as db:
        return {f.foothold["key"]: f for f in load_findings(db)}


def _first_hop(f):
    return f.hops[0]


def test_a_role_that_trusts_any_repository_is_reachable_from_anyone(findings) -> None:
    f = findings["github:anyone"]
    assert f.verdict == "reachable"
    hop = _first_hop(f)
    assert hop.type == "ASSUMES_VIA_OIDC" and hop.dst["name"] == "gha-release"
    assert "any repository" in hop.detail


def test_an_org_wide_subject_is_unknown(findings) -> None:
    f = findings["github:org:globex"]
    assert f.verdict == "unknown"
    assert _first_hop(f).dst["name"] == "gha-org-reader"


def test_another_account_is_a_foothold_and_an_external_id_leaves_it_unknown(findings) -> None:
    vendor = findings["aws:account:444455556666"]
    assert vendor.verdict == "unknown"
    assert "sts:ExternalId" in _first_hop(vendor).detail
    sibling = findings["aws:account:555566667777"]
    assert sibling.verdict == "reachable"
    assert sibling.foothold["name"].endswith("(trusted)")


def test_foothold_kinds_keep_trusted_accounts_apart_from_outsiders(store) -> None:
    from foothold.store import query

    with open_store(store, readonly=True) as db:
        kinds = {
            r["key"]: r["kind"]
            for r in query(db, "MATCH (n:Identity) RETURN n.key AS key, n.kind AS kind")
        }
    assert kinds["aws:account:555566667777"] == "trusted-account"
    assert kinds["aws:account:444455556666"] == "third-party"
    assert kinds["aws:any-account"] == "external"
    assert kinds["github:org:globex"] == "org-member"


def test_principal_star_lets_any_account_in_unless_the_org_condition_holds(findings) -> None:
    f = findings["aws:any-account"]
    assert f.verdict == "reachable"
    # org-only-read requires aws:PrincipalOrgID, which an outside account cannot meet.
    assert _first_hop(f).dst["name"] == "legacy-public-read"
    assert f.alternatives == 0


def test_a_role_pinned_to_one_branch_lets_no_outsider_in(findings) -> None:
    for f in findings.values():
        assert all(h.dst.get("name") != "gha-deploy" for h in f.hops)


def test_tested_fixes_close_each_trust_route(tmp_path) -> None:
    plans = {p.finding.foothold["key"]: p for p in plan_fixes(TRUST, workdir=tmp_path)}
    best = {k: (p.best.candidate.id if p.best else None) for k, p in plans.items()}
    assert best["github:anyone"] == "narrow-oidc-sub:gha-release"
    assert plans["github:anyone"].best.keeps_intended  # the release job still uploads
    assert best["aws:any-account"] == "trust-own-account:legacy-public-read"
    assert best["aws:account:444455556666"] == "remove-trust-account:444455556666@vendor-audit"
    assert best["aws:account:555566667777"] == "remove-trust-account:555566667777@sibling-ops"


def test_trusted_accounts_must_be_account_numbers(tmp_path) -> None:
    (tmp_path / "foothold.yml").write_text(
        'org: x\naws_account: "111122223333"\ntrusted_accounts: ["prod"]\n'
    )
    with pytest.raises(ConfigError, match="12 digits"):
        load_config(tmp_path)
