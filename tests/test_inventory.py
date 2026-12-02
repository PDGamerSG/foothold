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
