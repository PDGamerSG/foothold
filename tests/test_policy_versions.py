import json
import shutil

from foothold.config import load_config
from foothold.fixes.edits import apply_edits
from foothold.fixes.templates import GENERATORS
from foothold.iam.rules import admin_key
from foothold.scan import build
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


def test_deleting_the_old_version_closes_the_path(tmp_path):
    root = tmp_path / "in"
    root.mkdir()
    account(root, doc({"Effect": "Allow", "Action": "*", "Resource": "*"}))
    b = build(root)
    [edge] = [
        e
        for e in b.graph.edges.values()
        if e.type == "CAN_ESCALATE_TO" and e.props.get("technique") == "foothold-iam-001"
    ]
    candidates = {c.template: c for c in GENERATORS["CAN_ESCALATE_TO"](b, edge, None)}
    assert {"delete-policy-version", "remove-action"} <= set(candidates)
    fix = candidates["delete-policy-version"]
    assert fix.title == "Delete version v1 of ops"

    after = tmp_path / "after"
    shutil.copytree(root, after)
    apply_edits(after, fix.edits)
    data = json.loads((after / "aws" / "authz.json").read_text())
    assert [v["VersionId"] for v in data["Policies"][0]["PolicyVersionList"]] == ["v2"]
    assert escalations(aws.load(load_config(after))) == []
