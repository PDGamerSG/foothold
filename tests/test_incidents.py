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
