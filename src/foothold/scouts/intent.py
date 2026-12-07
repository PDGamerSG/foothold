"""Crown jewels, repos and intended flows from foothold.yml."""

from __future__ import annotations

from foothold import arns
from foothold.config import Config
from foothold.model import Evidence, Graph
from foothold.sourcemap import pointer


def _ev(cfg: Config, ptr: str, excerpt: str) -> Evidence:
    return Evidence(cfg.doc.path, ptr, excerpt, cfg.doc.line(ptr))


def scout(cfg: Config, graph: Graph) -> None:
    for repo in cfg.repos:
        graph.add_node(
            "Repo",
            repo.full_name,
            full_name=repo.full_name,
            visibility=repo.visibility,
            default_branch=repo.default_branch,
        )

    for jewel in cfg.crown_jewels:
        ev = _ev(cfg, pointer("crown_jewels", jewel.index), f"crown jewel {jewel.arn}")
        graph.add_node(
            "Resource",
            jewel.arn,
            arn=jewel.arn,
            name=arns.name_of(jewel.arn),
            service=arns.service_of(jewel.arn),
            crown_jewel=True,
            jewel_reason=jewel.reason,
            jewel_actions=jewel.actions,
            jewel_evidence=graph.add_evidence(ev),
        )

    for flow in cfg.intended_flows:
        ptr = pointer("intended_flows", flow.index)
        summary = f"intended flow {flow.id}: {flow.from_} -> {flow.action} {flow.resource}"
        ev = _ev(cfg, ptr, summary)
        graph.add_node(
            "IntendedFlow",
            flow.id,
            description=flow.description,
            source=flow.from_,
            action=flow.action,
            resource=flow.resource,
            evidence=graph.add_evidence(ev),
        )

    today = cfg.today
    for exc in cfg.exceptions:
        ptr = pointer("exceptions", exc.index)
        ev = _ev(cfg, ptr, f"exception for {exc.finding} until {exc.expires}: {exc.reason}")
        graph.add_node(
            "Exception",
            f"exception:{exc.finding}",
            finding=exc.finding,
            reason=exc.reason,
            approved_by=exc.approved_by,
            expires=exc.expires.isoformat(),
            state=exc.state(today),
            evidence=graph.add_evidence(ev),
        )
