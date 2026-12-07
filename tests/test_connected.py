from conftest import ROOT

from foothold.store import open_store, query

STORE = ROOT / "stores" / "acme.rl"


def test_no_node_is_isolated():
    with open_store(STORE, readonly=True) as db:
        rows = query(
            db,
            "MATCH (n) WHERE NOT EXISTS { (n)--() } "
            "RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label",
        )
    assert rows == []


def test_one_patch_closes_four_paths_by_traversal():
    with open_store(STORE, readonly=True) as db:
        rows = query(
            db,
            "MATCH (x:Fix {key: 'F-5b7793/scope-passrole:gha-preview'})-[:CLOSES]->(f:Finding) "
            "RETURN f.key AS k ORDER BY k",
        )
    assert [r["k"] for r in rows] == ["F-04cdb9", "F-5b7793", "F-b45797", "F-f92f3c"]


def test_a_fix_that_breaks_the_preview_deploy_is_linked_to_that_flow():
    with open_store(STORE, readonly=True) as db:
        rows = query(
            db,
            "MATCH (x:Fix)-[:CLOSES]->(:Finding {key: 'F-5b7793'}) "
            "MATCH (x)-[:BREAKS]->(i:IntendedFlow {key: 'preview-exec-role'}) "
            "RETURN count(DISTINCT x) AS n",
        )
    assert rows[0]["n"] >= 1


def test_every_step_of_a_finding_is_a_relationship():
    with open_store(STORE, readonly=True) as db:
        rows = query(
            db,
            "MATCH (f:Finding {key: 'F-5b7793'})-[s:STEP]->(n) "
            "RETURN coalesce(n.name, n.key) AS name ORDER BY s.order",
        )
    assert [r["name"] for r in rows] == [
        "Any GitHub user",
        "build",
        "gha-preview",
        "prod-api-exec",
        "acme-prod-customer-data",
    ]


def test_source_files_rank_by_the_paths_they_support():
    with open_store(STORE, readonly=True) as db:
        rows = query(
            db,
            "MATCH (sf:SourceFile)<-[:IN_FILE]-(:Evidence)<-[:CITES]-(f:Finding) "
            "RETURN sf.key AS file, count(DISTINCT f) AS findings ORDER BY findings DESC, file",
        )
    assert rows and rows[0]["file"] == "aws/authz.json"
