"""Outside footholds that a role's trust policy lets in by itself.

The GitHub layer asks, for each job in a scanned repository, whether a role trusts that job's
OIDC token. That misses the people a trust policy lets in without any of your workflows:

- TR-001: a role that accepts a GitHub OIDC token from a workflow in any repository (no `sub`
  condition, or one that matches any owner) lets anyone on GitHub assume it: they create a
  repository, run a workflow there and present its token.
- TR-002: a role that accepts a token from any repository of the organization (`repo:org/*`)
  lets in whoever can push a workflow to a repository the scan does not cover. Who that is
  depends on organization settings that are not in the files, so the hop is `unknown`.
- TR-003: a role whose trust policy names another AWS account, or a principal in one, lets that
  account in; an `sts:ExternalId` condition leaves the hop `unknown` (only a holder of the ID
  passes it). Accounts listed under `trusted_accounts:` in foothold.yml are still footholds,
  of kind `trusted-account`, so outside-foothold policies leave them alone.
- TR-004: `"Principal": {"AWS": "*"}` or `"Principal": "*"` lets in any AWS account, unless a
  condition (for example `aws:PrincipalOrgID`) keeps outsiders out.

Each test is the same trust evaluation the rest of Foothold uses, run with a context that an
outsider controls, so conditions decide the verdict exactly as they do for your own jobs.
"""

from __future__ import annotations

import re
from dataclasses import replace

from foothold.config import Config
from foothold.iam.account import IamPrincipal
from foothold.iam.trust import trust_allows
from foothold.model import Graph
from foothold.scouts import github
from foothold.scouts.aws import AwsLayer, _principal_node

ACCOUNT_RE = re.compile(r"^(?:arn:aws[a-z-]*:iam::)?(\d{12})(?::|$)")
OUTSIDE_OWNER = "foothold-outsider"  # a GitHub owner no organization uses
OUTSIDE_REPO = "foothold-unscanned-repository"


def _claims(aws: AwsLayer, owner: str, repo: str) -> dict[str, str]:
    host = github.GITHUB_OIDC_HOST
    return {
        **aws.analyzer.time_context,
        f"{host}:sub": f"repo:{owner}/{repo}:ref:refs/heads/main",
        f"{host}:aud": "sts.amazonaws.com",
        f"{host}:repository": f"{owner}/{repo}",
        f"{host}:repository_owner": owner,
        f"{host}:ref": "refs/heads/main",
        f"{host}:job_workflow_ref": f"{owner}/{repo}/.github/workflows/x.yml@refs/heads/main",
    }


def _outside_account(own: str) -> str:
    return "999999999999" if own != "999999999999" else "888888888888"


def _trusts_github(role: IamPrincipal, provider: str) -> bool:
    return any(
        k == "Federated" and v == provider
        for s in role.trust
        if s.effect == "Allow"
        for k, v in s.principals
    )


# Conditions an outside account cannot meet: it is in none of your organizations and
# picks an account number of its own.
ORG_KEYS = {"aws:principalorgid", "aws:principalorgpaths"}
POSITIVE_OPS = {"stringequals", "stringlike", "stringequalsignorecase"}


def _keeps_outsiders_out(stmt) -> bool:
    for op, key, values in stmt.conditions:
        op_l = op.lower()
        for prefix in ("forallvalues:", "foranyvalue:"):
            op_l = op_l.removeprefix(prefix)
        if op_l not in POSITIVE_OPS:
            continue  # ...IfExists and negative tests let a caller without the key through
        key_l = key.lower()
        if key_l in ORG_KEYS and all(v.strip() != "*" for v in values):
            return True
        if key_l == "aws:principalaccount" and all("*" not in v and "?" not in v for v in values):
            return True
    return False


def _external_id(role: IamPrincipal) -> bool:
    return any(key.lower() == "sts:externalid" for s in role.trust for _, key, _ in s.conditions)


def scout(cfg: Config, graph: Graph, aws: AwsLayer | None) -> list[str]:
    """Add outside footholds and their edges into roles; return notes."""
    if aws is None:
        return []
    account = aws.account
    own = account.account_id
    provider = github.oidc_provider(own)
    trusted = set(cfg.trusted_accounts)
    notes: list[str] = []
    for role in account.by_type("role"):
        if not role.trust:
            continue
        if _trusts_github(role, provider):
            _github_outsiders(cfg, graph, aws, role, provider)
        _aws_outsiders(graph, aws, role, own, trusted)
    return notes


