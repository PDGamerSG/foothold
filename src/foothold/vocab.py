"""One table of hop wording and layers, shared by the terminal, the viewer and SARIF."""

from __future__ import annotations

# Which layer of the attack surface each node label belongs to.
LAYER_OF: dict[str, str] = {
    "Identity": "identity",
    "Credential": "identity",
    "Agent": "agent",
    "McpServer": "agent",
    "Job": "ci",
    "Principal": "cloud",
    "Resource": "data",
}

# Left-to-right order of the layers, from a foothold to a crown jewel.
LAYER_ORDER: tuple[str, ...] = ("identity", "agent", "ci", "cloud", "data")

# Wording of each attack relationship, per surface.
VIEW_VERB: dict[str, str] = {
    "HOLDS": "holds",
    "AUTHENTICATES_AS": "signs in as",
    "CAN_RUN_CODE_IN": "runs code in",
    "RUNS_ON": "runs on",
    "ASSUMES_VIA_OIDC": "assumes through OIDC",
    "CAN_ASSUME": "can assume",
    "CAN_ESCALATE_TO": "escalates to",
    "ALLOWED": "is allowed on",
    "CAN_INSTRUCT": "can instruct",
    "RUNS_IN": "runs in",
    "CONNECTS_TO": "starts",
}

SARIF_VERB: dict[str, str] = dict(VIEW_VERB)

CLI_VERB: dict[str, str] = {
    "HOLDS": "holds",
    "AUTHENTICATES_AS": "signs in as",
    "CAN_RUN_CODE_IN": "runs code in",
    "RUNS_ON": "runs on",
    "ASSUMES_VIA_OIDC": "assumes via OIDC",
    "CAN_ASSUME": "can assume",
    "CAN_ESCALATE_TO": "escalates to",
    "ALLOWED": "can read",
    "CAN_INSTRUCT": "can instruct",
    "RUNS_IN": "runs in",
    "CONNECTS_TO": "starts",
}


def verb(table: dict[str, str], rel: str) -> str:
    """The wording for rel in table, or the type name as plain words."""
    return table.get(rel, rel.lower().replace("_", " "))
