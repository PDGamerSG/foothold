"""A deliberately small AWS IAM policy evaluator.

It follows the documented evaluation order for identity policies in one account:
an explicit Deny wins, otherwise an Allow is required. Anything it cannot evaluate
exactly (an unsupported condition key or operator) makes the decision "unknown",
never a guess.

Supported: Action / NotAction, Resource / NotResource with * and ? wildcards,
case-insensitive action names, and the condition keys listed in SUPPORTED_KEYS with
the StringEquals / StringLike families (including ...IfExists and ForAnyValue: /
ForAllValues: prefixes on single-valued keys). The time keys aws:CurrentTime,
aws:EpochTime and aws:TokenIssueTime also take the Date... and Numeric... operators;
their values come from the request context the caller builds (see rules.Analyzer).
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Any

from foothold.model import Evidence, Verdict

# Resource value meaning "a resource the caller gets to name", for example the
# function created by lambda:CreateFunction.
ANY_RESOURCE = "<attacker-chosen>"

SUPPORTED_KEYS = frozenset(
    {
        "token.actions.githubusercontent.com:sub",
        "token.actions.githubusercontent.com:aud",
        "iam:passedtoservice",
        "cognito-identity.amazonaws.com:aud",
        "cognito-identity.amazonaws.com:amr",
        "aws:currenttime",
        "aws:epochtime",
        "aws:tokenissuetime",
    }
)
TIME_KEYS = frozenset({"aws:currenttime", "aws:epochtime", "aws:tokenissuetime"})
_COMPARE_OPS = {
    "equals": "eq",
    "notequals": "neq",
    "lessthan": "lt",
    "lessthanequals": "le",
    "greaterthan": "gt",
    "greaterthanequals": "ge",
}
_STRING_OPS = {
    "stringequals": ("eq", False),
    "stringequalsignorecase": ("eq", True),
    "stringlike": ("like", False),
    "stringnotequals": ("neq", False),
    "stringnotlike": ("nlike", False),
}


@lru_cache(maxsize=4096)
def _compile(pattern: str, ignore_case: bool) -> re.Pattern[str]:
    return re.compile(fnmatch.translate(pattern), re.IGNORECASE if ignore_case else 0)


def wildcard_match(pattern: str, value: str, *, ignore_case: bool = False) -> bool:
    """IAM-style matching: * is any run of characters, ? is one character.

    Square brackets have no special meaning in IAM, so they are escaped first.
    """
    pattern = pattern.replace("[", "[[]")
    return _compile(pattern, ignore_case).match(value) is not None


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


@dataclass(frozen=True)
class Statement:
    effect: str
    actions: tuple[str, ...]
    not_actions: tuple[str, ...]
    resources: tuple[str, ...]
    not_resources: tuple[str, ...]
    conditions: tuple[tuple[str, str, tuple[str, ...]], ...]
    sid: str
    source: str  # human name of the policy, for example "role gha-preview inline preview-site"
    evidence: Evidence
    # Trust policies only: (kind, value) pairs, kind is AWS, Service, Federated or *.
    principals: tuple[tuple[str, str], ...] = ()

    @classmethod
    def from_json(cls, raw: dict, *, source: str, evidence: Evidence) -> Statement:
        conditions = []
        for op, block in (raw.get("Condition") or {}).items():
            for key, values in (block or {}).items():
                conditions.append((op, key, tuple(_as_list(values))))
        return cls(
            effect=str(raw.get("Effect", "Deny")),
            actions=tuple(_as_list(raw.get("Action"))),
            not_actions=tuple(_as_list(raw.get("NotAction"))),
            resources=tuple(_as_list(raw.get("Resource"))),
            not_resources=tuple(_as_list(raw.get("NotResource"))),
            conditions=tuple(conditions),
            sid=str(raw.get("Sid", "")),
            source=source,
            evidence=evidence,
            principals=_principals(raw.get("Principal")),
        )

    def matches_action(self, action: str) -> bool:
        if self.actions:
            return any(wildcard_match(p, action, ignore_case=True) for p in self.actions)
        if self.not_actions:
            return not any(wildcard_match(p, action, ignore_case=True) for p in self.not_actions)
        return False

    def matches_resource(self, resource: str) -> bool:
        if resource == ANY_RESOURCE:
            # The caller picks the name. An Allow matches if it names any resource;
            # a Deny only blocks for certain if it covers every resource.
            if self.effect == "Allow":
                return bool(self.resources) or bool(self.not_resources)
            return "*" in self.resources
        if self.resources:
            return any(wildcard_match(p, resource) for p in self.resources)
        if self.not_resources:
            return not any(wildcard_match(p, resource) for p in self.not_resources)
        return False

    def condition_outcome(self, context: dict[str, str]) -> str:
        """'true', 'false' or 'unknown' for this statement's Condition block."""
        outcome = "true"
        for op, key, values in self.conditions:
            result = _evaluate_condition(op, key, values, context)
            if result == "false":
                return "false"
            if result == "unknown":
                outcome = "unknown"
        return outcome

    def describe(self) -> str:
        acts = ", ".join(self.actions) or "everything except " + ", ".join(self.not_actions)
        sid = f" (Sid {self.sid})" if self.sid else ""
        if self.principals:
            target = "for " + ", ".join(f"{k} {v}" for k, v in self.principals)
        elif self.resources:
            target = "on " + ", ".join(self.resources)
        else:
            target = "on everything except " + ", ".join(self.not_resources)
        conds = "; ".join(f"{op} {key} = {', '.join(vals)}" for op, key, vals in self.conditions)
        when = f" when {conds}" if conds else ""
        return f"{self.source}{sid}: {self.effect} {acts} {target}{when}"


