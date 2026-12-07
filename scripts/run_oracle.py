"""An independent check of Foothold's path engine.

Foothold finds paths with one Cypher quantified path pattern inside Relate. This script
reads only the flat list of attack relationships from a store, builds an adjacency list
in Python and enumerates simple paths of at most 12 hops with a depth-first search. It
compares, for every (foothold, crown jewel) pair, the number of routes it finds with
the number Foothold stored (`alternatives + 1`). No Foothold module computes anything
here; only the relationship type names are shared.

    uv run python scripts/run_oracle.py [stores/acme.rl]
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

from foothold import schema
from foothold.store import open_store, query

MAX_HOPS = 12
DEFAULT = Path(__file__).resolve().parents[1] / "stores" / "acme.rl"


def _graph(store: Path):
    with open_store(store, readonly=True) as db:
        edges = query(
            db,
            "MATCH (a)-[r]->(b) WHERE type(r) IN $types "
            "RETURN a.key AS a, labels(a)[0] AS al, b.key AS b, labels(b)[0] AS bl, "
            "type(r) AS t, coalesce(r.verdict, 'reachable') AS v",
            {"types": list(schema.ATTACK_RELATIONSHIPS)},
        )
        starts = query(db, "MATCH (s:Identity {foothold: true}) RETURN s.key AS k")
        jewels = query(db, "MATCH (t:Resource {crown_jewel: true}) RETURN t.key AS k")
        found = query(
            db,
            "MATCH (f:Finding) RETURN f.foothold AS s, f.jewel AS t, f.alternatives AS alt, "
            "coalesce(f.model_dependent, false) AS model",
        )
    adj: dict[tuple[str, str], list] = defaultdict(list)
    for e in edges:
        if e["v"] != "unreachable":
            adj[(e["al"], e["a"])].append(((e["bl"], e["b"]), e["t"]))
    start_nodes = [("Identity", r["k"]) for r in starts]
    jewel_nodes = {("Resource", r["k"]) for r in jewels}
    return adj, start_nodes, jewel_nodes, found


def _simple_paths(adj, start, jewels):
    """(jewel, relationship types) for every simple path of at most MAX_HOPS hops."""
    stack = [(start, [start], [])]
    while stack:
        node, seen, types = stack.pop()
        if node in jewels and types:
            yield node, types
        if len(types) == MAX_HOPS:
            continue
        for nxt, t in adj.get(node, []):
            if nxt not in seen:
                stack.append((nxt, [*seen, nxt], [*types, t]))


def oracle_counts(store: Path = DEFAULT):
    """Routes per (foothold, jewel, model-dependent) from the oracle and from the store."""
    adj, starts, jewels, found = _graph(store)
    counts: dict[tuple[str, str, bool], int] = defaultdict(int)
    for s in starts:
        for jewel, types in _simple_paths(adj, s, jewels):
            model = any(t in schema.MODEL_DEPENDENT for t in types)
            counts[(s[1], jewel[1], model)] += 1
    stored = {(f["s"], f["t"], f["model"]): f["alt"] + 1 for f in found}
    return dict(counts), stored


def main() -> int:
    store = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    counts, stored = oracle_counts(store)
    pairs = sorted(set(counts) | set(stored))
    print("| Foothold | Crown jewel | Model-dependent | Oracle routes | Foothold routes |")
    print("|---|---|---|---:|---:|")
    for s, t, m in pairs:
        print(
            f"| {s} | {t.rsplit(':', 1)[-1]} | {'yes' if m else 'no'} | "
            f"{counts.get((s, t, m), 0)} | {stored.get((s, t, m), 0)} |"
        )
    same = counts == stored
    print(
        f"\n{len(pairs)} pairs, {sum(counts.values())} oracle routes, "
        f"{sum(stored.values())} Foothold routes: {'identical' if same else 'DIFFERENT'}"
    )
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
