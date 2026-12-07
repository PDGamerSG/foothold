"""S3 bucket and Secrets Manager resource policies on the path to a crown jewel."""

import json

from test_actions_rules import ACCT, BUCKET, write_input

from foothold.cli import main
from foothold.fixes.verify import plan_fix
from foothold.scan import build, run_scan

READER = f"arn:aws:iam::{ACCT}:role/reader"
APP = f"arn:aws:iam::{ACCT}:user/app"
IDENTITIES = f"""
  - id: analyst
    kind: developer
    name: Analyst laptop
    credentials:
      - id: analyst-sso
        kind: aws-profile
        authenticates_as: {READER}
"""


def _input(tmp_path, *, reader_policy=None, bucket_statements=(), flows=""):
    root = write_input(tmp_path, {}, extra_identities=IDENTITIES)
    authz = json.loads((root / "aws" / "authz.json").read_text())
    # The machine user keeps no access, so only the analyst's role matters here.
    authz["UserDetailList"][0]["UserPolicyList"] = []
    authz["UserDetailList"].append(
        {
            "UserName": "app",
            "Arn": APP,
            "GroupList": [],
            "AttachedManagedPolicies": [],
            "UserPolicyList": [],
        }
    )
    authz["RoleDetailList"].append(
        {
            "RoleName": "reader",
            "Arn": READER,
            "AssumeRolePolicyDocument": {"Statement": []},
            "AttachedManagedPolicies": [],
            "RolePolicyList": [
                {"PolicyName": "read", "PolicyDocument": {"Statement": [reader_policy]}}
            ]
            if reader_policy
            else [],
        }
    )
    (root / "aws" / "authz.json").write_text(json.dumps(authz, indent=2))
    policies = {BUCKET: {"Version": "2012-10-17", "Statement": list(bucket_statements)}}
    (root / "aws" / "resource-policies.json").write_text(json.dumps(policies, indent=2) + "\n")
    if flows:
        cfg = root / "foothold.yml"
        cfg.write_text(cfg.read_text() + flows)
    return root


GRANT_READER_AND_APP = {
    "Sid": "Readers",
    "Effect": "Allow",
    "Principal": {"AWS": [READER, APP]},
    "Action": "s3:GetObject",
    "Resource": BUCKET + "/*",
}
APP_FLOW = f"""intended_flows:
  - id: app-reads-data
    description: The app reads the data.
    from: {APP}
    action: s3:GetObject
    resource: {BUCKET}/*
"""


def _analyst_findings(root, tmp_path):
    return [f for f in run_scan(root, tmp_path / "s.rl").findings if f.foothold["key"] == "analyst"]


def test_role_named_only_in_the_bucket_policy_reaches_the_bucket(tmp_path):
    root = _input(tmp_path / "in", bucket_statements=[GRANT_READER_AND_APP])
    [finding] = _analyst_findings(root, tmp_path)
    allowed = finding.hops[-1]
    assert allowed.type == "ALLOWED" and allowed.verdict == "reachable"
    edge = build(root).graph.edges[allowed.id]
    assert edge.props["granted_by"] == "resource policy"
    assert any(
        build(root).graph.evidence[k].file == "aws/resource-policies.json" for k in edge.evidence
    )


def test_bucket_policy_deny_beats_an_identity_allow(tmp_path):
    allow = {"Effect": "Allow", "Action": "s3:GetObject", "Resource": BUCKET + "/*"}
    deny = {
        "Sid": "NoReader",
        "Effect": "Deny",
        "Principal": {"AWS": READER},
        "Action": "s3:*",
        "Resource": [BUCKET, BUCKET + "/*"],
    }
    root = _input(tmp_path / "in", reader_policy=allow, bucket_statements=[deny])
    assert _analyst_findings(root, tmp_path) == []
    # Without the Deny the identity policy alone reaches it.
    root = _input(tmp_path / "in2", reader_policy=allow)
    [finding] = _analyst_findings(root, tmp_path)
    assert build(root).graph.edges[finding.hops[-1].id].props["granted_by"] == "identity policy"


def test_removing_the_role_from_the_bucket_policy_is_a_tested_fix(tmp_path):
    root = _input(tmp_path / "in", bucket_statements=[GRANT_READER_AND_APP], flows=APP_FLOW)
    [finding] = _analyst_findings(root, tmp_path)
    plan = plan_fix(root, finding.id)
    assert plan.best is not None and plan.best.status == "accepted"
    assert plan.best.candidate.template == "remove-policy-principal"
    assert "reader" in plan.best.candidate.title and plan.best.keeps_intended
    removing_all = [r for r in plan.results if "app-reads-data" in r.broken_flows]
    assert all(r.candidate.template != "remove-policy-principal" for r in removing_all)


def test_cross_account_principals_are_a_note_not_a_path(tmp_path):
    other = {
        "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::999988887777:root"},
        "Action": "s3:GetObject",
        "Resource": BUCKET + "/*",
    }
    root = _input(tmp_path / "in", bucket_statements=[other])
    assert _analyst_findings(root, tmp_path) == []
    assert any("999988887777" in n and "not modelled" in n for n in build(root).notes)


def test_import_aws_writes_resource_policies(tmp_path, capsys):
    bucket_out = tmp_path / "bucket-policy.json"
    bucket_out.write_text(json.dumps({"Policy": json.dumps({"Statement": [GRANT_READER_AND_APP]})}))
    secret_arn = f"arn:aws:secretsmanager:us-east-1:{ACCT}:secret:prod/db-AbCdEf"
    secret_out = tmp_path / "secret-policy.json"
    secret_out.write_text(
        json.dumps(
            {
                "ARN": secret_arn,
                "Name": "prod/db",
                "ResourcePolicy": json.dumps({"Statement": []}),
            }
        )
    )
    out = tmp_path / "resources.json"
    policies = tmp_path / "resource-policies.json"
    args = ["import", "aws", str(bucket_out), str(secret_out), "--account", ACCT, "-o", str(out)]
    assert main([*args, "--policies-out", str(policies)]) == 0
    data = json.loads(policies.read_text())
    assert data[BUCKET]["Statement"][0]["Sid"] == "Readers"
    assert data[secret_arn] == {"Statement": []}


def test_secret_resource_policy_grants_access_too(tmp_path):
    secret = f"arn:aws:secretsmanager:us-east-1:{ACCT}:secret:prod/api-key-AbCdEf"
    root = _input(tmp_path / "in")
    cfg = root / "foothold.yml"
    cfg.write_text(
        cfg.read_text().rstrip("\n")
        + f"\n  - arn: {secret}\n    reason: API key\n"
        + '    actions: ["secretsmanager:GetSecretValue"]\n'
    )
    policies = {
        secret: {
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": READER},
                    "Action": "secretsmanager:GetSecretValue",
                    "Resource": "*",
                }
            ]
        }
    }
    (root / "aws" / "resource-policies.json").write_text(json.dumps(policies, indent=2))
    [finding] = _analyst_findings(root, tmp_path)
    assert finding.jewel["key"] == secret
    assert (
        "AWS resource policies (aws/resource-policies.json)"
        in run_scan(root, tmp_path / "t.rl").scope
    )
