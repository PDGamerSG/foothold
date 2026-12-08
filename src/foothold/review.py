"""Access review: for every crown jewel, who and what can reach it, and how.

`foothold reach <store> --all` writes this as Markdown or CSV, one row per identity,
credential, agent, job or principal that has a route to a crown jewel: its shortest
route (reachable routes before unknown ones), the hop count, the verdict and the file
and line behind the first hop. The header names the store by its SHA-256, the scan
time and the scan scope, so a saved review can be traced back to the exact scan.
"""

from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path

import relate

from foothold.model import combine_verdicts
from foothold.paths import evidence_for
from foothold.queries import MAX_HOPS, A
from foothold.store import query

_RANK = {"reachable": 0, "unknown": 1, "unreachable": 2}
COLUMNS = ["jewel", "kind", "node", "key", "hops", "verdict", "route", "first_hop_evidence"]


def access_review(db: relate.Database, store: str | Path) -> dict:
    scan = query(db, "MATCH (s:Scan {key: 'scan'}) RETURN s {.*} AS s")
    meta = scan[0]["s"] if scan else {}
    jewels = query(
        db,
        "MATCH (t:Resource {crown_jewel: true}) RETURN t.key AS key, "
        "coalesce(t.name, t.key) AS name ORDER BY name",
    )
    routes = []
    for j in jewels:
        routes += query(
            db,
            f"MATCH (t:Resource {{key: $jewel}}) MATCH p = ACYCLIC (n)-[:{A}]->{{1,{MAX_HOPS}}}(t) "
            "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') "
            "RETURN t.key AS jewel, n.key AS key, labels(n)[0] AS kind, "
            "coalesce(n.name, n.key) AS name, [x IN nodes(p) | coalesce(x.name, x.key)] AS route, "
            "[r IN relationships(p) | coalesce(r.verdict, 'reachable')] AS verdicts, "
            "relationships(p)[0].evidence AS first",
            {"jewel": j["key"]},
        )
    best: dict[tuple[str, str], dict] = {}
    for r in routes:
        verdict = combine_verdicts(*r["verdicts"])
        cand = {**r, "verdict": verdict, "hops": len(r["verdicts"])}
        k = (r["jewel"], r["key"])
        old = best.get(k)
        if old is None or (_RANK[verdict], cand["hops"], cand["route"]) < (
            _RANK[old["verdict"]],
            old["hops"],
            old["route"],
        ):
            best[k] = cand
    keys = sorted({e for r in best.values() for e in (r["first"] or [])})
    evidence = evidence_for(db, keys)
    out = []
    for j in jewels:
        rows = []
        for (jewel, _), r in best.items():
            if jewel != j["key"]:
                continue
            first = [evidence[e] for e in r["first"] or [] if e in evidence]
            with_line = [e for e in first if e.get("line")]
            ev = (with_line or first or [None])[0]
            rows.append(
                {
                    "jewel": j["key"],
                    "kind": r["kind"],
                    "node": r["name"],
                    "key": r["key"],
                    "hops": r["hops"],
                    "verdict": r["verdict"],
                    "route": " > ".join(r["route"]),
                    "first_hop_evidence": f"{ev['file']}:{ev['line']}" if ev else "",
                }
            )
        rows.sort(key=lambda x: (x["kind"], x["hops"], x["node"]))
        out.append({"key": j["key"], "name": j["name"], "rows": rows})
    return {
        "store": str(store),
        "store_sha256": hashlib.sha256(Path(store).read_bytes()).hexdigest(),
        "scanned_at": meta.get("scanned_at", ""),
        "scope": list(meta.get("scope") or []),
        "jewels": out,
    }


def to_markdown(review: dict) -> str:
    lines = [
        "# Access review",
        "",
        f"- Store: `{review['store']}`, SHA-256 `{review['store_sha256']}`",
        f"- Scanned at: {review['scanned_at']}",
        "- Scan scope:",
        *[f"  - {entry}" for entry in review["scope"]],
        "",
        "Every identity, credential, agent, job and principal with a route to each crown "
        "jewel, with its shortest route and the file and line behind the first hop.",
        "",
    ]
    for j in review["jewels"]:
        lines += [f"## {j['name']}", "", f"`{j['key']}`: {len(j['rows'])} with a route.", ""]
        lines += [
            "| Kind | Name | Hops | Verdict | Route | First hop evidence |",
            "|---|---|---:|---|---|---|",
        ]
        for r in j["rows"]:
            name = r["node"].replace("|", "/")
            route = r["route"].replace("|", "/")
            lines.append(
                f"| {r['kind']} | {name} | {r['hops']} | {r['verdict']} | {route} | "
                f"`{r['first_hop_evidence']}` |"
            )
        lines.append("")
    return "\n".join(lines)


def to_csv(review: dict) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for j in review["jewels"]:
        writer.writerows(j["rows"])
    return buf.getvalue()
