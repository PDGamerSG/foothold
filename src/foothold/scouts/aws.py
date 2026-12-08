"""AWS layer: principals, policies, resources, escalation edges and crown-jewel access."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from foothold import arns
from foothold.config import Config
from foothold.iam import resource_policy
from foothold.iam.account import Account, IamPrincipal, load_account
from foothold.iam.inventory import Inventory, load_inventory
from foothold.iam.policy import Decision, evaluate
from foothold.iam.resource_policy import ResourcePolicies
from foothold.iam.rules import Analyzer, admin_key
from foothold.iam.scp import load_guardrails
from foothold.model import Evidence, Graph
from foothold.sourcemap import pointer

S3_OBJECT_ACTIONS = {"s3:getobject", "s3:putobject", "s3:deleteobject", "s3:getobjectversion"}


@dataclass
class AwsLayer:
    account: Account
    analyzer: Analyzer
    inventory: Inventory = field(default_factory=Inventory)
    notes: list[str] = field(default_factory=list)
    resource_policies: ResourcePolicies = field(default_factory=ResourcePolicies)


def access(
    layer: AwsLayer,
    p: IamPrincipal,
    action: str,
    resource: str,
    context: dict[str, str] | None = None,
) -> tuple[Decision, str]:
    """Identity and resource policy together, for one principal of the account.

    Returns the decision and which policy grants it: "identity policy", "resource
    policy", "identity and resource policy" or "" when nothing grants it.
    """
    identity = layer.analyzer.allowed(p, action, resource, context)
    stmts = layer.resource_policies.statements_for(resource)
    if not stmts:
        return identity, "identity policy" if identity.verdict != "unreachable" else ""
    ctx = layer.analyzer.context_for(p, context)
    rd = resource_policy.decide(stmts, p, layer.account.account_id, action, resource, ctx)
    if identity.deny or rd.deny:
        return Decision("unreachable", deny=identity.deny + rd.deny), ""
    grant = layer.analyzer.guard(rd.grant, action, resource, ctx)
    if rd.limited and grant.verdict != "unreachable" and p.boundary is not None:
        # A grant to the role ARN still stops at the role's permissions boundary.
        limit = evaluate(layer.account.boundary_for(p) or [], action, resource, ctx)
        if limit.verdict == "unreachable":
            grant = Decision("unreachable")
        elif limit.verdict == "unknown":
            grant = Decision("unknown", allow=grant.allow, uncertain=grant.uncertain)
    sources = [
        name
        for name, d in (("identity", identity), ("resource", grant))
        if d.verdict != "unreachable"
    ]
    granted_by = " and ".join(sources) + " policy" if sources else ""
    verdicts = {identity.verdict, grant.verdict}
    allow = identity.allow + grant.allow
    uncertain = identity.uncertain + grant.uncertain + rd.maybe_deny
    if "reachable" in verdicts and not rd.maybe_deny:
        return Decision("reachable", allow=allow), granted_by
    if verdicts != {"unreachable"}:
        return Decision("unknown", allow=allow, uncertain=uncertain), granted_by
    return Decision("unreachable"), ""


def request_resource(arn: str, action: str) -> str:
    """Concrete resource ARN to test an action against a crown-jewel ARN."""
    if action.lower() in S3_OBJECT_ACTIONS and arns.service_of(arn) == "s3" and "/" not in arn:
        return arn + "/foothold-probe-object"
    return arn


def load(cfg: Config) -> AwsLayer | None:
    authz = cfg.root / "aws" / "authz.json"
    if not authz.exists():
        return None
    account = load_account(authz, cfg.root, cfg.aws_account)
    inventory = load_inventory(cfg.root / "aws" / "resources.json", cfg.root, account)
    guardrails = load_guardrails(cfg.root)
    analyzer = Analyzer(account, inventory, now=cfg.as_of, guardrails=guardrails.levels)
    policies = resource_policy.load_resource_policies(cfg.root, account.account_id)
    notes = list(account.notes) + inventory.notes + policies.notes + guardrails.notes
    return AwsLayer(account, analyzer, inventory, notes, policies)


def _principal_node(graph: Graph, layer: AwsLayer, arn: str) -> tuple[str, str]:
    p = layer.account.principals.get(arn)
    if p is None:
        return graph.add_node(
            "Principal", arn, arn=arn, name=arns.name_of(arn), type=arns.principal_type(arn)
        )
    return graph.add_node(
        "Principal",
        arn,
        arn=arn,
        name=p.name,
        type=p.type,
        in_account=True,
        has_boundary=p.boundary is not None,
    )


def scout(cfg: Config, graph: Graph) -> AwsLayer | None:
    layer = load(cfg)
    if layer is None:
        return None
    account, doc = layer.account, layer.account.doc

    def ev(ptr: str, text: str) -> Evidence:
        return Evidence(doc.path, ptr, text, doc.line(ptr))

    admin = graph.add_node(
        "Principal",
        admin_key(account.account_id),
        name="Account administrator",
        type="admin",
        arn="",
    )

    for policy in account.policies.values():
        graph.add_node("Policy", policy.arn, arn=policy.arn, name=policy.name, managed=True)

    for p in account.principals.values():
        ref = _principal_node(graph, layer, p.arn)
        for arn in p.attached:
            pol = graph.add_node("Policy", arn, arn=arn, name=arns.name_of(arn), managed=True)
            graph.add_edge(
                "ATTACHED",
                ref,
                pol,
                evidence=[ev(p.pointer + "/AttachedManagedPolicies", f"{p.name} has {arn}")],
            )
        for group_arn in p.groups:
            grp = _principal_node(graph, layer, group_arn)
            graph.add_edge(
                "MEMBER_OF",
                ref,
                grp,
                evidence=[
                    ev(p.pointer + "/GroupList", f"{p.name} is in {arns.name_of(group_arn)}")
                ],
            )

    analysis = layer.analyzer.run()

    for arn in analysis.admins:
        p = account.principals[arn]
        stmts = [
            s.evidence
            for s in account.statements_for(p)
            if s.effect == "Allow" and "*" in s.actions and "*" in s.resources
        ]
        graph.add_edge(
            "CAN_ESCALATE_TO",
            _principal_node(graph, layer, arn),
            admin,
            evidence=stmts,
            discriminator="already-admin",
            technique="already-admin",
            technique_name="Allow * on *",
            detail=f"{p.name} already has full administrator access",
        )

    for esc in analysis.escalations:
        src = _principal_node(graph, layer, esc.source)
        dst = admin if esc.target == admin[1] else _principal_node(graph, layer, esc.target)
        graph.add_node(
            "Technique",
            esc.technique.id,
            name=esc.technique.name,
            category=esc.technique.category,
            summary=esc.technique.summary,
            recommendation=esc.technique.recommendation,
            url=esc.technique.url,
        )
        graph.add_edge(
            "CAN_ESCALATE_TO",
            src,
            dst,
            verdict=esc.verdict,
            evidence=esc.evidence,
            discriminator=esc.technique.id,
            technique=esc.technique.id,
            technique_name=esc.technique.name,
            detail=esc.detail,
        )

    # Inventory resources and which role each one runs as.
    for item in layer.inventory.all():
        res = graph.add_node(
            "Resource", item.arn, arn=item.arn, name=item.name, service=item.kind.service
        )
        if item.role:
            graph.add_edge(
                "RUNS_AS", res, _principal_node(graph, layer, item.role), evidence=item.evidence
            )
    for kind in ("s3_buckets", "secrets"):
        for item in layer.inventory.raw.get(kind) or []:
            graph.add_node(
                "Resource",
                item["arn"],
                arn=item["arn"],
                name=arns.name_of(item["arn"]),
                service=arns.service_of(item["arn"]),
                tags=json.dumps(item.get("tags") or {}, sort_keys=True),
            )

    # Who can read each crown jewel directly.
    actors = account.by_type("user") + account.by_type("role")
    for jewel in cfg.crown_jewels:
        jewel_ref = ("Resource", jewel.arn)
        jewel_ev = Evidence(
            cfg.doc.path,
            pointer("crown_jewels", jewel.index),
            f"crown jewel {jewel.arn}: {jewel.reason}",
            cfg.doc.line(pointer("crown_jewels", jewel.index)),
        )
        # An administrator can do anything the organization's SCPs leave allowed.
        verdicts = {
            layer.analyzer.guard(
                Decision("reachable"), action, request_resource(jewel.arn, action)
            ).verdict
            for action in jewel.actions
        }
        admin_verdict = (
            "reachable" if "reachable" in verdicts else "unknown" if "unknown" in verdicts else None
        )
        if admin_verdict is not None:
            graph.add_edge(
                "ALLOWED",
                admin,
                jewel_ref,
                verdict=admin_verdict,
                evidence=[jewel_ev],
                discriminator="*",
                action="*",
            )
        for p in actors:
            for action in jewel.actions:
                d, granted_by = access(layer, p, action, request_resource(jewel.arn, action))
                if d.verdict == "unreachable" or p.arn in analysis.admins:
                    continue
                graph.add_edge(
                    "ALLOWED",
                    _principal_node(graph, layer, p.arn),
                    jewel_ref,
                    verdict=d.verdict,
                    evidence=d.evidence(),
                    discriminator=action,
                    action=action,
                    granted_by=granted_by,
                )

    for tid, reason in sorted(analysis.unsupported.items()):
        layer.notes.append(f"technique {tid} not checked: {reason}")
    return layer


def check_flow(
    layer: AwsLayer,
    principal_arn: str,
    action: str,
    resource: str,
    context: dict[str, str] | None = None,
) -> Decision | None:
    """Decision for one intended flow, used by the fix verifier."""
    p = layer.account.principals.get(principal_arn)
    if p is None:
        return None
    return access(layer, p, action, resource, context)[0]
