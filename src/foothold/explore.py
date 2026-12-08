"""A page that runs Cypher against a hosted, read-only `relate serve` endpoint.

The page holds the named queries (with parameter values from this store's first
finding) and calls the endpoint's HTTP Query API from the browser. The endpoint is the
one in deploy/query: the committed Acme store, read-only, no credential, 10 seconds and
12 hops per statement.
"""

from __future__ import annotations

import json
import re
from importlib import resources
from urllib.parse import urlsplit

import relate

from foothold import queries
from foothold.paths import load_findings
from foothold.view import sample_params

DEFAULT_QUERY = "choke-points"


def origin(endpoint: str) -> str:
    """scheme://host[:port] of an endpoint URL. ValueError for anything else."""
    parts = urlsplit(endpoint)
    host_ok = re.fullmatch(r"([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(:\d{1,5})?", parts.netloc)
    if parts.scheme not in ("http", "https") or not host_ok or parts.query or parts.fragment:
        raise ValueError(f"expected an http(s) URL with a plain host, got {endpoint!r}")
    if parts.path not in ("", "/"):
        raise ValueError(f"expected the server's base URL with no path, got {endpoint!r}")
    return f"{parts.scheme}://{parts.netloc}"


def payload(db: relate.Database, endpoint: str, viewer: str | None = None) -> dict:
    base = origin(endpoint)
    sample = sample_params(load_findings(db))
    named = []
    for q in queries.CATALOG.values():
        if any(p not in sample for p in q.params):
            continue
        named.append(
            {
                "name": q.name,
                "question": q.question,
                "cypher": q.cypher,
                "params": {p: sample[p] for p in q.params},
            }
        )
    return {
        "endpoint": base,
        "query_url": base + "/db/neo4j/query/v2",
        "mcp_url": base + "/mcp",
        "queries": named,
        "default": DEFAULT_QUERY,
        "viewer": viewer,
    }


def render(db: relate.Database, endpoint: str, viewer: str | None = None) -> str:
    data = payload(db, endpoint, viewer)
    blob = json.dumps(data, sort_keys=True).replace("</", "<\\/")
    template = resources.files("foothold.data").joinpath("explore.html").read_text()
    head, tail = template.split("/*__DATA__*/null")
    # The origin is checked above: scheme and host only, so it is safe in the CSP.
    return head.replace("__CONNECT__", data["endpoint"]) + blob + tail
