"""Read foothold.yml (intent) and identities.yml (declared identities)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from foothold import sourcemap
from foothold.sourcemap import SourceDoc, pointer


class ConfigError(ValueError):
    pass


@dataclass
class Environment:
    """Protection rules of a GitHub deployment environment, as declared in foothold.yml
    (they are repository settings, not files)."""

    name: str
    reviewers: list[str] = field(default_factory=list)  # required reviewers
    branches: list[str] | None = None  # deployment branch policy; None: any branch
    pointer: str = ""


@dataclass
class RepoConfig:
    full_name: str
    path: str
    visibility: str = "private"
    default_branch: str = "main"
    index: int = 0
    environments: dict[str, Environment] = field(default_factory=dict)
    # GitHub's OIDC subject: "legacy" (repo:OWNER/REPO:...) or "immutable"
    # (repo:OWNER@OWNER_ID/REPO@REPO_ID:...), used by repositories created, renamed or
    # transferred after 2026-07-15 and by repositories that opted in.
    owner_id: str = ""
    repo_id: str = ""
    oidc_subject: str = "legacy"

    @property
    def oidc_repo(self) -> str:
        """The repository segment of this repository's OIDC subject claim."""
        if self.oidc_subject != "immutable":
            return self.full_name
        owner, name = self.full_name.split("/", 1)
        return f"{owner}@{self.owner_id}/{name}@{self.repo_id}"


@dataclass
class CrownJewel:
    arn: str
    reason: str
    actions: list[str]
    index: int = 0


@dataclass
class IntendedFlow:
    id: str
    description: str
    from_: str
    action: str
    resource: str
    index: int = 0
    # Request context for condition keys, for example iam:PassedToService.
    context: dict[str, str] = field(default_factory=dict)


@dataclass
class AcceptedRisk:
    """An exception in foothold.yml: a finding the team accepts until a date."""

    finding: str
    reason: str
    approved_by: str
    expires: date
    index: int = 0

    def state(self, today: date) -> str:
        """active through the expiry date, expired after it."""
        return "active" if today <= self.expires else "expired"


@dataclass
class Config:
    root: Path
    doc: SourceDoc
    org: str
    aws_account: str
    repos: list[RepoConfig] = field(default_factory=list)
    crown_jewels: list[CrownJewel] = field(default_factory=list)
    intended_flows: list[IntendedFlow] = field(default_factory=list)
    # Evaluate time conditions as of this moment instead of the time of the scan.
    as_of: datetime | None = None
    exceptions: list[AcceptedRisk] = field(default_factory=list)
    # Other AWS accounts the organization runs: still footholds, but not outsiders.
    trusted_accounts: list[str] = field(default_factory=list)

    @property
    def today(self) -> date:
        """The date exceptions are judged on: as_of when set, otherwise today (UTC)."""
        return (self.as_of or datetime.now(UTC)).date()


def _as_of(value) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ConfigError(f"foothold.yml: as_of is not an ISO 8601 time: {value}") from exc
    if moment.tzinfo is None:
        raise ConfigError("foothold.yml: as_of needs a time zone, for example 2026-12-01T00:00:00Z")
    return moment.astimezone(UTC)


FINDING_ID = re.compile(r"^F-[0-9a-f]{6}$")


def _require(data: dict, key: str, where: str):
    if key not in data or data[key] in (None, ""):
        raise ConfigError(f"{where}: missing required field '{key}'")
    return data[key]


def load_config(root: Path) -> Config:
    path = root / "foothold.yml"
    if not path.exists():
        raise ConfigError(f"no foothold.yml in {root}")
    doc = sourcemap.load(path, root)
    data = doc.data or {}
    cfg = Config(
        root=root,
        doc=doc,
        org=str(_require(data, "org", "foothold.yml")),
        aws_account=str(_require(data, "aws_account", "foothold.yml")),
        as_of=_as_of(data.get("as_of")),
    )
    for i, acct in enumerate(data.get("trusted_accounts") or []):
        acct = str(acct)
        if not re.fullmatch(r"\d{12}", acct):
            raise ConfigError(
                f"foothold.yml{pointer('trusted_accounts', i)}: an AWS account is 12 digits"
            )
        cfg.trusted_accounts.append(acct)
    for i, r in enumerate(data.get("repos") or []):
        where = f"foothold.yml{pointer('repos', i)}"
        subject = str(r.get("oidc_subject", "legacy"))
        if subject not in ("legacy", "immutable"):
            raise ConfigError(f"{where}/oidc_subject: must be legacy or immutable, not {subject}")
        if subject == "immutable":
            for key in ("owner_id", "repo_id"):
                if r.get(key) in (None, ""):
                    raise ConfigError(f"{where}: oidc_subject immutable needs {key}")
        cfg.repos.append(
            RepoConfig(
                full_name=_require(r, "full_name", where),
                path=_require(r, "path", where),
                visibility=r.get("visibility", "private"),
                default_branch=r.get("default_branch", "main"),
                index=i,
                owner_id=str(r.get("owner_id") or ""),
                repo_id=str(r.get("repo_id") or ""),
                oidc_subject=subject,
                environments={
                    str(name): Environment(
                        name=str(name),
                        reviewers=[str(x) for x in (env or {}).get("reviewers") or []],
                        branches=(
                            [str(x) for x in env["branches"]]
                            if (env or {}).get("branches") is not None
                            else None
                        ),
                        pointer=pointer("repos", i, "environments", name),
                    )
                    for name, env in (r.get("environments") or {}).items()
                },
            )
        )
    for i, c in enumerate(data.get("crown_jewels") or []):
        where = f"foothold.yml{pointer('crown_jewels', i)}"
        cfg.crown_jewels.append(
            CrownJewel(
                arn=_require(c, "arn", where),
                reason=c.get("reason", ""),
                actions=list(_require(c, "actions", where)),
                index=i,
            )
        )
    for i, f in enumerate(data.get("intended_flows") or []):
        where = f"foothold.yml{pointer('intended_flows', i)}"
        cfg.intended_flows.append(
            IntendedFlow(
                id=_require(f, "id", where),
                description=f.get("description", ""),
                from_=_require(f, "from", where),
                action=_require(f, "action", where),
                resource=_require(f, "resource", where),
                index=i,
                context={str(k): str(v) for k, v in (f.get("context") or {}).items()},
            )
        )
    seen: set[str] = set()
    for i, e in enumerate(data.get("exceptions") or []):
        where = f"foothold.yml{pointer('exceptions', i)}"
        finding = str(_require(e, "finding", where))
        if not FINDING_ID.match(finding):
            raise ConfigError(f"{where}/finding: not a finding ID: {finding}")
        if finding in seen:
            raise ConfigError(f"{where}/finding: {finding} has two exceptions")
        seen.add(finding)
        raw = _require(e, "expires", where)
        try:
            expires = raw if isinstance(raw, date) else date.fromisoformat(str(raw))
        except ValueError as exc:
            raise ConfigError(f"{where}/expires: not a date (YYYY-MM-DD): {raw}") from exc
        cfg.exceptions.append(
            AcceptedRisk(
                finding=finding,
                reason=str(_require(e, "reason", where)),
                approved_by=str(_require(e, "approved_by", where)),
                expires=expires,
                index=i,
            )
        )
    return cfg
