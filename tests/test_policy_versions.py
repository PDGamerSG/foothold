import json

from foothold.config import load_config
from foothold.iam.rules import admin_key
from foothold.scouts import aws

ACCT = "111122223333"
POLICY = f"arn:aws:iam::{ACCT}:policy/ops"
DEV = f"arn:aws:iam::{ACCT}:user/dev"


def doc(*statements):
    return {"Version": "2012-10-17", "Statement": list(statements)}


def version(vid, document, default):
    return {"VersionId": vid, "IsDefaultVersion": default, "Document": document}


def account(tmp_path, old_version):
    current = doc(
        {"Effect": "Allow", "Action": "iam:SetDefaultPolicyVersion", "Resource": POLICY},
        {"Effect": "Allow", "Action": "s3:ListAllMyBuckets", "Resource": "*"},
    )
    authz = {
        "UserDetailList": [
            {
                "UserName": "dev",
                "Arn": DEV,
                "GroupList": [],
                "UserPolicyList": [],
                "AttachedManagedPolicies": [{"PolicyName": "ops", "PolicyArn": POLICY}],
            }
        ],
        "RoleDetailList": [],
        "GroupDetailList": [],
        "Policies": [
            {
                "PolicyName": "ops",
                "Arn": POLICY,
                "DefaultVersionId": "v2",
                "PolicyVersionList": [
                    version("v1", old_version, False),
                    version("v2", current, True),
                ],
            }
        ],
    }
    (tmp_path / "aws").mkdir(exist_ok=True)
    (tmp_path / "foothold.yml").write_text(f'org: pv\naws_account: "{ACCT}"\n')
    (tmp_path / "aws" / "authz.json").write_text(json.dumps(authz, indent=2) + "\n")
    return aws.load(load_config(tmp_path))


def escalations(layer):
    return [e for e in layer.analyzer.run().escalations if e.technique.id == "foothold-iam-001"]


def test_an_old_admin_version_is_one_call_away(tmp_path):
    layer = account(tmp_path, doc({"Effect": "Allow", "Action": "*", "Resource": "*"}))
    policy = layer.account.policies[POLICY]
    assert policy.default_version == "v2"
    assert [v.version_id for v in policy.other_versions] == ["v1"]
    [esc] = escalations(layer)
    assert (esc.source, esc.target, esc.verdict) == (DEV, admin_key(ACCT), "reachable")
    assert "make version v1 of ops the default (now v2)" in esc.detail
    pointers = {ev.pointer for ev in esc.evidence}
    assert "/Policies/0/PolicyVersionList/0/Document/Statement/0" in pointers


def test_an_old_version_that_grants_less_is_not_a_path(tmp_path):
    layer = account(tmp_path, doc({"Effect": "Allow", "Action": "s3:*", "Resource": "*"}))
    assert escalations(layer) == []

