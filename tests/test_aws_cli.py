import json

import pytest
from conftest import ROOT

from foothold.importers.aws_cli import AwsCliError, collect, merge

ACCT = "111122223333"
DATA = ROOT / "tests" / "data" / "aws_cli"


def files(*names):
    return [(n, json.loads((DATA / n).read_text())) for n in names]


def test_each_file_is_recognised_by_its_keys():
    out = collect(files("machine.json", "functions.json", "stacks.json"), ACCT)
    assert out.inventory["lambda_functions"] == [
        {
            "name": "worker",
            "arn": f"arn:aws:lambda:us-east-1:{ACCT}:function:worker",
            "role": f"arn:aws:iam::{ACCT}:role/lambda-admin",
        }
    ]
    assert [m["role"] for m in out.inventory["state_machines"]] == [
        f"arn:aws:iam::{ACCT}:role/sfn-runner"
    ]
    # A stack without a service role acts with the caller's rights, so it is left out.
    assert [s["name"] for s in out.inventory["cloudformation_stacks"]] == ["app"]
    assert out.read == [
        "machine.json: stepfunctions describe-state-machine, 1 with a role",
        "functions.json: lambda list-functions, 1 with a role",
        "stacks.json: cloudformation describe-stacks, 1 with a role",
    ]


def test_instances_take_their_profile_region_and_name():
    out = collect(files("instances.json"), ACCT)
    web, other = out.inventory["ec2_instances"]
    assert web == {
        "name": "web",
        "arn": f"arn:aws:ec2:eu-west-1:{ACCT}:instance/i-0abc",
        "instance_profile": f"arn:aws:iam::{ACCT}:instance-profile/web-profile",
    }
    assert other["name"] == "i-0def"
    # Without SSM output, nothing is said about the agent: the verdict stays unknown.
    assert "ssm_managed" not in web


def test_ssm_output_marks_which_instances_have_an_online_agent():
    out = collect(files("instances.json", "ssm.json"), ACCT)
    managed = {i["name"]: i["ssm_managed"] for i in out.inventory["ec2_instances"]}
    assert managed == {"web": True, "i-0def": False}


def test_ecs_tasks_take_the_override_or_the_definition_role():
    out = collect(files("tasks.json", "taskdef-api.json"), ACCT)
    tasks = {t["name"]: (t["role"], t["exec_enabled"]) for t in out.inventory["ecs_tasks"]}
    assert tasks == {
        "service:api": (f"arn:aws:iam::{ACCT}:role/api-task", True),
        "2c3d": (f"arn:aws:iam::{ACCT}:role/batch-override", False),
    }
    # The cron task's definition was not given: left out, with a note naming the command.
    [note] = out.notes
    assert "4e5f" in note and "task-definition/cron:1" in note
    assert "describe-task-definition" in note


def test_launch_templates_use_the_default_version_profile():
    out = collect(files("templates.json"), ACCT, region="eu-west-1")
    # Version 3 is newer, but version 2 is the default. The bastion has no profile.
    assert out.inventory["ec2_launch_templates"] == [
        {
            "name": "web-fleet",
            "arn": f"arn:aws:ec2:eu-west-1:{ACCT}:launch-template/lt-0aaa",
            "instance_profile": f"arn:aws:iam::{ACCT}:instance-profile/web-profile",
        }
    ]


def test_launch_template_list_names_the_versions_command():
    doc = {"LaunchTemplates": [{"LaunchTemplateId": "lt-1", "DefaultVersionNumber": 1}]}
    with pytest.raises(AwsCliError, match=r"lt.json: .*describe-launch-template-versions"):
        collect([("lt.json", doc)], ACCT)


