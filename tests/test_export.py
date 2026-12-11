"""foothold export: the scan's graph as BloodHound OpenGraph, GraphML and a Cypher script."""

from __future__ import annotations

import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from foothold import export
from foothold.cli import main
from foothold.store import open_store, query

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "stores" / "acme.rl"
PRIMITIVE = (str, int, float, bool)


@pytest.fixture(scope="module")
def og() -> dict:
    with open_store(STORE, readonly=True) as db:
        return export.opengraph(db)


def test_opengraph_follows_the_ingest_schema(og) -> None:
    assert set(og) == {"metadata", "graph"} and set(og["metadata"]) == {"source_kind"}
    nodes, edges = og["graph"]["nodes"], og["graph"]["edges"]
    ids = [n["id"] for n in nodes]
    assert len(ids) == len(set(ids)) and all(":" not in i for i in ids)
    for n in nodes:
        assert 1 <= len(n["kinds"]) <= 3 and n["kinds"][1] == "FH_Base"
        assert "objectid" not in n["properties"]
        for k, v in n["properties"].items():
            assert k == k.lower()
            assert isinstance(v, PRIMITIVE) or (
                isinstance(v, list) and len({type(x) for x in v}) == 1
            ), (k, v)
    known = set(ids)
    for e in edges:
        assert re.fullmatch(r"[A-Za-z0-9_]+", e["kind"])
        assert e["start"]["value"] in known and e["end"]["value"] in known
        assert e["properties"]["verdict"] in {"reachable", "unknown", "unreachable"}


def test_opengraph_keeps_footholds_crown_jewels_and_evidence(og) -> None:
    nodes = og["graph"]["nodes"]
    anyone = next(n for n in nodes if n["properties"]["key"] == "github:anyone")
    assert anyone["kinds"] == ["FH_Identity", "FH_Base", "FH_Foothold"]
    bucket = next(n for n in nodes if n["properties"]["name"] == "acme-prod-customer-data")
    assert "FH_CrownJewel" in bucket["kinds"]
    runs = [e for e in og["graph"]["edges"] if e["kind"] == "FH_CanRunCodeIn"]
    assert runs and all(
        all(re.search(r"\.ya?ml:\d+$|\.json:\d+$", ev) for ev in e["properties"]["evidence"])
        for e in runs
    )


def test_graphml_parses_and_matches_the_opengraph_counts(og) -> None:
    with open_store(STORE, readonly=True) as db:
        text = export.graphml(db)
    root = ET.fromstring(text)
    ns = {"g": "http://graphml.graphdrawing.org/xmlns"}
    assert len(root.findall(".//g:node", ns)) == len(og["graph"]["nodes"])
    assert len(root.findall(".//g:edge", ns)) == len(og["graph"]["edges"])


def test_the_cypher_script_rebuilds_the_attack_graph(tmp_path, og) -> None:
    import relate

    with open_store(STORE, readonly=True) as db:
        script = export.cypher(db)
    target = tmp_path / "copy.rl"
    db = relate.Database(str(target))
    try:
        for stmt in script.splitlines():
            if stmt and not stmt.startswith("//"):
                db.execute(stmt.rstrip(";"))
        # Running it again changes nothing: every statement merges on its key.
        for stmt in script.splitlines():
            if stmt and not stmt.startswith("//"):
                db.execute(stmt.rstrip(";"))
        nodes = query(db, "MATCH (n) RETURN count(n) AS c")[0]["c"]
        rels = query(db, "MATCH ()-[r]->() RETURN count(r) AS c")[0]["c"]
        route = query(
            db,
            "MATCH (:Identity {key: 'github:anyone'})-[:CAN_RUN_CODE_IN]->(j:Job) "
            "RETURN j.key AS job",
        )
    finally:
        db.close()
    assert nodes == len(og["graph"]["nodes"]) and rels == len(og["graph"]["edges"])
    assert {"acme/web:.github/workflows/preview.yml#build"} <= {r["job"] for r in route}


def test_all_scope_adds_results(tmp_path) -> None:
    out = tmp_path / "all.json"
    assert main(["export", str(STORE), "--all", "-o", str(out)]) == 0
    kinds = {n["kinds"][0] for n in json.loads(out.read_text())["graph"]["nodes"]}
    assert {"FH_Finding", "FH_Fix", "FH_Evidence"} <= kinds


def test_cli_writes_each_format(tmp_path, capsys) -> None:
    for fmt in export.FORMATS:
        out = tmp_path / f"acme.{fmt}"
        assert main(["export", str(STORE), "--format", fmt, "-o", str(out)]) == 0
        assert out.stat().st_size > 1000
    assert main(["export", str(STORE), "--format", "cypher"]) == 0
    assert "MERGE (n:Identity {key: 'github:anyone'})" in capsys.readouterr().out
