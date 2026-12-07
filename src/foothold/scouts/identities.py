"""Declared identities: who holds which credential, and what it can reach.

Foothold does not search laptops for secrets. Teams declare their identities in
identities.yml, the same way they declare CODEOWNERS. Only the credential kind and
scope are recorded; a fingerprint is derived from the declaration, never a secret.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from foothold import arns, sourcemap
from foothold.config import Config, ConfigError
from foothold.model import Evidence, Graph
from foothold.sourcemap import SourceDoc, pointer


def _ev(doc: SourceDoc, ptr: str, excerpt: str) -> Evidence:
    return Evidence(doc.path, ptr, excerpt, doc.line(ptr))


def load(root: Path) -> SourceDoc | None:
    path = root / "identities.yml"
    return sourcemap.load(path, root) if path.exists() else None


def scout(cfg: Config, graph: Graph) -> int:
    doc = load(cfg.root)
    if doc is None:
        return 0
    identities = (doc.data or {}).get("identities") or []
    for i, ident in enumerate(identities):
        if "id" not in ident:
            raise ConfigError(f"identities.yml{pointer('identities', i)}: missing 'id'")
        ident_ref = graph.add_node(
            "Identity",
            ident["id"],
            name=ident.get("name", ident["id"]),
            kind=ident.get("kind", "developer"),
            foothold=True,
        )
        for j, cred in enumerate(ident.get("credentials") or []):
            cptr = pointer("identities", i, "credentials", j)
            cred_id = cred.get("id") or f"{ident['id']}-cred-{j}"
            fingerprint = hashlib.sha256(
                f"{ident['id']}|{cred_id}|{cred.get('kind')}".encode()
            ).hexdigest()[:12]
            cred_ref = graph.add_node(
                "Credential",
                cred_id,
                kind=cred.get("kind", "unknown"),
                scope=cred.get("scope", ""),
                fingerprint=fingerprint,
                aws_profile=cred.get("aws_profile"),
            )
            graph.add_edge(
                "HOLDS",
                ident_ref,
                cred_ref,
                evidence=[_ev(doc, cptr, f"{ident['id']} holds {cred_id} ({cred.get('kind')})")],
            )

            target = cred.get("authenticates_as")
            if target:
                principal_ref = graph.add_node(
                    "Principal",
                    target,
                    arn=target,
                    name=arns.name_of(target),
                    type=arns.principal_type(target),
                )
                graph.add_edge(
                    "AUTHENTICATES_AS",
                    cred_ref,
                    principal_ref,
                    evidence=[
                        _ev(doc, cptr + "/authenticates_as", f"{cred_id} authenticates as {target}")
                    ],
                )

            for k, push in enumerate(cred.get("can_push") or []):
                repo = push.get("repo")
                if not repo:
                    continue
                repo_ref = graph.add_node("Repo", repo, full_name=repo)
                branches = list(push.get("branches") or ["*"])
                graph.add_edge(
                    "CAN_PUSH_TO",
                    cred_ref,
                    repo_ref,
                    evidence=[
                        _ev(
                            doc,
                            f"{cptr}/can_push/{k}",
                            f"{cred_id} can push to {repo} branches {branches}",
                        )
                    ],
                    branches=branches,
                )
    return len(identities)
