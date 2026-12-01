"""Role trust policy evaluation."""

from __future__ import annotations

from dataclasses import dataclass

from foothold.iam.account import IamPrincipal
from foothold.iam.policy import Decision, Statement
from foothold.model import Verdict


@dataclass
class TrustDecision:
    decision: Decision
    # True when the trust policy names the whole account (":root"), which means the
    # caller also needs an identity-policy Allow for the assume action.
    needs_identity_allow: bool = False

    @property
    def verdict(self) -> Verdict:
        return self.decision.verdict


def _principal_matches(
    stmt: Statement, kind: str, value: str, account_id: str
) -> tuple[bool, bool]:
    """(matches, via_account_root)"""
    for p_kind, p_value in stmt.principals:
        if p_kind == "*" or (p_kind == "AWS" and p_value == "*" and kind == "AWS"):
            return True, kind == "AWS"
        if p_kind != kind:
            continue
        if p_value == value:
            return True, False
        if kind == "AWS" and p_value in (account_id, f"arn:aws:iam::{account_id}:root"):
            return True, True
    return False, False


def trust_allows(
    role: IamPrincipal,
    *,
    kind: str,
    value: str,
    account_id: str,
    context: dict[str, str] | None = None,
) -> TrustDecision:
    """Does the role's trust policy let this principal assume it?

    kind is "AWS" (value = caller ARN), "Service" (value = service principal) or
    "Federated" (value = identity provider ARN, with OIDC claims in context).
    """
    action = "sts:AssumeRoleWithWebIdentity" if kind == "Federated" else "sts:AssumeRole"
    context = context or {}
    allow, maybe, deny, maybe_deny = [], [], [], []
    direct = False
    for stmt in role.trust:
        matched, root = _principal_matches(stmt, kind, value, account_id)
        if not matched or not stmt.matches_action(action):
            continue
        outcome = stmt.condition_outcome(context)
        if outcome == "false":
            continue
        if stmt.effect == "Deny":
            (deny if outcome == "true" else maybe_deny).append(stmt)
        else:
            (allow if outcome == "true" else maybe).append(stmt)
            direct = direct or not root
    if deny:
        return TrustDecision(Decision("unreachable", deny=deny))
    needs_allow = kind == "AWS" and not direct
    if allow and not maybe_deny:
        return TrustDecision(Decision("reachable", allow=allow), needs_allow)
    if allow or maybe:
        return TrustDecision(
            Decision("unknown", allow=allow, uncertain=maybe + maybe_deny), needs_allow
        )
    return TrustDecision(Decision("unreachable"))
