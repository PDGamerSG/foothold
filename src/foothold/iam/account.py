"""Parse `aws iam get-account-authorization-details` output into principals with
their effective statements, trust policies and attachments."""

from __future__ import annotations

import json
import urllib.parse
from dataclasses import dataclass, field, replace
from pathlib import Path

from foothold import sourcemap
from foothold.iam.policy import Statement
from foothold.model import Evidence
from foothold.sourcemap import SourceDoc, pointer


@dataclass
class PolicyVersion:
    version_id: str
    statements: list[Statement]
    pointer: str


@dataclass
class ManagedPolicy:
    arn: str
    name: str
    statements: list[Statement]  # the default version
    pointer: str
    default_version: str = "v1"
    # Versions that exist but are not the default. Whoever can call
    # iam:SetDefaultPolicyVersion on the policy can switch to one of them.
    other_versions: list[PolicyVersion] = field(default_factory=list)


@dataclass
class IamPrincipal:
    arn: str
    name: str
    type: str  # user, role, group
    pointer: str
    own_statements: list[Statement] = field(default_factory=list)
    attached: list[str] = field(default_factory=list)  # managed policy ARNs
    groups: list[str] = field(default_factory=list)  # group ARNs (users only)
    trust: list[Statement] = field(default_factory=list)  # roles only
    boundary: str | None = None


