"""`foothold mcp`: an MCP server with Foothold's own security tools.

The server keeps one scan store open read-only for its whole life, on one thread (Relate
connections are thread-affine), and serves over stdio, or over streamable HTTP inside
`foothold api`. Every tool only reads. `check_edit` and `check_patch` are offered when
the server knows the input folder the store was scanned from; they scan temporary
copies, never the inputs, one check at a time and off the event loop.

Needs the optional `mcp` package (`uv sync --extra mcp`).
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable
from pathlib import Path
from typing import Any

from foothold import mcp_tools
from foothold.worker import StoreWorker

INSTRUCTIONS = (
    "Foothold attack-path tools over one scan store. A finding is a route from a foothold "
    "(a laptop, an outside contributor, a package maintainer) to a crown-jewel resource; "
    "every hop cites the file and line it comes from. Start with list_paths, then "
    "explain_path for evidence and tested_fixes for verified fixes. All tools are read-only."
)


def _answer(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Report a bad argument (unknown finding, ambiguous name, bad path, refused query) to
    the client in words. The MCP SDK hides the message of any other exception."""
    from mcp.server.mcpserver.exceptions import ToolError

    @functools.wraps(fn)
    async def call(*args: Any, **kwargs: Any) -> Any:
        try:
            return await fn(*args, **kwargs)
        except (ValueError, LookupError, RuntimeError) as exc:
            raise ToolError(str(exc)) from exc

    return call


def _relative(file_path: str) -> str:
    rel = Path(file_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("file_path must be a path relative to the input folder")
    return file_path


def build(
    store: str | Path,
    input_dir: str | Path | None = None,
    *,
    worker: StoreWorker | None = None,
    cypher: bool = True,
    remote: bool = False,
    checks: asyncio.Semaphore | None = None,
):
    """The server object. Returns (server, close).

    worker: an open StoreWorker to share (the caller closes it); otherwise one is opened
    on `store`. cypher=False leaves out run_cypher, whose query is not bounded. remote=True
    only accepts file paths relative to the input folder. checks bounds how many edit and
    patch checks run at once (one by default).
    """
    from mcp.server import MCPServer
    from mcp.types import ToolAnnotations
    from starlette.concurrency import run_in_threadpool

    own = worker is None
    worker = worker or StoreWorker(store)
    limit = checks or asyncio.Semaphore(1)
    server = MCPServer("foothold", instructions=INSTRUCTIONS)
    ro = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

    def tool(fn: Callable[..., Any]) -> Callable[..., Any]:
        return server.tool(annotations=ro)(_answer(fn))

    async def off_loop(fn: Callable[..., Any], *args: Any) -> Any:
        async with limit:
            return await run_in_threadpool(fn, *args)

    @tool
    async def list_paths(to: str = "") -> list[dict]:
        """Read-only. List attack paths (one per foothold and crown jewel), optionally only
        those whose crown-jewel ARN contains `to`."""
        return await worker.call(mcp_tools.list_paths, to)

    @tool
    async def explain_path(finding_id: str) -> dict:
        """Read-only. Every hop of one finding with the file, line and text behind it."""
        return await worker.call(mcp_tools.explain_path, finding_id)

    @tool
    async def choke_points(limit: int = 10) -> list[dict]:
        """Read-only. Nodes that the most routes from a foothold to a crown jewel pass
        through: the best places to cut."""
        return await worker.call(mcp_tools.choke_points, limit)

    @tool
    async def blast_radius(node: str) -> dict:
        """Read-only. Everything one identity, credential, job or role reaches, by key or
        name (for example sam-github or gha-preview)."""
        return await worker.call(mcp_tools.blast_radius, node)

    @tool
    async def who_can_reach(jewel: str) -> dict:
        """Read-only. Every identity, credential, job and role with a route to one crown
        jewel, by name or ARN."""
        return await worker.call(mcp_tools.who_can_reach, jewel)

    @tool
    async def tested_fixes(finding_id: str) -> list[dict]:
        """Read-only. Fixes tested against one finding by editing a copy of the inputs and
        scanning again: status, findings closed, intended flows broken, and the patch."""
        return await worker.call(mcp_tools.tested_fixes, finding_id)

    @tool
    async def check_policies(only: str = "") -> dict:
        """Read-only. Run Foothold's guardrail policies (each one Cypher query whose rows
        are violations) on the scan: pass or fail, the violating rows with file and line,
        and the query. `only` runs one policy by id."""
        return await worker.call(mcp_tools.check_policies, only)

    @tool
    async def pulse(category: str = "") -> dict:
        """Read-only. Where what the team said in security calls disagrees with the scan: a
        fix someone called done that a route still passes through, a risk accepted in a call
        with no exception, exceptions close to expiry, routes nobody discussed. Each risk
        quotes the call and cites file and line. Needs a store from `foothold meetings link`.
        `category` is contradiction, unrecorded_acceptance, expiring or undiscussed."""
        return await worker.call(mcp_tools.pulse, category)

    if cypher:

        @tool
        async def run_cypher(cypher: str) -> list[dict]:
            """Read-only. Rows of a Cypher query on the scan store; writes are refused."""
            return await worker.call(mcp_tools.run_cypher, cypher)

    if input_dir is not None:
        root = Path(input_dir).resolve()

        @tool
        async def check_edit(file_path: str, new_content: str) -> dict:
            """Read-only. Before writing new_content to an input file (an IAM export, a
            workflow, an MCP config), say whether it would open an attack path or break
            an intended flow: decision deny, ask or none, with the reason."""
            if remote:
                file_path = _relative(file_path)
            return await off_loop(mcp_tools.check_edit, root, file_path, new_content)

        @tool
        async def check_patch(patch: str) -> dict:
            """Read-only. Before applying a unified diff to the inputs (paths relative to
            the input folder, a/ and b/ prefixes as git diff writes them), say which attack
            paths it opens or closes and which intended flows it breaks."""
            return await off_loop(mcp_tools.check_patch, root, patch)

    def close() -> None:
        if own:
            worker.close()

    return server, close


def http_app(server, *, max_body: int):
    """The server as a Starlette app answering streamable HTTP at /mcp: stateless, plain
    JSON answers. Host and origin checks belong to the app it is mounted in."""
    from mcp.server.transport_security import TransportSecuritySettings

    return server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        max_request_body_size=max_body,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


def serve(store: str | Path, input_dir: str | Path | None = None) -> None:
    server, close = build(store, input_dir)
    try:
        server.run("stdio")
    finally:
        close()
