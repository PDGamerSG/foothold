"""Build aws/resources.json from AWS CLI output.

Each input is the JSON one read-only AWS CLI command prints. The kind of each file
is recognised from its top-level keys, so they can be given in any order:

    aws lambda list-functions                      > functions.json
    aws ec2 describe-instances                     > instances.json
    aws ec2 describe-launch-template-versions --versions '$Default' > templates.json
    aws ssm describe-instance-information          > ssm.json
    aws glue get-dev-endpoints                     > glue.json
    aws sagemaker describe-notebook-instance ...   > notebook-*.json (one per notebook)
    aws cloudformation describe-stacks             > stacks.json
    aws codebuild batch-get-projects --names ...   > codebuild.json
    aws stepfunctions describe-state-machine ...   > machine-*.json (one per machine)
    aws ecs describe-tasks --cluster ... --tasks   > tasks.json
    aws ecs describe-task-definition ...           > taskdef-*.json (one per definition)
    aws s3api list-buckets                         > buckets.json
    aws secretsmanager list-secrets                > secrets.json
    aws resourcegroupstaggingapi get-resources     > tags.json
    aws apprunner describe-service ...             > apprunner-*.json (one per service)
    aws batch describe-job-definitions --status ACTIVE > jobdefs.json
    aws batch describe-job-queues                  > queues.json
    aws deploy batch-get-deployment-groups ...     > deploy-groups.json
    aws bedrock-agentcore-control get-code-interpreter ... > interpreter-*.json
    aws bedrock-agentcore-control get-agent-runtime ...    > runtime-*.json
    aws bedrock-agentcore-control get-browser ...          > browser-*.json
    aws cognito-identity describe-identity-pool ...        > pool-*.json

Buckets and secrets become Resource nodes that crown jewels can name. Their tags come
from list-secrets, or from get-resources for any ARN; S3 list-buckets has no tags.

An ECS task runs as its task role: the override in describe-tasks, else the
definition's taskRoleArn. A task whose definition is not in the input is left out
with a note. enableExecuteCommand becomes exec_enabled.

A CodeDeploy deployment group on EC2 runs code as the instance profile of each
instance it targets. Its tag filters and Auto Scaling groups are matched against the
instances from describe-instances (an Auto Scaling instance carries the tag
aws:autoscaling:groupName), one item per instance profile. Without describe-instances
output, groups are left out with a note.

An AgentCore runtime with a custom JWT authorizer rejects IAM-signed calls, so its
iam_inbound_auth is false; otherwise true. An identity pool's
AllowUnauthenticatedIdentities becomes allow_unauthenticated.

List commands that leave out the role (ec2 describe-launch-templates, sagemaker
list-notebook-instances, stepfunctions list-state-machines, codebuild list-projects)
are rejected with the command to run instead.
Nothing here calls AWS.
"""

from __future__ import annotations

import json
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
    notes: list[str] = field(default_factory=list)
    policies: dict[str, dict] = field(default_factory=dict)  # resource ARN -> policy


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
                    "tags": tags,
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


