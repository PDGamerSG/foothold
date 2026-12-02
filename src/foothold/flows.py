"""Intended flows: access the business needs, which every fix must keep.

A flow in foothold.yml starts either at a GitHub Actions job
(`owner/repo:.github/workflows/file.yml#job`) or at an IAM principal ARN, and names
one action on one resource. A job-based flow holds if the job can assume some role
through OIDC and that role is allowed the action.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import relate

from foothold.model import Evidence, Verdict, combine_verdicts
from foothold.scouts import aws as aws_scout
from foothold.scouts.github import oidc_provider, oidc_verdict
from foothold.store import query

if TYPE_CHECKING:
    from foothold.config import IntendedFlow
    from foothold.scan import Build

_RANK = {"reachable": 0, "unknown": 1, "unreachable": 2}


@dataclass
class FlowResult:
    id: str
    verdict: Verdict
    via: str
    evidence: list[Evidence] = field(default_factory=list)


def _principal_flow(b: Build, flow: IntendedFlow, arn: str) -> FlowResult:
    decision = aws_scout.check_flow(b.aws, arn, flow.action, flow.resource, flow.context)
    if decision is None:
        return FlowResult(flow.id, "unreachable", f"{arn} is not in aws/authz.json")
    name = arn.rsplit("/", 1)[-1]
    return FlowResult(
        flow.id,
        decision.verdict,
        f"{name} is {'allowed' if decision.allowed else 'not allowed'} {flow.action}",
        decision.evidence(),
    )


def _job_flow(b: Build, flow: IntendedFlow) -> FlowResult:
    job = next((j for j in b.github.jobs if j.key == flow.from_), None)
    if job is None:
        return FlowResult(flow.id, "unreachable", f"no job {flow.from_} in the scanned workflows")
    if not job.roles:
        return FlowResult(flow.id, "unreachable", f"{job.key} assumes no AWS role")
    if not job.id_token:
        return FlowResult(flow.id, "unreachable", f"{job.key} lacks `id-token: write`")
    provider = oidc_provider(b.aws.account.account_id)
    best: FlowResult | None = None
    for role_arn, _ in job.roles:
        oidc, trust_ev, _subs = oidc_verdict(job, role_arn, provider, b.aws)
        allowed = aws_scout.check_flow(b.aws, role_arn, flow.action, flow.resource, flow.context)
        name = role_arn.rsplit("/", 1)[-1]
        if allowed is None:
            result = FlowResult(flow.id, "unreachable", f"role {name} is not in aws/authz.json")
        else:
            verdict = combine_verdicts(oidc, allowed.verdict)
            how = "allowed" if allowed.allowed else f"{allowed.verdict} for"
            result = FlowResult(
                flow.id,
                verdict,
                f"assumes {name} through OIDC ({oidc}); {name} is {how} {flow.action}",
                trust_ev + allowed.evidence(),
            )
        if best is None or _RANK[result.verdict] < _RANK[best.verdict]:
            best = result
    assert best is not None
    return best


def check_flows(b: Build) -> list[FlowResult]:
    out = []
    for flow in b.cfg.intended_flows:
        if b.aws is None:
            out.append(FlowResult(flow.id, "unknown", "no aws/authz.json to check against"))
        elif flow.from_.startswith("arn:aws:iam::"):
            out.append(_principal_flow(b, flow, flow.from_))
        else:
            out.append(_job_flow(b, flow))
    return out


def load_flows(db: relate.Database) -> dict[str, dict]:
    """Intended flows and their verdicts as recorded in a scan store."""
    rows = query(
        db,
        "MATCH (f:IntendedFlow) RETURN f.key AS id, f.verdict AS verdict, f.via AS via, "
        "f.description AS description",
    )
    return {r["id"]: r for r in rows}
