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
    assert result.inventory["lambda_functions"] == [
        {
            "name": "worker",
            "arn": f"arn:aws:lambda:us-east-1:{ACCT}:function:worker",
            "role": arn("role", "lambda-admin"),
            "terraform_address": "aws_lambda_function.fn",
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
    (tmp_path / "aws" / "resources.json").write_text(json.dumps(result.inventory))
    layer = aws.load(load_config(tmp_path))
    edges = {(e.source, e.technique.id, e.target) for e in layer.analyzer.run().escalations}
    assert (arn("role", "deploy"), "lambda-001", arn("role", "lambda-admin")) in edges
    assert (arn("user", "dev"), "sts-001", arn("role", "deploy")) in edges


def test_instances_and_service_resources_name_their_role():
    result = convert(PLAN, ACCT)
    roles = by(result.authz["RoleDetailList"], "RoleName")
    assert roles["web"]["InstanceProfileList"] == [
        {
            "InstanceProfileName": "web-profile",
            "Arn": f"arn:aws:iam::{ACCT}:instance-profile/web-profile",
            "Path": "/",
        }
    ]
    [web] = result.inventory["ec2_instances"]
    assert web["name"] == "web" and web["instance_profile"] == "web-profile"
    assert web["arn"] == f"arn:aws:ec2:us-east-1:{ACCT}:instance/i-pending-aws-instance-web"
    assert any("aws_instance.web: ID is not known until apply" in n for n in result.notes)
    [etl] = result.inventory["glue_dev_endpoints"]
    assert etl["role"] == arn("role", "web")
    assert etl["arn"] == f"arn:aws:glue:us-east-1:{ACCT}:devEndpoint/etl"
    # A stack with no service role runs with the caller's permissions: nothing to act as.
    assert "cloudformation_stacks" not in result.inventory


def test_overlay_inventory_replaces_by_arn_and_keeps_other_kinds():
    from foothold.importers.terraform import overlay_inventory

    fn = f"arn:aws:lambda:us-east-1:{ACCT}:function:worker"
    base = {
        "lambda_functions": [
            {"arn": fn, "role": arn("role", "old")},
            {"arn": fn + "-2", "role": arn("role", "kept")},
        ],
        "ec2_instances": [{"arn": "arn:aws:ec2:us-east-1:1:instance/i-1", "role": "r"}],
        "s3_buckets": [{"arn": "arn:aws:s3:::b"}],
    }
    merged = overlay_inventory(base, convert(PLAN, ACCT))
    fns = {f["arn"]: f["role"] for f in merged["lambda_functions"]}
    assert fns == {fn: arn("role", "lambda-admin"), fn + "-2": arn("role", "kept")}
    assert len(merged["ec2_instances"]) == 2
    assert merged["s3_buckets"] == base["s3_buckets"]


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


def test_apprunner_batch_agentcore_and_identity_pools():
    role = {
        "address": "aws_iam_role.svc",
        "mode": "managed",
        "type": "aws_iam_role",
        "name": "svc",
        "values": {"name": "svc", "assume_role_policy": json.dumps({"Statement": []})},
    }

    def res(rtype, name, values):
        return {
            "address": f"{rtype}.{name}",
            "mode": "managed",
            "type": rtype,
            "name": name,
            "values": values,
        }

    svc_ref = {"references": ["aws_iam_role.svc.arn", "aws_iam_role.svc"]}
    plan = {
        "planned_values": {
            "root_module": {
                "resources": [
                    role,
                    res("aws_apprunner_service", "api", {"service_name": "api"}),
                    res(
                        "aws_batch_job_definition",
                        "etl",
                        {
                            "name": "etl",
                            "container_properties": json.dumps(
                                {"jobRoleArn": arn("role", "batch-etl")}
                            ),
                        },
                    ),
                    res("aws_batch_job_queue", "main", {"name": "main", "state": "ENABLED"}),
                    res("aws_batch_job_queue", "off", {"name": "off", "state": "DISABLED"}),
                    res(
                        "aws_bedrockagentcore_agent_runtime",
                        "support",
                        {"agent_runtime_name": "support", "role_arn": arn("role", "agent")},
                    ),
                    res(
                        "aws_bedrockagentcore_browser",
                        "nobody",
                        {"name": "nobody"},  # no execution role: left out
                    ),
                    res(
                        "aws_cognito_identity_pool",
                        "users",
                        {"identity_pool_name": "users", "allow_unauthenticated_identities": True},
                    ),
                ]
            }
        },
        "configuration": {
            "root_module": {
                "resources": [
                    {
                        "address": "aws_apprunner_service.api",
                        "expressions": {"instance_configuration": [{"instance_role_arn": svc_ref}]},
                    }
                ]
            }
        },
    }
    inv = convert(plan, ACCT).inventory
    [api] = inv["apprunner_services"]
    assert api["role"] == arn("role", "svc")
    assert api["arn"].startswith(f"arn:aws:apprunner:us-east-1:{ACCT}:service/api/pending-")
    assert [j["role"] for j in inv["batch_job_definitions"]] == [arn("role", "batch-etl")]
    assert [q["arn"] for q in inv["batch_job_queues"]] == [
        f"arn:aws:batch:us-east-1:{ACCT}:job-queue/main"
    ]
    [runtime] = inv["bedrock_agent_runtimes"]
    assert runtime["iam_inbound_auth"] is True and runtime["role"] == arn("role", "agent")
    assert "bedrock_browsers" not in inv
    [pool] = inv["cognito_identity_pools"]
    assert pool["allow_unauthenticated"] is True
