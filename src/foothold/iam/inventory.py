"""Resources that run as an IAM role, read from aws/resources.json.

The existing-passrole techniques act through a resource that already exists: change
a Lambda function's code, send a command to an instance, update a stack. The
attacker then acts as the role that resource runs as. Each kind below names its key
in resources.json and the catalog techniques that use it.

A kind that is missing from resources.json means "not collected", so its techniques
are reported as not checked. An empty list means "collected, and there are none".

Some techniques also depend on a fact IAM cannot show, such as whether the SSM agent
is registered on an instance. CONDITIONS names those facts. An item that says the
fact is false is skipped; an item that does not say gives an unknown verdict.

Most techniques need each required action on the item itself. A few act on more than
one resource: a Batch job is submitted to a job queue as well as a job definition, and
a CodeDeploy deployment names an application and a deployment configuration as well
as the deployment group. Item.resources lists those, action by action.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from foothold import sourcemap
from foothold.iam.account import Account
from foothold.model import Evidence
from foothold.sourcemap import pointer


@dataclass(frozen=True)
class Kind:
    key: str  # list in resources.json
    service: str  # ARN service, for the Resource node
    noun: str  # what one item is called in messages
    prefixes: tuple[str, ...]  # catalog technique prefixes that act through it


KINDS: tuple[Kind, ...] = (
    Kind("lambda_functions", "lambda", "function", ("lambda",)),
    Kind("ec2_instances", "ec2", "instance", ("ec2", "ssm", "ec2instanceconnect")),
    Kind("ec2_launch_templates", "ec2", "launch template", ()),
    Kind("glue_dev_endpoints", "glue", "dev endpoint", ("glue",)),
    Kind("sagemaker_notebooks", "sagemaker", "notebook instance", ("sagemaker",)),
    Kind("cloudformation_stacks", "cloudformation", "stack", ("cloudformation",)),
    Kind("codebuild_projects", "codebuild", "project", ("codebuild",)),
    Kind("state_machines", "states", "state machine", ("stepfunctions",)),
    Kind("ecs_tasks", "ecs", "task", ("ecs",)),
    Kind("apprunner_services", "apprunner", "App Runner service", ("apprunner",)),
    Kind("batch_job_definitions", "batch", "job definition", ("batch",)),
    Kind("codedeploy_deployment_groups", "codedeploy", "deployment group", ("codedeploy",)),
    Kind("bedrock_code_interpreters", "bedrock-agentcore", "code interpreter", ()),
    Kind("bedrock_agent_runtimes", "bedrock-agentcore", "agent runtime", ()),
    Kind("bedrock_browsers", "bedrock-agentcore", "browser", ()),
    Kind("cognito_identity_pools", "cognito-identity", "identity pool", ("cognitoidentity",)),
)

# Techniques whose resource is not the default one for their prefix.
TECHNIQUE_KIND = {
    "ec2-005": "ec2_launch_templates",
    "bedrock-002": "bedrock_code_interpreters",
    "bedrock-004": "bedrock_agent_runtimes",
    "bedrock-007": "bedrock_browsers",
}

# Lists in resources.json that other kinds refer to, rather than kinds of their own.
BATCH_QUEUES = "batch_job_queues"
# CodeDeploy uses this configuration when a deployment group names none.
DEFAULT_DEPLOYMENT_CONFIG = "CodeDeployDefault.OneAtATime"

# Technique ID -> (item field, what it means). See the module docstring.
CONDITIONS: dict[str, tuple[str, str]] = {
    "ssm-001": ("ssm_managed", "the SSM agent on the instance is registered"),
    "ssm-002": ("ssm_managed", "the SSM agent on the instance is registered"),
    "ec2instanceconnect-003": ("ssh_open", "the attacker can reach the instance over SSH"),
    "ecs-006": ("exec_enabled", "ECS Exec is enabled on the task"),
    "bedrock-004": ("iam_inbound_auth", "the runtime accepts IAM-signed calls"),
    "cognitoidentity-001": (
        "allow_unauthenticated",
        "the identity pool allows unauthenticated identities",
    ),
}

_BY_KEY = {k.key: k for k in KINDS}
_BY_PREFIX = {p: k for k in KINDS for p in k.prefixes}


def kind_for(technique_id: str) -> Kind | None:
    key = TECHNIQUE_KIND.get(technique_id)
    if key:
        return _BY_KEY[key]
    return _BY_PREFIX.get(technique_id.rsplit("-", 1)[0])


@dataclass
class Item:
    kind: Kind
    arn: str
    name: str
    role: str | None  # role ARN the resource runs as
    facts: dict
    evidence: list[Evidence]
    # action (lower case) -> groups of resource ARNs; the action must be allowed on
    # one resource of every group. None for a group means it was not collected.
    # Actions not listed act on the item's own ARN.
    resources: dict[str, list[list[str] | None]] = field(default_factory=dict)

    def groups(self, action: str) -> list[list[str] | None]:
        return self.resources.get(action.lower(), [[self.arn]])


@dataclass
class Inventory:
    items: dict[str, list[Item]] = field(default_factory=dict)  # only kinds present
    raw: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def has(self, kind: Kind) -> bool:
        return kind.key in self.items

    def of(self, kind: Kind) -> list[Item]:
        return self.items.get(kind.key, [])

    def all(self) -> list[Item]:
        return [i for items in self.items.values() for i in items]


def _role(raw: dict, kind: Kind, ptr: str, doc, account: Account | None, notes: list[str]):
    """Role ARN for one item, and the evidence for it."""
    name = raw.get("name") or raw.get("arn")
    if raw.get("role"):
        role_ptr = ptr + "/role"
        excerpt = f"{kind.noun} {name} runs as {raw['role']}"
        return raw["role"], [Evidence(doc.path, role_ptr, excerpt, doc.line(role_ptr))]
    profile = raw.get("instance_profile")
    if profile:
        prof_ptr = ptr + "/instance_profile"
        found = account.instance_profiles.get(profile) if account else None
        if found is None:
            notes.append(f"{kind.noun} {name} uses instance profile {profile}, not in authz.json")
            return None, []
        role_arn, profile_ev = found
        excerpt = f"{kind.noun} {name} uses instance profile {profile}"
        return role_arn, [Evidence(doc.path, prof_ptr, excerpt, doc.line(prof_ptr)), profile_ev]
    return None, []


def load_inventory(path: Path, root: Path, account: Account | None = None) -> Inventory:
    if not path.exists():
        return Inventory()
    doc = sourcemap.load(path, root)
    data = doc.data or {}
    inv = Inventory(raw=data)
    for kind in KINDS:
        if kind.key not in data:
            continue
        items = []
        for i, raw in enumerate(data[kind.key] or []):
            if not raw.get("arn"):
                inv.notes.append(f"{kind.key}[{i}] has no arn; skipped")
                continue
            ptr = pointer(kind.key, i)
            role, ev = _role(raw, kind, ptr, doc, account, inv.notes)
            facts = {k: v for k, v in raw.items() if isinstance(v, bool)}
            name = raw.get("name") or raw["arn"].rsplit(":", 1)[-1].rsplit("/", 1)[-1]
            if not ev:
                ev = [Evidence(doc.path, ptr, f"{kind.noun} {name}", doc.line(ptr))]
            resources = _resources(kind, raw, data)
            items.append(Item(kind, raw["arn"], name, role, facts, ev, resources))
        inv.items[kind.key] = items
    return inv


def _region_account(arn: str) -> tuple[str, str]:
    parts = arn.split(":")
    return (parts[3], parts[4]) if len(parts) > 4 else ("", "")


def _resources(kind: Kind, raw: dict, data: dict) -> dict[str, list[list[str] | None]]:
    """The other resources an item's techniques act on (see the module docstring)."""
    if kind.key == "batch_job_definitions":
        queues = data.get(BATCH_QUEUES)
        arns = None if queues is None else [q["arn"] for q in queues or [] if q.get("arn")]
        return {"batch:submitjob": [[raw["arn"]], arns]}
    if kind.key == "codedeploy_deployment_groups":
        region, account = _region_account(raw["arn"])
        app = raw.get("application") or raw["arn"].split(":deploymentgroup:", 1)[-1]
        app = app.split("/", 1)[0]
        config = raw.get("deployment_config") or DEFAULT_DEPLOYMENT_CONFIG
        prefix = f"arn:aws:codedeploy:{region}:{account}"
        return {
            "codedeploy:registerapplicationrevision": [[f"{prefix}:application:{app}"]],
            "codedeploy:getdeploymentconfig": [[f"{prefix}:deploymentconfig:{config}"]],
        }
    return {}
