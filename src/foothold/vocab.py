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


# MITRE ATT&CK (Enterprise) techniques for hop kinds, names as on attack.mitre.org.
ATTACK_NAMES: dict[str, str] = {
    "T1677": "Poisoned Pipeline Execution",
    "T1195.001": "Compromise Software Dependencies and Development Tools",
    "T1552.001": "Credentials In Files",
    "T1078.004": "Cloud Accounts",
    "T1548.005": "Temporary Elevated Cloud Access",
    "T1098.003": "Additional Cloud Roles",
    "T1530": "Data from Cloud Storage",
    "T1555.006": "Cloud Secrets Management Stores",
}


def _technique_category(technique: str) -> str:
    from foothold.iam.rules import techniques

    if technique.startswith("foothold-iam-"):
        return "policy-version"
    return next((t.category for t in techniques() if t.id == technique), "")


def attack_ids(hop_type: str, discriminator: str, technique: str | None, dst_key: str) -> list[str]:
    """ATT&CK technique IDs for one hop. A hop that depends on a model following
    injected text has none: ATT&CK has no technique for it."""
    if hop_type == "CAN_RUN_CODE_IN":
        if discriminator.startswith("unpinned"):
            return ["T1195.001"]
        if discriminator in ("untrusted-trigger", "untrusted-artifact", "push"):
            return ["T1677"]
        if discriminator.startswith("fork-pr:"):
            return ["T1677"]
        return []
    if hop_type == "HOLDS":
        return ["T1552.001"]
    if hop_type == "AUTHENTICATES_AS":
        return ["T1078.004"]
    if hop_type in ("ASSUMES_VIA_OIDC", "CAN_ASSUME"):
        return ["T1548.005"]
    if hop_type == "CAN_ESCALATE_TO" and technique and technique != "already-admin":
        category = _technique_category(technique)
        if category in ("self-escalation", "policy-version"):
            return ["T1098.003"]
        return ["T1548.005"]
    if hop_type == "ALLOWED":
        if dst_key.startswith("arn:aws:secretsmanager:"):
            return ["T1555.006"]
        if dst_key.startswith("arn:aws:s3:::"):
            return ["T1530"]
    return []


def attack_ids_for(hop) -> list[str]:
    return attack_ids(hop.type, hop.discriminator, hop.technique, hop.dst["key"])
