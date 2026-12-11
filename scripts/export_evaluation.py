"""Write web/public/data/evaluation.json: the measured numbers behind the web app's Evaluation page.

Every figure is measured by this script or read from a committed results file:

- IAM Vulnerable: scans eval/iam-vulnerable and scores it against labels.yml, as
  scripts/run_eval.py does. Earlier runs (the held-out first run, before two bugs were fixed)
  cannot be rerun from today's code, so they come from the results tables in eval/README.md.
- Independent check: the depth-first search of scripts/run_oracle.py on stores/acme.rl.
- Incident replays: scans each folder in fixtures/incidents and tests fixes for its route.
- Fix rehearsal: foothold.rehearse on a temporary copy of stores/acme.rl.
- Flat list against the graph: the Cypher statements the page runs live on the hosted stores,
  run here on stores/acme.rl and stores/repos.rl, so the page has the same answer when the
  hosted store is down; the per-repository warnings come from web/public/data/repos.
- Scale: the table in eval/README.md. scripts/bench_scale.py takes about 40 minutes at
  10,000 principals, so it is not rerun here.

Run from the repository root:

    uv run python scripts/export_evaluation.py
"""

from __future__ import annotations

import importlib.util
import json
import re
import tempfile
from collections import Counter
from pathlib import Path

from foothold.evaluate import load_labels, score
from foothold.fixes.verify import plan_fix
from foothold.queries import MAX_HOPS, A
from foothold.rehearse import CUT, ROUTE_COUNT, rehearse
from foothold.scan import run_scan
from foothold.store import open_store

ROOT = Path(__file__).resolve().parents[1]
ACME = ROOT / "stores" / "acme.rl"
REPOS = ROOT / "stores" / "repos.rl"
IAM = ROOT / "eval" / "iam-vulnerable"
EVAL_README = ROOT / "eval" / "README.md"
INCIDENTS = ROOT / "fixtures" / "incidents"
INCIDENTS_README = ROOT / "eval" / "incidents" / "README.md"
REPO_DATA = ROOT / "web" / "public" / "data" / "repos"
OUT = ROOT / "web" / "public" / "data" / "evaluation.json"

# The foothold each incident replay starts from (the same labels as tests/test_incidents.py).
INCIDENT_FOOTHOLDS = {
    "mutable-action-tag": "maintainer:example-tools/changed-files",
    "stolen-developer-token": "dev-alex",
    "oidc-trust-no-subject": "github:anyone",
    "pwn-request": "github:anyone",
    "ci-agent-injection": "github:anyone",
    "mcp-package-takeover": "maintainer:mcp:@example-mail/mcp-server",
}

# The page runs these same statements live; the answers below are its fallback.
ATTACK_FACTS = (
    f"MATCH ()-[r:{A}]->() RETURN type(r) AS type, count(r) AS facts ORDER BY facts DESC, type"
)
ROUTE_EDGES = (
    f"MATCH p = ACYCLIC (s:Identity {{foothold: true}})-[:{A}]->{{1,{MAX_HOPS}}}"
    "(t:Resource {crown_jewel: true}) "
    "WHERE none(r IN relationships(p) WHERE r.verdict = 'unreachable') "
    "RETURN s.key AS foothold, t.key AS jewel, [r IN relationships(p) | r.id] AS edges, "
    "[r IN relationships(p) | type(r)] AS types, "
    "[n IN nodes(p) | coalesce(n.name, n.key)] AS names "
    "ORDER BY foothold, jewel, size(edges), edges"
)
REPO_ROUTES = (
    "MATCH (f:Finding)-[:REACHES]->(t:Resource) MATCH (f)-[:STARTS_AT]->(i:Identity) "
    "RETURN t.repo AS repo, count(f) AS routes, "
    "count(CASE WHEN i.key = 'github:anyone' THEN 1 END) AS from_anyone "
    "ORDER BY routes DESC, repo"
)


def _answer(store: Path, cypher: str) -> dict:
    with open_store(store, readonly=True) as db:
        r = db.execute(cypher, {})
        columns = list(r.columns)
        rows = [[row[c] for c in columns] for row in r.data]
    return {"cypher": cypher, "columns": columns, "rows": rows}


def _int(text: str) -> int:
    return int(text.replace(",", "").strip())


def _table_after(text: str, heading: str, nth: int = 0) -> list[list[str]]:
    """Body rows of the nth Markdown table after `heading`, as lists of stripped cells."""
    rest = text.split(heading, 1)[1]
    tables, current = [], []
    for line in rest.splitlines():
        if line.startswith("|"):
            current.append(line)
        elif current:
            tables.append(current)
            current = []
            if len(tables) > nth:
                break
        elif line.startswith("## "):
            break
    if current:
        tables.append(current)
    lines = tables[nth][2:]  # skip the header and the --- row
    return [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines]


def _of(text: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d+) of (\d+)", text)
    if not m:
        raise ValueError(f"expected 'n of m', got {text!r}")
    return int(m[1]), int(m[2])


