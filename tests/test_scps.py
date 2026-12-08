"""Service control policies (aws/scps.json) on the Acme fixture."""

import json
import shutil

import pytest
from conftest import ROOT

from foothold.cli import main
from foothold.scan import build, run_scan

ACME = ROOT / "fixtures" / "acme"
FULL_ACCESS = {
    "Policy": {
        "PolicySummary": {"Id": "p-FullAWSAccess", "Name": "FullAWSAccess", "AwsManaged": True},
        "Content": json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}],
            }
        ),
    }
}
PREVIEW_ONLY_PASSROLE = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "PassOnlyPreviewRole",
            "Effect": "Deny",
            "Action": "iam:PassRole",
            "NotResource": "arn:aws:iam::111122223333:role/lambda-preview-exec",
        }
    ],
}
NO_LAMBDA_ALLOW_LIST = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "OnlyTheseServices",
            "Effect": "Allow",
            "Action": ["s3:*", "secretsmanager:*", "iam:*", "sts:*"],
            "Resource": "*",
        }
    ],
}


@pytest.fixture
def baseline(tmp_path_factory):
    out = tmp_path_factory.mktemp("base") / "a.rl"
    return {f.id for f in run_scan(ACME, out).findings}


def _with_scps(tmp_path, levels):
    root = tmp_path / "acme"
    shutil.copytree(ACME, root)
    (root / "aws" / "scps.json").write_text(json.dumps(levels, indent=2) + "\n")
    return root


def test_scp_denying_pass_role_outside_one_role_removes_the_preview_path(tmp_path, baseline):
    root = _with_scps(
        tmp_path,
        [
            {"target": "Root r-ex12", "policies": [FULL_ACCESS, PREVIEW_ONLY_PASSROLE]},
            {"target": "Account 111122223333", "policies": [FULL_ACCESS]},
        ],
    )
    result = run_scan(root, tmp_path / "s.rl")
    ids = {f.id for f in result.findings}
    assert {"F-5b7793", "F-b45797", "F-04cdb9", "F-f92f3c"}.isdisjoint(ids)
    assert ids < baseline
    assert {f.id: f.verdict for f in result.flows}["preview-exec-role"] == "reachable"
    assert any("management account" in n for n in result.notes)


def test_allow_list_scp_without_lambda_removes_the_lambda_techniques(tmp_path):
    root = _with_scps(
        tmp_path,
        [
            {"target": "Root", "policies": [FULL_ACCESS]},
            {"target": "OU", "policies": [NO_LAMBDA_ALLOW_LIST]},
        ],
    )
    b = build(root)
    techniques = {e.props.get("technique") for e in b.graph.edges_of("CAN_ESCALATE_TO")}
    assert not {t for t in techniques if t and t.startswith("lambda-")}
    before = {e.props.get("technique") for e in build(ACME).graph.edges_of("CAN_ESCALATE_TO")}
    assert {t for t in before if t and t.startswith("lambda-")}


def test_removing_the_file_restores_todays_results(tmp_path, baseline):
    root = _with_scps(
        tmp_path, [{"target": "Root", "policies": [FULL_ACCESS, PREVIEW_ONLY_PASSROLE]}]
    )
    (root / "aws" / "scps.json").unlink()
    assert {f.id for f in run_scan(root, tmp_path / "s.rl").findings} == baseline


def test_full_access_alone_changes_nothing(tmp_path, baseline):
    root = _with_scps(tmp_path, [{"target": "Root", "policies": [FULL_ACCESS]}])
    assert {f.id for f in run_scan(root, tmp_path / "s.rl").findings} == baseline


def test_deleting_scps_json_is_reported_as_lost_scope(tmp_path, capsys):
    base = _with_scps(tmp_path / "base", [{"target": "Root", "policies": [FULL_ACCESS]}])
    head = tmp_path / "head"
    shutil.copytree(base, head)
    (head / "aws" / "scps.json").unlink()
    assert main(["diff", str(base), str(head), "--markdown", "--fail-on-scope-loss"]) == 1
    assert "Service control policies (aws/scps.json)" in capsys.readouterr().out
