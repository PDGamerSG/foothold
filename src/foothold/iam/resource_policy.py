"""Resource-based policies (S3 bucket policies, Secrets Manager resource policies).

Input: `aws/resource-policies.json`, a map from resource ARN to its policy document
(an object, or the JSON string the AWS CLI prints). Inside one account AWS allows a
request when the identity policy or the resource policy allows it and no policy denies
it. Two details from the AWS evaluation logic matter here: a resource policy that
names an IAM role ARN is still limited by the role's permissions boundary, while one
that names an IAM user ARN or a role session ARN is not. Principals of other accounts
are reported in the scan notes, not modelled.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from foothold import arns
from foothold.iam.account import IamPrincipal, _statements
from foothold.iam.policy import Decision, Statement, evaluate
from foothold.sourcemap import SourceDoc, load, pointer

FILE = Path("aws") / "resource-policies.json"


@dataclass
class ResourcePolicies:
    doc: SourceDoc | None = None
    by_arn: dict[str, list[Statement]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def statements_for(self, resource: str) -> list[Statement]:
        """The policy of the resource itself, or of the bucket that holds an object."""
        if resource in self.by_arn:
            return self.by_arn[resource]
        if resource.startswith("arn:aws:s3:::") and "/" in resource:
            return self.by_arn.get(resource.split("/", 1)[0], [])
        return []


def _label(arn: str) -> str:
    service = arns.service_of(arn)
    kind = {"s3": "bucket policy", "secretsmanager": "secret resource policy"}.get(
        service, "resource policy"
    )
    return f"{kind} {arns.name_of(arn)}"


def load_resource_policies(root: Path, account_id: str) -> ResourcePolicies:
    path = root / FILE
    out = ResourcePolicies()
    if not path.is_file():
        return out
    doc = load(path, root)
    out.doc = doc
    for arn, raw in (doc.data or {}).items():
        document = json.loads(raw) if isinstance(raw, str) else raw
        stmts = _statements(doc, document, pointer(arn), _label(arn))
        out.by_arn[arn] = stmts
        for s in stmts:
            for kind, value in s.principals:
                other = _other_account(kind, value, account_id)
                if other:
                    out.notes.append(
                        f"{_label(arn)} names {value} in account {other}; cross-account "
                        "access is not modelled"
                    )
    return out


def _other_account(kind: str, value: str, account_id: str) -> str | None:
    if kind != "AWS" or value == "*":
        return None
    acct = value if value.isdigit() else (value.split(":")[4] if value.count(":") >= 5 else "")
    return acct if acct and acct != account_id else None


def _names(stmt: Statement, p: IamPrincipal, account_id: str) -> str | None:
    """How the statement names the principal: "direct" (user ARN or role session, not
    limited by a boundary), "role" (role ARN or *, limited by a boundary), or None."""
    session = f"arn:aws:sts::{account_id}:assumed-role/{p.name}/"
    for kind, value in stmt.principals:
        if kind == "*" or (kind == "AWS" and value == "*"):
            return "role" if p.type == "role" else "direct"
        if kind != "AWS":
            continue
        if value == p.arn:
            return "role" if p.type == "role" else "direct"
        if p.type == "role" and value.startswith(session):
            return "direct"  # a role session; whoever assumes the role picks its name
    return None


@dataclass
class ResourceDecision:
    grant: Decision  # what the resource policy allows this principal
    deny: list[Statement]  # explicit Deny statements that apply
    maybe_deny: list[Statement]
    limited: bool  # grant only through the role ARN, so a boundary still applies


def decide(
    stmts: list[Statement],
    p: IamPrincipal,
    account_id: str,
    action: str,
    resource: str,
    context: dict[str, str],
) -> ResourceDecision:
    named = [(s, _names(s, p, account_id)) for s in stmts]
    mine = [(s, how) for s, how in named if how is not None]
    deny = [s for s, _ in mine if s.effect == "Deny"]
    certain_deny, maybe_deny = [], []
    for s in deny:
        if not s.matches_action(action) or not s.matches_resource(resource):
            continue
        outcome = s.condition_outcome(context)
        if outcome == "true":
            certain_deny.append(s)
        elif outcome == "unknown":
            maybe_deny.append(s)
    allows = [(s, how) for s, how in mine if s.effect == "Allow"]
    grant = evaluate([s for s, _ in allows], action, resource, context)
    limited = bool(grant.allow or grant.uncertain) and all(
        how == "role" for s, how in allows if s in grant.allow + grant.uncertain
    )
    return ResourceDecision(grant, certain_deny, maybe_deny, limited)
