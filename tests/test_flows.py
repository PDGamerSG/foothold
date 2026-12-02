import json
import shutil

from foothold.flows import check_flows
from foothold.scan import build


def test_every_acme_flow_holds(acme):
    flows = {f.id: f for f in check_flows(build(acme))}
    assert {f.verdict for f in flows.values()} == {"reachable"}
    assert "gha-deploy-api" in flows["deploy-api"].via
    assert flows["deploy-api"].evidence


def _role(data, name):
    return next(r for r in data["RoleDetailList"] if r["RoleName"] == name)


def test_passrole_flow_uses_its_context(acme, tmp_path):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    authz = root / "aws" / "authz.json"
    data = json.loads(authz.read_text())
    stmt = _role(data, "gha-preview")["RolePolicyList"][0]["PolicyDocument"]["Statement"][1]
    stmt["Condition"] = {"StringEquals": {"iam:PassedToService": "ecs-tasks.amazonaws.com"}}
    authz.write_text(json.dumps(data, indent=2))
    flows = {f.id: f for f in check_flows(build(root))}
    # The flow passes the role to Lambda; the grant now only covers ECS.
    assert flows["preview-exec-role"].verdict == "unreachable"
    assert flows["preview-upload"].verdict == "reachable"


def test_missing_job_breaks_flow(acme, tmp_path):
    root = tmp_path / "acme"
    shutil.copytree(acme, root)
    (root / "repos/acme-api/.github/workflows/deploy.yml").unlink()
    flows = {f.id: f for f in check_flows(build(root))}
    assert flows["deploy-api"].verdict == "unreachable"
    assert "no job" in flows["deploy-api"].via
