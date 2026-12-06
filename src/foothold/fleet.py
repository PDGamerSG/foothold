"""Share aggregate scan results with Neo4j while keeping scan details in Relate."""

from __future__ import annotations

import os
from contextlib import contextmanager

import relate

from foothold.store import query


class FleetError(ValueError):
    pass


def summarize(db: relate.Database, project: str, revision: str) -> dict[str, str | int]:
    project, revision = project.strip(), revision.strip()
    if not project or not revision:
        raise FleetError("Project and revision must both have a value.")
    if not query(db, "MATCH (s:Scan {key: 'scan'}) RETURN count(s) AS total")[0]["total"]:
        raise FleetError("The store contains no Foothold scan.")

    findings = {
        row["verdict"]: row["total"]
        for row in query(db, "MATCH (f:Finding) RETURN f.verdict AS verdict, count(*) AS total")
    }
    flows = {
        row["verdict"]: row["total"]
        for row in query(
            db, "MATCH (f:IntendedFlow) RETURN f.verdict AS verdict, count(*) AS total"
        )
    }
    fixed = query(
        db,
        "MATCH (x:Fix)-[:TESTED]->(f:Finding) WHERE x.status = 'accepted' "
        "RETURN count(DISTINCT f) AS total",
    )[0]["total"]

    return {
        "project": project,
        "revision": revision,
        "reachable_findings": findings.get("reachable", 0),
        "unknown_findings": findings.get("unknown", 0),
        "findings_with_accepted_fixes": fixed,
        "passing_flows": flows.get("reachable", 0),
        "unknown_flows": flows.get("unknown", 0),
        "broken_flows": flows.get("unreachable", 0),
    }


@contextmanager
def _connect():
    keys = ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD")
    missing = [key for key in keys if not os.environ.get(key)]
    if missing:
        raise FleetError(f"Set {', '.join(missing)} to connect to Neo4j.")
    try:
        from neo4j import GraphDatabase
        from neo4j.exceptions import DriverError, Neo4jError
    except ImportError:
        raise FleetError("Install the fleet extra with `uv sync --extra fleet`.") from None

    uri, username, password = (os.environ[key] for key in keys)
    database = os.environ.get("NEO4J_DATABASE") or "neo4j"
    try:
        with GraphDatabase.driver(
            uri,
            auth=(username, password),
            connection_timeout=5,
            connection_acquisition_timeout=15,
            max_transaction_retry_time=8,
        ) as driver:
            yield driver, database
    except (DriverError, Neo4jError, ValueError) as exc:
        # Exception messages from the driver or server may contain connection settings,
        # so only the error class and Neo4j's status code are shown.
        code = getattr(exc, "code", None)
        kind = f"{type(exc).__name__}, {code}" if code else type(exc).__name__
        raise FleetError(f"Neo4j request failed ({kind}). {_hint(code)}") from None


def _hint(code: str | None) -> str:
    if code and code.startswith("Neo.ClientError.Security."):
        return "Check NEO4J_USERNAME and NEO4J_PASSWORD."
    if code == "Neo.ClientError.Database.DatabaseNotFound":
        return "Set NEO4J_DATABASE to the database name shown for the instance."
    return "Check the connection settings and database permissions."


def initialize() -> None:
    with _connect() as (driver, database):
        driver.execute_query(
            "CREATE CONSTRAINT foothold_project_key IF NOT EXISTS "
            "FOR (p:FootholdProject) REQUIRE p.key IS UNIQUE",
            database_=database,
        )
        driver.execute_query(
            "CREATE CONSTRAINT foothold_snapshot_revision IF NOT EXISTS "
            "FOR (s:FootholdSnapshot) REQUIRE (s.project, s.revision) IS UNIQUE",
            database_=database,
        )


def publish(summary: dict[str, str | int]) -> None:
    with _connect() as (driver, database):
        driver.execute_query(
            "MERGE (p:FootholdProject {key: $summary.project}) "
            "MERGE (s:FootholdSnapshot {project: $summary.project, revision: $summary.revision}) "
            "ON CREATE SET s.published_at = datetime() "
            "SET s += $summary "
            "MERGE (p)-[:HAS_FOOTHOLD_SNAPSHOT]->(s)",
            summary=summary,
            database_=database,
        )


def list_snapshots(project: str | None) -> list[dict]:
    with _connect() as (driver, database):
        result = driver.execute_query(
            "MATCH (s:FootholdSnapshot) WHERE $project IS NULL OR s.project = $project "
            "RETURN s { .project, .revision, .reachable_findings, .unknown_findings, "
            ".findings_with_accepted_fixes, .passing_flows, .unknown_flows, .broken_flows, "
            "published_at: toString(s.published_at) } AS snapshot "
            "ORDER BY s.published_at DESC, s.project, s.revision LIMIT 50",
            project=project,
            database_=database,
            routing_="r",
        )
    return [record["snapshot"] for record in result.records]