def iam_vulnerable() -> dict:
    labels = load_labels(IAM / "labels.yml")
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "eval.rl"
        run_scan(IAM, store)
        with open_store(store) as db:
            report = score(db, labels)

    def counts(module: bool) -> dict:
        c = report.counts(module)
        return {
            "escalations": sum(v for (e, _), v in c.items() if e == "escalates"),
            "found": c[("escalates", "found")],
            "unknown": c[("escalates", "unknown")],
            "missed": c[("escalates", "missed")],
            "checks": sum(v for (e, _), v in c.items() if e == "none"),
            "clean": c[("none", "clean")],
            "false_alarms": c[("none", "false-alarm")],
        }

    text = EVAL_README.read_text()
    runs = []
    for run, found, unknown, missed, alarms in _table_after(text, "### Results", 0):
        n, of = _of(found)
        runs.append(
            {
                "run": run,
                "found": n,
                "of": of,
                "unknown": _int(unknown),
                "missed": _int(missed),
                "false_alarms": _int(alarms),
            }
        )
    module_runs = [
        {"run": run, "found": _int(found), "unknown": _int(unknown), "missed": _int(missed)}
        for run, _, found, unknown, missed in _table_after(text, "### Results", 1)
    ]
    return {
        "source": labels["source"],
        "default": counts(False),
        "optional": counts(True),
        "runs": runs,
        "module_runs": module_runs,
        "not_found": [
            {"id": s.id, "path": s.path, "module": s.module, "outcome": s.outcome}
            for s in report.scenarios
            if s.outcome not in ("found", "clean")
        ],
    }


def oracle() -> dict:
    spec = importlib.util.spec_from_file_location("run_oracle", ROOT / "scripts" / "run_oracle.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    counts, stored = module.oracle_counts(ACME)
    pairs = sorted(set(counts) | set(stored))
    return {
        "pairs": len(pairs),
        "oracle_routes": sum(counts.values()),
        "foothold_routes": sum(stored.values()),
        "identical": counts == stored,
        "rows": [
            {
                "foothold": s,
                "jewel": t,
                "model_dependent": m,
                "oracle": counts.get((s, t, m), 0),
                "foothold_routes": stored.get((s, t, m), 0),
            }
            for s, t, m in pairs
        ],
    }


def incidents() -> list[dict]:
    titles = {
        k: v.replace("`", "")
        for k, v in re.findall(r"^## ([a-z-]+): (.+)$", INCIDENTS_README.read_text(), re.M)
    }
    out = []
    for folder in sorted(p for p in INCIDENTS.iterdir() if p.is_dir()):
        foothold = INCIDENT_FOOTHOLDS[folder.name]
        with tempfile.TemporaryDirectory() as tmp:
            result = run_scan(folder, Path(tmp) / "scan.rl")
        found = [f for f in result.findings if f.foothold["key"] == foothold]
        row = {
            "id": folder.name,
            "title": titles.get(folder.name, folder.name),
            "foothold": foothold,
            "found": len(found) == 1,
        }
        if found:
            f = found[0]
            plan = plan_fix(folder, f.id)
            row.update(
                verdict=f.verdict,
                route=[f.hops[0].src["name"], *(h.dst["name"] for h in f.hops)],
                hops=len(f.hops),
                evidence_on_every_hop=all(h.evidence for h in f.hops),
                fixes_tested=len(plan.results),
                fixes_accepted=sum(r.status == "accepted" for r in plan.results),
            )
        out.append(row)
    return out


def rehearsal() -> dict:
    results, unchanged = rehearse(ACME)
    keep = (
        "candidate",
        "title",
        "status",
        "cut_names",
        "routes_before",
        "routes_after",
        "graph_closed",
        "rescan_closed",
        "rolled_back",
        "agrees",
        "overclaims",
    )
    return {
        "unchanged": unchanged,
        "cypher": {"cut": CUT, "count": ROUTE_COUNT},
        "fixes": [{k: r.as_dict()[k] for k in keep} for r in results],
    }


def repo_warnings() -> dict:
    index = json.loads((REPO_DATA / "index.json").read_text())
    per_repo, by_check = [], Counter()
    for r in index["repos"]:
        checks = json.loads((REPO_DATA / f"{r['name']}.json").read_text())["checks"]
        by_check.update(c["id"] for c in checks)
        per_repo.append({"repo": r["repo"], "warnings": len(checks)})
    per_repo.sort(key=lambda r: (-r["warnings"], r["repo"]))
    return {
        "repositories": len(index["repos"]),
        "per_repo": per_repo,
        "by_check": dict(by_check.most_common()),
    }


def scale() -> dict:
    text = EVAL_README.read_text()
    section = text.split("## Scale", 1)[1]
    machine = next(
        line for line in section.splitlines() if "cores" in line
    )
    rows = []
    for cells in _table_after(text, "## Scale"):
        principals, nodes, rels, findings, routes, scan_s, store_kb, path_ms, fix_s = cells
        rows.append(
            {
                "principals": _int(principals),
                "nodes": _int(nodes),
                "relationships": _int(rels),
                "findings": _int(findings),
                "routes": _int(routes),
                "scan_s": float(scan_s),
                "store_kb": _int(store_kb),
                "path_query_ms": float(path_ms),
                "fix_one_s": float(fix_s.replace(",", "")),
            }
        )
    return {"machine": machine.rstrip(":").strip(), "rows": rows}


def build() -> dict:
    return {
        "iam_vulnerable": iam_vulnerable(),
        "oracle": oracle(),
        "incidents": incidents(),
        "rehearsal": rehearsal(),
        "flat": {
            "acme": {"facts": _answer(ACME, ATTACK_FACTS), "routes": _answer(ACME, ROUTE_EDGES)},
            "repos": {"routes": _answer(REPOS, REPO_ROUTES), **repo_warnings()},
        },
        "scale": scale(),
    }


def main() -> int:
    data = build()
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