@dataclass
class Account:
    account_id: str
    doc: SourceDoc
    principals: dict[str, IamPrincipal] = field(default_factory=dict)
    policies: dict[str, ManagedPolicy] = field(default_factory=dict)
    # Instance profile name and ARN -> (role ARN, where authz.json says so).
    instance_profiles: dict[str, tuple[str, Evidence]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def by_type(self, type_: str) -> list[IamPrincipal]:
        return [p for p in self.principals.values() if p.type == type_]

    def statements_for(self, principal: IamPrincipal) -> list[Statement]:
        """Every identity-policy statement that applies to the principal."""
        out = list(principal.own_statements)
        for arn in principal.attached:
            if arn in self.policies:
                out.extend(self.policies[arn].statements)
        for group_arn in principal.groups:
            group = self.principals.get(group_arn)
            if group is not None:
                out.extend(self.statements_for(group))
        return out

    def boundary_for(self, principal: IamPrincipal) -> list[Statement] | None:
        if principal.boundary is None:
            return None
        policy = self.policies.get(principal.boundary)
        return policy.statements if policy else []

    def attached_policies(self, principal: IamPrincipal) -> list[str]:
        """Managed policies attached to the principal or to one of its groups."""
        arns = list(principal.attached)
        for group_arn in principal.groups:
            group = self.principals.get(group_arn)
            if group is not None:
                arns.extend(group.attached)
        return arns


def _document(raw) -> dict:
    """Policy documents may arrive URL-encoded (raw API) or as objects (AWS CLI)."""
    if isinstance(raw, str):
        return json.loads(urllib.parse.unquote(raw))
    return raw or {}


def _statements(doc: SourceDoc, raw_doc, base_ptr: str, source: str) -> list[Statement]:
    document = _document(raw_doc)
    stmts = document.get("Statement") or []
    if isinstance(stmts, dict):
        stmts = [stmts]
        indexed = [(base_ptr + "/Statement", stmts[0])]
    else:
        indexed = [(f"{base_ptr}/Statement/{i}", s) for i, s in enumerate(stmts)]
    out = []
    for ptr, raw in indexed:
        stmt = Statement.from_json(raw, source=source, evidence=Evidence(doc.path, ptr, "", None))
        out.append(replace(stmt, evidence=Evidence(doc.path, ptr, stmt.describe(), doc.line(ptr))))
    return out


def load_account(path: Path, root: Path, account_id: str) -> Account:
    doc = sourcemap.load(path, root)
    data = doc.data or {}
    account = Account(account_id=account_id, doc=doc)

    for i, pol in enumerate(data.get("Policies") or []):
        base = pointer("Policies", i)
        versions = pol.get("PolicyVersionList") or []
        default = next(
            (
                (j, v)
                for j, v in enumerate(versions)
                if v.get("IsDefaultVersion") or v.get("VersionId") == pol.get("DefaultVersionId")
            ),
            None,
        )
        if default is None:
            account.notes.append(f"policy {pol.get('Arn')} has no default version; skipped")
            continue
        j, version = default
        name = pol.get("PolicyName", pol["Arn"])
        others = [
            PolicyVersion(
                str(v.get("VersionId")),
                _statements(
                    doc,
                    v.get("Document"),
                    f"{base}/PolicyVersionList/{k}/Document",
                    f"managed policy {name} version {v.get('VersionId')} (not default)",
                ),
                f"{base}/PolicyVersionList/{k}",
            )
            for k, v in enumerate(versions)
            if k != j and v.get("Document")
        ]
        account.policies[pol["Arn"]] = ManagedPolicy(
            arn=pol["Arn"],
            name=name,
            statements=_statements(
                doc,
                version.get("Document"),
                f"{base}/PolicyVersionList/{j}/Document",
                f"managed policy {name}",
            ),
            pointer=base,
            default_version=str(version.get("VersionId") or pol.get("DefaultVersionId")),
            other_versions=others,
        )

    def inline(principal: IamPrincipal, items, base: str, label: str) -> None:
        for k, item in enumerate(items or []):
            principal.own_statements.extend(
                _statements(
                    doc,
                    item.get("PolicyDocument"),
                    f"{base}/{k}/PolicyDocument",
                    f"{label} inline policy {item.get('PolicyName')}",
                )
            )

    for i, grp in enumerate(data.get("GroupDetailList") or []):
        base = pointer("GroupDetailList", i)
        p = IamPrincipal(grp["Arn"], grp["GroupName"], "group", base)
        inline(p, grp.get("GroupPolicyList"), base + "/GroupPolicyList", f"group {p.name}")
        p.attached = [a["PolicyArn"] for a in grp.get("AttachedManagedPolicies") or []]
        account.principals[p.arn] = p

    groups_by_name = {p.name: p.arn for p in account.by_type("group")}

    for i, usr in enumerate(data.get("UserDetailList") or []):
        base = pointer("UserDetailList", i)
        p = IamPrincipal(usr["Arn"], usr["UserName"], "user", base)
        inline(p, usr.get("UserPolicyList"), base + "/UserPolicyList", f"user {p.name}")
        p.attached = [a["PolicyArn"] for a in usr.get("AttachedManagedPolicies") or []]
        p.groups = [groups_by_name[g] for g in usr.get("GroupList") or [] if g in groups_by_name]
        p.boundary = (usr.get("PermissionsBoundary") or {}).get("PermissionsBoundaryArn")
        account.principals[p.arn] = p

    for i, role in enumerate(data.get("RoleDetailList") or []):
        base = pointer("RoleDetailList", i)
        p = IamPrincipal(role["Arn"], role["RoleName"], "role", base)
        inline(p, role.get("RolePolicyList"), base + "/RolePolicyList", f"role {p.name}")
        p.attached = [a["PolicyArn"] for a in role.get("AttachedManagedPolicies") or []]
        p.trust = _statements(
            doc,
            role.get("AssumeRolePolicyDocument"),
            base + "/AssumeRolePolicyDocument",
            f"role {p.name} trust policy",
        )
        p.boundary = (role.get("PermissionsBoundary") or {}).get("PermissionsBoundaryArn")
        account.principals[p.arn] = p
        for j, profile in enumerate(role.get("InstanceProfileList") or []):
            ptr = f"{base}/InstanceProfileList/{j}"
            name = profile.get("InstanceProfileName")
            ev = Evidence(
                doc.path, ptr, f"instance profile {name} holds role {p.name}", doc.line(ptr)
            )
            for key in (name, profile.get("Arn")):
                if key:
                    account.instance_profiles[key] = (p.arn, ev)

    return account
