import importlib.util
import json
import sys
from pathlib import Path

import pytest
from conftest import ROOT

from foothold.config import load_config
from foothold.evaluate import load_labels, score
from foothold.iam.rules import admin_key
from foothold.scan import run_scan
from foothold.scouts import aws
from foothold.store import open_store

ACCT = "111122223333"
ALL = {"Effect": "Allow", "Action": "*", "Resource": "*"}


def arn(kind, name):
    return f"arn:aws:iam::{ACCT}:{kind}/{name}"


def policy(name, *statements):
    return {
        "PolicyName": name,
        "Arn": arn("policy", name),
        "DefaultVersionId": "v1",
        "PolicyVersionList": [
            {
                "VersionId": "v1",
                "IsDefaultVersion": True,
                "Document": {"Version": "2012-10-17", "Statement": list(statements)},
            }
        ],
    }


def role(name, trusted, policies=()):
    return {
        "RoleName": name,
        "Arn": arn("role", name),
        "AssumeRolePolicyDocument": {
            "Version": "2012-10-17",
            "Statement": [
                {"Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"AWS": trusted}}
            ],
        },
        "RolePolicyList": [],
        "AttachedManagedPolicies": [{"PolicyArn": arn("policy", p)} for p in policies],
    }


def user(name, policies=()):
    return {
        "UserName": name,
        "Arn": arn("user", name),
        "GroupList": [],
        "UserPolicyList": [],
        "AttachedManagedPolicies": [{"PolicyArn": arn("policy", p)} for p in policies],
    }


def account(tmp_path: Path, users, roles, policies):
    (tmp_path / "aws").mkdir()
    (tmp_path / "foothold.yml").write_text(f'org: test\naws_account: "{ACCT}"\n')
    authz = {
        "UserDetailList": users,
        "GroupDetailList": [],
        "RoleDetailList": roles,
        "Policies": policies,
    }
    (tmp_path / "aws" / "authz.json").write_text(json.dumps(authz))
    layer = aws.load(load_config(tmp_path))
    return {(e.source, e.technique.id, e.target) for e in layer.analyzer.run().escalations}


def test_user_only_actions_do_not_escalate_a_role(tmp_path):
    allow = {"Effect": "Allow", "Resource": "*"}
    got = account(
        tmp_path,
        [user("u", ["user-acts"])],
        [role("r", arn("user", "nobody"), ["user-acts"]), role("r2", "x", ["role-acts"])],
        [
            policy("user-acts", {**allow, "Action": ["iam:AttachUserPolicy", "iam:PutUserPolicy"]}),
            policy("role-acts", {**allow, "Action": ["iam:PutRolePolicy"]}),
        ],
    )
    admin = admin_key(ACCT)
    assert (arn("user", "u"), "iam-008", admin) in got
    assert (arn("user", "u"), "iam-007", admin) in got
    assert not {e for e in got if e[0] == arn("role", "r")}
    assert (arn("role", "r2"), "iam-005", admin) in got


def test_trust_naming_the_caller_needs_no_identity_allow(tmp_path):
    got = account(
        tmp_path,
        [user("named"), user("via-root"), user("denied", ["deny-assume"])],
        [
            role("target-named", [arn("user", "named"), arn("user", "denied")], ["admin"]),
            role("target-root", f"arn:aws:iam::{ACCT}:root", ["admin"]),
        ],
        [
            policy("admin", ALL),
            policy("deny-assume", {"Effect": "Deny", "Action": "sts:AssumeRole", "Resource": "*"}),
        ],
    )
    assert (arn("user", "named"), "sts-001", arn("role", "target-named")) in got
    # Trusting the account root needs an identity-policy Allow as well.
    assert not {e for e in got if e[0] == arn("user", "via-root")}
    # An explicit Deny in the caller's own policies still wins.
    assert not {e for e in got if e[0] == arn("user", "denied")}


def _converter():
    path = ROOT / "scripts" / "convert_iam_vulnerable.py"
    spec = importlib.util.spec_from_file_location("convert_iam_vulnerable", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


TF = """
# a comment
data "aws_iam_policy_document" "doc" {
  statement {
    actions   = ["iam:CreatePolicyVersion"]
    resources = ["*"]
    condition {
      test     = "DateLessThan"
      variable = "aws:TokenIssueTime"
      values   = ["2020-01-01T00:00:01Z"]
    }
  }
}
resource "aws_iam_policy" "p" {
  name   = "p"
  path   = "/"
  policy = data.aws_iam_policy_document.doc.json
}
resource "aws_iam_policy" "q" {
  name   = "q"
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Action = "iam:AddUserToGroup", Effect = "Allow", Resource = "*" }]
  })
}
resource "aws_iam_user" "u" {
  name = "u"
  path = "/"
}
resource "aws_iam_group" "g" {
  name = "g"
}
resource "aws_iam_group_membership" "m" {
  name  = "m"
  users = [aws_iam_user.u.name]
  group = aws_iam_group.g.name
}
resource "aws_iam_role" "r" {
  name               = "r"
  assume_role_policy = jsonencode({
    Statement = [{ Action = "sts:AssumeRole", Effect = "Allow",
                   Principal = { AWS = var.aws_assume_role_arn } }]
  })
  managed_policy_arns = [aws_iam_policy.q.arn]
}
resource "aws_iam_user_policy_attachment" "a" {
  user       = aws_iam_user.u.name
  policy_arn = aws_iam_policy.p.arn
}
"""


def test_converter_reads_terraform(tmp_path):
    conv = _converter()
    src = tmp_path / "src"
    (src / "modules/free-resources/privesc-paths").mkdir(parents=True)
    (src / "modules/free-resources/privesc-paths/main.tf").write_text(TF)
    authz, resources, files = conv.convert(src)
    users = {u["UserName"]: u for u in authz["UserDetailList"]}
    assert set(users) == {"u", conv.OPERATOR}
    assert users["u"]["GroupList"] == ["g"]
    assert [a["PolicyArn"] for a in users["u"]["AttachedManagedPolicies"]] == [arn("policy", "p")]
    p = next(x for x in authz["Policies"] if x["PolicyName"] == "p")
    stmt = p["PolicyVersionList"][0]["Document"]["Statement"][0]
    assert stmt["Condition"] == {"DateLessThan": {"aws:TokenIssueTime": ["2020-01-01T00:00:01Z"]}}
    r = authz["RoleDetailList"][0]
    assert r["AssumeRolePolicyDocument"]["Statement"][0]["Principal"] == {
        "AWS": arn("user", conv.OPERATOR)
    }
    assert [a["PolicyArn"] for a in r["AttachedManagedPolicies"]] == [arn("policy", "q")]
    assert resources["lambda_functions"] == [] and resources["ec2_instances"] == []
    assert set(resources) >= {"glue_dev_endpoints", "codebuild_projects", "state_machines"}
    assert files == ["modules/free-resources/privesc-paths/main.tf"]


EC2_TF = """
resource "aws_security_group" "ssh" {
  name = "ssh"
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "aws_instance" "box" {
  ami                         = data.aws_ami.amazon-2.id
  iam_instance_profile        = "box-profile"
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.ssh.id]
}
"""

GLUE_TF = """
resource "aws_glue_dev_endpoint" "dev" {
  name     = "dev"
  role_arn = aws_iam_role.glue.arn
}
resource "aws_iam_role" "glue" {
  name               = "glue"
  assume_role_policy = data.aws_iam_policy_document.example.json
}
data "aws_iam_policy_document" "example" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["glue.amazonaws.com"]
    }
  }
}
"""


def test_converter_reads_optional_modules(tmp_path):
    conv = _converter()
    src = tmp_path / "src"
    for name, text in (("ec2", EC2_TF), ("glue", GLUE_TF), ("sagemaker", GLUE_TF)):
        (src / "modules/non-free-resources" / name).mkdir(parents=True)
        (src / "modules/non-free-resources" / name / "main.tf").write_text(text)
    authz, resources, _ = conv.convert(src)
    [box] = resources["ec2_instances"]
    assert box["instance_profile"] == "box-profile" and box["ssh_open"] is True
    # Glue and SageMaker both define data.aws_iam_policy_document.example; each
    # module resolves its own.
    assert [e["role"] for e in resources["glue_dev_endpoints"]] == [arn("role", "glue")] * 2
    glue = next(r for r in authz["RoleDetailList"] if r["RoleName"] == "glue")
    stmt = glue["AssumeRolePolicyDocument"]["Statement"][0]
    assert stmt["Principal"] == {"Service": ["glue.amazonaws.com"]}


def test_converter_rejects_unknown_resources(tmp_path):
    conv = _converter()
    src = tmp_path / "src"
    (src / "modules/free-resources/privesc-paths").mkdir(parents=True)
    (src / "modules/free-resources/privesc-paths/x.tf").write_text(
        'resource "aws_s3_bucket" "b" {\n  bucket = "b"\n}\n'
    )
    with pytest.raises(SystemExit, match="aws_s3_bucket"):
        conv.convert(src)


def test_iam_vulnerable_scores(tmp_path):
    root = ROOT / "eval" / "iam-vulnerable"
    run_scan(root, tmp_path / "eval.rl")
    with open_store(tmp_path / "eval.rl") as db:
        report = score(db, load_labels(root / "labels.yml"))
    outcomes = {s.id: s.outcome for s in report.scenarios}
    assert len(outcomes) == 40
    default = report.counts(module=False)
    assert default[("escalates", "found")] == 27
    assert default[("none", "false-alarm")] == 0
    assert outcomes["privesc2"] == "missed"
    # aws:TokenIssueTime after 2020 holds for a fresh role session; before 2020 cannot.
    assert outcomes["fn3"] == "found" and outcomes["fp5"] == "clean"
    assert outcomes["privesc-assumerole"] == "found"
    assert outcomes["privesc17"] == "found"
    optional = report.counts(module=True)
    assert optional[("escalates", "found")] == 5
    # SSM needs a registered agent, which the Terraform cannot show.
    assert outcomes["privesc-ssm-command"] == outcomes["privesc-ssm-session"] == "unknown"
    assert outcomes["privesc-instanceConnect"] == "found"
