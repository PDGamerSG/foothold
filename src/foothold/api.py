"""`foothold api`: a JSON HTTP API over one scan store.

Every endpoint answers from the scan store (and, if given, a history store) opened
read-only for the life of the server, so a client gets the same answers as the CLI
without installing anything and without writing Cypher. The stores never change while
the server runs, so GET responses carry a strong ETag and are cached in memory.

Raw Cypher is not offered here: every endpoint runs a fixed, bounded query. Relate's own
HTTP Query API (`foothold serve --http`) is the place for ad hoc Cypher, with its
per-statement timeout.

Needs the optional `api` extra (`uv sync --extra api`).
"""

from __future__ import annotations

import hashlib
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import relate
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from foothold import __version__, mcp_tools, queries
from foothold.paths import load_findings
from foothold.store import query
from foothold.worker import StoreWorker

PREFIX = "/api/v1"
VERDICTS = ("reachable", "unknown", "unreachable")
_CACHE_SIZE = 512


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


# --- What each endpoint reads: plain functions of an open read-only store ---------------


def scan_summary(db: relate.Database) -> dict:
    """Scan metadata and counts."""
    rows = query(db, "MATCH (s:Scan {key: 'scan'}) RETURN s {.*} AS s")
    meta = {k: v for k, v in (rows[0]["s"] if rows else {}).items() if k != "key"}
    verdicts = {v: 0 for v in VERDICTS}
    for r in query(db, "MATCH (f:Finding) RETURN f.verdict AS v, count(*) AS n"):
        verdicts[r["v"]] = r["n"]
    one = query(
        db,
        "RETURN COUNT { (:Identity {foothold: true}) } AS footholds, "
        "COUNT { (:Resource {crown_jewel: true}) } AS crown_jewels, "
        "COUNT { (:Fix) } AS fixes_tested, COUNT { (:IntendedFlow) } AS intended_flows, "
        "COUNT { (:Plan) } AS plans",
    )[0]
    return {
        **meta,
        "counts": {
            "nodes": db.node_count(),
            "relationships": db.relationship_count(),
            "findings": sum(verdicts.values()),
            "findings_by_verdict": verdicts,
            "footholds": one["footholds"],
            "crown_jewels": one["crown_jewels"],
            "fixes_tested": one["fixes_tested"],
            "intended_flows": one["intended_flows"],
        },
        "has_plan": one["plans"] > 0,
    }


def list_paths(db: relate.Database, to: str = "", verdict: str = "") -> list[dict]:
    rows = mcp_tools.list_paths(db, to)
    return [r for r in rows if not verdict or r["verdict"] == verdict]


def catalog(db: relate.Database) -> list[dict]:
    """Every named query, with a ready-to-run URL that uses values from this store."""
    from urllib.parse import urlencode

    from foothold.view import sample_params

    sample = sample_params(load_findings(db))
    out = []
    for q in queries.CATALOG.values():
        example = {p: sample[p] for p in q.params if p in sample}
        url = f"{PREFIX}/queries/{q.name}"
        if example:
            url += "?" + urlencode(example)
        out.append(
            {
                "name": q.name,
                "question": q.question,
                "cypher": q.cypher,
                "params": list(q.params),
                "example": url if len(example) == len(q.params) else None,
            }
        )
    return out


def named_query(db: relate.Database, name: str, params: dict[str, str]) -> dict:
    q = queries.CATALOG.get(name)
    if q is None:
        raise ApiError(404, "unknown_query", f"no named query {name!r}; see {PREFIX}/queries")
    missing = [p for p in q.params if p not in params]
    if missing:
        raise ApiError(
            400, "missing_parameter", f"query {name} needs parameter(s): {', '.join(missing)}"
        )
    used = {p: params[p] for p in q.params}
    rows = queries.plain(query(db, q.cypher, used))
    return {
        "name": q.name,
        "question": q.question,
        "cypher": q.cypher,
        "params": used,
        "rows": rows,
    }


def plan(db: relate.Database) -> dict:
    from foothold.view import _plan

    found = _plan(db)
    if found is None:
        raise ApiError(404, "no_plan", "this store has no remediation plan (run fix --plan)")
    return found


def graph(db: relate.Database) -> dict:
    from foothold.view import _graph

    return _graph(db, load_findings(db))


def report(db: relate.Database, history_db: relate.Database | None) -> dict:
    from foothold.view import collect

    return collect(db, history_db)


def access_review(db: relate.Database, store: Path, fmt: str) -> tuple[str, Any]:
    from foothold import review

    data = review.access_review(db, store)
    if fmt == "csv":
        return "text/csv; charset=utf-8", review.to_csv(data)
    if fmt == "markdown":
        return "text/markdown; charset=utf-8", review.to_markdown(data)
    return "application/json", data


