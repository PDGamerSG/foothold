import json
import shutil
import subprocess
from dataclasses import replace

import pytest

from foothold.agent import decide_by_rules
from foothold.cli import main
from foothold.fixes import verify
from foothold.fixes.record import load_fixes, record_plan
from foothold.fixes.templates import PLACEHOLDER_SHA, Candidate
from foothold.fixes.verify import plan_fix, plan_fixes
from foothold.scan import run_scan
from foothold.store import open_store

OUTSIDER_DATA = "F-5b7793"
MAINTAINER_DATA = "F-66d765"
PRIYA_DATA = "F-1a552d"


@pytest.fixture(scope="module")
def plans(request):
    acme = request.config.rootpath / "fixtures" / "acme"
    return {p.finding.id: p for p in plan_fixes(acme)}


# Lena's own laptop reaches the customer bucket because her work needs it (intended flow
# lena-reads-customers). Every candidate that closes the path breaks that flow, so the
# honest answer is "no fix", not a fix that breaks the business.
NO_FIX_KEEPS_FLOWS = {"F-1df10a"}


def test_every_acme_path_has_a_tested_fix(plans):
    assert len(plans) == 13
    for plan in plans.values():
        if plan.finding.id in NO_FIX_KEEPS_FLOWS:
            assert plan.best is None
            continue
        assert plan.best is not None, plan.finding.id
        assert plan.best.closes and plan.best.keeps_intended and not plan.best.opened


def test_the_path_without_a_fix_is_only_closed_by_breaking_lenas_work(plans):
    plan = plans["F-1df10a"]
    closing = [r for r in plan.results if r.routes_after < r.routes_before]
    assert closing
    assert all(r.status != "accepted" for r in plan.results)


def test_verifier_rejects_strengthening_an_existing_finding(acme, tmp_path, monkeypatch):
    original = verify.analyze(acme, tmp_path / "original.rl")
    target, other = original.findings[:2]
    before = replace(original, findings=[target, replace(other, verdict="unknown")])
    after = replace(original, findings=[other])
    monkeypatch.setattr(verify, "analyze", lambda *_: after)
    candidate = Candidate("narrow", "example", "Narrow sample access", "", [])

    result = verify.try_candidate(before, target.id, candidate, tmp_path, before)

    assert result.closes and result.keeps_intended and result.opened == []
    assert result.status == "opens-paths"
    assert result.strengthened == [other.id]
    assert f"strengthens {other.id}" in result.summary()
    decision = decide_by_rules(verify.FixPlan(target, results=[result]))
    assert decision.recommended is None
    assert other.id in decision.rejected[0].cites


def test_outsider_fix_keeps_previews_working(plans):
    plan = plans[OUTSIDER_DATA]
    assert plan.best.candidate.template == "scope-passrole"
    status = {r.candidate.id: r for r in plan.results}
    # Removing any of the three permissions closes the path but breaks a preview flow.
    assert status["remove-action:iam:PassRole@gha-preview"].broken_flows == ["preview-exec-role"]
    assert status["remove-action:lambda:CreateFunction@gha-preview"].broken_flows == [
        "preview-functions"
    ]
    assert status["drop-id-token:acme/web:preview.yml#build"].status == "breaks-intended"
    # Fixing the trigger alone is also a valid fix; fixing one symptom is not.
    assert status["pr-target-to-pr:acme/web:preview.yml#build"].status == "accepted"
    assert status["checkout-base:acme/web:preview.yml#build"].status == "no-effect"
    assert status["narrow-oidc-sub:gha-preview"].status == "no-effect"
    assert '"iam:PassedToService": "lambda.amazonaws.com"' in plan.best.diff


def test_unpinned_action_fix_is_a_pin(plans):
    plan = plans[MAINTAINER_DATA]
    best = plan.best
    assert best.candidate.template == "pin-action"
    assert PLACEHOLDER_SHA in best.diff and best.candidate.needs
    deploy = {r.candidate.id: r for r in plan.results}
    assert deploy["remove-action:lambda:UpdateFunctionCode@gha-deploy-api"].broken_flows == [
        "deploy-api"
    ]


def test_resolver_fills_in_the_sha(acme):
    sha = "a" * 40
    plan = plan_fix(acme, MAINTAINER_DATA, resolve=lambda name, ref: sha)
    assert f"@{sha} # v45" in plan.best.diff
    assert not plan.best.candidate.needs


def test_paths_with_several_routes_get_a_combined_fix(plans):
    plan = plans[PRIYA_DATA]
    assert plan.combined
    assert [s.candidate.template for s in plan.steps] == ["remove-action", "scope-passrole"]
    assert plan.best.routes_before == 3 and plan.best.routes_after == 0


def test_best_patch_applies_and_closes_the_path(acme, tmp_path, plans):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    patch = tmp_path / "fix.patch"
    patch.write_text(plans[OUTSIDER_DATA].best.diff)
    subprocess.run(["git", "apply", str(patch)], cwd=root, check=True)
    after = run_scan(root, tmp_path / "after.rl")
    assert OUTSIDER_DATA not in {f.id for f in after.findings}
    assert {f.verdict for f in after.flows} == {"reachable"}


def test_results_are_recorded_in_the_store(acme, tmp_path, plans):
    out = tmp_path / "acme.rl"
    run_scan(acme, out)
    plan = plans[OUTSIDER_DATA]
    with open_store(out) as db:
        assert record_plan(db, plan) == len(plan.results)
        rows = [r["fix"] for r in load_fixes(db, OUTSIDER_DATA)]
    assert rows[0]["best"] and rows[0]["template"] == "scope-passrole"
    assert {r["status"] for r in rows} >= {"accepted", "breaks-intended", "no-effect"}


def test_cli_fix(acme, tmp_path, capsys):
    out = tmp_path / "acme.rl"
    run_scan(acme, out)
    patch = tmp_path / "best.patch"
    args = ["fix", str(acme), "F-088e2e", "--store", str(out), "--patch", str(patch)]
    assert main(args) == 0
    text = capsys.readouterr().out
    assert "Best tested fix" in text and "Recorded" in text
    assert "iam:CreatePolicyVersion" in patch.read_text()
    assert main(["fix", str(acme), "F-088e2e", "--json", "--store", str(out)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["best"]["template"] == "remove-action"
    assert main(["fix", str(acme), "F-nope"]) == 2
