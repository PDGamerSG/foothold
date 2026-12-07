"""Turn key lists into relationships, so the store answers by traversal.

Scouts record evidence as a list of keys on each relationship, techniques as an ID on
the escalation edge, and fix results as lists on the Fix node. These functions add the
matching relationships after the data is written, so a question such as "which source
file supports the most paths" is one graph pattern instead of a join in Python.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import relate

from foothold import schema

if TYPE_CHECKING:
    from foothold.paths import Finding


def link_evidence(db: relate.Database) -> None:
    """Evidence -> SourceFile, any node -> the Evidence its facts cite, Scan -> SourceFile."""
    db.execute("MATCH (e:Evidence) MERGE (sf:SourceFile {key: e.file}) MERGE (e)-[:IN_FILE]->(sf)")
    db.execute(
        "MATCH (a)-[r]->() WHERE r.evidence IS NOT NULL "
        "UNWIND r.evidence AS k MATCH (e:Evidence {key: k}) "
        "MERGE (a)-[:EVIDENCED_BY {edge: r.id}]->(e)"
    )
    for label in ("IntendedFlow", "Exception"):
        db.execute(
            f"MATCH (i:{label}) WHERE i.evidence IS NOT NULL "
            "MATCH (e:Evidence {key: i.evidence}) MERGE (i)-[:EVIDENCED_BY {edge: ''}]->(e)"
        )
    db.execute(
        "MATCH (r:Resource) WHERE r.jewel_evidence IS NOT NULL "
        "MATCH (e:Evidence {key: r.jewel_evidence}) MERGE (r)-[:EVIDENCED_BY {edge: ''}]->(e)"
    )
    db.execute("MATCH (s:Scan {key: 'scan'}), (sf:SourceFile) MERGE (s)-[:READ]->(sf)")


def link_techniques(db: relate.Database) -> None:
    """Principal -> the escalation Technique it can use."""
    db.execute(
        "MATCH (a:Principal)-[r:CAN_ESCALATE_TO]->() WHERE r.technique IS NOT NULL "
        "MATCH (t:Technique {key: r.technique}) MERGE (a)-[:CAN_USE {edge: r.id}]->(t)"
    )


def link_finding(db: relate.Database, finding: Finding) -> None:
    """Finding -> each node of its best route, the evidence it cites and its techniques."""
    by_label: dict[str, list[dict]] = {}
    nodes = [finding.hops[0].src] + [h.dst for h in finding.hops]
    for order, node in enumerate(nodes):
        hop = finding.hops[order - 1] if order else None
        by_label.setdefault(schema.check_label(node["label"]), []).append(
            {
                "key": node["key"],
                "order": order,
                "edge": hop.id if hop else "",
                "type": hop.type if hop else "",
            }
        )
    for label, steps in by_label.items():
        db.execute(
            f"MATCH (f:Finding {{key: $id}}) UNWIND $steps AS st "
            f"MATCH (n:{label} {{key: st.key}}) "
            "MERGE (f)-[s:STEP {order: st.order}]->(n) SET s.edge = st.edge, s.type = st.type",
            {"id": finding.id, "steps": steps},
        )
    evidence = sorted({k for h in finding.hops for k in h.evidence})
    db.execute(
        "MATCH (f:Finding {key: $id}) UNWIND $keys AS k "
        "MATCH (e:Evidence {key: k}) MERGE (f)-[:CITES]->(e)",
        {"id": finding.id, "keys": evidence},
    )
    techniques = sorted({h.technique for h in finding.hops if h.technique})
    db.execute(
        "MATCH (f:Finding {key: $id}) UNWIND $keys AS k "
        "MATCH (t:Technique {key: k}) MERGE (f)-[:USES_TECHNIQUE]->(t)",
        {"id": finding.id, "keys": techniques},
    )
    db.execute(
        "MATCH (s:Scan {key: 'scan'}), (f:Finding {key: $id}) MERGE (s)-[:OBSERVED]->(f)",
        {"id": finding.id},
    )


def link_fix(
    db: relate.Database, fix_key: str, closed: list[str], broken: list[str], files: list[str]
) -> None:
    """Fix -> the findings it closed, the intended flows it broke and the files it edits."""
    db.execute(
        "MATCH (x:Fix {key: $key}) UNWIND $ids AS id "
        "MATCH (f:Finding {key: id}) MERGE (x)-[:CLOSES]->(f)",
        {"key": fix_key, "ids": closed},
    )
    db.execute(
        "MATCH (x:Fix {key: $key}) UNWIND $ids AS id "
        "MATCH (i:IntendedFlow {key: id}) MERGE (x)-[:BREAKS]->(i)",
        {"key": fix_key, "ids": broken},
    )
    db.execute(
        "MATCH (x:Fix {key: $key}), (s:Scan {key: 'scan'}) UNWIND $files AS p "
        "MERGE (sf:SourceFile {key: p}) MERGE (x)-[:EDITS]->(sf) MERGE (s)-[:READ]->(sf)",
        {"key": fix_key, "files": files},
    )


def patched_files(diff: str) -> list[str]:
    """Paths on the `+++ b/` lines of a unified diff."""
    return sorted({line[6:].strip() for line in diff.splitlines() if line.startswith("+++ b/")})


def link_exceptions(db: relate.Database) -> None:
    """Exception -> the finding it accepts, with the route it was scanned with."""
    db.execute(
        "MATCH (x:Exception) MATCH (f:Finding {key: x.finding}) "
        "MERGE (x)-[a:ACCEPTS]->(f) SET a.signature = f.signature"
    )