def history_revisions(hdb: relate.Database) -> dict:
    from foothold import history

    return {"revisions": history.revisions(hdb), "first_seen": history.first_seen(hdb)}


def history_timeline(hdb: relate.Database, finding: str) -> dict:
    from foothold import history

    return {"finding": finding, "events": history.timeline(hdb, finding)}


# --- Endpoint table: routes and the OpenAPI document come from the same list ------------


@dataclass(frozen=True)
class Param:
    name: str
    where: str  # "path" or "query"
    description: str
    required: bool = False
    schema: dict = field(default_factory=lambda: {"type": "string"})


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str  # relative to PREFIX, Starlette syntax
    summary: str
    handler: Callable[[Request, Context], Awaitable[Response | Any]]
    params: tuple[Param, ...] = ()
    body: dict | None = None  # JSON schema of a request body
    cache: bool = True
    produces: tuple[str, ...] = ("application/json",)


@dataclass
class Context:
    worker: StoreWorker
    endpoints: list[Endpoint]
    cache: OrderedDict[str, tuple[bytes, str, str]] = field(default_factory=OrderedDict)


def _int(request: Request, name: str, default: int, lo: int, hi: int) -> int:
    raw = request.query_params.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ApiError(400, "bad_parameter", f"{name} must be an integer") from None
    if not lo <= value <= hi:
        raise ApiError(400, "bad_parameter", f"{name} must be between {lo} and {hi}")
    return value


def _required(request: Request, name: str) -> str:
    value = request.query_params.get(name, "").strip()
    if not value:
        raise ApiError(400, "missing_parameter", f"give ?{name}=")
    return value


async def h_index(request: Request, ctx: Context) -> dict:
    return {
        "name": "foothold",
        "version": __version__,
        "store": {"file": ctx.worker.path.name, "sha256": ctx.worker.sha256},
        "history": (
            {"file": ctx.worker.history_path.name, "sha256": ctx.worker.history_sha256}
            if ctx.worker.history_path
            else None
        ),
        "openapi": f"{PREFIX}/openapi.json",
        "endpoints": [
            {"method": e.method, "path": PREFIX + e.path, "summary": e.summary}
            for e in ctx.endpoints
        ],
    }


async def h_health(request: Request, ctx: Context) -> dict:
    n = await ctx.worker.call(lambda db: query(db, "MATCH (f:Finding) RETURN count(f) AS n"))
    return {"status": "ok", "findings": n[0]["n"], "store_sha256": ctx.worker.sha256}


async def h_openapi(request: Request, ctx: Context) -> dict:
    return openapi(ctx.endpoints)


async def h_scan(request: Request, ctx: Context) -> dict:
    out = await ctx.worker.call(scan_summary)
    return {**out, "store_sha256": ctx.worker.sha256}


async def h_paths(request: Request, ctx: Context) -> dict:
    verdict = request.query_params.get("verdict", "")
    if verdict and verdict not in VERDICTS:
        raise ApiError(400, "bad_parameter", f"verdict must be one of {', '.join(VERDICTS)}")
    rows = await ctx.worker.call(list_paths, request.query_params.get("to", ""), verdict)
    return {"paths": rows, "count": len(rows)}


async def h_path(request: Request, ctx: Context) -> dict:
    return await ctx.worker.call(mcp_tools.explain_path, request.path_params["id"])


async def h_fixes(request: Request, ctx: Context) -> dict:
    fid = request.path_params["id"]
    return {"finding": fid, "fixes": await ctx.worker.call(mcp_tools.tested_fixes, fid)}


async def h_choke(request: Request, ctx: Context) -> dict:
    limit = _int(request, "limit", 10, 1, 100)
    by = request.query_params.get("by", "nodes")
    if by not in ("nodes", "edges"):
        raise ApiError(400, "bad_parameter", "by must be nodes or edges")
    name = "choke-points" if by == "nodes" else "choke-edges"
    rows = await ctx.worker.call(lambda db: queries.run(db, name)[:limit])
    return {"by": by, "rows": rows}


async def h_blast(request: Request, ctx: Context) -> dict:
    return await ctx.worker.call(mcp_tools.blast_radius, _required(request, "node"))


async def h_reach(request: Request, ctx: Context) -> dict:
    return await ctx.worker.call(mcp_tools.who_can_reach, _required(request, "jewel"))


async def h_plan(request: Request, ctx: Context) -> dict:
    return await ctx.worker.call(plan)


async def h_graph(request: Request, ctx: Context) -> dict:
    return await ctx.worker.call(graph)


async def h_report(request: Request, ctx: Context) -> dict:
    return await ctx.worker.call(report, store="both")


async def h_queries(request: Request, ctx: Context) -> dict:
    return {"queries": await ctx.worker.call(catalog)}