def _principals(raw: Any) -> tuple[tuple[str, str], ...]:
    if raw is None:
        return ()
    if raw == "*":
        return (("*", "*"),)
    out = []
    for kind, values in (raw or {}).items():
        out.extend((kind, v) for v in _as_list(values))
    return tuple(out)


def _evaluate_condition(op: str, key: str, values: tuple[str, ...], ctx: dict[str, str]) -> str:
    op_l = op.lower()
    if_exists = op_l.endswith("ifexists")
    if if_exists:
        op_l = op_l[: -len("ifexists")]
    for prefix in ("forallvalues:", "foranyvalue:"):
        if op_l.startswith(prefix):
            op_l = op_l[len(prefix) :]
    key_l = key.lower()
    if key_l in TIME_KEYS and op_l.startswith(("date", "numeric")):
        return _compare_condition(op_l, key_l, values, ctx, if_exists)
    if key_l not in SUPPORTED_KEYS or op_l not in _STRING_OPS:
        return "unknown"
    present = {k.lower(): v for k, v in ctx.items()}
    if key_l not in present:
        if if_exists:
            return "true"
        # A missing key fails a positive string test and passes a negative one.
        return "true" if _STRING_OPS[op_l][0] in ("neq", "nlike") else "false"
    actual = present[key_l]
    kind, ignore_case = _STRING_OPS[op_l]
    if kind in ("eq", "neq"):
        hit = any((v.lower() == actual.lower()) if ignore_case else (v == actual) for v in values)
    else:
        hit = any(wildcard_match(v, actual) for v in values)
    if kind in ("neq", "nlike"):
        hit = not hit
    return "true" if hit else "false"


def _instant(value: str) -> float | None:
    """Seconds since the epoch for an ISO 8601 date or an epoch number, else None."""
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        pass
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None  # AWS reads these as UTC; a bare local time is ambiguous here
    return moment.timestamp()


def _compare_condition(
    op: str, key: str, values: tuple[str, ...], ctx: dict[str, str], if_exists: bool
) -> str:
    """Date... and Numeric... operators on a time key."""
    family = "date" if op.startswith("date") else "numeric"
    kind = _COMPARE_OPS.get(op[len(family) :])
    if kind is None:
        return "unknown"
    present = {k.lower(): v for k, v in ctx.items()}
    if key not in present:
        if key != "aws:tokenissuetime":
            return "unknown"  # AWS always sets the time; this caller did not model it
        # aws:TokenIssueTime is absent for long-term credentials.
        if if_exists:
            return "true"
        return "true" if kind == "neq" else "false"
    actual = _instant(present[key])
    wanted = [_instant(v) for v in values]
    if actual is None or any(w is None for w in wanted):
        return "unknown"
    test = {
        "eq": lambda a, w: a == w,
        "neq": lambda a, w: a == w,
        "lt": lambda a, w: a < w,
        "le": lambda a, w: a <= w,
        "gt": lambda a, w: a > w,
        "ge": lambda a, w: a >= w,
    }[kind]
    hit = any(test(actual, w) for w in wanted)
    if kind == "neq":
        hit = not hit
    return "true" if hit else "false"


