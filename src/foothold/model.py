"""In-memory graph that scouts fill before it is written to a Relate store."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Literal

from foothold import schema

Verdict = Literal["reachable", "unknown", "unreachable"]
VERDICTS: tuple[Verdict, ...] = ("reachable", "unknown", "unreachable")


def combine_verdicts(*verdicts: Verdict) -> Verdict:
    """Verdict of a chain of hops: any unreachable hop breaks it, any unknown hop taints it."""
    if "unreachable" in verdicts:
        return "unreachable"
    if "unknown" in verdicts:
        return "unknown"
    return "reachable"


@dataclass(frozen=True)
class Evidence:
    """A pointer into a source file that supports one fact."""

    file: str
    pointer: str
    excerpt: str
    line: int | None = None

    @property
    def key(self) -> str:
        digest = hashlib.sha1(f"{self.file}\0{self.pointer}\0{self.excerpt}".encode()).hexdigest()
        return f"ev:{digest[:16]}"

    def props(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "pointer": self.pointer,
            "excerpt": self.excerpt[:400],
            "line": self.line if self.line is not None else -1,
        }


@dataclass
class Node:
    label: str
    key: str
    props: dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    type: str
    src: tuple[str, str]
    dst: tuple[str, str]
    verdict: Verdict = "reachable"
    evidence: list[str] = field(default_factory=list)
    props: dict[str, Any] = field(default_factory=dict)
    discriminator: str = ""

    @property
    def key(self) -> str:
        raw = f"{self.type}|{self.src[1]}|{self.dst[1]}|{self.discriminator}"
        return f"{self.type.lower()}:{hashlib.sha1(raw.encode()).hexdigest()[:16]}"


class Graph:
    """Nodes, edges and evidence collected during one scan."""

    def __init__(self) -> None:
        self.nodes: dict[tuple[str, str], Node] = {}
        self.edges: dict[str, Edge] = {}
        self.evidence: dict[str, Evidence] = {}

    def add_node(self, label: str, key: str, **props: Any) -> tuple[str, str]:
        schema.check_label(label)
        ref = (label, key)
        node = self.nodes.get(ref)
        if node is None:
            self.nodes[ref] = Node(label, key, {k: v for k, v in props.items() if v is not None})
        else:
            for k, v in props.items():
                if v is not None:
                    node.props[k] = v
        return ref

    def add_evidence(self, ev: Evidence) -> str:
        self.evidence.setdefault(ev.key, ev)
        return ev.key

    def add_edge(
        self,
        type_: str,
        src: tuple[str, str],
        dst: tuple[str, str],
        *,
        verdict: Verdict = "reachable",
        evidence: list[Evidence] | None = None,
        discriminator: str = "",
        **props: Any,
    ) -> Edge:
        schema.check_relationship(type_)
        if src not in self.nodes or dst not in self.nodes:
            raise KeyError(f"edge {type_} needs both endpoints: {src} -> {dst}")
        ev_keys = list(dict.fromkeys(self.add_evidence(e) for e in (evidence or [])))
        edge = Edge(type_, src, dst, verdict, ev_keys, dict(props), discriminator)
        existing = self.edges.get(edge.key)
        if existing is None:
            self.edges[edge.key] = edge
            return edge
        existing.evidence.extend(k for k in ev_keys if k not in existing.evidence)
        existing.verdict = _best_verdict(existing.verdict, verdict)
        existing.props.update(props)
        return existing

    def node(self, label: str, key: str) -> Node | None:
        return self.nodes.get((label, key))

    def nodes_with(self, label: str) -> list[Node]:
        return [n for (lbl, _), n in self.nodes.items() if lbl == label]

    def edges_of(self, type_: str) -> list[Edge]:
        return [e for e in self.edges.values() if e.type == type_]


def _best_verdict(a: Verdict, b: Verdict) -> Verdict:
    """Two sources for the same fact: the stronger claim wins."""
    order = {"reachable": 0, "unknown": 1, "unreachable": 2}
    return a if order[a] <= order[b] else b