async def h_query(request: Request, ctx: Context) -> dict:
    name = request.path_params["name"]
    return await ctx.worker.call(named_query, name, dict(request.query_params))


async def h_access_review(request: Request, ctx: Context) -> Response | dict:
    fmt = request.query_params.get("format", "json")
    if fmt not in ("json", "csv", "markdown"):
        raise ApiError(400, "bad_parameter", "format must be json, csv or markdown")
    media, body = await ctx.worker.call(access_review, ctx.worker.path, fmt)
    if fmt == "json":
        return body
    return Response(body, media_type=media)


def _need_history(ctx: Context) -> None:
    if not ctx.worker.has_history:
        raise ApiError(404, "no_history", "this server was started without a history store")


async def h_history(request: Request, ctx: Context) -> dict:
    _need_history(ctx)
    return await ctx.worker.call(history_revisions, store="history")


async def h_history_finding(request: Request, ctx: Context) -> dict:
    _need_history(ctx)
    return await ctx.worker.call(history_timeline, request.path_params["id"], store="history")


FINDING_ID = Param("id", "path", "finding id, for example F-5b7793", required=True)

ENDPOINTS: list[Endpoint] = [
    Endpoint("GET", "", "This API: version, store hash and every endpoint", h_index),
    Endpoint("GET", "/health", "Liveness: the store answers a query", h_health, cache=False),
    Endpoint("GET", "/openapi.json", "OpenAPI 3.1 description of this API", h_openapi),
    Endpoint("GET", "/scan", "Scan metadata, scope and counts", h_scan),
    Endpoint(
        "GET",
        "/paths",
        "Attack paths: one per foothold and crown jewel, with verdict and route",
        h_paths,
        (
            Param("to", "query", "only paths whose crown-jewel ARN contains this text"),
            Param(
                "verdict",
                "query",
                "only paths with this verdict",
                schema={"type": "string", "enum": list(VERDICTS)},
            ),
        ),
    ),
    Endpoint(
        "GET",
        "/paths/{id}",
        "Every hop of one path with its verdict, technique and file and line evidence",
        h_path,
        (FINDING_ID,),
    ),
    Endpoint(
        "GET",
        "/paths/{id}/fixes",
        "Fixes tested on a copy of the inputs: what each closes and breaks, and its patch",
        h_fixes,
        (FINDING_ID,),
    ),
    Endpoint(
        "GET",
        "/choke-points",
        "Nodes (or single facts) that the most routes pass through",
        h_choke,
        (
            Param("limit", "query", "rows to return (1 to 100)", schema={"type": "integer"}),
            Param(
                "by",
                "query",
                "nodes or edges",
                schema={"type": "string", "enum": ["nodes", "edges"]},
            ),
        ),
    ),
    Endpoint(
        "GET",
        "/blast-radius",
        "Everything one identity, credential, job or role reaches",
        h_blast,
        (Param("node", "query", "key or name, for example sam-github", required=True),),
    ),
    Endpoint(
        "GET",
        "/who-can-reach",
        "Every identity, credential, job and role with a route to one crown jewel",
        h_reach,
        (Param("jewel", "query", "crown jewel name or ARN", required=True),),
    ),
    Endpoint("GET", "/plan", "The verified remediation plan, if the store has one", h_plan),
    Endpoint("GET", "/graph", "Every node and relationship on a route, by layer", h_graph),
    Endpoint(
        "GET",
        "/report",
        "Everything the offline viewer shows, as one JSON document",
        h_report,
    ),
    Endpoint("GET", "/queries", "The named Cypher queries and their parameters", h_queries),
    Endpoint(
        "GET",
        "/queries/{name}",
        "Run one named query; its parameters come from the query string",
        h_query,
        (Param("name", "path", "named query, for example choke-points", required=True),),
    ),
    Endpoint(
        "GET",
        "/access-review",
        "For every crown jewel, everything that can reach it, with route and evidence",
        h_access_review,
        (
            Param(
                "format",
                "query",
                "json, csv or markdown",
                schema={"type": "string", "enum": ["json", "csv", "markdown"]},
            ),
        ),
        produces=("application/json", "text/csv", "text/markdown"),
    ),
    Endpoint("GET", "/history", "Open paths per recorded revision", h_history),
    Endpoint(
        "GET",
        "/history/{id}",
        "When one path was first seen, closed and reopened",
        h_history_finding,
        (FINDING_ID,),
    ),
]


