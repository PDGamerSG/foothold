"""AWS layer: principals, policies, resources, escalation edges and crown-jewel access."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from foothold import arns
from foothold.config import Config
from foothold.iam.account import Account, load_account
from foothold.iam.policy import Decision
from foothold.iam.rules import Analyzer, admin_key
from foothold.model import Evidence, Graph
from foothold.sourcemap import pointer

S3_OBJECT_ACTIONS = {"s3:getobject", "s3:putobject", "s3:deleteobject", "s3:getobjectversion"}


@dataclass
class AwsLayer:
    account: Account
    analyzer: Analyzer
    resources: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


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
    inv_path = cfg.root / "aws" / "resources.json"
    inventory = json.loads(inv_path.read_text()) if inv_path.exists() else {}
    analyzer = Analyzer(account, inventory.get("lambda_functions") or [])
    return AwsLayer(account, analyzer, inventory, list(account.notes))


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
    for i, fn in enumerate(layer.resources.get("lambda_functions") or []):
        res = graph.add_node(
            "Resource", fn["arn"], arn=fn["arn"], name=fn.get("name"), service="lambda"
        )
        role = fn.get("role")
        if role:
            graph.add_edge(
                "RUNS_AS",
                res,
                _principal_node(graph, layer, role),
                evidence=[
                    Evidence(
                        "aws/resources.json",
                        pointer("lambda_functions", i, "role"),
                        f"{fn.get('name')} runs as {role}",
                    )
                ],
            )
    for kind in ("s3_buckets", "secrets"):
        for item in layer.resources.get(kind) or []:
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
        graph.add_edge(
            "ALLOWED",
            admin,
            jewel_ref,
            evidence=[jewel_ev],
            discriminator="*",
            action="*",
        )
        for p in actors:
            for action in jewel.actions:
                d = layer.analyzer.allowed(p, action, request_resource(jewel.arn, action))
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
    return layer.analyzer.allowed(p, action, resource, context)
