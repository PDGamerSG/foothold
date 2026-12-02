"""Build aws/resources.json from AWS CLI output.

Each input is the JSON one read-only AWS CLI command prints. The kind of each file
is recognised from its top-level keys, so they can be given in any order:

    aws lambda list-functions                      > functions.json
    aws ec2 describe-instances                     > instances.json
    aws ec2 describe-launch-templates ...          (not read: no role in the output)
    aws ssm describe-instance-information          > ssm.json
    aws glue get-dev-endpoints                     > glue.json
    aws sagemaker describe-notebook-instance ...   > notebook-*.json (one per notebook)
    aws cloudformation describe-stacks             > stacks.json
    aws codebuild batch-get-projects --names ...   > codebuild.json
    aws stepfunctions describe-state-machine ...   > machine-*.json (one per machine)

List commands that leave out the role (sagemaker list-notebook-instances,
stepfunctions list-state-machines) are rejected with the describe command to run.
Nothing here calls AWS.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class AwsCliError(ValueError):
    pass


@dataclass
class Collected:
    inventory: dict[str, list[dict]] = field(default_factory=dict)
    ssm_online: set[str] | None = None  # instance IDs with a registered, online agent
    read: list[str] = field(default_factory=list)  # "<file>: <what>"


ZONE = re.compile(r"^([a-z]{2}(?:-[a-z]+)+-\d+)[a-z]$")


def _lambda(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    return "lambda_functions", [
        {"name": f["FunctionName"], "arn": f["FunctionArn"], "role": f["Role"]}
        for f in doc.get("Functions") or []
        if f.get("Role")
    ]


def _ec2(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    out = []
    for reservation in doc.get("Reservations") or []:
        for inst in reservation.get("Instances") or []:
            profile = (inst.get("IamInstanceProfile") or {}).get("Arn")
            if not profile:
                continue  # no instance profile: nothing to act as
            zone = ZONE.match((inst.get("Placement") or {}).get("AvailabilityZone") or "")
            region = zone.group(1) if zone else ctx["region"]
            owner = reservation.get("OwnerId") or ctx["account"]
            tags = {t.get("Key"): t.get("Value") for t in inst.get("Tags") or []}
            out.append(
                {
                    "name": tags.get("Name") or inst["InstanceId"],
                    "arn": f"arn:aws:ec2:{region}:{owner}:instance/{inst['InstanceId']}",
                    "instance_profile": profile,
                    "instance_id": inst["InstanceId"],
                }
            )
    return "ec2_instances", out


def _glue(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    region, account = ctx["region"], ctx["account"]
    return "glue_dev_endpoints", [
        {
            "name": e["EndpointName"],
            "arn": f"arn:aws:glue:{region}:{account}:devEndpoint/{e['EndpointName']}",
            "role": e["RoleArn"],
        }
        for e in doc.get("DevEndpoints") or []
        if e.get("RoleArn")
    ]


def _notebook(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    items = doc.get("NotebookInstances") if "NotebookInstances" in doc else [doc]
    out = []
    for n in items or []:
        if not n.get("RoleArn"):
            raise AwsCliError(
                "SageMaker notebook entries carry no RoleArn; save "
                "`aws sagemaker describe-notebook-instance --notebook-instance-name <name>` "
                "for each notebook instead of list-notebook-instances"
            )
        out.append(
            {
                "name": n["NotebookInstanceName"],
                "arn": n["NotebookInstanceArn"],
                "role": n["RoleArn"],
            }
        )
    return "sagemaker_notebooks", out


def _stacks(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    return "cloudformation_stacks", [
        {"name": s["StackName"], "arn": s["StackId"], "role": s["RoleARN"]}
        for s in doc.get("Stacks") or []
        if s.get("RoleARN")  # without a service role, a stack acts with the caller's rights
    ]


def _codebuild(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    if any(isinstance(p, str) for p in doc.get("projects") or []):
        raise AwsCliError(
            "this is `aws codebuild list-projects`, which has names only; save "
            "`aws codebuild batch-get-projects --names <names>` instead"
        )
    return "codebuild_projects", [
        {"name": p["name"], "arn": p["arn"], "role": p["serviceRole"]}
        for p in doc.get("projects") or []
        if p.get("serviceRole")
    ]


def _state_machine(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    items = doc.get("stateMachines") if "stateMachines" in doc else [doc]
    out = []
    for m in items or []:
        if not m.get("roleArn"):
            raise AwsCliError(
                "Step Functions entries carry no roleArn; save "
                "`aws stepfunctions describe-state-machine --state-machine-arn <arn>` "
                "for each state machine instead of list-state-machines"
            )
        out.append({"name": m["name"], "arn": m["stateMachineArn"], "role": m["roleArn"]})
    return "state_machines", out


# Top-level key that identifies each command's output, and its reader.
READERS: list[tuple[str, str, Callable[[dict, dict], tuple[str, list[dict]]]]] = [
    ("Functions", "lambda list-functions", _lambda),
    ("Reservations", "ec2 describe-instances", _ec2),
    ("DevEndpoints", "glue get-dev-endpoints", _glue),
    ("NotebookInstances", "sagemaker list-notebook-instances", _notebook),
    ("NotebookInstanceArn", "sagemaker describe-notebook-instance", _notebook),
    ("Stacks", "cloudformation describe-stacks", _stacks),
    ("projects", "codebuild batch-get-projects", _codebuild),
    ("stateMachines", "stepfunctions list-state-machines", _state_machine),
    ("stateMachineArn", "stepfunctions describe-state-machine", _state_machine),
]


def collect(files: list[tuple[str, Any]], account: str, region: str = "us-east-1") -> Collected:
    """Read each (file name, parsed JSON) pair into resources.json kinds."""
    ctx = {"account": account, "region": region}
    out = Collected()
    for name, doc in files:
        if not isinstance(doc, dict):
            raise AwsCliError(f"{name}: expected a JSON object from the AWS CLI")
        if "InstanceInformationList" in doc:
            online = {
                i["InstanceId"]
                for i in doc["InstanceInformationList"]
                if i.get("PingStatus") == "Online" and i.get("InstanceId")
            }
            out.ssm_online = (out.ssm_online or set()) | online
            out.read.append(f"{name}: ssm describe-instance-information, {len(online)} online")
            continue
        reader = next(((cmd, fn) for key, cmd, fn in READERS if key in doc), None)
        if reader is None:
            keys = ", ".join(sorted(doc)[:5]) or "none"
            raise AwsCliError(f"{name}: not output of a command Foothold reads (keys: {keys})")
        cmd, fn = reader
        try:
            kind, items = fn(doc, ctx)
        except AwsCliError as exc:
            raise AwsCliError(f"{name}: {exc}") from None
        out.inventory.setdefault(kind, []).extend(items)
        out.read.append(f"{name}: {cmd}, {len(items)} with a role")
    if out.ssm_online is not None:
        for inst in out.inventory.get("ec2_instances", []):
            inst["ssm_managed"] = inst["instance_id"] in out.ssm_online
    for inst in out.inventory.get("ec2_instances", []):
        inst.pop("instance_id", None)
    return out


def merge(base: dict, collected: Collected) -> dict:
    """The base resources.json with every collected kind replaced; other keys kept."""
    out = dict(base)
    for kind, items in collected.inventory.items():
        out[kind] = sorted(items, key=lambda i: i["arn"])
    return out
