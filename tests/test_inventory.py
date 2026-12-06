import json

from foothold.config import load_config
from foothold.scouts import aws

ACCT = "111122223333"
ADMIN = {
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Action": "*", "Resource": "*"}],
}


def arn(kind, name):
    return f"arn:aws:iam::{ACCT}:{kind}/{name}"


def trust(service):
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Principal": {"Service": service}, "Action": "sts:AssumeRole"}
        ],
    }


def role(name, policy=None, service="ec2.amazonaws.com", profile=None):
    r = {
        "RoleName": name,
        "Arn": arn("role", name),
        "AssumeRolePolicyDocument": trust(service),
        "RolePolicyList": [{"PolicyName": "p", "PolicyDocument": policy}] if policy else [],
        "AttachedManagedPolicies": [],
    }
    if profile:
        r["InstanceProfileList"] = [
            {"InstanceProfileName": profile, "Arn": arn("instance-profile", profile)}
        ]
    return r


def user(name, actions):
    doc = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Action": actions, "Resource": "*"}],
    }
    return {
        "UserName": name,
        "Arn": arn("user", name),
        "UserPolicyList": [{"PolicyName": "p", "PolicyDocument": doc}],
        "AttachedManagedPolicies": [],
        "GroupList": [],
    }


def write(tmp_path, users, roles, resources=None):
    (tmp_path / "aws").mkdir(exist_ok=True)
    (tmp_path / "foothold.yml").write_text(f'org: inv\naws_account: "{ACCT}"\n')
    authz = {
        "UserDetailList": users,
        "RoleDetailList": roles,
        "GroupDetailList": [],
        "Policies": [],
    }
    (tmp_path / "aws" / "authz.json").write_text(json.dumps(authz, indent=2))
    if resources is not None:
        (tmp_path / "aws" / "resources.json").write_text(json.dumps(resources, indent=2))
    return aws.load(load_config(tmp_path))


def test_instance_profiles_resolve_to_their_role(tmp_path):
    layer = write(tmp_path, [], [role("app", ADMIN, profile="app-profile")])
    role_arn, ev = layer.account.instance_profiles["app-profile"]
    assert role_arn == arn("role", "app")
    assert layer.account.instance_profiles[arn("instance-profile", "app-profile")][0] == role_arn
    assert ev.file == "aws/authz.json" and ev.pointer.endswith("/InstanceProfileList/0") and ev.line


INSTANCE = f"arn:aws:ec2:us-east-1:{ACCT}:instance/i-0abc"


def analysis(tmp_path, actions, resources):
    users = [user("dev", actions)]
    roles = [role("app", ADMIN, profile="app-profile")]
    layer = write(tmp_path, users, roles, resources)
    result = layer.analyzer.run()
    found = {
        (e.technique.id, e.target): e for e in result.escalations if e.source == arn("user", "dev")
    }
    return layer, result, found


def test_ec2_instance_role_comes_from_its_instance_profile(tmp_path):
    actions = ["ec2:ModifyInstanceAttribute", "ec2:StopInstances", "ec2:StartInstances"]
    inv = {"ec2_instances": [{"arn": INSTANCE, "name": "web", "instance_profile": "app-profile"}]}
    _, _, found = analysis(tmp_path, actions, inv)
    esc = found[("ec2-002", arn("role", "app"))]
    assert esc.verdict == "reachable"
    assert "instance web, which runs as app" in esc.detail
    files = {(ev.file, ev.pointer) for ev in esc.evidence}
    assert ("aws/resources.json", "/ec2_instances/0/instance_profile") in files
    assert any(f == "aws/authz.json" and p.endswith("/InstanceProfileList/0") for f, p in files)


def test_ssm_needs_a_registered_agent(tmp_path):
    item = {"arn": INSTANCE, "name": "web", "role": arn("role", "app")}
    _, _, found = analysis(tmp_path, ["ssm:SendCommand"], {"ec2_instances": [item]})
    esc = found[("ssm-002", arn("role", "app"))]
    assert esc.verdict == "unknown" and "SSM agent" in esc.detail

    _, _, found = analysis(
        tmp_path, ["ssm:SendCommand"], {"ec2_instances": [{**item, "ssm_managed": True}]}
    )
    assert found[("ssm-002", arn("role", "app"))].verdict == "reachable"

    _, _, found = analysis(
        tmp_path, ["ssm:SendCommand"], {"ec2_instances": [{**item, "ssm_managed": False}]}
    )
    assert ("ssm-002", arn("role", "app")) not in found


