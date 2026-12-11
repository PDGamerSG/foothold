"""Graph vocabulary. Labels and relationship types are a closed set so they can be
safely formatted into Cypher text."""

from __future__ import annotations

LABELS: frozenset[str] = frozenset(
    {
        "Scan",
        "Identity",
        "Credential",
        "Repo",
        "Workflow",
        "Job",
        "Action",
        "Principal",
        "Policy",
        "Resource",
        "Evidence",
        "Technique",
        "IntendedFlow",
        "Finding",
        "Fix",
        "SourceFile",
        "Plan",
        "Agent",
        "McpServer",
        "Exception",
        # security calls, linked to the graph (stores/acme-meetings.rl)
        "Meeting",
        "Utterance",
    }
)

RELATIONSHIPS: frozenset[str] = frozenset(
    {
        # meetings: never part of an attack route
        "SAID_IN",
        "SPOKEN_BY",
        "MENTIONS",
        "CLAIMS_CLOSED",
        "DISCUSSES",
        # observed facts
        "HOLDS",
        "AUTHENTICATES_AS",
        "CAN_PUSH_TO",
        "HAS_WORKFLOW",
        "HAS_JOB",
        "USES",
        "ASSUMES_VIA_OIDC",
        "MEMBER_OF",
        "ATTACHED",
        "CAN_ASSUME",
        "RUNS_AS",
        "RUNS_ON",
        "ALLOWED",
        # derived attack edges
        "CAN_ESCALATE_TO",
        "CAN_RUN_CODE_IN",
        # intent and results
        "EXPECTS",
        "STARTS_AT",
        "REACHES",
        "TESTED",
        # connected context: evidence, techniques, flows and fix results as relationships
        "IN_FILE",
        "EVIDENCED_BY",
        "CAN_USE",
        "FLOW_FROM",
        "READ",
        "OBSERVED",
        "STEP",
        "CITES",
        "USES_TECHNIQUE",
        "CLOSES",
        "BREAKS",
        "EDITS",
        "INCLUDES",
        # AI agents
        "CAN_INSTRUCT",
        "RUNS_IN",
        "CONNECTS_TO",
        "RUNS_AGENT",
        # accepted risk
        "ACCEPTS",
    }
)

# Relationship types that an attacker can traverse when searching for paths.
ATTACK_RELATIONSHIPS: tuple[str, ...] = (
    "HOLDS",
    "AUTHENTICATES_AS",
    "CAN_RUN_CODE_IN",
    "RUNS_ON",
    "ASSUMES_VIA_OIDC",
    "CAN_ASSUME",
    "CAN_ESCALATE_TO",
    "ALLOWED",
    "CAN_INSTRUCT",
    "RUNS_IN",
    "CONNECTS_TO",
)

# A hop of this type depends on a model following injected text, so it is never
# reachable for certain; a route through it is reported as its own finding.
MODEL_DEPENDENT: frozenset[str] = frozenset({"CAN_INSTRUCT"})

UNIQUE_KEY_LABELS: tuple[str, ...] = tuple(sorted(LABELS))


def check_label(label: str) -> str:
    if label not in LABELS:
        raise ValueError(f"unknown label {label!r}")
    return label


def check_relationship(rel: str) -> str:
    if rel not in RELATIONSHIPS:
        raise ValueError(f"unknown relationship type {rel!r}")
    return rel