def _launch_templates(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    # Several versions of one template may be given; the default one is used, else
    # the newest. A new version is built from it, keeping its instance profile.
    chosen: dict[str, dict] = {}
    for v in doc.get("LaunchTemplateVersions") or []:
        tid = v.get("LaunchTemplateId")
        if not tid:
            continue
        held = chosen.get(tid)
        rank = (bool(v.get("DefaultVersion")), v.get("VersionNumber") or 0)
        if held is None or rank > (bool(held.get("DefaultVersion")), held["VersionNumber"]):
            chosen[tid] = {**v, "VersionNumber": v.get("VersionNumber") or 0}
    out = []
    for tid, v in sorted(chosen.items()):
        profile = (v.get("LaunchTemplateData") or {}).get("IamInstanceProfile") or {}
        ref = profile.get("Arn") or profile.get("Name")
        if not ref:
            continue  # no instance profile: instances launched from it get no role
        out.append(
            {
                "name": v.get("LaunchTemplateName") or tid,
                "arn": f"arn:aws:ec2:{ctx['region']}:{ctx['account']}:launch-template/{tid}",
                "instance_profile": ref,
            }
        )
    return "ec2_launch_templates", out


def _launch_template_list(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    raise AwsCliError(
        "this is `aws ec2 describe-launch-templates`, which has no instance profile; "
        "save `aws ec2 describe-launch-template-versions --versions '$Default'` instead"
    )


def _tags(raw: list | None) -> dict[str, str]:
    return {t["Key"]: t.get("Value", "") for t in raw or [] if t.get("Key")}


def _buckets(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    return "s3_buckets", [
        {"arn": f"arn:aws:s3:::{b['Name']}"} for b in doc.get("Buckets") or [] if b.get("Name")
    ]


def _secrets(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    out = []
    for sec in doc.get("SecretList") or []:
        if not sec.get("ARN"):
            continue
        item = {"arn": sec["ARN"]}
        if sec.get("Tags"):
            item["tags"] = _tags(sec["Tags"])
        out.append(item)
    return "secrets", out


def _apprunner(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    svc = doc.get("Service") or {}
    role = (svc.get("InstanceConfiguration") or {}).get("InstanceRoleArn")
    if not role:
        return "apprunner_services", []  # no instance role: the code gets no credentials
    return "apprunner_services", [
        {"name": svc["ServiceName"], "arn": svc["ServiceArn"], "role": role}
    ]


def _apprunner_list(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    raise AwsCliError(
        "this is `aws apprunner list-services`, which has no instance role; save "
        "`aws apprunner describe-service --service-arn <arn>` for each service instead"
    )


def _job_role(jd: dict) -> str | None:
    role = (jd.get("containerProperties") or {}).get("jobRoleArn")
    if role:
        return role
    for task in (jd.get("ecsProperties") or {}).get("taskProperties") or []:
        if task.get("taskRoleArn"):
            return task["taskRoleArn"]
    for node in (jd.get("nodeProperties") or {}).get("nodeRangeProperties") or []:
        role = (node.get("container") or {}).get("jobRoleArn")
        if role:
            return role
    return None


def _job_definitions(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    out = []
    for jd in doc.get("jobDefinitions") or []:
        if jd.get("status", "ACTIVE") != "ACTIVE":
            continue  # an inactive revision cannot be submitted
        role = _job_role(jd)
        if role and jd.get("jobDefinitionArn"):
            name = f"{jd['jobDefinitionName']}:{jd.get('revision', '')}".rstrip(":")
            out.append({"name": name, "arn": jd["jobDefinitionArn"], "role": role})
    return "batch_job_definitions", out


def _job_queues(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    return "batch_job_queues", [
        {"name": q.get("jobQueueName") or q["jobQueueArn"], "arn": q["jobQueueArn"]}
        for q in doc.get("jobQueues") or []
        if q.get("jobQueueArn") and q.get("state", "ENABLED") == "ENABLED"
    ]


def _agentcore(key: str, arn_field: str, name_field: str, role_field: str):
    def read(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
        role = doc.get(role_field)
        if not role:
            return key, []  # no execution role: nothing to act as
        item = {"name": doc.get(name_field) or doc[arn_field], "arn": doc[arn_field], "role": role}
        if key == "bedrock_agent_runtimes":
            jwt = (doc.get("authorizerConfiguration") or {}).get("customJWTAuthorizer")
            item["iam_inbound_auth"] = not jwt
        return key, [item]

    return read


def _identity_pool(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    pool_id = doc["IdentityPoolId"]
    region = pool_id.split(":", 1)[0] if ":" in pool_id else ctx["region"]
    return "cognito_identity_pools", [
        {
            "name": doc.get("IdentityPoolName") or pool_id,
            "arn": f"arn:aws:cognito-identity:{region}:{ctx['account']}:identitypool/{pool_id}",
            "allow_unauthenticated": bool(doc.get("AllowUnauthenticatedIdentities")),
        }
    ]


def _deployment_groups(doc: dict, ctx: dict) -> tuple[str, list[dict]]:
    groups = doc.get("deploymentGroupsInfo")
    if groups is None:
        groups = [doc.get("deploymentGroupInfo") or {}]
    prefix = f"arn:aws:codedeploy:{ctx['region']}:{ctx['account']}"
    out = []
    for g in groups:
        if g.get("computePlatform", "Server") != "Server":
            continue  # Lambda and ECS deployments do not run on instances
        name = f"{g['applicationName']}/{g['deploymentGroupName']}"
        out.append(
            {
                "name": name,
                "arn": f"{prefix}:deploymentgroup:{name}",
                "application": g["applicationName"],
                "deployment_config": g.get("deploymentConfigName")
                or "CodeDeployDefault.OneAtATime",
                "_tag_sets": _tag_sets(g),
                "_asgs": [a["name"] for a in g.get("autoScalingGroups") or [] if a.get("name")],
            }
        )
    return "codedeploy_deployment_groups", out


def _tag_sets(group: dict) -> list[list[dict]]:
    """Tag filter sets: an instance must match one filter of every set."""
    sets = (group.get("ec2TagSet") or {}).get("ec2TagSetList") or []
    if group.get("ec2TagFilters"):
        sets = [*sets, group["ec2TagFilters"]]
    return [s for s in sets if s]


def _filter_matches(f: dict, tags: dict[str, str]) -> bool:
    kind = f.get("Type") or "KEY_AND_VALUE"
    if kind == "KEY_ONLY":
        return f.get("Key") in tags
    if kind == "VALUE_ONLY":
        return f.get("Value") in tags.values()
    return tags.get(f.get("Key")) == f.get("Value")


def _targets(group: dict, instances: list[dict]) -> list[dict]:
    hits = []
    for inst in instances:
        tags = inst.get("tags") or {}
        by_tag = bool(group["_tag_sets"]) and all(
            any(_filter_matches(f, tags) for f in fset) for fset in group["_tag_sets"]
        )
        by_asg = tags.get("aws:autoscaling:groupName") in group["_asgs"]
        if by_tag or by_asg:
            hits.append(inst)
    return hits


# Top-level key that identifies each command's output, and its reader.
READERS: list[tuple[str, str, Callable[[dict, dict], tuple[str, list[dict]]]]] = [
    ("Functions", "lambda list-functions", _lambda),
    ("Reservations", "ec2 describe-instances", _ec2),
    ("LaunchTemplateVersions", "ec2 describe-launch-template-versions", _launch_templates),
    ("LaunchTemplates", "ec2 describe-launch-templates", _launch_template_list),
    ("DevEndpoints", "glue get-dev-endpoints", _glue),
    ("NotebookInstances", "sagemaker list-notebook-instances", _notebook),
    ("NotebookInstanceArn", "sagemaker describe-notebook-instance", _notebook),
    ("Stacks", "cloudformation describe-stacks", _stacks),
    ("projects", "codebuild batch-get-projects", _codebuild),
    ("Buckets", "s3api list-buckets", _buckets),
    ("SecretList", "secretsmanager list-secrets", _secrets),
    ("stateMachines", "stepfunctions list-state-machines", _state_machine),
    ("stateMachineArn", "stepfunctions describe-state-machine", _state_machine),
    ("Service", "apprunner describe-service", _apprunner),
    ("ServiceSummaryList", "apprunner list-services", _apprunner_list),
    ("jobDefinitions", "batch describe-job-definitions", _job_definitions),
    ("jobQueues", "batch describe-job-queues", _job_queues),
    ("deploymentGroupsInfo", "deploy batch-get-deployment-groups", _deployment_groups),
    ("deploymentGroupInfo", "deploy get-deployment-group", _deployment_groups),
    (
        "codeInterpreterArn",
        "bedrock-agentcore-control get-code-interpreter",
        _agentcore("bedrock_code_interpreters", "codeInterpreterArn", "name", "executionRoleArn"),
    ),
    (
        "agentRuntimeArn",
        "bedrock-agentcore-control get-agent-runtime",
        _agentcore("bedrock_agent_runtimes", "agentRuntimeArn", "agentRuntimeName", "roleArn"),
    ),
    (
        "browserArn",
        "bedrock-agentcore-control get-browser",
        _agentcore("bedrock_browsers", "browserArn", "name", "executionRoleArn"),
    ),
    ("IdentityPoolId", "cognito-identity describe-identity-pool", _identity_pool),
]


LABELS = {
    "s3_buckets": "buckets",
    "secrets": "secrets",
    "batch_job_queues": "enabled queues",
    "cognito_identity_pools": "pools",
    "codedeploy_deployment_groups": "EC2 deployment groups",
}


def _policy_document(raw: Any, name: str) -> dict:
    """A resource policy as printed by the AWS CLI: a JSON string, or already an object."""
    if isinstance(raw, dict):
        return raw
    try:
        doc = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError) as exc:
        raise AwsCliError(f"{name}: the policy is not JSON") from exc
    if not isinstance(doc, dict):
        raise AwsCliError(f"{name}: the policy is not a JSON object")
    return doc


def _policy_resource(policy: dict, name: str) -> str:
    """The bucket a bucket policy belongs to. get-bucket-policy does not print the bucket
    name, but every statement must name the bucket or its objects."""
    stmts = policy.get("Statement") or []
    stmts = [stmts] if isinstance(stmts, dict) else stmts
    found = set()
    for stmt in stmts:
        res = stmt.get("Resource") or []
        for r in [res] if isinstance(res, str) else res:
            if str(r).startswith("arn:aws:s3:::"):
                found.add(str(r).split("/", 1)[0])
    if len(found) != 1:
        raise AwsCliError(
            f"{name}: cannot tell which bucket this policy belongs to "
            f"(it names {len(found)} buckets)"
        )
    return found.pop()


def collect(files: list[tuple[str, Any]], account: str, region: str = "us-east-1") -> Collected:
    """Read each (file name, parsed JSON) pair into resources.json kinds."""
    ctx = {"account": account, "region": region}
    out = Collected()
    definitions: dict[str, str | None] = {}  # task definition ARN -> task role
    ecs_tasks: list[dict] = []
    tagged: dict[str, dict[str, str]] = {}  # ARN -> tags, from get-resources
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
        if "ResourceTagMappingList" in doc:
            for m in doc["ResourceTagMappingList"] or []:
                if m.get("ResourceARN"):
                    tagged[m["ResourceARN"]] = _tags(m.get("Tags"))
            out.read.append(
                f"{name}: resourcegroupstaggingapi get-resources, "
                f"{len(doc['ResourceTagMappingList'] or [])} tagged"
            )
            continue
        if "ResourcePolicy" in doc and "ARN" in doc:
            out.policies[doc["ARN"]] = _policy_document(doc["ResourcePolicy"], name)
            out.read.append(f"{name}: secretsmanager get-resource-policy for {doc['ARN']}")
            continue
        if set(doc) == {"Policy"}:
            policy = _policy_document(doc["Policy"], name)
            arn = _policy_resource(policy, name)
            out.policies[arn] = policy
            out.read.append(f"{name}: s3api get-bucket-policy for {arn}")
            continue
        if "taskDefinition" in doc:
            td = doc["taskDefinition"] or {}
            definitions[td.get("taskDefinitionArn")] = td.get("taskRoleArn")
            out.read.append(f"{name}: ecs describe-task-definition")
            continue
        if "tasks" in doc:
            ecs_tasks.extend(doc["tasks"] or [])
            out.read.append(f"{name}: ecs describe-tasks, {len(doc['tasks'] or [])} tasks")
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
        what = LABELS.get(kind, "with a role")
        out.read.append(f"{name}: {cmd}, {len(items)} {what}")
    if out.ssm_online is not None:
        for inst in out.inventory.get("ec2_instances", []):
            inst["ssm_managed"] = inst["instance_id"] in out.ssm_online
    _deploy_targets(out)
    for inst in out.inventory.get("ec2_instances", []):
        inst.pop("instance_id", None)
        inst.pop("tags", None)
    if ecs_tasks:
        out.inventory.setdefault("ecs_tasks", []).extend(_ecs(ecs_tasks, definitions, out.notes))
    # Tags from get-resources apply to listed buckets and secrets. get-resources lists
    # only resources that have or had tags, so it does not add items of its own.
    for kind in ("s3_buckets", "secrets"):
        for item in out.inventory.get(kind, []):
            if tagged.get(item["arn"]):
                item["tags"] = {**item.get("tags", {}), **tagged[item["arn"]]}
    return out


def _deploy_targets(out: Collected) -> None:
    """Give each deployment group the instance profiles of the instances it targets."""
    groups = out.inventory.pop("codedeploy_deployment_groups", None)
    if groups is None:
        return
    if "ec2_instances" not in out.inventory:
        out.notes.append(
            f"{len(groups)} CodeDeploy deployment groups left out: their instances are not "
            "known, so codedeploy-001 stays not checked; add `aws ec2 describe-instances` output"
        )
        return
    items = []
    for g in groups:
        profiles = sorted(
            {i["instance_profile"] for i in _targets(g, out.inventory["ec2_instances"])}
        )
        base = {k: v for k, v in g.items() if not k.startswith("_")}
        items.extend({**base, "instance_profile": p} for p in profiles)
    out.inventory["codedeploy_deployment_groups"] = items


def _ecs(tasks: list[dict], definitions: dict[str, str | None], notes: list[str]) -> list[dict]:
    out = []
    for t in tasks:
        arn = t.get("taskArn")
        if not arn:
            continue
        name = arn.rsplit("/", 1)[-1]
        role = (t.get("overrides") or {}).get("taskRoleArn")
        if not role:
            td = t.get("taskDefinitionArn")
            if td not in definitions:
                notes.append(
                    f"ECS task {name}: task definition {td} is not in the input, so its "
                    "role is not known; add `aws ecs describe-task-definition` output"
                )
                continue
            role = definitions[td]
        if not role:
            continue  # no task role: the containers get no IAM credentials
        out.append(
            {
                "name": t.get("group") or name,
                "arn": arn,
                "role": role,
                "exec_enabled": bool(t.get("enableExecuteCommand")),
            }
        )
    return out


def merge(base: dict, collected: Collected) -> dict:
    """The base resources.json with every collected kind replaced; other keys kept."""
    out = dict(base)
    for kind, items in collected.inventory.items():
        out[kind] = sorted(items, key=lambda i: i["arn"])
    return out