def test_missing_kind_is_not_checked_but_an_empty_one_is(tmp_path):
    _, result, _ = analysis(tmp_path, ["glue:UpdateDevEndpoint"], {"lambda_functions": []})
    assert result.unsupported["glue-002"] == "needs 'glue_dev_endpoints' in aws/resources.json"
    assert "lambda-003" not in result.unsupported

    _, result, found = analysis(tmp_path, ["glue:UpdateDevEndpoint"], {"glue_dev_endpoints": []})
    assert "glue-002" not in result.unsupported and not found


def test_each_kind_reaches_its_role(tmp_path):
    cases = {
        "glue-002": ("glue_dev_endpoints", f"arn:aws:glue:us-east-1:{ACCT}:devEndpoint/dev"),
        "sagemaker-004": (
            "sagemaker_notebooks",
            f"arn:aws:sagemaker:us-east-1:{ACCT}:notebook-instance/nb",
        ),
        "cloudformation-002": (
            "cloudformation_stacks",
            f"arn:aws:cloudformation:us-east-1:{ACCT}:stack/app/1",
        ),
        "codebuild-002": ("codebuild_projects", f"arn:aws:codebuild:us-east-1:{ACCT}:project/b"),
        "stepfunctions-002": (
            "state_machines",
            f"arn:aws:states:us-east-1:{ACCT}:stateMachine:sm",
        ),
        "ec2-005": ("ec2_launch_templates", f"arn:aws:ec2:us-east-1:{ACCT}:launch-template/lt-1"),
    }
    from foothold.iam.rules import catalog

    required = {t.id: list(t.required) for t in catalog()}
    for tid, (key, res) in cases.items():
        inv = {key: [{"arn": res, "role": arn("role", "app")}]}
        _, result, found = analysis(tmp_path, required[tid], inv)
        assert tid not in result.unsupported, tid
        assert found[(tid, arn("role", "app"))].verdict == "reachable", tid


def test_resources_run_as_their_role_in_the_graph(tmp_path):
    from foothold.model import Graph

    write(
        tmp_path,
        [],
        [role("app", ADMIN, profile="app-profile")],
        {"ec2_instances": [{"arn": INSTANCE, "name": "web", "instance_profile": "app-profile"}]},
    )
    graph = Graph()
    aws.scout(load_config(tmp_path), graph)
    node = graph.node("Resource", INSTANCE)
    assert node is not None and node.props["service"] == "ec2"
    runs = [e for e in graph.edges.values() if e.type == "RUNS_AS"]
    assert [e.dst for e in runs] == [("Principal", arn("role", "app"))]


def test_unknown_instance_profile_is_a_note(tmp_path):
    layer = write(
        tmp_path,
        [],
        [role("app", ADMIN)],
        {"ec2_instances": [{"arn": INSTANCE, "name": "web", "instance_profile": "gone"}]},
    )
    assert any("instance profile gone, not in authz.json" in n for n in layer.notes)


def test_token_issue_time_is_fresh_for_roles_and_open_for_users(tmp_path):
    from datetime import UTC, datetime

    cond = {"DateGreaterThan": {"aws:TokenIssueTime": "2020-01-01T00:00:01Z"}}
    doc = {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": "s3:GetObject", "Resource": "*", "Condition": cond}
        ],
    }
    u = user("dev", [])
    u["UserPolicyList"] = [{"PolicyName": "p", "PolicyDocument": doc}]
    layer = write(tmp_path, [u], [role("app", doc)])
    analyzer = layer.analyzer
    assert analyzer.now.tzinfo is not None and datetime.now(UTC) >= analyzer.now
    app = layer.account.principals[arn("role", "app")]
    dev = layer.account.principals[arn("user", "dev")]
    assert analyzer.allowed(app, "s3:GetObject", "arn:aws:s3:::b/k").verdict == "reachable"
    # Long-term keys carry no token time; a GetSessionToken session does.
    assert analyzer.allowed(dev, "s3:GetObject", "arn:aws:s3:::b/k").verdict == "unknown"


