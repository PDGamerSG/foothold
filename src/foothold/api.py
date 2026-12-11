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

import asyncio
import hashlib
import json
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import relate
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from foothold import __version__, gate, mcp_tools, queries, repo_api
from foothold.paths import load_findings
from foothold.store import query
from foothold.worker import StoreWorker

PREFIX = "/api/v1"
VERDICTS = ("reachable", "unknown", "unreachable")
_CACHE_SIZE = 512
MAX_BODY = 256 * 1024  # bytes in a check request
MAX_CHECKS = 1  # checks that scan at once; each scans two copies of the inputs
CHECK_WAIT = 20.0  # seconds a check waits for its turn before the server says it is busy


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
    root: Path | None = None
    mcp_path: str | None = None
    repos: repo_api.RepoService | None = None
    cache: OrderedDict[str, tuple[bytes, str, str]] = field(default_factory=OrderedDict)
    checks: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(MAX_CHECKS))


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
        "mcp": ctx.mcp_path,
        "endpoints": [
            {"method": e.method, "path": PREFIX + _doc_path(e.path), "summary": e.summary}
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


# --- Checks: an edit or a patch, scanned on a copy of the inputs -------------------------


def _need_inputs(ctx: Context) -> Path:
    if ctx.root is None:
        raise ApiError(404, "no_inputs", "this server was started without --input")
    return ctx.root


def _rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root).as_posix()


def _input_path(root: Path, raw: Any) -> Path:
    if not isinstance(raw, str) or not raw.strip():
        raise ApiError(400, "bad_body", "file_path must be a path relative to the input folder")
    rel = Path(raw.strip())
    if rel.is_absolute() or ".." in rel.parts:
        raise ApiError(400, "bad_body", "file_path must be a path relative to the input folder")
    return (root / rel).resolve()


async def _body(request: Request) -> dict:
    size = 0
    chunks = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY:
            raise ApiError(413, "too_large", f"the request body is over {MAX_BODY} bytes")
        chunks.append(chunk)
    try:
        body = json.loads(b"".join(chunks) or b"null")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ApiError(400, "bad_body", "the request body must be a JSON object") from None
    if not isinstance(body, dict):
        raise ApiError(400, "bad_body", "the request body must be a JSON object")
    return body


async def _checked(ctx: Context, fn, *args) -> Any:
    """Run one check in a worker thread, at most MAX_CHECKS at a time."""
    try:
        await asyncio.wait_for(ctx.checks.acquire(), CHECK_WAIT)
    except TimeoutError:
        raise ApiError(503, "busy", "another check is running; try again shortly") from None
    try:
        return await run_in_threadpool(fn, *args)
    finally:
        ctx.checks.release()


def _decision(root: Path, result: gate.GateResult, files: list[Path]) -> dict:
    checked = [p for p in files if gate.is_input(root, p)]
    return {
        **gate.describe(result),
        "files": {
            "checked": [_rel(root, p) for p in checked],
            "ignored": [_rel(root, p) for p in files if p not in checked],
        },
    }


async def h_inputs(request: Request, ctx: Context) -> dict:
    root = _need_inputs(ctx)
    files = await run_in_threadpool(gate.input_files, root)
    return {
        "files": [
            {"path": _rel(root, f), "bytes": f.stat().st_size}
            for f in files
            if f.resolve().is_relative_to(root)
        ]
    }


async def h_input(request: Request, ctx: Context) -> Response:
    root = _need_inputs(ctx)
    path = _input_path(root, request.path_params["path"])
    if not path.is_file() or not gate.is_input(root, path) or not path.is_relative_to(root):
        raise ApiError(404, "not_found", "no input file at that path; see " + PREFIX + "/inputs")
    return Response(path.read_bytes(), media_type="text/plain; charset=utf-8")


