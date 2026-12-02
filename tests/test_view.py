import hashlib
import json
import re

from conftest import ROOT

from foothold import view
from foothold.cli import main
from foothold.store import open_store

STORE = ROOT / "stores" / "acme.rl"


def _data(html: str) -> dict:
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    assert m, "embedded data block missing"
    return json.loads(m.group(1))


def test_render_embeds_every_finding():
    with open_store(STORE, readonly=True) as db:
        html = view.render(db)
    data = _data(html)
    assert len(data["findings"]) == 10
    assert len(data["flows"]) == 7
    f = next(x for x in data["findings"] if x["id"] == "F-1a552d")
    assert f["foothold"]["name"].startswith("Priya")
    assert [h["type"] for h in f["hops"]][-1] == "ALLOWED"
    best = [x for x in f["fixes"] if x["best"]]
    assert len(best) == 1 and best[0]["status"] == "accepted" and best[0]["diff"]
    assert f["decision"]["recommended"] == best[0]["candidate"]
    cited = {k for h in f["hops"] for k in h["evidence"]}
    assert cited <= set(data["evidence"])
    assert "<title>Foothold: acme</title>" in html


def test_input_text_cannot_close_the_script(monkeypatch):
    hostile = "</script><script>alert(1)</script>"
    monkeypatch.setattr(
        view,
        "collect",
        lambda db: {"scan": {"input": hostile}, "findings": [], "flows": [], "evidence": {}},
    )
    html = view.render(None)
    assert hostile not in html
    assert _data(html)["scan"]["input"] == hostile


def test_view_command_leaves_store_untouched(tmp_path):
    before = hashlib.sha256(STORE.read_bytes()).hexdigest()
    out = tmp_path / "page" / "acme.html"
    assert main(["view", str(STORE), "-o", str(out)]) == 0
    assert out.read_text().startswith("<!doctype html>")
    assert hashlib.sha256(STORE.read_bytes()).hexdigest() == before


def test_page_has_the_overview_and_filters_and_builds_text_safely():
    with open_store(STORE, readonly=True) as db:
        html = view.render(db)
    script = html.split('<script id="data"', 1)[1]
    for piece in ('id="tab-overview"', "function overview()", "function filters()", "matches(f)"):
        assert piece in html, piece
    # Page text is built with createTextNode and textContent only, never as HTML.
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script