@dataclass
class Decision:
    verdict: Verdict  # reachable = allowed, unreachable = not allowed, unknown = cannot tell
    allow: list[Statement] = field(default_factory=list)
    deny: list[Statement] = field(default_factory=list)
    uncertain: list[Statement] = field(default_factory=list)

    @property
    def allowed(self) -> bool:
        return self.verdict == "reachable"

    def evidence(self) -> list[Evidence]:
        stmts = self.deny if self.verdict == "unreachable" else self.allow + self.uncertain
        return [s.evidence for s in stmts]


def evaluate(
    statements: Iterable[Statement],
    action: str,
    resource: str,
    context: dict[str, str] | None = None,
) -> Decision:
    context = context or {}
    allow: list[Statement] = []
    maybe_allow: list[Statement] = []
    deny: list[Statement] = []
    maybe_deny: list[Statement] = []
    for stmt in statements:
        if not stmt.matches_action(action) or not stmt.matches_resource(resource):
            continue
        outcome = stmt.condition_outcome(context)
        if outcome == "false":
            continue
        if stmt.effect == "Deny":
            (deny if outcome == "true" else maybe_deny).append(stmt)
        elif stmt.effect == "Allow":
            (allow if outcome == "true" else maybe_allow).append(stmt)

    if deny:
        return Decision("unreachable", deny=deny)
    if allow and not maybe_deny:
        return Decision("reachable", allow=allow)
    if allow or maybe_allow:
        return Decision("unknown", allow=allow, uncertain=maybe_allow + maybe_deny)
    return Decision("unreachable")


def evaluate_with_boundary(
    identity: list[Statement],
    boundary: list[Statement] | None,
    action: str,
    resource: str,
    context: dict[str, str] | None = None,
) -> Decision:
    """Identity policy decision intersected with a permission boundary, if any."""
    decision = evaluate(identity, action, resource, context)
    if boundary is None or decision.verdict == "unreachable":
        return decision
    limit = evaluate(boundary, action, resource, context)
    if limit.verdict == "unreachable":
        return Decision("unreachable", deny=limit.deny or [])
    if limit.verdict == "unknown":
        return Decision(
            "unknown", allow=decision.allow, uncertain=decision.uncertain + limit.uncertain
        )
    return Decision(
        decision.verdict,
        allow=decision.allow + limit.allow,
        uncertain=decision.uncertain,
    )


def apply_guardrails(
    decision: Decision,
    levels: list[list[Statement]],
    action: str,
    resource: str,
    context: dict[str, str] | None = None,
) -> Decision:
    """Organization guardrails (SCP levels) on top of a decision: the action must be
    allowed at every level and denied at none."""
    if not levels or decision.verdict == "unreachable":
        return decision
    verdict, uncertain = decision.verdict, list(decision.uncertain)
    for level in levels:
        limit = evaluate(level, action, resource, context)
        if limit.verdict == "unreachable":
            return Decision("unreachable", deny=limit.deny)
        if limit.verdict == "unknown":
            verdict = "unknown"
            uncertain += limit.uncertain
    return Decision(verdict, allow=decision.allow, deny=decision.deny, uncertain=uncertain)


def is_full_admin(statements: Iterable[Statement]) -> bool:
    """True if some unconditioned Allow grants every action on every resource and no
    Deny restricts anything."""
    stmts = list(statements)
    if any(s.effect == "Deny" for s in stmts):
        return False
    return any(
        s.effect == "Allow" and "*" in s.actions and "*" in s.resources and not s.conditions
        for s in stmts
    )
