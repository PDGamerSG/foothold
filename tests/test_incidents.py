"""Replays of documented incident shapes, each a small fictional input folder.

Each folder reproduces the configuration an incident needed, not the attack. The test
checks that Foothold finds the incident's route, with the expected hops and verdict,
and that at least one tested fix closes it. See eval/incidents/README.md.
"""

import pytest
from conftest import ROOT

from foothold.fixes.verify import plan_fix
from foothold.scan import run_scan

INCIDENTS = ROOT / "fixtures" / "incidents"
CASES = [
    (
        "mutable-action-tag",
        "maintainer:example-tools/changed-files",
        ["CAN_RUN_CODE_IN", "ASSUMES_VIA_OIDC", "ALLOWED"],
        "reachable",
    ),
    (
        "stolen-developer-token",
        "dev-alex",
        [
            "HOLDS",
            "CAN_RUN_CODE_IN",
            "ASSUMES_VIA_OIDC",
            "CAN_ESCALATE_TO",
            "CAN_ESCALATE_TO",
            "ALLOWED",
        ],
        "reachable",
    ),
    (
        "oidc-trust-no-subject",
        "github:anyone",
        ["ASSUMES_VIA_OIDC", "CAN_ESCALATE_TO", "CAN_ESCALATE_TO", "ALLOWED"],
        "reachable",
    ),
    (
        "pwn-request",
        "github:anyone",
        ["CAN_RUN_CODE_IN", "ASSUMES_VIA_OIDC", "ALLOWED"],
        "reachable",
    ),
    (
        "ci-agent-injection",
        "github:anyone",
        ["CAN_INSTRUCT", "RUNS_IN", "ASSUMES_VIA_OIDC", "ALLOWED"],
        "unknown",
    ),
    (
        "mcp-package-takeover",
        "maintainer:mcp:@example-mail/mcp-server",
        ["CAN_RUN_CODE_IN", "HOLDS", "AUTHENTICATES_AS", "ALLOWED"],
        "reachable",
    ),
]


@pytest.mark.parametrize(
    ("folder", "foothold", "hops", "verdict"), CASES, ids=[c[0] for c in CASES]
)
def test_incident_route_is_found_and_has_a_tested_fix(folder, foothold, hops, verdict, tmp_path):
    result = run_scan(INCIDENTS / folder, tmp_path / "scan.rl")
    found = [f for f in result.findings if f.foothold["key"] == foothold]
    assert len(found) == 1, [f.id for f in result.findings]
    finding = found[0]
    assert [h.type for h in finding.hops] == hops
    assert finding.verdict == verdict
    assert finding.model_dependent == (verdict == "unknown")
    assert all(h.evidence for h in finding.hops)
    plan = plan_fix(INCIDENTS / folder, finding.id)
    assert any(r.status == "accepted" for r in plan.results)


def test_every_incident_folder_is_replayed():
    assert sorted(p.name for p in INCIDENTS.iterdir() if p.is_dir()) == sorted(c[0] for c in CASES)


def test_oidc_trust_without_subject_fix_must_keep_the_deploy(tmp_path):
    """Pinning `sub` to the deploy job's environment shuts out every other repository and
    keeps the deploy; cutting the CloudFormation permissions closes the route but breaks
    it. The stolen token pushes to the repository the pinned subject trusts, so that
    route stays open with no accepted fix."""
    folder = INCIDENTS / "oidc-trust-no-subject"
    result = run_scan(folder, tmp_path / "scan.rl")
    by_foothold = {f.foothold["key"]: f for f in result.findings}
    assert sorted(by_foothold) == ["dev-sam", "github:anyone"]

    outsider = plan_fix(folder, by_foothold["github:anyone"].id)
    status = {r.candidate.template: r.status for r in outsider.results}
    assert outsider.best.candidate.template == "narrow-oidc-sub"
    assert status["narrow-oidc-sub"] == "accepted"
    assert "repo:example/platform:environment:production" in outsider.best.diff
    assert status["remove-action"] == "breaks-intended"
    broken = {f for r in outsider.results for f in r.broken_flows}
    assert {"deploy-creates-stacks", "deploy-passes-stack-role"} <= broken

    insider = by_foothold["dev-sam"]
    assert [h.type for h in insider.hops][:3] == ["HOLDS", "CAN_RUN_CODE_IN", "ASSUMES_VIA_OIDC"]
    assert all(h.evidence for h in insider.hops)
    plan = plan_fix(folder, insider.id)
    assert not any(r.status == "accepted" for r in plan.results)
    narrow = next(r for r in plan.results if r.candidate.template == "narrow-oidc-sub")
    assert narrow.status == "no-effect"