def openapi(endpoints: Sequence[Endpoint]) -> dict:
    error = {"$ref": "#/components/schemas/Error"}
    paths: dict[str, dict] = {}
    for e in endpoints:
        op: dict[str, Any] = {
            "summary": e.summary,
            "operationId": (e.method.lower() + (e.path or "/index"))
            .replace("/", "_")
            .replace("{", "")
            .replace("}", "")
            .replace("-", "_")
            .replace(".", "_"),
            "responses": {
                "200": {"description": "OK", "content": {m: {} for m in e.produces}},
                "4XX": {
                    "description": "Bad request or not found",
                    "content": {"application/json": {"schema": error}},
                },
            },
        }
        if e.params:
            op["parameters"] = [
                {
                    "name": p.name,
                    "in": p.where,
                    "description": p.description,
                    "required": p.required or p.where == "path",
                    "schema": p.schema,
                }
                for p in e.params
            ]
        if e.body:
            op["requestBody"] = {
                "required": True,
                "content": {"application/json": {"schema": e.body}},
            }
        paths.setdefault(PREFIX + e.path, {})[e.method.lower()] = op
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Foothold API",
            "version": __version__,
            "description": (
                "Attack paths across developer identities, GitHub Actions and AWS IAM, "
                "answered from one read-only Foothold scan store."
            ),
        },
        "paths": paths,
        "components": {
            "schemas": {
                "Error": {
                    "type": "object",
                    "properties": {
                        "error": {
                            "type": "object",
                            "properties": {
                                "code": {"type": "string"},
                                "message": {"type": "string"},
                            },
                        }
                    },
                }
            }
        },
    }


# --- App ------------------------------------------------------------------------------


def _etag(ctx: Context, request: Request) -> str:
    seed = f"{ctx.worker.sha256}:{ctx.worker.history_sha256}:{__version__}:{request.url.path}?"
    seed += "&".join(f"{k}={v}" for k, v in sorted(request.query_params.multi_items()))
    return '"' + hashlib.sha256(seed.encode()).hexdigest()[:32] + '"'


def _wrap(endpoint: Endpoint, ctx: Context):
    async def handle(request: Request) -> Response:
        key = _etag(ctx, request) if endpoint.cache and request.method == "GET" else None
        if key and request.headers.get("if-none-match") == key:
            return Response(status_code=304, headers={"ETag": key})
        if key and key in ctx.cache:
            body, media, _ = ctx.cache[key]
            ctx.cache.move_to_end(key)
            return Response(body, media_type=media, headers=_cache_headers(key))
        try:
            out = await endpoint.handler(request, ctx)
        except ApiError as exc:
            return _error(exc.status, exc.code, exc.message)
        except ValueError as exc:  # unknown finding, node or crown jewel
            return _error(404, "not_found", str(exc))
        if isinstance(out, Response):
            response = out
        else:
            response = JSONResponse(out)
        if key and response.status_code == 200:
            ctx.cache[key] = (response.body, response.media_type or "", key)
            while len(ctx.cache) > _CACHE_SIZE:
                ctx.cache.popitem(last=False)
            response.headers.update(_cache_headers(key))
        return response

    return handle


def _cache_headers(etag: str) -> dict[str, str]:
    return {"ETag": etag, "Cache-Control": "public, max-age=300"}


async def _not_found(request: Request, exc: Exception) -> JSONResponse:
    return _error(404, "not_found", f"no endpoint {request.url.path}; see {PREFIX}")


async def _method_not_allowed(request: Request, exc: Exception) -> JSONResponse:
    return _error(405, "method_not_allowed", f"{request.method} is not allowed here")


async def _server_error(request: Request, exc: Exception) -> JSONResponse:
    return _error(500, "internal_error", "the server could not answer this request")


def create_app(
    store: str | Path,
    *,
    history: str | Path | None = None,
    origins: Sequence[str] = (),
) -> Starlette:
    """The API app. Opens the stores read-only now; they close when the app shuts down."""
    worker = StoreWorker(store, history=history)
    ctx = Context(worker, list(ENDPOINTS))
    routes = [
        Route(PREFIX + e.path, _wrap(e, ctx), methods=[e.method], name=e.path or "index")
        for e in ctx.endpoints
    ]
    routes.append(Route(PREFIX + "/", _wrap(ctx.endpoints[0], ctx), methods=["GET"]))

    @asynccontextmanager
    async def lifespan(app: Starlette):
        try:
            yield
        finally:
            worker.close()

    middleware = []
    if origins:
        middleware.append(
            Middleware(
                CORSMiddleware,
                allow_origins=list(origins),
                allow_methods=["GET", "POST"],
                allow_headers=["Content-Type"],
                max_age=600,
            )
        )
    app = Starlette(
        routes=routes,
        middleware=middleware,
        lifespan=lifespan,
        exception_handlers={404: _not_found, 405: _method_not_allowed, 500: _server_error},
    )
    app.state.worker = worker
    return app


def serve(
    store: str | Path,
    *,
    history: str | Path | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    origins: Sequence[str] = (),
) -> None:
    import uvicorn

    app = create_app(store, history=history, origins=origins)
    uvicorn.run(app, host=host, port=port, log_level="info", proxy_headers=True)
