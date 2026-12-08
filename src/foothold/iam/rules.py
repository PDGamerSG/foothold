"""Privilege-escalation edges derived from the pathfinding.cloud catalog.

Each catalog entry gives a category and the permissions it needs. Foothold applies
one generic check per category (see docs/design.md, section 6). An entry whose
service has no known service principal, or that needs a resource inventory Foothold
does not have, is reported as unsupported instead of being silently skipped.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from importlib import resources

from foothold.iam.account import Account, IamPrincipal
from foothold.iam.inventory import CONDITIONS, Inventory, Item, kind_for
from foothold.iam.policy import (
    ANY_RESOURCE,
    Decision,
    Statement,
    apply_guardrails,
    evaluate_with_boundary,
    is_full_admin,
)
from foothold.iam.trust import trust_allows
from foothold.model import Evidence, Verdict, combine_verdicts

# Service principal that a passed role must trust, keyed by technique ID prefix.
SERVICE_PRINCIPALS: dict[str, str] = {
    "lambda": "lambda.amazonaws.com",
    "ec2": "ec2.amazonaws.com",
    "ecs": "ecs-tasks.amazonaws.com",
    "batch": "ecs-tasks.amazonaws.com",
    "glue": "glue.amazonaws.com",
    "cloudformation": "cloudformation.amazonaws.com",
    "codebuild": "codebuild.amazonaws.com",
    "sagemaker": "sagemaker.amazonaws.com",
    "datapipeline": "datapipeline.amazonaws.com",
    "emr": "elasticmapreduce.amazonaws.com",
    "emrserverless": "emr-serverless.amazonaws.com",
    "stepfunctions": "states.amazonaws.com",
    "scheduler": "scheduler.amazonaws.com",
    "apprunner": "tasks.apprunner.amazonaws.com",
    "ssm": "ssm.amazonaws.com",
    "bedrock": "bedrock-agentcore.amazonaws.com",
    "gamelift": "gamelift.amazonaws.com",
    "kinesisanalytics": "kinesisanalytics.amazonaws.com",
    "imagebuilder": "ec2.amazonaws.com",
    "braket": "braket.amazonaws.com",
    "omics": "omics.amazonaws.com",
}

COGNITO = "cognito-identity.amazonaws.com"

USER_ACTIONS = {
    "iam:createaccesskey",
    "iam:deleteaccesskey",
    "iam:createloginprofile",
    "iam:updateloginprofile",
    "iam:putuserpolicy",
    "iam:attachuserpolicy",
}
ROLE_ACTIONS = {
    "sts:assumerole",
    "iam:updateassumerolepolicy",
    "iam:putrolepolicy",
    "iam:attachrolepolicy",
}
GROUP_ACTIONS = {"iam:putgrouppolicy", "iam:attachgrouppolicy", "iam:addusertogroup"}
POLICY_ACTIONS = {"iam:createpolicyversion", "iam:setdefaultpolicyversion"}
# Self-escalation actions that only make sense for one kind of principal: a role
# cannot join a group or receive a user policy, and a user has no role policy.
USER_ONLY = {
    "iam:putuserpolicy",
    "iam:attachuserpolicy",
    "iam:addusertogroup",
    "iam:putgrouppolicy",
    "iam:attachgrouppolicy",
}
ROLE_ONLY = {"iam:putrolepolicy", "iam:attachrolepolicy"}


@dataclass(frozen=True)
class Technique:
    id: str
    name: str
    category: str
    required: tuple[str, ...]
    summary: str
    recommendation: str
    url: str

    @property
    def prefix(self) -> str:
        return self.id.rsplit("-", 1)[0]


@cache
def catalog() -> tuple[Technique, ...]:
    raw = json.loads(resources.files("foothold.data").joinpath("pathfinding_aws.json").read_text())
    return tuple(
        Technique(
            p["id"],
            p["name"],
            p["category"],
            tuple(p["required"]),
            p["summary"],
            p["recommendation"],
            p["url"],
        )
        for p in raw["paths"]
    )


# Techniques the pathfinding.cloud catalog does not have yet. Same shape, own IDs.
LOCAL_TECHNIQUES: tuple[Technique, ...] = (
    Technique(
        id="foothold-iam-001",
        name="iam:SetDefaultPolicyVersion",
        category="policy-version",
        required=("iam:SetDefaultPolicyVersion",),
        summary=(
            "A managed policy keeps up to five versions, and only the default one is in "
            "effect. A principal that can call iam:SetDefaultPolicyVersion on a policy "
            "attached to itself can switch to an older or newer version that grants more."
        ),
        recommendation=(
            "Delete policy versions that are no longer meant to be used, and grant "
            "iam:SetDefaultPolicyVersion only to the people who manage the policy."
        ),
        url="https://docs.aws.amazon.com/IAM/latest/APIReference/API_SetDefaultPolicyVersion.html",
    ),
)


def techniques() -> tuple[Technique, ...]:
    """The catalog plus Foothold's own techniques: everything the analyzer checks."""
    return catalog() + LOCAL_TECHNIQUES


