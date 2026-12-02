"""Write a scan graph to a Relate store and read it back."""

from __future__ import annotations

import shutil
import tempfile
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import relate

from foothold import schema
from foothold.model import Graph

_BATCH = 500


def _remove_store(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()
    for suffix in (".lock", ".writer"):
        side = path.with_name(path.name + suffix)
        if side.exists():
            side.unlink()


@contextmanager
def open_store(path: str | Path, *, readonly: bool = False) -> Iterator[relate.Database]:
    """Open a store. readonly works on a temporary copy, because closing a Relate
    store checkpoints it, which rewrites the file even when nothing changed."""
    if not readonly:
        db = relate.Database(str(path))
        try:
            yield db
        finally:
            db.close()
        return
    with tempfile.TemporaryDirectory(prefix="foothold-") as tmp:
        src = Path(path)
        copy = Path(tmp) / src.name
        if src.is_dir():
            shutil.copytree(src, copy)
        else:
            shutil.copy2(src, copy)
        db = relate.Database(str(copy))
        try:
            yield db
        finally:
            db.close()


def query(db: relate.Database, cypher: str, params: dict[str, Any] | None = None) -> list[dict]:
    return list(db.execute(cypher, params or {}).data)


def _chunks(rows: list[dict], size: int = _BATCH) -> Iterator[list[dict]]:
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def write_graph(graph: Graph, path: str | Path, scan_props: dict[str, Any]) -> dict[str, int]:
    """Replace the store at path with the contents of graph."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _remove_store(path)

    with open_store(path) as db:
        for label in schema.UNIQUE_KEY_LABELS:
            db.execute(
                f"CREATE CONSTRAINT {label.lower()}_key IF NOT EXISTS "
                f"FOR (n:{label}) REQUIRE n.key IS UNIQUE"
            )

        db.execute("CREATE (:Scan {key: 'scan'})")
        props = {k: v for k, v in scan_props.items() if v is not None}
        db.execute("MATCH (s:Scan {key: 'scan'}) SET s += $p", {"p": props})

        by_label: dict[str, list[dict]] = defaultdict(list)
        for node in graph.nodes.values():
            by_label[node.label].append({"key": node.key, "props": node.props})
        for ev_key, ev in graph.evidence.items():
            by_label["Evidence"].append({"key": ev_key, "props": ev.props()})

        for label, rows in sorted(by_label.items()):
            schema.check_label(label)
            for chunk in _chunks(rows):
                db.execute(
                    f"UNWIND $rows AS r MERGE (n:{label} {{key: r.key}}) SET n += r.props",
                    {"rows": chunk},
                )

        by_type: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
        for edge in graph.edges.values():
            props = dict(edge.props)
            props.update({"verdict": edge.verdict, "evidence": list(edge.evidence)})
            by_type[(edge.type, edge.src[0], edge.dst[0])].append(
                {"id": edge.key, "src": edge.src[1], "dst": edge.dst[1], "props": props}
            )

        for (rel, src_label, dst_label), rows in sorted(by_type.items()):
            schema.check_relationship(rel)
            schema.check_label(src_label)
            schema.check_label(dst_label)
            for chunk in _chunks(rows):
                db.execute(
                    f"UNWIND $rows AS r "
                    f"MATCH (a:{src_label} {{key: r.src}}) "
                    f"MATCH (b:{dst_label} {{key: r.dst}}) "
                    f"MERGE (a)-[e:{rel} {{id: r.id}}]->(b) SET e += r.props",
                    {"rows": chunk},
                )

        return {"nodes": db.node_count(), "relationships": db.relationship_count()}
