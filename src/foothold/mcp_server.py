"""`foothold mcp`: an MCP server with Foothold's own security tools.

The server opens one scan store read-only for its whole life and serves over stdio.
Every tool only reads. `check_edit` is offered when the server is started with the
input folder the store was scanned from; it scans a temporary copy, never the inputs.
Needs the optional `mcp` package (`uv sync --extra mcp`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from foothold import mcp_tools
from foothold.store import open_store

INSTRUCTIONS = (
    "Foothold attack-path tools over one scan store. A finding is a route from a foothold "
    "(a laptop, an outside contributor, a package maintainer) to a crown-jewel resource; "
    "every hop cites the file and line it comes from. Start with list_paths, then "
    "explain_path for evidence and tested_fixes for verified fixes. All tools are read-only."
)


def build(store: str | Path, input_dir: str | Path | None = None):
    """The server object, with the store opened read-only. Returns (server, close)."""
    from mcp.server import MCPServer
    from mcp.types import ToolAnnotations

    # A Relate connection belongs to the thread that opened it. The store tools are
    # async, so they run on the server's event loop, in the thread that calls run().
    ctx = open_store(store, readonly=True)
    db = ctx.__enter__()
    server = MCPServer("foothold", instructions=INSTRUCTIONS)
    ro = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

    def on_db(fn):
        def call(*args: Any):
            return fn(db, *args)

        return call

    @server.tool(annotations=ro)
    async def list_paths(to: str = "") -> list[dict]:
        """Read-only. List attack paths (one per foothold and crown jewel), optionally only
        those whose crown-jewel ARN contains `to`."""
        return on_db(mcp_tools.list_paths)(to)

    @server.tool(annotations=ro)
    async def explain_path(finding_id: str) -> dict:
        """Read-only. Every hop of one finding with the file, line and text behind it."""
        return on_db(mcp_tools.explain_path)(finding_id)

    @server.tool(annotations=ro)
    async def choke_points(limit: int = 10) -> list[dict]:
        """Read-only. Nodes that the most routes from a foothold to a crown jewel pass
        through: the best places to cut."""
        return on_db(mcp_tools.choke_points)(limit)

    @server.tool(annotations=ro)
    async def blast_radius(node: str) -> dict:
        """Read-only. Everything one identity, credential, job or role reaches, by key or
        name (for example sam-github or gha-preview)."""
        return on_db(mcp_tools.blast_radius)(node)

    @server.tool(annotations=ro)
    async def who_can_reach(jewel: str) -> dict:
        """Read-only. Every identity, credential, job and role with a route to one crown
        jewel, by name or ARN."""
        return on_db(mcp_tools.who_can_reach)(jewel)

    @server.tool(annotations=ro)
    async def tested_fixes(finding_id: str) -> list[dict]:
        """Read-only. Fixes tested against one finding by editing a copy of the inputs and
        scanning again: status, findings closed, intended flows broken, and the patch."""
        return on_db(mcp_tools.tested_fixes)(finding_id)

    @server.tool(annotations=ro)
    async def run_cypher(cypher: str) -> list[dict]:
        """Read-only. Rows of a Cypher query on the scan store; writes are refused."""
        return on_db(mcp_tools.run_cypher)(cypher)

    if input_dir is not None:
        root = Path(input_dir).resolve()

        @server.tool(annotations=ro)
        def check_edit(file_path: str, new_content: str) -> dict:  # own stores; any thread
            """Read-only. Before writing new_content to an input file (an IAM export, a
            workflow, an MCP config), say whether it would open an attack path or break
            an intended flow: decision deny, ask or none, with the reason."""
            return mcp_tools.check_edit(root, file_path, new_content)

        @server.tool(annotations=ro)
        def check_patch(patch: str) -> dict:  # own stores; any thread
            """Read-only. Before applying a unified diff to the inputs (paths relative to
            the input folder, a/ and b/ prefixes as git diff writes them), say which attack
            paths it opens or closes and which intended flows it breaks."""
            return mcp_tools.check_patch(root, patch)

    def close() -> None:
        ctx.__exit__(None, None, None)

    return server, close


def serve(store: str | Path, input_dir: str | Path | None = None) -> None:
    server, close = build(store, input_dir)
    try:
        server.run("stdio")
    finally:
        close()
