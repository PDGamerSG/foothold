import json
import re
import tomllib

import pytest
import yaml
from conftest import ROOT

from foothold import explore, queries, view
from foothold.cli import main
from foothold.store import open_store

STORE = ROOT / "stores" / "acme.rl"
ENDPOINT = "https://foothold-query.onrender.com"


def _data(html: str) -> dict:
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    assert m, "embedded data block missing"
    return json.loads(m.group(1))


def test_page_holds_every_named_query_with_sample_parameters():
    with open_store(STORE, readonly=True) as db:
        html = explore.render(db, ENDPOINT + "/", viewer="./")
    data = _data(html)
    assert [q["name"] for q in data["queries"]] == list(queries.CATALOG)
    assert data["default"] == "choke-points"
    assert data["query_url"] == ENDPOINT + "/db/neo4j/query/v2"
    assert data["mcp_url"] == ENDPOINT + "/mcp"
    assert data["viewer"] == "./"
    blast = next(q for q in data["queries"] if q["name"] == "blast-radius")
    assert blast["params"] == {"key": "github:anyone"}
    for q in data["queries"]:
        assert q["cypher"] == queries.CATALOG[q["name"]].cypher
        assert set(q["params"]) == set(queries.CATALOG[q["name"]].params)


def test_page_may_connect_to_the_endpoint_only():
    with open_store(STORE, readonly=True) as db:
        html = explore.render(db, ENDPOINT)
    csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html).group(1)
    assert f"connect-src {ENDPOINT};" in csp
    assert "default-src 'none'" in csp
    assert "innerHTML" not in html


@pytest.mark.parametrize(
    "bad",
    [
        "ftp://example.com",
        "https://example.com/db/neo4j",
        "https://example.com?x=1",
        "https://user@example.com",
        "https://exa mple.com",
        "https://example.com;script-src *",
        "example.com",
    ],
)
def test_endpoint_must_be_a_plain_origin(bad):
    with pytest.raises(ValueError):
        explore.origin(bad)


def test_cli_writes_the_page_and_rejects_a_bad_endpoint(tmp_path):
    out = tmp_path / "explore.html"
    assert main(["explore", str(STORE), "--endpoint", "http://127.0.0.1:7474", "-o", str(out)]) == 0
    assert _data(out.read_text())["endpoint"] == "http://127.0.0.1:7474"
    assert main(["explore", str(STORE), "--endpoint", "https://x.example/p", "-o", str(out)]) == 2


def test_viewer_links_to_the_live_page_only_when_asked():
    with open_store(STORE, readonly=True) as db:
        assert _data(view.render(db, live="explore.html"))["live"] == "explore.html"
        assert _data(view.render(db))["live"] is None


def test_hosted_endpoint_matches_the_site_and_the_pinned_relate():
    """The query image pins the relate the package pins; the site may call that image."""
    pin = next(
        d
        for d in tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
        if d.startswith("relate-db==")
    ).split("==")[1]
    dockerfile = (ROOT / "deploy" / "query" / "Dockerfile").read_text()
    assert f"ARG RELATE_VERSION={pin}\n" in dockerfile
    blueprint = yaml.safe_load((ROOT / "render.yaml").read_text())
    services = {s["name"]: s for s in blueprint["services"]}
    query, site = services["foothold-query"], services["foothold-demo"]
    assert query["runtime"] == "docker" and query["dockerfilePath"] == "./deploy/query/Dockerfile"
    build = (ROOT / "scripts" / "build_site.sh").read_text()
    url = re.search(r"FOOTHOLD_QUERY_URL:-(https://[^}]+)\}", build).group(1)
    # Every CSP rule that can match /query.html (the /* rule too) must let it reach the endpoint.
    for h in site["headers"]:
        if h["name"] == "Content-Security-Policy" and h["path"] in ("/*", "/query.html"):
            directives = dict(d.strip().split(" ", 1) for d in h["value"].split(";") if d.strip())
            assert url in directives["connect-src"].split()
    origins = next(e["value"] for e in query["envVars"] if e["key"] == "FOOTHOLD_ORIGINS")
    assert "https://foothold-demo.onrender.com" in origins.split()
    start = (ROOT / "deploy" / "query" / "start.sh").read_text()
    assert "--read-only" in start and "--host 127.0.0.1" in start
