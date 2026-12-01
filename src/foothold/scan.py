"""Run every scout over an input folder and write one Relate store."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from foothold import __version__
from foothold.config import load_config
from foothold.model import Graph
from foothold.paths import Finding, find_paths, write_findings
from foothold.scouts import aws, github, identities, intent
from foothold.store import open_store, write_graph


@dataclass
class ScanResult:
    store: Path
    graph: Graph
    counts: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)


def input_digest(root: Path) -> str:
    """Stable hash of every input file, so two scans of the same inputs match."""
    h = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(path.relative_to(root).as_posix().encode())
        h.update(b"\0")
        h.update(path.read_bytes())
    return h.hexdigest()


def build_graph(root: Path) -> tuple[Graph, list[str]]:
    cfg = load_config(root)
    graph = Graph()
    notes: list[str] = []
    intent.scout(cfg, graph)
    identities.scout(cfg, graph)
    layer = aws.scout(cfg, graph)
    if layer is None:
        notes.append("no aws/authz.json; AWS layer skipped")
    else:
        notes.extend(layer.notes)
    gh_layer = github.scout(cfg, graph, layer)
    notes.extend(gh_layer.notes)
    return graph, notes


def run_scan(root: str | Path, out: str | Path) -> ScanResult:
    root = Path(root).resolve()
    graph, notes = build_graph(root)
    counts = write_graph(
        graph,
        out,
        {
            "input": root.name,
            "input_sha256": input_digest(root),
            "foothold_version": __version__,
            "scanned_at": datetime.now(UTC).isoformat(timespec="seconds"),
        },
    )
    with open_store(out) as db:
        findings = find_paths(db)
        write_findings(db, findings)
    return ScanResult(Path(out), graph, counts, notes, findings)