def test_as_of_sets_the_time_conditions_are_evaluated_at(tmp_path):
    doc = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "s3:GetObject",
                "Resource": "*",
                "Condition": {"DateLessThan": {"aws:CurrentTime": "2026-06-01T00:00:00Z"}},
            }
        ],
    }
    write(tmp_path, [], [role("app", doc)])
    yml = tmp_path / "foothold.yml"
    app = arn("role", "app")
    for as_of, verdict in (
        ("2026-05-31T23:59:59Z", "reachable"),
        ("2026-06-01T00:00:01Z", "unreachable"),
    ):
        yml.write_text(f'org: inv\naws_account: "{ACCT}"\nas_of: "{as_of}"\n')
        layer = aws.load(load_config(tmp_path))
        p = layer.account.principals[app]
        assert layer.analyzer.allowed(p, "s3:GetObject", "arn:aws:s3:::b/k").verdict == verdict


def test_as_of_needs_a_time_zone(tmp_path):
    import pytest

    from foothold.config import ConfigError

    write(tmp_path, [], [])
    (tmp_path / "foothold.yml").write_text(
        f'org: inv\naws_account: "{ACCT}"\nas_of: "2026-06-01T00:00:00"\n'
    )
    with pytest.raises(ConfigError, match="time zone"):
        load_config(tmp_path)


def test_new_kinds_reach_their_role(tmp_path):
    from foothold.iam.rules import catalog

    cases = {
        "apprunner-002": (
            "apprunner_services",
            f"arn:aws:apprunner:us-east-1:{ACCT}:service/api/0123",
        ),
        "bedrock-002": (
            "bedrock_code_interpreters",
            f"arn:aws:bedrock-agentcore:us-east-1:{ACCT}:code-interpreter-custom/ci-1",
        ),
        "bedrock-007": (
            "bedrock_browsers",
            f"arn:aws:bedrock-agentcore:us-east-1:{ACCT}:browser-custom/br-1",
        ),
    }
    required = {t.id: list(t.required) for t in catalog()}
    for tid, (key, res) in cases.items():
        inv = {key: [{"arn": res, "role": arn("role", "app")}]}
        _, result, found = analysis(tmp_path, required[tid], inv)
        assert tid not in result.unsupported, tid
        assert found[(tid, arn("role", "app"))].verdict == "reachable", tid


RUNTIME = f"arn:aws:bedrock-agentcore:us-east-1:{ACCT}:runtime/agent-1"


def test_agent_runtime_needs_iam_inbound_auth(tmp_path):
    action = ["bedrock-agentcore:InvokeAgentRuntimeCommand"]
    item = {"arn": RUNTIME, "role": arn("role", "app")}
    _, _, found = analysis(tmp_path, action, {"bedrock_agent_runtimes": [item]})
    assert found[("bedrock-004", arn("role", "app"))].verdict == "unknown"
    inv = {"bedrock_agent_runtimes": [{**item, "iam_inbound_auth": True}]}
    _, _, found = analysis(tmp_path, action, inv)
    assert found[("bedrock-004", arn("role", "app"))].verdict == "reachable"
    inv = {"bedrock_agent_runtimes": [{**item, "iam_inbound_auth": False}]}
    _, _, found = analysis(tmp_path, action, inv)
    assert ("bedrock-004", arn("role", "app")) not in found


JOBDEF = f"arn:aws:batch:us-east-1:{ACCT}:job-definition/etl:3"
QUEUE = f"arn:aws:batch:us-east-1:{ACCT}:job-queue/main"


