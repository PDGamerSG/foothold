import json

import pytest
from conftest import ROOT

from foothold import queries
from foothold.cli import main
from foothold.store import open_store

STORE = ROOT / "stores" / "acme.rl"
SAMPLE = {
    "key": "github:anyone",
    "jewel": "arn:aws:s3:::acme-prod-customer-data",
    "foothold": "github:anyone",
    "text": "PassRole",
}


@pytest.mark.parametrize("name", sorted(queries.CATALOG))
def test_every_named_query_runs_on_the_committed_store(name):
    q = queries.CATALOG[name]
    with open_store(STORE, readonly=True) as db:
        rows = queries.run(db, name, **{p: SAMPLE[p] for p in q.params})
    assert isinstance(rows, list)
    assert "CALL {" not in q.cypher and "CALL (" not in q.cypher


def test_choke_points_name_the_preview_job_or_its_role_first():
    with open_store(STORE, readonly=True) as db:
        rows = queries.run(db, "choke-points")
    assert rows[0]["node"] in {"build", "acme/web:preview.yml#build", "gha-preview"}
    assert rows[0]["routes"] >= rows[-1]["routes"]


def test_blast_radius_of_any_github_user_includes_the_customer_bucket():
    with open_store(STORE, readonly=True) as db:
        rows = queries.run(db, "blast-radius", key="github:anyone")
    assert "acme-prod-customer-data" in {r["node"] for r in rows}


def test_reverse_reach_lists_every_foothold_with_a_finding_on_that_jewel():
    with open_store(STORE, readonly=True) as db:
        rows = queries.run(db, "who-can-reach", jewel=SAMPLE["jewel"])
        expected = {
            r["k"]
            for r in db.execute(
                "MATCH (f:Finding)-[:REACHES]->(:Resource {key: $j}) RETURN f.foothold AS k",
                {"j": SAMPLE["jewel"]},
            ).data
        }
    assert expected <= {r["key"] for r in rows}


def test_unknown_query_and_missing_parameter_are_errors():
    with open_store(STORE, readonly=True) as db:
        with pytest.raises(KeyError):
            queries.run(db, "no-such-query")
        with pytest.raises(TypeError):
            queries.run(db, "blast-radius")


def test_route_counts_are_stored_on_nodes():
    with open_store(STORE, readonly=True) as db:
        top = queries.run(db, "choke-points")[0]
        rows = db.execute(
            "MATCH (n {key: $k}) RETURN n.routes_through AS r", {"k": top["key"]}
        ).data
    assert rows[0]["r"] == top["routes"]


def test_query_list_names_every_query(capsys):
    assert main(["query", str(STORE), "--list"]) == 0
    out = capsys.readouterr().out
    assert all(name in out for name in queries.CATALOG)


def test_query_runs_a_named_query_as_json(capsys):
    assert (
        main(
            [
                "query",
                str(STORE),
                "--name",
                "blast-radius",
                "--param",
                "key=github:anyone",
                "--json",
            ]
        )
        == 0
    )
    rows = json.loads(capsys.readouterr().out)
    assert "acme-prod-customer-data" in {r["node"] for r in rows}


def test_query_runs_raw_cypher_and_refuses_writes(capsys):
    assert main(["query", str(STORE), "MATCH (f:Finding) RETURN count(f) AS n", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [{"n": 13}]
    assert main(["query", str(STORE), "CREATE (:Finding {key: 'x'})"]) == 2


def test_choke_prints_nodes_and_edges(capsys):
    assert main(["choke", str(STORE), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["routes"] == 12
    assert main(["choke", str(STORE), "--edges"]) == 0
    out = capsys.readouterr().out
    assert "ASSUMES_VIA" in out and "gha-preview" in out


def test_blast_resolves_a_name_and_lists_fixes_per_crown_jewel(capsys):
    assert main(["blast", str(STORE), "sam-github", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["start"]["key"] == "sam-github"
    jewels = [r for r in out["reach"] if r["crown_jewel"]]
    assert jewels and all(r["fixes"] for r in jewels)


def test_blast_lists_matches_when_a_name_is_ambiguous(capsys):
    assert main(["blast", str(STORE), "no-such-node"]) == 2


def test_reach_prints_an_access_review_as_csv(capsys):
    assert main(["reach", str(STORE), "acme-prod-customer-data", "--format", "csv"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == "kind,node,key,hops,routes"
    assert any(",github:anyone," in line for line in lines)


def test_exposure_ranks_every_foothold_with_a_finding_once():
    with open_store(STORE, readonly=True) as db:
        rows = queries.run(db, "exposure")
        footholds = {
            r["key"]
            for r in db.execute(
                "MATCH (:Finding)-[:STARTS_AT]->(s) RETURN DISTINCT s.key AS key"
            ).data
        }
    assert {r["key"] for r in rows} == footholds and len(rows) == len(footholds)
    assert rows[0]["crown_jewels"] >= rows[-1]["crown_jewels"]
    lena = next(r for r in rows if r["foothold"].startswith("Lena"))
    assert lena["accepted_risk"] == 1 and lena["with_tested_fix"] == 0
    assert all(r["routes"] >= r["paths"] for r in rows)