def _edit_text(path: Path, body: dict) -> str:
    """The file's text after the edit in body: new_content, or old_string/new_string."""
    if "new_content" in body:
        if not isinstance(body["new_content"], str):
            raise ApiError(400, "bad_body", "new_content must be a string")
        return body["new_content"]
    old, new = body.get("old_string"), body.get("new_string")
    if not isinstance(old, str) or not isinstance(new, str) or not old:
        raise ApiError(400, "bad_body", "give new_content, or old_string and new_string")
    if not path.is_file():
        raise ApiError(404, "not_found", "old_string edits need an existing input file")
    try:
        text = path.read_text(encoding="utf-8")
        return gate.replace_once(text, old, new, every=bool(body.get("replace_all")))
    except gate._CannotApply:
        raise ApiError(
            422, "cannot_apply", "old_string is missing, or not unique without replace_all"
        ) from None


async def h_check_edit(request: Request, ctx: Context) -> dict:
    root = _need_inputs(ctx)
    body = await _body(request)
    path = _input_path(root, body.get("file_path"))
    text = _edit_text(path, body)
    result = await _checked(ctx, gate.check_changes, root, [(path, text)])
    return _decision(root, result, [path])


async def h_check_patch(request: Request, ctx: Context) -> dict:
    root = _need_inputs(ctx)
    body = await _body(request)
    patch = body.get("patch")
    if not isinstance(patch, str) or not patch.strip():
        raise ApiError(400, "bad_body", "patch must be a unified diff")

    def run() -> tuple[gate.GateResult, list[Path]]:
        changes = gate.patch_changes(root, patch)
        return gate.check_changes(root, changes), [p for p, _ in changes]

    try:
        result, files = await _checked(ctx, run)
    except gate.PatchError as exc:
        raise ApiError(422, "cannot_apply", str(exc)) from None
    return _decision(root, result, files)


EDIT_BODY = {
    "type": "object",
    "required": ["file_path"],
    "properties": {
        "file_path": {"type": "string", "description": "path relative to the input folder"},
        "new_content": {"type": "string", "description": "the whole new file"},
        "old_string": {"type": "string", "description": "text to replace (an Edit)"},
        "new_string": {"type": "string"},
        "replace_all": {"type": "boolean"},
    },
}
PATCH_BODY = {
    "type": "object",
    "required": ["patch"],
    "properties": {
        "patch": {
            "type": "string",
            "description": "unified diff with a/ and b/ prefixes, paths relative to the inputs",
        }
    },
}

CHECK_ENDPOINTS: list[Endpoint] = [
    Endpoint("GET", "/inputs", "The input files the scan reads (with --input)", h_inputs),
    Endpoint(
        "GET",
        "/inputs/{path:path}",
        "One input file as it is now (with --input)",
        h_input,
        (Param("path", "path", "path relative to the input folder", required=True),),
        produces=("text/plain",),
    ),
    Endpoint(
        "POST",
        "/check-edit",
        "Would this edit to one input file open a path or break an intended flow?",
        h_check_edit,
        body=EDIT_BODY,
        cache=False,
    ),
    Endpoint(
        "POST",
        "/check-patch",
        "Which paths would this patch open or close, and which flows would it break?",
        h_check_patch,
        body=PATCH_BODY,
        cache=False,
    ),
]


# --- Listen: read text aloud in an Indian language (Sarvam; needs SARVAM_API_KEY) ----------

SPEAK_CACHE: OrderedDict[str, dict] = OrderedDict()
SPEAK_CACHE_SIZE = 64


async def h_speak_languages(request: Request, ctx: Context) -> dict:
    from foothold import sarvam

    return {"languages": sarvam.LANGUAGES, "available": sarvam.api_key() is not None}