def test_batch_job_needs_a_queue_it_may_submit_to(tmp_path):
    jobdef = {"arn": JOBDEF, "name": "etl", "role": arn("role", "app")}
    key = ("batch-002", arn("role", "app"))

    _, _, found = analysis(tmp_path, ["batch:SubmitJob"], {"batch_job_definitions": [jobdef]})
    assert found[key].verdict == "unknown" and "not in aws/resources.json" in found[key].detail

    inv = {"batch_job_definitions": [jobdef], "batch_job_queues": [{"arn": QUEUE}]}
    _, _, found = analysis(tmp_path, ["batch:SubmitJob"], inv)
    assert found[key].verdict == "reachable"

    inv = {"batch_job_definitions": [jobdef], "batch_job_queues": []}
    _, _, found = analysis(tmp_path, ["batch:SubmitJob"], inv)
    assert key not in found

    # Allowed on the job definition but not on any queue.
    users = [user("dev", [])]
    users[0]["UserPolicyList"][0]["PolicyDocument"]["Statement"] = [
        {"Effect": "Allow", "Action": "batch:SubmitJob", "Resource": JOBDEF}
    ]
    inv = {"batch_job_definitions": [jobdef], "batch_job_queues": [{"arn": QUEUE}]}
    layer = write(tmp_path, users, [role("app", ADMIN)], inv)
    assert not [e for e in layer.analyzer.run().escalations if e.technique.id == "batch-002"]


GROUP = f"arn:aws:codedeploy:us-east-1:{ACCT}:deploymentgroup:web/prod"


def test_codedeploy_checks_application_and_config(tmp_path):
    item = {
        "arn": GROUP,
        "name": "web/prod",
        "instance_profile": "app-profile",
        "deployment_config": "CodeDeployDefault.AllAtOnce",
    }
    actions = [
        "codedeploy:CreateDeployment",
        "codedeploy:RegisterApplicationRevision",
        "codedeploy:GetDeploymentConfig",
    ]
    layer, _, found = analysis(tmp_path, actions, {"codedeploy_deployment_groups": [item]})
    assert found[("codedeploy-001", arn("role", "app"))].verdict == "reachable"

    groups = layer.inventory.items["codedeploy_deployment_groups"][0].resources
    prefix = f"arn:aws:codedeploy:us-east-1:{ACCT}"
    assert groups["codedeploy:registerapplicationrevision"] == [[f"{prefix}:application:web"]]
    assert groups["codedeploy:getdeploymentconfig"] == [
        [f"{prefix}:deploymentconfig:CodeDeployDefault.AllAtOnce"]
    ]


POOL = f"arn:aws:cognito-identity:us-east-1:{ACCT}:identitypool/us-east-1:abcd-1234"


def cognito_role(name, pool_id="us-east-1:abcd-1234"):
    r = role(name, ADMIN)
    r["AssumeRolePolicyDocument"] = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Federated": "cognito-identity.amazonaws.com"},
                "Action": "sts:AssumeRoleWithWebIdentity",
                "Condition": {
                    "StringEquals": {"cognito-identity.amazonaws.com:aud": pool_id},
                    "ForAnyValue:StringLike": {
                        "cognito-identity.amazonaws.com:amr": "unauthenticated"
                    },
                },
            }
        ],
    }
    return r


def test_identity_pool_hands_out_a_passed_role(tmp_path):
    actions = ["iam:PassRole", "cognito-identity:SetIdentityPoolRoles"]
    users = [user("dev", actions)]
    key = ("cognitoidentity-001", arn("role", "pool-admin"))

    def run(pools, roles=None):
        layer = write(tmp_path, users, roles or [cognito_role("pool-admin")], pools)
        result = layer.analyzer.run()
        return result, {(e.technique.id, e.target): e for e in result.escalations}

    result, _ = run({})
    assert "cognitoidentity-001" in result.unsupported

    pool = {"arn": POOL, "name": "app-users"}
    _, found = run({"cognito_identity_pools": [pool]})
    assert found[key].verdict == "unknown" and "unauthenticated" in found[key].detail

    _, found = run({"cognito_identity_pools": [{**pool, "allow_unauthenticated": True}]})
    assert found[key].verdict == "reachable"
    assert any(ev.pointer == "/cognito_identity_pools/0" for ev in found[key].evidence)

    _, found = run({"cognito_identity_pools": [{**pool, "allow_unauthenticated": False}]})
    assert key not in found

    # A role that trusts a different pool cannot be handed out by this one.
    other = [cognito_role("pool-admin", pool_id="us-east-1:other")]
    _, found = run({"cognito_identity_pools": [{**pool, "allow_unauthenticated": True}]}, other)
    assert key not in found
