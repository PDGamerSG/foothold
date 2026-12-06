"""Read IAM resources from Terraform's JSON output and write the shape Foothold scans.

Input is `terraform show -json plan.out` (a plan) or `terraform show -json` (state).
For a plan, Foothold models the account as it will be after apply. With an existing
`get-account-authorization-details` export as the base, the planned resources are laid
over it: created and updated resources replace the export's entry with the same ARN,
and deleted ones are removed. That is the account a pull request would leave behind.

Values Terraform does not know until apply, such as the ARN of a policy created in the
same plan, are worked out from the configuration's references and the resource's planned
name. A policy document that is still unknown is skipped and reported, never guessed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

IAM_KINDS = {"aws_iam_user": "user", "aws_iam_role": "role", "aws_iam_group": "group"}

# Resources that run as a role: type -> (resources.json key, name attribute, role
# attribute, ARN when the plan does not know it yet). See foothold/iam/inventory.py.
PENDING = "pending"
SERVICE_RESOURCES = {
    "aws_lambda_function": (
        "lambda_functions",
        "function_name",
        "role",
        "arn:aws:lambda:{region}:{account}:function:{name}",
    ),
    "aws_glue_dev_endpoint": (
        "glue_dev_endpoints",
        "name",
        "role_arn",
        "arn:aws:glue:{region}:{account}:devEndpoint/{name}",
    ),
    "aws_sagemaker_notebook_instance": (
        "sagemaker_notebooks",
        "name",
        "role_arn",
        "arn:aws:sagemaker:{region}:{account}:notebook-instance/{lower}",
    ),
    "aws_cloudformation_stack": (
        "cloudformation_stacks",
        "name",
        "iam_role_arn",
        "arn:aws:cloudformation:{region}:{account}:stack/{name}/" + PENDING,
    ),
    "aws_codebuild_project": (
        "codebuild_projects",
        "name",
        "service_role",
        "arn:aws:codebuild:{region}:{account}:project/{name}",
    ),
    "aws_sfn_state_machine": (
        "state_machines",
        "name",
        "role_arn",
        "arn:aws:states:{region}:{account}:stateMachine:{name}",
    ),
}
# A CloudFormation stack without a service role runs with the caller's permissions.
ROLE_OPTIONAL = {"aws_cloudformation_stack"}


class TerraformError(ValueError):
    pass


@dataclass
class Resource:
    address: str  # full address, e.g. module.ci.aws_iam_role.deploy
    module: str  # module address, "" for the root module
    type: str
    name: str
    values: dict
    unknown: dict
    expressions: dict


@dataclass
class Result:
    authz: dict
    inventory: dict[str, list[dict]]  # resources.json kinds the plan has resources of
    deleted: list[str] = field(default_factory=list)  # ARNs removed by the plan
    notes: list[str] = field(default_factory=list)


def _walk_modules(module: dict | None, out: list[dict]) -> None:
    if not module:
        return
    out.extend(module.get("resources") or [])
    for child in module.get("child_modules") or []:
        _walk_modules(child, out)


def _config_index(config_module: dict | None, prefix: str, out: dict[str, dict]) -> None:
    """address -> expressions, for every resource in the configuration tree."""
    if not config_module:
        return
    for res in config_module.get("resources") or []:
        out[prefix + res["address"]] = res.get("expressions") or {}
    for name, call in (config_module.get("module_calls") or {}).items():
        _config_index(call.get("module"), f"{prefix}module.{name}.", out)


def _module_of(address: str) -> str:
    parts = address.split(".")
    mods = []
    i = 0
    while i + 1 < len(parts) and parts[i] == "module":
        mods.append(f"module.{parts[i + 1]}")
        i += 2
    return ".".join(mods)


class Plan:
    def __init__(self, doc: dict, account_id: str) -> None:
        if "planned_values" not in doc and "values" not in doc:
            raise TerraformError(
                "not Terraform JSON output: expected 'planned_values' (a plan) or 'values' "
                "(state); run `terraform show -json`"
            )
        self.account_id = account_id
        self.is_plan = "planned_values" in doc
        raw: list[dict] = []
        _walk_modules(
            (doc.get("planned_values") or doc.get("values") or {}).get("root_module"), raw
        )
        unknown = {
            rc["address"]: (rc.get("change") or {}).get("after_unknown") or {}
            for rc in doc.get("resource_changes") or []
        }
        self.deleted_addresses = [
            rc["address"]
            for rc in doc.get("resource_changes") or []
            if (rc.get("change") or {}).get("actions") == ["delete"]
        ]
        self.before = {
            rc["address"]: (rc.get("change") or {}).get("before") or {}
            for rc in doc.get("resource_changes") or []
        }
        exprs: dict[str, dict] = {}
        _config_index((doc.get("configuration") or {}).get("root_module"), "", exprs)
        self.resources: dict[str, Resource] = {}
        for r in raw:
            if r.get("mode", "managed") != "managed":
                continue
            addr = r["address"]
            mod = _module_of(addr)
            base = addr.split("[")[0]
            self.resources[addr] = Resource(
                addr,
                mod,
                r["type"],
                r["name"],
                r.get("values") or {},
                unknown.get(addr, {}),
                exprs.get(base, {}),
            )

    # ---- values --------------------------------------------------------------

    def of_type(self, rtype: str) -> list[Resource]:
        return [r for r in self.resources.values() if r.type == rtype]

    def get(self, res: Resource, attr: str) -> Any:
        """A planned value, or the value its configuration reference will have."""
        value = res.values.get(attr)
        if value is not None and value != "":
            return value
        expr = res.expressions.get(attr)
        if isinstance(expr, dict):
            if "constant_value" in expr:
                return expr["constant_value"]
            for ref in expr.get("references") or []:
                resolved = self._reference(res.module, ref)
                if resolved is not None:
                    return resolved
        return None

    def get_list(self, res: Resource, attr: str) -> list:
        """A list value. When any element is unknown until apply, every element comes
        from the configuration's references instead, e.g. users = [a.name, b.name]."""
        value = res.values.get(attr)
        unknown = res.unknown.get(attr)
        if isinstance(value, list) and not (
            unknown is True or (isinstance(unknown, list) and any(unknown))
        ):
            return list(value)
        expr = res.expressions.get(attr)
        if isinstance(expr, dict) and "constant_value" in expr:
            return list(expr["constant_value"] or [])
        out: list = []
        refs = expr.get("references") if isinstance(expr, dict) else None
        for ref in refs or []:
            if ref.count(".") < 2:
                continue  # Terraform also lists the bare resource address
            resolved = self._reference(res.module, ref)
            if resolved is not None and resolved not in out:
                out.append(resolved)
        if isinstance(value, list):
            out.extend(v for v in value if v and v not in out)
        return out

    def _reference(self, module: str, ref: str) -> Any:
        parts = ref.split(".")
        if len(parts) < 3 or parts[0] in ("var", "local", "data", "module", "each", "count"):
            return None
        rtype, name, attr = parts[0], parts[1], parts[2]
        address = f"{module}.{rtype}.{name}" if module else f"{rtype}.{name}"
        target = self.resources.get(address)
        if target is None:
            return None
        if attr in ("name", "id") and rtype in IAM_KINDS:
            return self.get(target, "name")
        if attr in ("arn", "id") and rtype == "aws_iam_policy":
            return self.arn("policy", target)
        if attr == "arn" and rtype in IAM_KINDS:
            return self.arn(IAM_KINDS[rtype], target)
        if attr == "name" and rtype == "aws_iam_policy":
            return self.get(target, "name")
        return target.values.get(attr)

    def arn(self, kind: str, res: Resource) -> str:
        known = res.values.get("arn")
        if known:
            return known
        path = res.values.get("path") or "/"
        name = self.get(res, "name")
        if not name:
            raise TerraformError(f"{res.address}: name is not known until apply")
        return f"arn:aws:iam::{self.account_id}:{kind}{path}{name}"