async def h_speak(request: Request, ctx: Context) -> dict:
    from foothold import sarvam

    body = await _body(request)
    text, language = body.get("text"), body.get("language", "hi-IN")
    if not isinstance(text, str) or not text.strip():
        raise ApiError(400, "bad_body", "text must be a non-empty string")
    if len(text) > sarvam.SPEAK_MAX:
        raise ApiError(413, "too_long", f"text is over {sarvam.SPEAK_MAX} characters")
    if language not in sarvam.LANGUAGES:
        raise ApiError(
            400, "bad_language", f"language must be one of {', '.join(sarvam.LANGUAGES)}"
        )
    if sarvam.api_key() is None:
        raise ApiError(503, "unavailable", "this server has no Sarvam key")
    key = hashlib.sha256(f"{language}\x1f{text}".encode()).hexdigest()
    if key in SPEAK_CACHE:
        SPEAK_CACHE.move_to_end(key)
        return SPEAK_CACHE[key]
    try:
        out = await _checked(ctx, sarvam.speak, text, language)
    except sarvam.SarvamError as exc:
        raise ApiError(502, "upstream", str(exc)) from None
    except ValueError as exc:
        raise ApiError(400, "bad_body", str(exc)) from None
    SPEAK_CACHE[key] = out
    while len(SPEAK_CACHE) > SPEAK_CACHE_SIZE:
        SPEAK_CACHE.popitem(last=False)
    return out


SPEAK_BODY = {
    "type": "object",
    "required": ["text"],
    "properties": {
        "text": {"type": "string", "maxLength": 2400, "description": "English text to read"},
        "language": {"type": "string", "default": "hi-IN", "description": "for example ta-IN"},
    },
}

SPEAK_ENDPOINTS: list[Endpoint] = [
    Endpoint(
        "GET",
        "/speak/languages",
        "Languages Listen can read in, and whether this server has a Sarvam key",
        h_speak_languages,
        cache=False,
    ),
    Endpoint(
        "POST",
        "/speak",
        "Translate English text and read it aloud (MP3, base64); the audio is not stored",
        h_speak,
        body=SPEAK_BODY,
        cache=False,
    ),
]


# --- Public GitHub repositories (with repo_scan; the only part that uses the network) ----


def _need_repos(ctx: Context) -> repo_api.RepoService:
    if ctx.repos is None:
        raise ApiError(404, "no_repo_scan", "this server was started without repository scans")
    return ctx.repos


async def h_repos(request: Request, ctx: Context) -> dict:
    return {"featured": list(_need_repos(ctx).featured)}


async def h_scan_repo(request: Request, ctx: Context) -> Response | dict:
    service = _need_repos(ctx)
    body = await _body(request)
    repo = repo_api.valid_repo(body.get("repo"))
    if repo is None:
        raise ApiError(400, "bad_repo", "repo must be a public GitHub repository as owner/name")
    hit = service.cached(repo)
    if hit is not None:
        return {**hit, "cached": True}
    client = repo_api.client_key(request.headers, request.client.host if request.client else None)
    wait = service.admit(client)
    if wait:
        response = _error(429, "rate_limited", f"too many repository scans; retry in {wait} s")
        response.headers["Retry-After"] = str(wait)
        return response
    try:
        result = await _checked(ctx, service.scan, repo)
    except ApiError:
        raise
    except Exception as exc:  # RepoScanError from foothold.repo_scan
        code = getattr(exc, "code", None)
        if type(exc).__name__ != "RepoScanError" or code not in repo_api.ERROR_STATUS:
            raise
        status, public = repo_api.ERROR_STATUS[code]
        message = getattr(exc, "message", None) or str(exc)
        raise ApiError(status, public, message) from None
    result = {**result, "repo": repo, "featured": service.is_featured(repo)}
    service.remember(repo, result)
    return {**result, "cached": False}


REPO_BODY = {
    "type": "object",
    "required": ["repo"],
    "properties": {"repo": {"type": "string", "pattern": repo_api.REPO_RE.pattern}},
}

REPO_ENDPOINTS: list[Endpoint] = [
    Endpoint("GET", "/repos", "Repositories this server features for scanning", h_repos),
    Endpoint(
        "POST",
        "/scan-repo",
        "Scan the workflows of one public GitHub repository (rate limited, cached 10 min)",
        h_scan_repo,
        body=REPO_BODY,
        cache=False,
    ),
]


def _doc_path(path: str) -> str:
    """A Starlette path as OpenAPI writes it: {path:path} becomes {path}."""
    return re.sub(r"\{(\w+):\w+\}", r"{\1}", path)