@dataclass
class Escalation:
    source: str
    target: str  # principal ARN, or the account-admin key
    technique: Technique
    verdict: Verdict
    evidence: list[Evidence]
    detail: str


@dataclass
class Analysis:
    escalations: list[Escalation] = field(default_factory=list)
    admins: list[str] = field(default_factory=list)
    unsupported: dict[str, str] = field(default_factory=dict)


def admin_key(account_id: str) -> str:
    return f"admin:{account_id}"


class Analyzer:
    def __init__(
        self,
        account: Account,
        inventory: Inventory | None = None,
        now: datetime | None = None,
        guardrails: list[list[Statement]] | None = None,
    ) -> None:
        self.account = account
        self.inventory = inventory or Inventory()
        # Service control policy levels, outermost first (see iam/scp.py).
        self.guardrails = guardrails or []
        self._trust_index: dict[str, tuple[set[str], bool]] | None = None
        self._cache: dict[tuple, Decision] = {}
        # Requests are evaluated as if made at `now`. A role's session is assumed to be
        # fresh, so aws:TokenIssueTime is `now` too; an attacker can always get one.
        self.now = (now or datetime.now(UTC)).astimezone(UTC)
        self.stamp = self.now.isoformat(timespec="seconds").replace("+00:00", "Z")
        self.time_context = {
            "aws:CurrentTime": self.stamp,
            "aws:EpochTime": str(int(self.now.timestamp())),
        }
        self._token_time = any(
            key.lower() == "aws:tokenissuetime"
            for stmt in self._every_statement()
            for _, key, _ in stmt.conditions
        )

    def _every_statement(self):
        for policy in self.account.policies.values():
            yield from policy.statements
        for p in self.account.principals.values():
            yield from p.own_statements
            yield from p.trust

    def context_for(self, principal: IamPrincipal, extra: dict | None = None) -> dict[str, str]:
        """Request context for a call made by this principal now."""
        ctx = {**self.time_context, **(extra or {})}
        if principal.type == "role":
            ctx["aws:TokenIssueTime"] = self.stamp
        return ctx

    # ---- primitive checks -------------------------------------------------

    def allowed(
        self,
        principal: IamPrincipal,
        action: str,
        resource: str,
        context: dict[str, str] | None = None,
    ) -> Decision:
        key = (principal.arn, action.lower(), resource, tuple(sorted((context or {}).items())))
        if key not in self._cache:
            self._cache[key] = self._decide(principal, action, resource, context)
        return self._cache[key]

    def _decide(
        self, principal: IamPrincipal, action: str, resource: str, context: dict | None
    ) -> Decision:
        identity = self.account.statements_for(principal)
        boundary = self.account.boundary_for(principal)
        ctx = self.context_for(principal, context)
        decision = self.guard(
            evaluate_with_boundary(identity, boundary, action, resource, ctx), action, resource, ctx
        )
        if principal.type != "user" or not self._token_time:
            return decision
        # A user calls with long-term keys (no aws:TokenIssueTime) or with a session
        # from sts:GetSessionToken (a fresh one). Foothold does not check whether the
        # second is possible, so when the two differ the answer is unknown.
        session = {**ctx, "aws:TokenIssueTime": self.stamp}
        other = self.guard(
            evaluate_with_boundary(identity, boundary, action, resource, session),
            action,
            resource,
            session,
        )
        if other.verdict == decision.verdict:
            return decision
        return Decision(
            "unknown",
            allow=decision.allow + [s for s in other.allow if s not in decision.allow],
            uncertain=decision.uncertain + other.uncertain,
        )

    def guard(
        self, decision: Decision, action: str, resource: str, context: dict | None = None
    ) -> Decision:
        """The decision after the organization's service control policies."""
        ctx = context if context is not None else self.time_context
        return apply_guardrails(decision, self.guardrails, action, resource, ctx)

    def is_admin(self, principal: IamPrincipal) -> bool:
        if principal.boundary is not None:
            return False
        return is_full_admin(self.account.statements_for(principal))

    def roles_trusting_service(self, service: str) -> list[tuple[IamPrincipal, Decision]]:
        out = []
        for role in self.account.by_type("role"):
            td = trust_allows(
                role,
                kind="Service",
                value=service,
                account_id=self.account.account_id,
                context=self.time_context,
            )
            if td.verdict != "unreachable":
                out.append((role, td.decision))
        return out

    # ---- category checks --------------------------------------------------

    def _candidates(self, action: str, target: IamPrincipal) -> list[str]:
        a = action.lower()
        if a in POLICY_ACTIONS:
            return [
                arn
                for arn in self.account.attached_policies(target)
                if not arn.startswith("arn:aws:iam::aws:policy/")
            ]
        if a in GROUP_ACTIONS:
            if a == "iam:addusertogroup":
                return [g.arn for g in self.account.by_type("group")]
            return list(target.groups)
        return [target.arn]

    def _all_required(
        self,
        principal: IamPrincipal,
        technique: Technique,
        target: IamPrincipal,
        skip: frozenset[str] = frozenset(),
    ) -> tuple[Verdict, list[Evidence], str]:
        """Is every required action allowed on some candidate resource of target?"""
        verdicts: list[Verdict] = []
        evidence: list[Evidence] = []
        parts: list[str] = []
        for action in technique.required:
            if action.lower() in skip:
                continue
            best: tuple[Verdict, Decision, str] | None = None
            for resource in self._candidates(action, target):
                d = self.allowed(principal, action, resource)
                if best is None or _rank(d.verdict) < _rank(best[0]):
                    best = (d.verdict, d, resource)
                if d.verdict == "reachable":
                    break
            if best is None or best[0] == "unreachable":
                return "unreachable", [], ""
            verdicts.append(best[0])
            evidence.extend(best[1].evidence())
            parts.append(f"{action} on {best[2]}")
        return combine_verdicts(*verdicts), evidence, "; ".join(parts)

    def _self_escalation(self, p: IamPrincipal, t: Technique) -> list[Escalation]:
        req = {a.lower() for a in t.required}
        if (req & USER_ONLY and p.type != "user") or (req & ROLE_ONLY and p.type != "role"):
            return []
        verdict, ev, detail = self._all_required(p, t, p)
        if verdict == "unreachable":
            return []
        return [Escalation(p.arn, admin_key(self.account.account_id), t, verdict, ev, detail)]

    def _principal_access(self, p: IamPrincipal, t: Technique) -> list[Escalation]:
        req = {a.lower() for a in t.required}
        if req & USER_ACTIONS:
            targets = self.account.by_type("user")
        elif req & ROLE_ACTIONS:
            targets = self.account.by_type("role")
        else:
            return []
        assume = "sts:assumerole" in req and "iam:updateassumerolepolicy" not in req
        # Prune targets that cannot succeed, so the work grows with real candidates rather
        # than with every pair of principals. Both cuts are exact: a principal with no
        # Allow for an action on any resource cannot be allowed it on one target, and a
        # role's trust policy can only match a caller it names, the account or "*".
        others = [a for a in t.required if not (assume and a.lower() == "sts:assumerole")]
        if not self._could(p, others):
            return []
        if assume:
            targets = self._assume_targets(p, targets)
        out = []
        for target in targets:
            if target.arn == p.arn:
                continue
            if not assume:
                verdict, ev, detail = self._all_required(p, t, target)
                if verdict != "unreachable":
                    out.append(Escalation(p.arn, target.arn, t, verdict, ev, detail))
                continue
            esc = self._assume(p, t, target)
            if esc is not None:
                out.append(esc)
        return out

    def _could(self, p: IamPrincipal, actions: list[str]) -> bool:
        """False when some action is allowed on no resource at all."""
        return all(self.allowed(p, a, ANY_RESOURCE).verdict != "unreachable" for a in actions)

    def _assume_targets(self, p: IamPrincipal, roles: list[IamPrincipal]) -> list[IamPrincipal]:
        """Roles whose trust policy could let p assume them."""
        if self._trust_index is None:
            index = {}
            acct = self.account.account_id
            for role in self.account.by_type("role"):
                direct, broad = set(), False
                for stmt in role.trust:
                    for kind, value in stmt.principals:
                        if kind == "*" or (kind == "AWS" and value in ("*", acct)):
                            broad = True
                        elif kind == "AWS" and value == f"arn:aws:iam::{acct}:root":
                            broad = True
                        elif kind == "AWS":
                            direct.add(value)
                index[role.arn] = (direct, broad)
            self._trust_index = index
        via_account = self._could(p, ["sts:AssumeRole"])
        out = []
        for role in roles:
            direct, broad = self._trust_index.get(role.arn, (set(), False))
            if p.arn in direct or (broad and via_account):
                out.append(role)
        return out

    def _assume(self, p: IamPrincipal, t: Technique, target: IamPrincipal) -> Escalation | None:
        """A technique that ends with sts:AssumeRole on target.

        In the same account, a trust policy that names the caller's own ARN is enough
        on its own; the caller needs an identity-policy Allow only when the trust
        policy names the whole account, or when a permissions boundary applies.
        """
        td = trust_allows(
            target,
            kind="AWS",
            value=p.arn,
            account_id=self.account.account_id,
            context=self.context_for(p),
        )
        if td.verdict == "unreachable":
            return None
        verdict, ev, detail = self._all_required(p, t, target, skip=frozenset({"sts:assumerole"}))
        if verdict == "unreachable":
            return None
        d = self.allowed(p, "sts:AssumeRole", target.arn)
        if d.verdict == "unreachable":
            if td.needs_identity_allow or d.deny or p.boundary is not None:
                return None
            how = f"trust policy of {target.name} names {p.name}"
            assume_verdict, assume_ev = td.verdict, []
        else:
            how = f"sts:AssumeRole on {target.arn}"
            assume_verdict, assume_ev = combine_verdicts(d.verdict, td.verdict), d.evidence()
        detail = "; ".join(x for x in (detail, how) if x)
        return Escalation(
            p.arn,
            target.arn,
            t,
            combine_verdicts(verdict, assume_verdict),
            ev + assume_ev + td.decision.evidence(),
            detail,
        )

    def _new_passrole(self, p: IamPrincipal, t: Technique) -> list[Escalation]:
        if t.prefix == "cognitoidentity":
            return self._identity_pool(p, t)
        service = SERVICE_PRINCIPALS.get(t.prefix)
        if service is None:
            raise _Unsupported(f"no service principal mapping for '{t.prefix}'")
        others = [a for a in t.required if a.lower() != "iam:passrole"]
        other_verdicts: list[Verdict] = []
        other_ev: list[Evidence] = []
        for action in others:
            d = self.allowed(p, action, ANY_RESOURCE)
            if d.verdict == "unreachable":
                return []
            other_verdicts.append(d.verdict)
            other_ev.extend(d.evidence())
        out = []
        for role, trust in self.roles_trusting_service(service):
            if role.arn == p.arn:
                continue
            passd = self.allowed(p, "iam:PassRole", role.arn, {"iam:PassedToService": service})
            if passd.verdict == "unreachable":
                continue
            verdict = combine_verdicts(passd.verdict, trust.verdict, *other_verdicts)
            ev = passd.evidence() + other_ev + trust.evidence()
            detail = f"pass {role.name} to {service}, then {', '.join(others)}"
            out.append(Escalation(p.arn, role.arn, t, verdict, ev, detail))
        return out

    def _existing_passrole(self, p: IamPrincipal, t: Technique) -> list[Escalation]:
        kind = kind_for(t.id)
        if kind is None:
            raise _Unsupported(f"no resource inventory for '{t.prefix}'")
        if not self.inventory.has(kind):
            raise _Unsupported(f"needs '{kind.key}' in aws/resources.json")
        condition = CONDITIONS.get(t.id)
        out = []
        for item in self.inventory.of(kind):
            if not item.role or item.role == p.arn or item.role not in self.account.principals:
                continue
            fact = item.facts.get(condition[0]) if condition else True
            if fact is False:
                continue
            found = self._on_item(p, t, item)
            if found is None:
                continue
            verdicts, ev, missing = found
            detail = f"{', '.join(t.required)} on {kind.noun} {item.name}, which runs as "
            detail += self.account.principals[item.role].name
            for what in missing:
                verdicts.append("unknown")
                detail += f"; {what}"
            if fact is None:
                verdicts.append("unknown")
                detail += f"; not known whether {condition[1]}"
            verdict = combine_verdicts(*verdicts)
            out.append(Escalation(p.arn, item.role, t, verdict, ev + item.evidence, detail))
        return out

    def _on_item(
        self, p: IamPrincipal, t: Technique, item: Item
    ) -> tuple[list[Verdict], list[Evidence], list[str]] | None:
        """Is every required action allowed on the resources it needs for this item?

        None when one is not. Otherwise the verdicts, their evidence, and a note for
        each resource group that was not collected.
        """
        verdicts: list[Verdict] = []
        ev: list[Evidence] = []
        missing: list[str] = []
        for action in t.required:
            for group in item.groups(action):
                if group is None:
                    missing.append(f"{action} also needs a resource not in aws/resources.json")
                    continue
                best: Decision | None = None
                for resource in group:
                    d = self.allowed(p, action, resource)
                    if best is None or _rank(d.verdict) < _rank(best.verdict):
                        best = d
                    if d.verdict == "reachable":
                        break
                if best is None or best.verdict == "unreachable":
                    return None
                verdicts.append(best.verdict)
                ev.extend(best.evidence())
        return verdicts, ev, missing

    def _identity_pool(self, p: IamPrincipal, t: Technique) -> list[Escalation]:
        """Bind a role to an identity pool, then get its credentials without signing in.

        The role must trust cognito-identity.amazonaws.com for web identities from
        that pool's unauthenticated identities.
        """
        kind = kind_for(t.id)
        if kind is None or not self.inventory.has(kind):
            raise _Unsupported("needs 'cognito_identity_pools' in aws/resources.json")
        condition = CONDITIONS[t.id]
        out = []
        for pool in self.inventory.of(kind):
            fact = pool.facts.get(condition[0])
            if fact is False:
                continue
            setd = self.allowed(p, "cognito-identity:SetIdentityPoolRoles", pool.arn)
            if setd.verdict == "unreachable":
                continue
            pool_id = pool.arn.rsplit("/", 1)[-1]
            claims = {
                "cognito-identity.amazonaws.com:aud": pool_id,
                "cognito-identity.amazonaws.com:amr": "unauthenticated",
                **self.time_context,
            }
            for role in self.account.by_type("role"):
                if role.arn == p.arn:
                    continue
                td = trust_allows(
                    role,
                    kind="Federated",
                    value=COGNITO,
                    account_id=self.account.account_id,
                    context=claims,
                )
                if td.verdict == "unreachable":
                    continue
                passd = self.allowed(p, "iam:PassRole", role.arn, {"iam:PassedToService": COGNITO})
                if passd.verdict == "unreachable":
                    continue
                verdicts = [setd.verdict, td.verdict, passd.verdict]
                detail = (
                    f"pass {role.name} to identity pool {pool.name} as its unauthenticated "
                    "role, then get credentials without signing in"
                )
                if fact is None:
                    verdicts.append("unknown")
                    detail += f"; not known whether {condition[1]}"
                ev = passd.evidence() + setd.evidence() + td.decision.evidence() + pool.evidence
                out.append(Escalation(p.arn, role.arn, t, combine_verdicts(*verdicts), ev, detail))
        return out

    def _policy_version(self, p: IamPrincipal, t: Technique) -> list[Escalation]:
        """Switch an attached policy to a non-default version that grants everything."""
        if p.boundary is not None:
            return []  # the boundary still applies, so this is not full admin
        out = []
        for policy_arn in dict.fromkeys(self.account.attached_policies(p)):
            policy = self.account.policies.get(policy_arn)
            if policy is None or not policy.other_versions:
                continue
            d = self.allowed(p, "iam:SetDefaultPolicyVersion", policy_arn)
            if d.verdict == "unreachable":
                continue
            current = [
                s
                for s in self.account.statements_for(p)
                if not any(s is x for x in policy.statements)
            ]
            for version in policy.other_versions:
                if not is_full_admin(current + version.statements):
                    continue
                grant = next(s for s in version.statements if is_full_admin([s]))
                detail = (
                    f"make version {version.version_id} of {policy.name} the default "
                    f"(now {policy.default_version}); it allows everything"
                )
                ev = d.evidence() + [grant.evidence]
                out.append(
                    Escalation(p.arn, admin_key(self.account.account_id), t, d.verdict, ev, detail)
                )
                break
        return out

    # ---- driver -------------------------------------------------------------

    def run(self) -> Analysis:
        analysis = Analysis()
        actors = self.account.by_type("user") + self.account.by_type("role")
        analysis.admins = [p.arn for p in actors if self.is_admin(p)]
        handlers = {
            "self-escalation": self._self_escalation,
            "principal-access": self._principal_access,
            "new-passrole": self._new_passrole,
            "existing-passrole": self._existing_passrole,
            "policy-version": self._policy_version,
        }
        for technique in techniques():
            handler = handlers.get(technique.category)
            if handler is None:
                analysis.unsupported[technique.id] = f"category '{technique.category}'"
                continue
            for principal in actors:
                if principal.arn in analysis.admins:
                    continue
                try:
                    analysis.escalations.extend(handler(principal, technique))
                except _Unsupported as exc:
                    analysis.unsupported[technique.id] = str(exc)
                    break
        return analysis


class _Unsupported(Exception):
    pass


def _rank(v: Verdict) -> int:
    return {"reachable": 0, "unknown": 1, "unreachable": 2}[v]