def _document(plan: Plan, res: Resource, attr: str, notes: list[str]) -> dict | None:
    raw = plan.get(res, attr)
    if raw in (None, ""):
        notes.append(f"{res.address}: {attr} is not known until apply; left out")
        return None
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise TerraformError(f"{res.address}: {attr} is not valid JSON: {exc}") from exc


def _managed(arns: list[str]) -> list[dict]:
    out = []
    for arn in arns:
        if arn and arn not in [a["PolicyArn"] for a in out]:
            out.append({"PolicyName": arn.rsplit("/", 1)[-1], "PolicyArn": arn})
    return out


def convert(doc: dict, account_id: str) -> Result:
    plan = Plan(doc, account_id)
    notes: list[str] = []

    policies = []
    for res in plan.of_type("aws_iam_policy"):
        document = _document(plan, res, "policy", notes)
        if document is None:
            continue
        policies.append(
            {
                "PolicyName": plan.get(res, "name"),
                "Arn": plan.arn("policy", res),
                "Path": res.values.get("path") or "/",
                "DefaultVersionId": "v1",
                "IsAttachable": True,
                "TerraformAddress": res.address,
                "PolicyVersionList": [
                    {"Document": document, "VersionId": "v1", "IsDefaultVersion": True}
                ],
            }
        )

    def attachments(rtype: str, key: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for res in plan.of_type(rtype):
            who, arn = plan.get(res, key), plan.get(res, "policy_arn")
            if who and arn:
                out.setdefault(who, []).append(arn)
            else:
                notes.append(f"{res.address}: attachment is not known until apply; left out")
        return out

    def inline(rtype: str, key: str) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for res in plan.of_type(rtype):
            who = plan.get(res, key)
            document = _document(plan, res, "policy", notes)
            if who and document is not None:
                out.setdefault(who, []).append(
                    {"PolicyName": plan.get(res, "name") or res.name, "PolicyDocument": document}
                )
        return out

    role_att = attachments("aws_iam_role_policy_attachment", "role")
    user_att = attachments("aws_iam_user_policy_attachment", "user")
    group_att = attachments("aws_iam_group_policy_attachment", "group")
    role_inline = inline("aws_iam_role_policy", "role")
    user_inline = inline("aws_iam_user_policy", "user")
    group_inline = inline("aws_iam_group_policy", "group")

    groups_of: dict[str, list[str]] = {}
    for res in plan.of_type("aws_iam_group_membership"):
        group = plan.get(res, "group")
        for user in plan.get_list(res, "users"):
            groups_of.setdefault(user, []).append(group)
    for res in plan.of_type("aws_iam_user_group_membership"):
        user = plan.get(res, "user")
        for group in plan.get_list(res, "groups"):
            groups_of.setdefault(user, []).append(group)

    groups = []
    for res in plan.of_type("aws_iam_group"):
        name = plan.get(res, "name")
        groups.append(
            {
                "GroupName": name,
                "Arn": plan.arn("group", res),
                "Path": res.values.get("path") or "/",
                "TerraformAddress": res.address,
                "GroupPolicyList": group_inline.get(name, []),
                "AttachedManagedPolicies": _managed(group_att.get(name, [])),
            }
        )

    users = []
    for res in plan.of_type("aws_iam_user"):
        name = plan.get(res, "name")
        entry = {
            "UserName": name,
            "Arn": plan.arn("user", res),
            "Path": res.values.get("path") or "/",
            "TerraformAddress": res.address,
            "GroupList": sorted(set(groups_of.get(name, []))),
            "UserPolicyList": user_inline.get(name, []),
            "AttachedManagedPolicies": _managed(user_att.get(name, [])),
        }
        boundary = plan.get(res, "permissions_boundary")
        if boundary:
            entry["PermissionsBoundary"] = {"PermissionsBoundaryArn": boundary}
        users.append(entry)

    roles = []
    for res in plan.of_type("aws_iam_role"):
        name = plan.get(res, "name")
        trust = _document(plan, res, "assume_role_policy", notes)
        if trust is None:
            continue
        own_inline = [
            {
                "PolicyName": block.get("name") or "inline",
                "PolicyDocument": json.loads(block["policy"]),
            }
            for block in res.values.get("inline_policy") or []
            if block.get("policy")
        ]
        attached = role_att.get(name, []) + plan.get_list(res, "managed_policy_arns")
        entry = {
            "RoleName": name,
            "Arn": plan.arn("role", res),
            "Path": res.values.get("path") or "/",
            "TerraformAddress": res.address,
            "AssumeRolePolicyDocument": trust,
            "RolePolicyList": role_inline.get(name, []) + own_inline,
            "AttachedManagedPolicies": _managed(attached),
        }
        boundary = plan.get(res, "permissions_boundary")
        if boundary:
            entry["PermissionsBoundary"] = {"PermissionsBoundaryArn": boundary}
        roles.append(entry)

    profiles: dict[str, list[dict]] = {}
    for res in plan.of_type("aws_iam_instance_profile"):
        name, role = plan.get(res, "name"), plan.get(res, "role")
        if not name or not role:
            notes.append(f"{res.address}: name or role is not known until apply; left out")
            continue
        path = res.values.get("path") or "/"
        profiles.setdefault(role, []).append(
            {
                "InstanceProfileName": name,
                "Arn": res.values.get("arn")
                or f"arn:aws:iam::{account_id}:instance-profile{path}{name}",
                "Path": path,
            }
        )
    for role in roles:
        if role["RoleName"] in profiles:
            role["InstanceProfileList"] = profiles[role["RoleName"]]

    deleted = []
    for address in plan.deleted_addresses:
        before = plan.before.get(address) or {}
        if before.get("arn"):
            deleted.append(before["arn"])

    authz = {
        "UserDetailList": users,
        "GroupDetailList": groups,
        "RoleDetailList": roles,
        "Policies": policies,
    }
    return Result(authz, _inventory(plan, notes), deleted, notes)


def _pending_id(res: Resource) -> str:
    return PENDING + "-" + "".join(c if c.isalnum() else "-" for c in res.address).strip("-")


def _inventory(plan: Plan, notes: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    account = plan.account_id
    for rtype, (key, name_attr, role_attr, arn_format) in SERVICE_RESOURCES.items():
        for res in plan.of_type(rtype):
            name, role = plan.get(res, name_attr), plan.get(res, role_attr)
            if not role and rtype in ROLE_OPTIONAL and name:
                continue
            if not name or not role:
                notes.append(f"{res.address}: name or role is not known until apply; left out")
                continue
            region = res.values.get("region") or "us-east-1"
            arn = res.values.get("arn") or arn_format.format(
                region=region, account=account, name=name, lower=name.lower()
            )
            out.setdefault(key, []).append(
                {"name": name, "arn": arn, "role": role, "terraform_address": res.address}
            )

    def profile_of(res: Resource, value) -> str | None:
        if isinstance(value, list):  # launch templates: a block with name or arn
            value = (value[0] or {}) if value else {}
        if isinstance(value, dict):
            return value.get("name") or value.get("arn")
        return value or plan.get(res, "iam_instance_profile")

    for rtype, key, kind in (
        ("aws_instance", "ec2_instances", "instance/i-"),
        ("aws_launch_template", "ec2_launch_templates", "launch-template/lt-"),
    ):
        for res in plan.of_type(rtype):
            profile = profile_of(res, res.values.get("iam_instance_profile"))
            if not profile:
                continue  # no instance profile: nothing to act as
            region = res.values.get("region") or "us-east-1"
            arn = res.values.get("arn")
            if not arn:
                arn = f"arn:aws:ec2:{region}:{account}:{kind}{_pending_id(res)}"
                notes.append(f"{res.address}: ID is not known until apply; using {arn}")
            name = (res.values.get("tags") or {}).get("Name") or res.values.get("name") or res.name
            out.setdefault(key, []).append(
                {
                    "name": name,
                    "arn": arn,
                    "instance_profile": profile,
                    "terraform_address": res.address,
                }
            )
    _more_inventory(plan, out, notes)
    return out


def _nested(plan: Plan, res: Resource, block: str, attr: str) -> Any:
    """An attribute of the first nested block, e.g. instance_configuration.instance_role_arn."""
    values = res.values.get(block)
    if isinstance(values, list) and values and isinstance(values[0], dict):
        value = values[0].get(attr)
        if value:
            return value
    exprs = res.expressions.get(block)
    if isinstance(exprs, list) and exprs and isinstance(exprs[0], dict):
        expr = exprs[0].get(attr)
        if isinstance(expr, dict):
            if "constant_value" in expr:
                return expr["constant_value"]
            for ref in expr.get("references") or []:
                resolved = plan._reference(res.module, ref)
                if resolved is not None:
                    return resolved
    return None


def _arn_or_pending(res: Resource, attr: str, pending: str, notes: list[str]) -> str:
    arn = res.values.get(attr)
    if arn:
        return arn
    notes.append(f"{res.address}: ARN is not known until apply; using {pending}")
    return pending


def _more_inventory(plan: Plan, out: dict[str, list[dict]], notes: list[str]) -> None:
    """App Runner, Batch, Bedrock AgentCore and Cognito identity pools."""
    account = plan.account_id

    def region(res: Resource) -> str:
        return res.values.get("region") or "us-east-1"

    def add(key: str, res: Resource, item: dict) -> None:
        out.setdefault(key, []).append({**item, "terraform_address": res.address})

    for res in plan.of_type("aws_apprunner_service"):
        name = plan.get(res, "service_name")
        role = _nested(plan, res, "instance_configuration", "instance_role_arn")
        if not name or not role:
            continue  # no instance role: the code gets no credentials
        pending = f"arn:aws:apprunner:{region(res)}:{account}:service/{name}/{_pending_id(res)}"
        arn = _arn_or_pending(res, "arn", pending, notes)
        add("apprunner_services", res, {"name": name, "arn": arn, "role": role})

    for res in plan.of_type("aws_batch_job_definition"):
        name = plan.get(res, "name")
        role = None
        for attr, path in (
            ("container_properties", ("jobRoleArn",)),
            ("ecs_properties", ("taskProperties", 0, "taskRoleArn")),
        ):
            raw = plan.get(res, attr)
            if not raw:
                continue
            try:
                doc: Any = json.loads(raw) if isinstance(raw, str) else raw
                for step in path:
                    doc = doc[step]
            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                continue
            role = doc
            break
        if not name or not role:
            continue
        pending = f"arn:aws:batch:{region(res)}:{account}:job-definition/{name}:{_pending_id(res)}"
        arn = _arn_or_pending(res, "arn", pending, notes)
        add("batch_job_definitions", res, {"name": name, "arn": arn, "role": role})

    for res in plan.of_type("aws_batch_job_queue"):
        name = plan.get(res, "name")
        if not name or (plan.get(res, "state") or "ENABLED") != "ENABLED":
            continue
        arn = res.values.get("arn") or f"arn:aws:batch:{region(res)}:{account}:job-queue/{name}"
        add("batch_job_queues", res, {"name": name, "arn": arn})

    for rtype, key, name_attr, role_attr, arn_attr, kind in (
        (
            "aws_bedrockagentcore_code_interpreter",
            "bedrock_code_interpreters",
            "name",
            "execution_role_arn",
            "code_interpreter_arn",
            "code-interpreter-custom",
        ),
        (
            "aws_bedrockagentcore_browser",
            "bedrock_browsers",
            "name",
            "execution_role_arn",
            "browser_arn",
            "browser-custom",
        ),
        (
            "aws_bedrockagentcore_agent_runtime",
            "bedrock_agent_runtimes",
            "agent_runtime_name",
            "role_arn",
            "agent_runtime_arn",
            "runtime",
        ),
    ):
        for res in plan.of_type(rtype):
            name, role = plan.get(res, name_attr), plan.get(res, role_attr)
            if not name or not role:
                continue  # no execution role: nothing to act as
            pending = f"arn:aws:bedrock-agentcore:{region(res)}:{account}:{kind}/{_pending_id(res)}"
            item = {"name": name, "arn": _arn_or_pending(res, arn_attr, pending, notes)}
            item["role"] = role
            if key == "bedrock_agent_runtimes":
                jwt = _nested(plan, res, "authorizer_configuration", "custom_jwt_authorizer")
                item["iam_inbound_auth"] = not jwt
            add(key, res, item)

    for res in plan.of_type("aws_cognito_identity_pool"):
        name = plan.get(res, "identity_pool_name")
        if not name:
            continue
        pending = (
            f"arn:aws:cognito-identity:{region(res)}:{account}:identitypool/{_pending_id(res)}"
        )
        add(
            "cognito_identity_pools",
            res,
            {
                "name": name,
                "arn": _arn_or_pending(res, "arn", pending, notes),
                "allow_unauthenticated": bool(plan.get(res, "allow_unauthenticated_identities")),
            },
        )


_KEYS = {
    "UserDetailList": "Arn",
    "GroupDetailList": "Arn",
    "RoleDetailList": "Arn",
    "Policies": "Arn",
}


def overlay(base: dict, planned: Result) -> dict:
    """The base export with the plan applied: same-ARN entries replaced, deleted removed."""
    out = {k: v for k, v in base.items()}
    for key, id_key in _KEYS.items():
        new = planned.authz.get(key) or []
        replaced = {item[id_key] for item in new} | set(planned.deleted)
        kept = [item for item in base.get(key) or [] if item.get(id_key) not in replaced]
        out[key] = kept + new
    return out


def overlay_inventory(base: dict, planned: Result) -> dict:
    """The base resources.json with the plan applied, kind by kind. Keys the plan
    does not touch, such as s3_buckets, are kept as they are."""
    out = dict(base)
    gone = set(planned.deleted)
    for key in set(planned.inventory) | {k for k, v in base.items() if isinstance(v, list)}:
        new = planned.inventory.get(key, [])
        replaced = {item["arn"] for item in new} | gone
        kept = [i for i in base.get(key) or [] if i.get("arn") not in replaced]
        if key in planned.inventory or len(kept) != len(base.get(key) or []):
            out[key] = kept + new
    return out