def openapi(endpoints: Sequence[Endpoint]) -> dict:
    error = {"$ref": "#/components/schemas/Error"}
    paths: dict[str, dict] = {}
    for e in endpoints:
        op: dict[str, Any] = {
            "summary": e.summary,
            "operationId": (e.method.lower() + (_doc_path(e.path) or "/index"))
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
        paths.setdefault(PREFIX + _doc_path(e.path), {})[e.method.lower()] = op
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


MCP_MOUNT = "/foothold"  # Foothold's MCP tools answer at /foothold/mcp


def create_app(
    store: str | Path,
    *,
    input_dir: str | Path | None = None,
    history: str | Path | None = None,
    origins: Sequence[str] = (),
    allowed_hosts: Sequence[str] | None = None,
    mcp: bool = True,
    repos: repo_api.RepoService | None = None,
) -> Starlette:
    """The API app. Opens the stores read-only now; they close when the app shuts down.

    input_dir (the folder the store was scanned from) adds the edit and patch checks,
    which scan copies of those inputs; the inputs themselves are never changed.
    origins: browser origins that get CORS headers. allowed_hosts: Host header values
    the app answers (None answers any; a local server should list only its own names,
    so a web page cannot reach it through DNS rebinding). mcp: also serve Foothold's MCP
    tools over streamable HTTP at /foothold/mcp (without run_cypher, whose query is not
    bounded). repos: scan public GitHub repositories at /scan-repo (network access)."""
    root = Path(input_dir).resolve() if input_dir is not None else None
    if root is not None and not root.is_dir():
        raise FileNotFoundError(f"no input folder at {root}")
    worker = StoreWorker(store, history=history)
    endpoints = list(ENDPOINTS) + (CHECK_ENDPOINTS if root is not None else []) + SPEAK_ENDPOINTS
    endpoints += REPO_ENDPOINTS if repos is not None else []
    ctx = Context(worker, endpoints, root, repos=repos)
    routes: list[Route | Mount] = [
        Route(PREFIX + e.path, _wrap(e, ctx), methods=[e.method], name=e.path or "index")
        for e in ctx.endpoints
    ]
    routes.append(Route(PREFIX + "/", _wrap(ctx.endpoints[0], ctx), methods=["GET"]))

    session_manager = None
    if mcp:
        from foothold import mcp_server

        server, _ = mcp_server.build(
            store, root, worker=worker, cypher=False, remote=True, checks=ctx.checks
        )
        routes.append(Mount(MCP_MOUNT, app=mcp_server.http_app(server, max_body=MAX_BODY)))
        session_manager = server.session_manager
        ctx.mcp_path = MCP_MOUNT + "/mcp"

    @asynccontextmanager
    async def lifespan(app: Starlette):
        try:
            if session_manager is not None:
                async with session_manager.run():
                    yield
            else:
                yield
        finally:
            worker.close()

    middleware = []
    if allowed_hosts is not None and "*" not in allowed_hosts:
        middleware.append(Middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts)))
    if origins:
        middleware.append(
            Middleware(
                CORSMiddleware,
                allow_origins=list(origins),
                allow_methods=["GET", "POST"],
                allow_headers=["Content-Type", "Accept", "Mcp-Protocol-Version", "Mcp-Session-Id"],
                expose_headers=["ETag", "Mcp-Session-Id"],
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
    app.state.context = ctx
    return app


LOCAL_HOSTS = ("127.0.0.1", "localhost")


def serve(
    store: str | Path,
    *,
    input_dir: str | Path | None = None,
    history: str | Path | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    origins: Sequence[str] = (),
    allowed_hosts: Sequence[str] = (),
    repos: repo_api.RepoService | None = None,
) -> None:
    import uvicorn

    app = create_app(
        store,
        input_dir=input_dir,
        history=history,
        origins=origins,
        allowed_hosts=[*LOCAL_HOSTS, *allowed_hosts],
        repos=repos,
    )
    uvicorn.run(app, host=host, port=port, log_level="info", proxy_headers=True)
