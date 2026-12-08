"""Service control policies (aws/scps.json).

The file lists the levels of the organization that apply to the scanned account,
outermost first: the root, each organizational unit, then the account. Each entry is
either `{"target": "...", "policies": [...]}` or a single policy, which is then a level
of its own. A policy is a policy document or the saved output of
`aws organizations describe-policy` (whose `Policy.Content` is the document as a string).

AWS allows an action only when some SCP at every level allows it, and denies it when
any SCP at any level denies it. The filter applies to every principal of the account.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from foothold.config import ConfigError
from foothold.iam.account import _statements
from foothold.iam.policy import Statement
from foothold.sourcemap import SourceDoc, load, pointer

FILE = Path("aws") / "scps.json"


@dataclass
class Guardrails:
    levels: list[list[Statement]] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    doc: SourceDoc | None = None
    notes: list[str] = field(default_factory=list)


def _document(item: dict, where: str) -> tuple[dict, str, str]:
    """(policy document, its name, pointer suffix to the document)."""
    if isinstance(item, dict) and isinstance(item.get("Policy"), dict):
        pol = item["Policy"]
        content = pol.get("Content")
        name = (pol.get("PolicySummary") or {}).get("Name") or "SCP"
        try:
            doc = json.loads(content) if isinstance(content, str) else content
        except json.JSONDecodeError as exc:
            raise ConfigError(f"aws/scps.json{where}/Policy/Content: not JSON") from exc
        return doc or {}, str(name), "/Policy/Content"
    if isinstance(item, dict) and "Statement" in item:
        return item, str(item.get("Sid") or "SCP"), ""
    raise ConfigError(f"aws/scps.json{where}: not a policy document or describe-policy output")


def load_guardrails(root: Path) -> Guardrails:
    path = root / FILE
    out = Guardrails()
    if not path.is_file():
        return out
    doc = load(path, root)
    out.doc = doc
    entries = doc.data if isinstance(doc.data, list) else None
    if entries is None:
        raise ConfigError("aws/scps.json: expected a list of levels, outermost first")
    for i, entry in enumerate(entries):
        if isinstance(entry, dict) and "policies" in entry:
            target = str(entry.get("target") or f"level {i + 1}")
            items = [(pointer(i, "policies", j), p) for j, p in enumerate(entry["policies"])]
        else:
            target = f"level {i + 1}"
            items = [(pointer(i), entry)]
        level: list[Statement] = []
        for ptr, item in items:
            document, name, suffix = _document(item, ptr)
            level += _statements(doc, document, ptr + suffix, f"SCP {name} at {target}")
        out.levels.append(level)
        out.names.append(target)
    out.notes.append(
        "aws/scps.json applies to every principal of the account; SCPs do not restrict the "
        "organization's management account or service-linked roles, which Foothold does not "
        "tell apart"
    )
    return out
