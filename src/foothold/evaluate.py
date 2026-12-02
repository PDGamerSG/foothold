"""Score a scan against hand-written labels (docs/design.md, section 11).

The labels say, per scenario, whether some principal in it can reach the account
administrator. Foothold's answer comes from the Relate store: the best chain of
CAN_ESCALATE_TO / CAN_ASSUME edges from one of the scenario's principals to the
admin node. Labels and rules never share code.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import relate
import yaml

from foothold.iam.rules import admin_key
from foothold.store import query

MAX_HOPS = 4

_CHAIN = (
    "MATCH p = (s:Principal {key: $arn})-[:CAN_ESCALATE_TO|CAN_ASSUME]->{1,%d}"
    "(a:Principal {key: $admin}) "
    "WHERE all(r IN relationships(p) WHERE coalesce(r.verdict, 'reachable') IN $allowed) "
    "RETURN [r IN relationships(p) | coalesce(r.technique, type(r))] AS techniques, "
    "[n IN nodes(p) | n.name] AS names "
    "ORDER BY size(relationships(p)) LIMIT 1"
)


@dataclass
class Chain:
    principal: str
    verdict: str  # reachable or unknown
    techniques: list[str]
    names: list[str]

    def describe(self) -> str:
        steps = [self.names[0]]
        for tech, name in zip(self.techniques, self.names[1:], strict=True):
            steps.append(f"-[{tech}]-> {name}")
        return " ".join(steps)


@dataclass
class Scored:
    id: str
    path: str
    category: str
    expect: str  # escalates or none
    module: str
    principals: list[str]
    chain: Chain | None = None

    @property
    def verdict(self) -> str:
        return self.chain.verdict if self.chain else "unreachable"

    @property
    def outcome(self) -> str:
        """found / unknown / missed for positives; clean / unknown / false-alarm otherwise."""
        if self.expect == "escalates":
            return {"reachable": "found", "unknown": "unknown"}.get(self.verdict, "missed")
        return {"reachable": "false-alarm", "unknown": "unknown"}.get(self.verdict, "clean")


@dataclass
class Report:
    source: str
    scenarios: list[Scored] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    def counts(self, module: bool | None = None) -> Counter:
        """Outcome counts; module=False keeps scenarios that need no optional module."""
        out: Counter = Counter()
        for s in self.scenarios:
            if module is None or (s.module != "none") == module:
                out[(s.expect, s.outcome)] += 1
        return out


def best_chain(db: relate.Database, arn: str, account_id: str) -> Chain | None:
    admin = admin_key(account_id)
    for verdict, allowed in (("reachable", ["reachable"]), ("unknown", ["reachable", "unknown"])):
        rows = query(db, _CHAIN % MAX_HOPS, {"arn": arn, "admin": admin, "allowed": allowed})
        if rows:
            return Chain(arn, verdict, rows[0]["techniques"], rows[0]["names"])
    return None


def load_labels(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def score(db: relate.Database, labels: dict) -> Report:
    account = str(labels["account"])
    report = Report(labels["source"])
    for item in labels["scenarios"]:
        s = Scored(
            item["id"],
            item["path"],
            item["category"],
            item["expect"],
            str(item.get("module") or "none"),
            list(item["principals"]),
        )
        for name in s.principals:
            chain = best_chain(db, f"arn:aws:iam::{account}:{name}", account)
            if chain and (
                s.chain is None
                or (chain.verdict, len(chain.techniques))
                < (
                    s.chain.verdict,
                    len(s.chain.techniques),
                )
            ):
                s.chain = chain
        report.scenarios.append(s)
    return report


def to_markdown(report: Report, unsupported: list[str] | None = None) -> str:
    def summary(module: bool | None, title: str) -> list[str]:
        c = report.counts(module)
        pos = sum(v for (e, _), v in c.items() if e == "escalates")
        neg = sum(v for (e, _), v in c.items() if e == "none")
        return [
            f"| {title} | {pos} | {c[('escalates', 'found')]} | {c[('escalates', 'unknown')]} "
            f"| {c[('escalates', 'missed')]} | {neg} | {c[('none', 'clean')]} "
            f"| {c[('none', 'unknown')]} | {c[('none', 'false-alarm')]} |"
        ]

    lines = [
        "| Scenarios | Escalations | Found | Unknown | Missed "
        "| No-escalation checks | Clean | Unknown | False alarms |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        *summary(False, "Default deployment (no optional module)"),
        *summary(True, "Needs an optional module"),
        *summary(None, "All"),
        "",
        "| Scenario | Path | Expected | Outcome | Foothold's chain |",
        "| --- | --- | --- | --- | --- |",
    ]
    for s in report.scenarios:
        chain = s.chain.describe() if s.chain else ""
        module = "" if s.module == "none" else f" (needs {s.module})"
        lines.append(f"| {s.id} | {s.path}{module} | {s.expect} | {s.outcome} | {chain} |")
    if unsupported:
        lines += ["", "Techniques Foothold reported as not checked:", ""]
        lines += [f"- {note}" for note in unsupported]
    return "\n".join(lines) + "\n"