def _github_outsiders(
    cfg: Config, graph: Graph, aws: AwsLayer, role: IamPrincipal, provider: str
) -> None:
    own = aws.account.account_id
    # Owners an outsider can register: an unrelated one, and one that starts with the
    # organization's name (which "repo:org*" without the slash also matches).
    owners = [OUTSIDE_OWNER] + ([f"{cfg.org}-{OUTSIDE_OWNER}"] if cfg.org else [])
    tests = [
        (
            (owner, "any-repository"),
            ("Identity", github.ANYONE, {"name": "Any GitHub user", "kind": "external"}),
            "any-repo",
            "the trust policy accepts a GitHub OIDC token from a workflow in any repository"
            + (
                "; anyone can create one"
                if owner == OUTSIDE_OWNER
                else f" whose owner starts with {cfg.org!r}; anyone can register such an owner"
            ),
        )
        for owner in owners
    ]
    if cfg.org:
        tests.append(
            (
                (cfg.org, OUTSIDE_REPO),
                (
                    "Identity",
                    f"github:org:{cfg.org}",
                    {
                        "name": f"Anyone who can push a workflow to a {cfg.org} repository",
                        "kind": "org-member",
                    },
                ),
                "org-wide",
                f"the trust policy accepts a token from any repository of {cfg.org}, including "
                "ones this scan does not cover; who can push workflows there is an "
                "organization setting",
            )
        )
    for (owner, repo), (label, key, props), disc, detail in tests:
        td = trust_allows(
            role,
            kind="Federated",
            value=provider,
            account_id=own,
            context=_claims(aws, owner, repo),
        )
        if td.verdict == "unreachable":
            continue
        verdict = td.verdict if disc == "any-repo" else "unknown"
        src = graph.add_node(label, key, foothold=True, **props)
        graph.add_edge(
            "ASSUMES_VIA_OIDC",
            src,
            _principal_node(graph, aws, role.arn),
            verdict=verdict,
            evidence=td.decision.evidence(),
            discriminator=disc,
            detail=detail,
        )
        return  # the broadest outsider is enough: any repository includes the org's


def _aws_outsiders(
    graph: Graph, aws: AwsLayer, role: IamPrincipal, own: str, trusted: set[str]
) -> None:
    outside = _outside_account(own)
    named: dict[str, str] = {}  # account -> principal value to test
    anyone = False
    for stmt in role.trust:
        if stmt.effect != "Allow":
            continue
        for kind, value in stmt.principals:
            if kind == "*" or (kind == "AWS" and value == "*"):
                anyone = True
            elif kind == "AWS":
                m = ACCOUNT_RE.match(value)
                if m and m.group(1) != own:
                    named.setdefault(m.group(1), value)
    targets: list[tuple[str, str, dict, str, str]] = []
    if anyone:
        targets.append(
            (
                f"arn:aws:iam::{outside}:root",
                "aws:any-account",
                {"name": "Any AWS account", "kind": "external"},
                "any-account",
                'the trust policy names every AWS principal ("*")',
            )
        )
    for acct, value in sorted(named.items()):
        is_trusted = acct in trusted
        targets.append(
            (
                value,
                f"aws:account:{acct}",
                {
                    "name": f"AWS account {acct}" + (" (trusted)" if is_trusted else ""),
                    "kind": "trusted-account" if is_trusted else "third-party",
                    "account": acct,
                },
                f"account:{acct}",
                f"the trust policy names {value}, outside account {own}",
            )
        )
    for value, key, props, disc, detail in targets:
        tested = role
        if disc == "any-account":
            # Statements whose conditions only members of your organization (or listed
            # accounts) meet do not let an arbitrary account in.
            kept = [s for s in role.trust if not _keeps_outsiders_out(s)]
            if len(kept) != len(role.trust):
                tested = replace(role, trust=kept)
        td = trust_allows(
            tested, kind="AWS", value=value, account_id=own, context=aws.analyzer.time_context
        )
        if td.verdict == "unreachable":
            continue
        if _external_id(role) and td.verdict == "unknown":
            detail += "; an sts:ExternalId condition admits only a holder of the ID"
        src = graph.add_node("Identity", key, foothold=True, **props)
        graph.add_edge(
            "CAN_ASSUME",
            src,
            _principal_node(graph, aws, role.arn),
            verdict=td.verdict,
            evidence=td.decision.evidence(),
            discriminator=disc,
            detail=detail,
        )
