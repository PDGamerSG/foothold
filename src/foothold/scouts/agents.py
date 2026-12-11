"""AI agent layer: coding agents, the MCP servers they start, and what those servers hold.

Inputs are files, never a machine. Repository MCP configurations are read from each
repo in foothold.yml. Agents on developer machines are declared in identities.yml
(`agents:`), with an optional copy of their user-level MCP configuration that has the
secret values removed. Environment values are only matched against declared
credentials; they are never stored, and evidence shows a server's name and command.

Rules:
- AG-001: an MCP server started from a package with no exact version runs whatever
  its maintainer publishes next, with the credentials the server holds.
- AG-003: an agent that reads text anyone can write (a catalogued server) and also
  starts a server that holds a credential can be instructed to use that credential.
  Whether a model follows injected text cannot be decided from files, so this hop is
  always `unknown`.
AG-002 (CI agents an outsider can start) lives with the other workflow rules in
scouts/github.py.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path

from foothold.config import Config, ConfigError
from foothold.model import Evidence, Graph
from foothold.scouts import identities
from foothold.sourcemap import SourceDoc, load, pointer

# Repository files that define MCP servers, the key that holds them, and the product.
REPO_CONFIGS: tuple[tuple[str, str, str], ...] = (
    (".mcp.json", "mcpServers", "claude-code"),
    (".cursor/mcp.json", "mcpServers", "cursor"),
    (".gemini/settings.json", "mcpServers", "gemini-cli"),
    (".kiro/settings/mcp.json", "mcpServers", "kiro"),
    (".amazonq/mcp.json", "mcpServers", "amazon-q"),
    (".vscode/mcp.json", "servers", "vscode"),
)
RUNNERS = {"npx", "bunx", "uvx", "pipx"}
EXACT_VERSION = re.compile(r"^v?\d+(\.\d+)*([-+][0-9A-Za-z.-]+)?$")
INSTRUCT_DETAIL = "reachable if the agent follows injected text"


@dataclass
class Server:
    key: str
    name: str
    file: str  # path relative to the input folder
    pointer: str  # JSON pointer of the server entry
    command: str
    package: str
    pinned: bool
    env: dict[str, str]
    owners: set[str] = field(default_factory=set)  # identities whose agents start it
    url: str = ""
    product: str = ""


@dataclass
class AgentLayer:
    servers: dict[str, Server] = field(default_factory=dict)
    agents: dict[str, list[str]] = field(default_factory=dict)  # agent key -> server keys
    notes: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    docs: dict[str, SourceDoc] = field(default_factory=dict)

    @property
    def agent_servers(self) -> dict[str, list[str]]:
        return self.agents


def _ev(doc: SourceDoc, ptr: str, excerpt: str) -> Evidence:
    return Evidence(doc.path, ptr, excerpt, doc.line(ptr))


def package_of(command: str, args: list[str]) -> tuple[str, bool] | None:
    """(package, pinned) for a server started through a package runner, else None."""
    runner = Path(command).name
    if runner not in RUNNERS:
        return None
    rest = list(args)
    if runner == "pipx":
        if not rest or rest[0] != "run":
            return None
        rest = rest[1:]
    spec = next((a for a in rest if not a.startswith("-")), None)
    if spec is None:
        return None
    if runner in {"uvx", "pipx"} and "==" in spec:
        name, version = spec.split("==", 1)
        return name, bool(EXACT_VERSION.match(version))
    at = spec.rfind("@")
    if at <= 0:
        return spec, False
    name, version = spec[:at], spec[at + 1 :]
    return name, bool(EXACT_VERSION.match(version))


@cache
def _capabilities() -> list[dict]:
    raw = resources.files("foothold.data").joinpath("mcp_capabilities.json").read_text()
    return json.loads(raw)["servers"]


def _catalogued(server: Server, catalogue: list[dict]) -> dict | None:
    for entry in catalogue:
        m = entry["match"]
        if server.package == m or (server.url and m in server.url):
            return entry
    return None


def _servers(doc: SourceDoc, key: str, scope: str, owner: str) -> list[Server]:
    out = []
    block = (doc.data or {}).get(key) or {}
    if not isinstance(block, dict):
        return out
    for name, spec in block.items():
        if not isinstance(spec, dict):
            continue
        command = str(spec.get("command") or "")
        args = [str(a) for a in spec.get("args") or []]
        found = package_of(command, args)
        env = {str(k): str(v) for k, v in (spec.get("env") or {}).items()}
        out.append(
            Server(
                key=f"mcp:{scope}:{owner}:{doc.path}#{name}",
                name=str(name),
                file=doc.path,
                pointer=pointer(key, name),
                command=" ".join([command, *args]).strip(),
                package=found[0] if found else "",
                pinned=bool(found and found[1]),
                env=env,
                url=str(spec.get("url") or spec.get("httpUrl") or ""),
            )
        )
    return out


def _add_server(graph: Graph, layer: AgentLayer, s: Server, doc: SourceDoc, scope: str) -> None:
    layer.servers[s.key] = s
    entry = _catalogued(s, _capabilities())
    known = (
        {
            "reads_untrusted": bool(entry.get("reads_untrusted")),
            "sends_out": bool(entry.get("sends_out")),
        }
        if entry
        else {}
    )
    graph.add_node(
        "McpServer",
        s.key,
        name=s.name,
        transport="http" if s.url and not s.command else "stdio",
        command=s.command or s.url,
        package=s.package,
        pinned=s.pinned,
        scope=scope,
        file=s.file,
        pointer=s.pointer,
        **known,
    )
    if s.package and not s.pinned:
        # AG-001: the package's maintainer runs code in the server on its next start.
        maint = graph.add_node(
            "Identity",
            f"maintainer:mcp:{s.package}",
            name=f"Maintainer of {s.package} (MCP server)",
            kind="third-party",
            foothold=True,
        )
        args_ptr = s.pointer + "/args"
        graph.add_edge(
            "CAN_RUN_CODE_IN",
            maint,
            ("McpServer", s.key),
            evidence=[_ev(doc, args_ptr, f"MCP server {s.name}: {s.command} (no exact version)")],
            discriminator="unpinned-mcp",
            via=f"unpinned MCP server package {s.package}",
        )


def _declared_credentials(cfg: Config) -> list[dict]:
    """Declared credentials with the identity that holds them."""
    doc = identities.load(cfg.root)
    out = []
    for ident in ((doc.data if doc else None) or {}).get("identities") or []:
        for j, cred in enumerate(ident.get("credentials") or []):
            out.append(
                {
                    "identity": ident.get("id"),
                    "id": cred.get("id") or f"{ident.get('id')}-cred-{j}",
                    "kind": cred.get("kind"),
                    "aws_profile": cred.get("aws_profile"),
                    "key_id": cred.get("key_id"),
                }
            )
    return out


def _holds(graph: Graph, layer: AgentLayer, s: Server, doc: SourceDoc, creds: list[dict]) -> None:
    """HOLDS from a server to the declared credentials its environment names."""
    for var, value in sorted(s.env.items()):
        if var == "AWS_PROFILE":
            match = [c for c in creds if c["aws_profile"] == value and c["identity"] in s.owners]
            what = f"AWS profile {value}"
        elif var == "AWS_ACCESS_KEY_ID":
            match = [c for c in creds if c["kind"] == "aws-access-key" and c["key_id"] == value]
            what = "an AWS access key"
        else:
            continue
        if "${" in value:
            layer.notes.append(
                f"MCP server {s.name} in {s.file} takes {var} from the environment; "
                "which credential it holds is not known"
            )
            continue
        if not match:
            whose = ", ".join(sorted(s.owners)) or "no declared agent"
            layer.notes.append(
                f"MCP server {s.name} in {s.file} uses {what}, which matches no declared "
                f"credential of {whose}"
            )
            continue
        for c in match:
            graph.add_edge(
                "HOLDS",
                ("McpServer", s.key),
                ("Credential", c["id"]),
                evidence=[
                    _ev(doc, s.pointer + "/env/" + var, f"MCP server {s.name} env sets {var}")
                ],
                discriminator=f"env:{var}",
                via=f"env {var}",
                env_var=var,
            )


def scout(cfg: Config, graph: Graph) -> AgentLayer:
    layer = AgentLayer()
    docs: dict[str, SourceDoc] = {}
    repo_servers: dict[str, list[Server]] = {}

    for repo in cfg.repos:
        for rel, key, product in REPO_CONFIGS:
            path = cfg.root / repo.path / rel
            if not path.is_file():
                continue
            doc = load(path, cfg.root)
            docs[doc.path] = doc
            layer.files.append(doc.path)
            found = _servers(doc, key, "repo", repo.full_name)
            for s in found:
                _add_server(graph, layer, s, doc, "repo")
            repo_servers.setdefault(repo.full_name, []).extend(found)
            graph.add_node("Repo", repo.full_name, full_name=repo.full_name)
            for s in found:
                s.product = product

    # Declared agents on developer machines.
    ident_doc = identities.load(cfg.root)
    claimed: set[str] = set()
    for i, ident in enumerate(
        ((ident_doc.data if ident_doc else None) or {}).get("identities") or []
    ):
        for j, agent in enumerate(ident.get("agents") or []):
            aptr = pointer("identities", i, "agents", j)
            if "id" not in agent:
                raise ConfigError(f"identities.yml{aptr}: missing 'id'")
            akey = f"agent:{ident['id']}:{agent['id']}"
            graph.add_node(
                "Agent",
                akey,
                name=agent["id"],
                product=str(agent.get("product") or "unknown"),
                surface="local",
                evidence=f"{ident_doc.path}:{ident_doc.line(aptr)}",
            )
            graph.add_edge(
                "RUNS_AGENT",
                ("Identity", ident["id"]),
                ("Agent", akey),
                evidence=[_ev(ident_doc, aptr, f"{ident['id']} runs agent {agent['id']}")],
            )
            mine: list[Server] = []
            if agent.get("config"):
                path = cfg.root / str(agent["config"])
                if not path.is_file():
                    raise ConfigError(
                        f"identities.yml{aptr}/config: no file {agent['config']} in the input"
                    )
                doc = load(path, cfg.root)
                docs[doc.path] = doc
                layer.files.append(doc.path)
                key = "servers" if "servers" in (doc.data or {}) else "mcpServers"
                for s in _servers(doc, key, "user", ident["id"]):
                    _add_server(graph, layer, s, doc, "user")
                    mine.append(s)
            for repo in agent.get("works_on") or []:
                claimed.add(str(repo))
                mine.extend(repo_servers.get(str(repo), []))
            for s in mine:
                s.owners.add(ident["id"])
                graph.add_edge(
                    "CONNECTS_TO",
                    ("Agent", akey),
                    ("McpServer", s.key),
                    evidence=[
                        _ev(docs[s.file], s.pointer, f"MCP server {s.name}: {s.command}"),
                        _ev(ident_doc, aptr, f"{ident['id']} runs agent {agent['id']}"),
                    ],
                )
            layer.agents[akey] = [s.key for s in mine]

    # Repository configurations nobody declared an agent for.
    for repo, found in repo_servers.items():
        if repo in claimed:
            continue
        for s in found:
            akey = f"agent:repo:{repo}:{s.file}"
            if akey not in layer.agents:
                graph.add_node(
                    "Agent",
                    akey,
                    name=f"{s.product or 'agent'} in {repo}",
                    product=s.product or "unknown",
                    surface="local",
                    evidence=s.file,
                )
                layer.agents[akey] = []
            layer.agents[akey].append(s.key)
            graph.add_edge(
                "CONNECTS_TO",
                ("Agent", akey),
                ("McpServer", s.key),
                evidence=[_ev(docs[s.file], s.pointer, f"MCP server {s.name}: {s.command}")],
            )

    creds = _declared_credentials(cfg)
    for s in layer.servers.values():
        _holds(graph, layer, s, docs[s.file], creds)

    _toxic_flows(graph, layer, docs)
    layer.docs = docs
    return layer


def _toxic_flows(graph: Graph, layer: AgentLayer, docs: dict[str, SourceDoc]) -> None:
    """AG-003: an agent that reads text anyone can write and starts a server with a
    credential. The instruction hop depends on the model, so it is always unknown."""
    catalogue = _capabilities()
    holding = {e.src[1] for e in graph.edges_of("HOLDS") if e.src[0] == "McpServer"}
    for akey, keys in sorted(layer.agents.items()):
        servers = [layer.servers[k] for k in keys]
        with_creds = [s for s in servers if s.key in holding]
        if not with_creds:
            continue
        readers = []
        for s in servers:
            entry = _catalogued(s, catalogue)
            if entry is None:
                note = f"capability of MCP server {s.name} ({s.package or s.url or s.command}) "
                note += "is not known"
                if note not in layer.notes:
                    layer.notes.append(note)
            elif entry.get("reads_untrusted"):
                readers.append((s, entry))
        if not readers:
            continue
        # AG-004: a server that also sends data where outsiders read it completes the lethal
        # trifecta (untrusted text, private data, a way out): what the credential reads can
        # leave without any other access.
        senders = []
        for s in servers:
            entry = _catalogued(s, catalogue)
            if entry and entry.get("sends_out"):
                senders.append((s, entry))
        exfil = "; ".join(f"{s.name} can send {entry['sends_what']}" for s, entry in senders)
        if senders:
            graph.add_node("Agent", akey, lethal_trifecta=True)
        anyone = graph.add_node(
            "Identity", "github:anyone", name="Any GitHub user", kind="external", foothold=True
        )
        graph.add_edge(
            "CAN_INSTRUCT",
            anyone,
            ("Agent", akey),
            verdict="unknown",
            evidence=[
                _ev(docs[s.file], s.pointer, f"MCP server {s.name} reads {entry['what']}")
                for s, entry in readers
            ]
            + [
                _ev(docs[s.file], s.pointer, f"MCP server {s.name} holds a credential")
                for s in with_creds
            ],
            discriminator="toxic-flow",
            detail=INSTRUCT_DETAIL
            + (f"; lethal trifecta: what it reads can leave ({exfil})" if senders else ""),
            via="; ".join(f"{s.name} reads {entry['what']}" for s, entry in readers),
            **({"exfiltration": exfil} if senders else {}),
        )