def test_buckets_and_secrets_take_tags_from_get_resources():
    out = collect(files("tags.json", "buckets.json", "secrets.json"), ACCT)
    assert out.inventory["s3_buckets"] == [
        {"arn": "arn:aws:s3:::acme-prod-customer-data", "tags": {"data-class": "restricted"}},
        {"arn": "arn:aws:s3:::acme-web-previews"},
    ]
    prod, dev = out.inventory["secrets"]
    assert prod["tags"] == {"env": "prod", "owner": "payments"}
    assert "tags" not in dev
    # get-resources names a bucket list-buckets did not: it is not added.
    assert all("old-logs" not in b["arn"] for b in out.inventory["s3_buckets"])
    assert out.read[1] == "buckets.json: s3api list-buckets, 2 buckets"


def test_list_output_without_roles_names_the_describe_command():
    doc = {"NotebookInstances": [{"NotebookInstanceName": "nb", "NotebookInstanceArn": "a"}]}
    with pytest.raises(AwsCliError, match=r"notebooks.json: .*describe-notebook-instance"):
        collect([("notebooks.json", doc)], ACCT)


def test_codebuild_project_names_alone_are_rejected():
    with pytest.raises(AwsCliError, match=r"projects.json: .*batch-get-projects"):
        collect([("projects.json", {"projects": ["build", "deploy"]})], ACCT)


def test_other_json_is_rejected_with_its_keys():
    with pytest.raises(AwsCliError, match=r"users.json: .*keys: Users"):
        collect([("users.json", {"Users": []})], ACCT)


def test_merge_replaces_collected_kinds_and_keeps_the_rest():
    base = {
        "lambda_functions": [{"arn": "old", "role": "r"}],
        "s3_buckets": [{"arn": "arn:aws:s3:::data"}],
    }
    merged = merge(base, collect(files("functions.json"), ACCT))
    assert [f["name"] for f in merged["lambda_functions"]] == ["worker"]
    assert merged["s3_buckets"] == base["s3_buckets"]
    assert base["lambda_functions"] == [{"arn": "old", "role": "r"}]


def test_import_command_updates_resources_and_scans(acme, tmp_path):
    import shutil

    from foothold.cli import main
    from foothold.config import load_config
    from foothold.scouts import aws

    after = tmp_path / "after"
    shutil.copytree(acme, after)
    res = after / "aws" / "resources.json"
    before = json.loads(res.read_text())
    args = ["import", "aws", str(DATA / "functions.json"), "--account", ACCT, "-o", str(res)]
    assert main(args) == 0
    data = json.loads(res.read_text())
    assert [f["name"] for f in data["lambda_functions"]] == ["worker"]
    assert {k: v for k, v in data.items() if k != "lambda_functions"} == {
        k: v for k, v in before.items() if k != "lambda_functions"
    }
    # The worker's role is not in acme's authz.json; the scan still loads.
    layer = aws.load(load_config(after))
    assert [i.name for i in layer.inventory.all() if i.kind.key == "lambda_functions"] == ["worker"]


def test_import_command_reports_unreadable_input(tmp_path):
    from foothold.cli import main

    bad = tmp_path / "users.json"
    bad.write_text('{"Users": []}')
    out = tmp_path / "resources.json"
    assert main(["import", "aws", str(bad), "--account", ACCT, "-o", str(out)]) == 2
    assert not out.exists()


