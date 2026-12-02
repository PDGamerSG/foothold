import json

import pytest
from conftest import ROOT

from foothold.config import load_config
from foothold.importers.terraform import TerraformError, convert, overlay
from foothold.scouts import aws

ACCT = "111122223333"
PLAN = json.loads((ROOT / "tests" / "data" / "terraform" / "plan.json").read_text())


def arn(kind, name, path="/"):
    return f"arn:aws:iam::{ACCT}:{kind}{path}{name}"


def by(items, key):
    return {i[key]: i for i in items}


def test_unknown_arns_come_from_configuration_references():
    result = convert(PLAN, ACCT)
    roles = by(result.authz["RoleDetailList"], "RoleName")
    attached = [a["PolicyArn"] for a in roles["deploy"]["AttachedManagedPolicies"]]
    assert attached == [arn("policy", "deployer")]
    assert roles["deploy"]["TerraformAddress"] == "aws_iam_role.deploy"
    policies = by(result.authz["Policies"], "PolicyName")
    assert policies["deployer"]["Arn"] == arn("policy", "deployer")


def test_inline_policies_groups_and_modules():
    result = convert(PLAN, ACCT)
    roles = by(result.authz["RoleDetailList"], "RoleName")
    assert [p["PolicyName"] for p in roles["lambda-admin"]["RolePolicyList"]] == ["everything"]
    runner = roles["ci-runner"]
    assert runner["Arn"] == arn("role", "ci-runner", "/ci/")
    assert [p["PolicyName"] for p in runner["RolePolicyList"]] == ["runner"]
    users = by(result.authz["UserDetailList"], "UserName")
    assert users["dev"]["GroupList"] == ["ops"]
    groups = by(result.authz["GroupDetailList"], "GroupName")
    assert [p["PolicyName"] for p in groups["ops"]["GroupPolicyList"]] == ["read"]


def test_lambda_role_and_unknowns_are_reported():
    result = convert(PLAN, ACCT)
    assert result.functions == [
        {
            "name": "worker",
            "arn": f"arn:aws:lambda:us-east-1:{ACCT}:function:worker",
            "role": arn("role", "lambda-admin"),
        }
    ]
    assert "pending" not in by(result.authz["Policies"], "PolicyName")
    assert any("aws_iam_policy.pending: policy is not known until apply" in n for n in result.notes)
    assert result.deleted == [arn("role", "old")]


def test_overlay_replaces_and_deletes_by_arn():
    base = {
        "UserDetailList": [{"UserName": "dev", "Arn": arn("user", "dev"), "GroupList": []}],
        "RoleDetailList": [
            {"RoleName": "old", "Arn": arn("role", "old")},
            {"RoleName": "kept", "Arn": arn("role", "kept")},
        ],
        "GroupDetailList": [],
        "Policies": [],
    }
    merged = overlay(base, convert(PLAN, ACCT))
    roles = [r["RoleName"] for r in merged["RoleDetailList"]]
    assert "old" not in roles and "kept" in roles and "deploy" in roles
    users = [u for u in merged["UserDetailList"] if u["UserName"] == "dev"]
    assert len(users) == 1 and users[0]["GroupList"] == ["ops"]


def test_converted_plan_scans_to_an_escalation(tmp_path):
    result = convert(PLAN, ACCT)
    (tmp_path / "aws").mkdir()
    (tmp_path / "foothold.yml").write_text(f'org: tf\naws_account: "{ACCT}"\n')
    (tmp_path / "aws" / "authz.json").write_text(json.dumps(result.authz))
    (tmp_path / "aws" / "resources.json").write_text(
        json.dumps({"lambda_functions": result.functions})
    )
    layer = aws.load(load_config(tmp_path))
    edges = {(e.source, e.technique.id, e.target) for e in layer.analyzer.run().escalations}
    assert (arn("role", "deploy"), "lambda-001", arn("role", "lambda-admin")) in edges
    assert (arn("user", "dev"), "sts-001", arn("role", "deploy")) in edges


def test_rejects_other_json():
    with pytest.raises(TerraformError, match="terraform show -json"):
        convert({"resources": []}, ACCT)


def test_import_command_overlays_an_input_folder(acme, tmp_path):
    import shutil

    from foothold.cli import main

    after = tmp_path / "after"
    shutil.copytree(acme, after)
    plan = ROOT / "tests" / "data" / "terraform" / "plan.json"
    authz = after / "aws" / "authz.json"
    args = ["import", "terraform", str(plan), "--account", ACCT, "--over", str(authz)]
    assert main([*args, "-o", str(authz)]) == 0
    data = json.loads(authz.read_text())
    roles = {r["RoleName"] for r in data["RoleDetailList"]}
    assert {"deploy", "lambda-admin", "gha-preview"} <= roles
    functions = json.loads((after / "aws" / "resources.json").read_text())["lambda_functions"]
    assert {f["name"] for f in functions} >= {"worker", "prod-api"}
    # The overlaid folder still scans, and the diff command can compare it.
    assert main(["diff", str(acme), str(after)]) == 0
