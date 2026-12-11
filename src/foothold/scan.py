"""Run every scout over an input folder and write one Relate store."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from foothold import __version__
from foothold.config import Config, load_config
from foothold.flows import FlowResult, check_flows
from foothold.model import Graph
from foothold.paths import Finding, find_paths, write_findings
from foothold.scouts import agents, aws, github, identities, intent, trust
from foothold.store import open_store, write_graph


@dataclass
class Build:
    """Everything the scouts learned from one input folder, before it is stored."""

    root: Path
    cfg: Config
    graph: Graph
    notes: list[str]
    aws: aws.AwsLayer | None
    github: github.GithubLayer
    agents: agents.AgentLayer = field(default_factory=agents.AgentLayer)


@dataclass
class ScanResult:
    store: Path
    build: Build
    counts: dict[str, int] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    flows: list[FlowResult] = field(default_factory=list)
    scope: list[str] = field(default_factory=list)

    @property
    def graph(self) -> Graph:
        return self.build.graph

    @property
    def notes(self) -> list[str]:
        return self.build.notes


def input_digest(root: Path) -> str:
    """Stable hash of every input file, so two scans of the same inputs match."""
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(path.relative_to(root).as_posix().encode())
        h.update(b"\0")
        h.update(path.read_bytes())
    return h.hexdigest()


def build(root: str | Path) -> Build:
    root = Path(root).resolve()
    cfg = load_config(root)
    graph = Graph()
    notes: list[str] = []
    intent.scout(cfg, graph)
    identities.scout(cfg, graph)
    agent_layer = agents.scout(cfg, graph)
    notes.extend(agent_layer.notes)
    aws_layer = aws.scout(cfg, graph)
    if aws_layer is None:
        notes.append("no aws/authz.json; AWS layer skipped")
    else:
        notes.extend(aws_layer.notes)
    notes.extend(trust.scout(cfg, graph, aws_layer))
    gh_layer = github.scout(cfg, graph, aws_layer)
    notes.extend(gh_layer.notes)
    return Build(root, cfg, graph, notes, aws_layer, gh_layer, agent_layer)


def _scan_scope(b: Build) -> list[str]:
    entries = {f"GitHub Actions workflows for {key.split(':', 1)[0]}" for key in b.github.docs}
    entries.update(
        f"Crown jewel {jewel.arn} ({action.lower()})"
        for jewel in b.cfg.crown_jewels
        for action in jewel.actions
    )
    if (b.root / "identities.yml").is_file():
        entries.add("Declared identities (identities.yml)")
    entries.update(f"AI agent configuration {f}" for f in b.agents.files)
    if b.aws is not None:
        entries.add(f"IAM authorization for account {b.aws.account.account_id} (aws/authz.json)")
        if (b.root / "aws" / "resources.json").is_file():
            entries.add("AWS resource inventory (aws/resources.json)")
        if (b.root / "aws" / "resource-policies.json").is_file():
            entries.add("AWS resource policies (aws/resource-policies.json)")
        if (b.root / "aws" / "scps.json").is_file():
            entries.add("Service control policies (aws/scps.json)")
        entries.update(f"AWS inventory kind {kind}" for kind in b.aws.inventory.items)
    return sorted(entries)


def _link_flows(b: Build) -> None:
    """IntendedFlow -> the job or principal it starts at, and -> the resource it expects."""
    for flow in b.cfg.intended_flows:
        ref = ("IntendedFlow", flow.id)
        source = next(
            (
                (label, flow.from_)
                for label in ("Job", "Principal")
                if b.graph.node(label, flow.from_) is not None
            ),
            None,
        )
        if source is None:
            b.notes.append(f"intended flow {flow.id} starts at {flow.from_}, which is not scanned")
        else:
            b.graph.add_edge("FLOW_FROM", ref, source)
        for key in dict.fromkeys((flow.resource, flow.resource.removesuffix("/*"))):
            if b.graph.node("Resource", key) is not None:
                b.graph.add_edge("EXPECTS", ref, ("Resource", key))
                break


def run_scan(root: str | Path, out: str | Path) -> ScanResult:
    b = build(root)
    flows = check_flows(b)
    for flow in flows:
        b.graph.add_node("IntendedFlow", flow.id, verdict=flow.verdict, via=flow.via)
    _link_flows(b)
    scope = _scan_scope(b)
    counts = write_graph(
        b.graph,
        out,
        {
            "input": b.root.name,
            "input_sha256": input_digest(b.root),
            "foothold_version": __version__,
            "scanned_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "as_of": b.aws.analyzer.stamp if b.aws else None,
            "scope": scope,
        },
    )
    with open_store(out) as db:
        findings = find_paths(db)
        write_findings(db, findings)
        counts = {"nodes": db.node_count(), "relationships": db.relationship_count()}
    return ScanResult(Path(out), b, counts, findings, flows, scope)