def test_imported_tasks_give_the_ecs_exec_escalation(tmp_path):
    from foothold.config import load_config
    from foothold.scouts import aws

    def role(name):
        trust = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "ecs-tasks.amazonaws.com"},
                    "Action": "sts:AssumeRole",
                }
            ],
        }
        return {
            "RoleName": name,
            "Arn": f"arn:aws:iam::{ACCT}:role/{name}",
            "Path": "/",
            "AssumeRolePolicyDocument": trust,
            "RolePolicyList": [],
            "AttachedManagedPolicies": [],
            "InstanceProfileList": [],
        }

    exec_policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": ["ecs:ExecuteCommand", "ecs:DescribeTasks"],
                "Resource": "*",
            }
        ],
    }
    authz = {
        "UserDetailList": [
            {
                "UserName": "ops",
                "Arn": f"arn:aws:iam::{ACCT}:user/ops",
                "Path": "/",
                "GroupList": [],
                "UserPolicyList": [{"PolicyName": "exec", "PolicyDocument": exec_policy}],
                "AttachedManagedPolicies": [],
            }
        ],
        "RoleDetailList": [role("api-task"), role("batch-override")],
        "GroupDetailList": [],
        "Policies": [],
    }
    (tmp_path / "aws").mkdir()
    (tmp_path / "foothold.yml").write_text(f'org: ecs\naws_account: "{ACCT}"\n')
    (tmp_path / "aws" / "authz.json").write_text(json.dumps(authz))
    collected = collect(files("tasks.json", "taskdef-api.json"), ACCT)
    (tmp_path / "aws" / "resources.json").write_text(json.dumps(merge({}, collected)))
    layer = aws.load(load_config(tmp_path))
    edges = {
        (e.target.rsplit("/", 1)[-1], e.verdict)
        for e in layer.analyzer.run().escalations
        if e.technique.id == "ecs-006"
    }
    # ECS Exec is on for the api task and off for the batch task.
    assert edges == {("api-task", "reachable")}


def test_apprunner_batch_agentcore_and_identity_pools():
    names = (
        "apprunner-api.json",
        "jobdefs.json",
        "queues.json",
        "interpreter.json",
        "runtime.json",
        "browser.json",
        "pool.json",
    )
    out = collect(files(*names), ACCT)
    inv = out.inventory
    assert inv["apprunner_services"] == [
        {
            "name": "api",
            "arn": f"arn:aws:apprunner:us-east-1:{ACCT}:service/api/0123abcd",
            "role": f"arn:aws:iam::{ACCT}:role/apprunner-api",
        }
    ]
    # Inactive revisions and definitions without a role are left out.
    assert {(j["name"], j["role"].rsplit("/", 1)[-1]) for j in inv["batch_job_definitions"]} == {
        ("etl:3", "batch-etl"),
        ("report:1", "batch-report"),
    }
    assert [q["name"] for q in inv["batch_job_queues"]] == ["main"]
    assert inv["bedrock_code_interpreters"][0]["role"].endswith("/agentcore-ci")
    assert inv["bedrock_browsers"][0]["name"] == "scraper"
    # A runtime behind a JWT authorizer rejects IAM-signed calls.
    assert inv["bedrock_agent_runtimes"][0]["iam_inbound_auth"] is False
    assert inv["cognito_identity_pools"] == [
        {
            "name": "app-users",
            "arn": f"arn:aws:cognito-identity:us-east-1:{ACCT}:identitypool/us-east-1:abcd-1234",
            "allow_unauthenticated": True,
        }
    ]


def test_apprunner_list_is_rejected_with_the_command_to_run():
    with pytest.raises(AwsCliError, match="describe-service"):
        collect([("svc.json", {"ServiceSummaryList": []})], ACCT)


def test_deployment_groups_run_as_the_instances_they_target():
    out = collect(files("deploy-groups.json", "instances.json", "asg-instances.json"), ACCT)
    groups = {
        (g["name"], g["instance_profile"]) for g in out.inventory["codedeploy_deployment_groups"]
    }
    assert groups == {
        ("web/prod", f"arn:aws:iam::{ACCT}:instance-profile/web-profile"),
        ("web/fleet", f"arn:aws:iam::{ACCT}:instance-profile/fleet-profile"),
    }
    prod = next(g for g in out.inventory["codedeploy_deployment_groups"] if g["name"] == "web/prod")
    assert prod["deployment_config"] == "CodeDeployDefault.AllAtOnce"
    assert prod["arn"] == f"arn:aws:codedeploy:us-east-1:{ACCT}:deploymentgroup:web/prod"
    # Matching tags are only used to find targets; they are not written out.
    assert all("tags" not in i for i in out.inventory["ec2_instances"])


def test_deployment_groups_without_instances_are_a_note():
    out = collect(files("deploy-groups.json"), ACCT)
    assert "codedeploy_deployment_groups" not in out.inventory
    assert any("describe-instances" in n for n in out.notes)
