"""What a change does to the declarations Foothold checks against.

A pull request can change two kinds of input. Configuration (workflows, IAM exports,
agent settings) is what Foothold checks. Declarations are what it checks them against,
written by people: the crown jewels, intended flows, trusted accounts and guardrail
policies in foothold.yml and the identities in identities.yml. A change that removes a
crown jewel or an identity, marks another AWS account as the organization's own, or
removes or edits a policy hides routes or violations without changing any access, so the
same change must not also change configuration: what it hides could be what it opens.

`compare` reads both sides of a change; `judge` applies the result to a diff:

- every declaration the change adds, removes or edits is listed for the reviewer;
- a path that closes only because its crown jewel or its foothold's declaration was
  removed is reported as closed by a declaration, not by a fix;
- removing a crown jewel, an identity or a credential, adding a trusted account, or
  removing or editing a policy in the same change as a configuration change is a
  failure (`--fail-on-new`).

Accepted-risk exceptions are declarations too; `diff.judge_exceptions` honours only
those already on the base side.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from foothold import sourcemap
from foothold.config import load_config

DECLARATION_FILES = ("foothold.yml", "identities.yml")


@dataclass
class Declarations:
    jewels_added: list[str] = field(default_factory=list)
    jewels_removed: list[str] = field(default_factory=list)
    flows_added: list[str] = field(default_factory=list)
    flows_removed: list[str] = field(default_factory=list)
    flows_changed: list[str] = field(default_factory=list)
    identities_added: list[str] = field(default_factory=list)
    identities_removed: list[str] = field(default_factory=list)
    credentials_removed: list[str] = field(default_factory=list)  # identity/credential
    trusted_added: list[str] = field(default_factory=list)  # AWS accounts
    trusted_removed: list[str] = field(default_factory=list)
    policies_added: list[str] = field(default_factory=list)  # policy ids in foothold.yml
    policies_removed: list[str] = field(default_factory=list)
    policies_changed: list[str] = field(default_factory=list)
    config_changed: list[str] = field(default_factory=list)  # other input files

    def narrowed(self) -> list[str]:
        """Changes that hide routes or violations without changing access."""
        return (
            [f"crown jewel {a} removed" for a in self.jewels_removed]
            + [f"identity {i} removed" for i in self.identities_removed]
            + [f"credential {c} removed" for c in self.credentials_removed]
            + [f"AWS account {a} marked as trusted" for a in self.trusted_added]
            + [f"policy {p} removed" for p in self.policies_removed]
            + [f"policy {p} changed" for p in self.policies_changed]
        )

    def owned(self) -> list[str]:
        """Every change to what Foothold protects or accepts, except added coverage
        (a new crown jewel, identity or policy only adds routes or checks)."""
        return (
            self.narrowed()
            + [f"intended flow {f} added" for f in self.flows_added]
            + [f"intended flow {f} removed" for f in self.flows_removed]
            + [f"intended flow {f} changed" for f in self.flows_changed]
            + [f"AWS account {a} no longer trusted" for a in self.trusted_removed]
        )

    def lines(self) -> list[str]:
        return (
            [f"crown jewel {a} added" for a in self.jewels_added]
            + [f"identity {i} added" for i in self.identities_added]
            + [f"policy {p} added" for p in self.policies_added]
            + self.owned()
        )


def _identities(root: Path) -> dict[str, set[str]]:
    path = root / "identities.yml"
    if not path.is_file():
        return {}
    data = sourcemap.load(path, root).data or {}
    out: dict[str, set[str]] = {}
    for ident in data.get("identities") or []:
        if isinstance(ident, dict) and ident.get("id"):
            out[str(ident["id"])] = {
                str(c["id"])
                for c in ident.get("credentials") or []
                if isinstance(c, dict) and c.get("id")
            }
    return out


def _policies(root: Path) -> dict[str, tuple]:
    """The team's policies in foothold.yml, by id. A file that does not parse gives none;
    `foothold check` reports that error itself."""
    from foothold import policies

    try:
        found = policies.load_file(root / "foothold.yml")
    except policies.PolicyError:
        return {}
    return {p.id: (p.title, p.severity, p.cypher, p.needs) for p in found}


def _flow_terms(flow) -> tuple:
    return (flow.from_, flow.action, flow.resource, sorted(flow.context.items()))


def _config_files(root: Path) -> dict[str, bytes]:
    """Configuration a scan of root reads (not the declaration files), by relative path."""
    from foothold.gate import input_files

    top = root.resolve()
    out = {}
    for f in input_files(top):
        rel = os.path.relpath(f, top)
        if rel not in DECLARATION_FILES:
            out[rel] = f.read_bytes()
    return out


def compare(base_root: str | Path, head_root: str | Path) -> Declarations:
    """Declarations and configuration files that differ between two input folders."""
    base_root, head_root = Path(base_root), Path(head_root)
    base, head = load_config(base_root), load_config(head_root)
    d = Declarations()
    b_jewels = {j.arn for j in base.crown_jewels}
    h_jewels = {j.arn for j in head.crown_jewels}
    d.jewels_added = sorted(h_jewels - b_jewels)
    d.jewels_removed = sorted(b_jewels - h_jewels)
    b_flows = {f.id: _flow_terms(f) for f in base.intended_flows}
    h_flows = {f.id: _flow_terms(f) for f in head.intended_flows}
    d.flows_added = sorted(h_flows.keys() - b_flows.keys())
    d.flows_removed = sorted(b_flows.keys() - h_flows.keys())
    d.flows_changed = sorted(k for k in b_flows.keys() & h_flows.keys() if b_flows[k] != h_flows[k])
    b_ids, h_ids = _identities(base_root), _identities(head_root)
    d.identities_added = sorted(h_ids.keys() - b_ids.keys())
    d.identities_removed = sorted(b_ids.keys() - h_ids.keys())
    d.credentials_removed = sorted(
        f"{i}/{c}" for i in b_ids.keys() & h_ids.keys() for c in b_ids[i] - h_ids[i]
    )
    b_trust, h_trust = set(base.trusted_accounts), set(head.trusted_accounts)
    d.trusted_added = sorted(h_trust - b_trust)
    d.trusted_removed = sorted(b_trust - h_trust)
    b_pol, h_pol = _policies(base_root), _policies(head_root)
    d.policies_added = sorted(h_pol.keys() - b_pol.keys())
    d.policies_removed = sorted(b_pol.keys() - h_pol.keys())
    d.policies_changed = sorted(k for k in b_pol.keys() & h_pol.keys() if b_pol[k] != h_pol[k])
    b_cfg, h_cfg = _config_files(base_root), _config_files(head_root)
    d.config_changed = sorted(
        rel for rel in b_cfg.keys() | h_cfg.keys() if b_cfg.get(rel) != h_cfg.get(rel)
    )
    return d


def judge(d, dec: Declarations) -> None:
    """Record a change's declarations on a ScanDiff (see the module docstring)."""
    d.declarations = dec.lines()
    removed_ids = set(dec.identities_removed)
    cut_ids = {c.split("/", 1)[0] for c in dec.credentials_removed}
    for change in d.closed:
        f = change.finding
        jewel, foothold = f.jewel["key"], f.foothold["key"]
        if jewel in dec.jewels_removed:
            d.closed_by_declaration[change.id] = f"crown jewel {jewel} removed"
        elif foothold in removed_ids:
            d.closed_by_declaration[change.id] = f"identity {foothold} removed"
        elif foothold in cut_ids and not dec.config_changed:
            d.closed_by_declaration[change.id] = f"a credential of {foothold} removed"
    narrowed = dec.narrowed()
    if narrowed and dec.config_changed:
        files = ", ".join(dec.config_changed[:5])
        more = f" and {len(dec.config_changed) - 5} more" if len(dec.config_changed) > 5 else ""
        d.declaration_failures = [
            f"{line}, in the same change as configuration ({files}{more})" for line in narrowed
        ]
