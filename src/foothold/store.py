"""Write a scan graph to a Relate store and read it back."""

from __future__ import annotations

import shutil
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import relate

from foothold import links, schema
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


def relate_db_version() -> str:
    """The relate-db version Foothold is running with (pinned in pyproject.toml)."""
    from importlib.metadata import version

    return version("relate-db")


def relate_cli_mismatch(cli_version_text: str, package_version: str) -> str | None:
    """Why a relate CLI should not open a store the pinned relate-db wrote, or None.

    `cli_version_text` is the output of `relate --version` ("Relate v1.6.0 ..."). The CLI
    is installed separately from the Python package. A different minor release may not
    read the store, and a newer one may rewrite it: 1.6 migrates older stores to its
    storage format when it opens them.
    """
    import re

    found = re.search(r"v?(\d+)\.(\d+)\.(\d+)", cli_version_text)
    if not found:
        return f"cannot read the relate CLI version from {cli_version_text.strip()!r}"
    cli = tuple(int(x) for x in found.groups())
    pinned = tuple(int(x) for x in re.findall(r"\d+", package_version)[:3])
    if cli[:2] == pinned[:2]:
        return None
    newer = "newer" if cli[:2] > pinned[:2] else "older"
    return (
        f"the relate CLI is v{'.'.join(map(str, cli))}, {newer} than relate-db "
        f"{package_version} that Foothold pins and writes its stores with"
    )


def relate_cli_problem(command: str) -> str | None:
    """relate_cli_mismatch for the relate CLI at `command`."""
    import subprocess

    try:
        out = subprocess.run(
            [command, "--version"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"cannot run {command} --version: {exc}"
    return relate_cli_mismatch(out.stdout or out.stderr, relate_db_version())


def copy_store(src: str | Path, dest: Path) -> Path:
    """Copy a store (a file, or a folder from older releases) to dest."""
    src = Path(src)
    if src.is_dir():
        shutil.copytree(src, dest)
    else:
        shutil.copy2(src, dest)
    return dest


@contextmanager
def open_store(path: str | Path, *, readonly: bool = False) -> Iterator[relate.Database]:
    """Open a store. readonly uses Relate's read-only mode, which never rewrites the file."""
    db = relate.Database(str(path), read_only=readonly)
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
            props.update(
                {
                    "verdict": edge.verdict,
                    "evidence": list(edge.evidence),
                    "discriminator": edge.discriminator,
                }
            )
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

        links.link_evidence(db)
        links.link_techniques(db)
        return {"nodes": db.node_count(), "relationships": db.relationship_count()}
