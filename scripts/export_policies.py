"""Write web/public/data/policies.json: Foothold's built-in guardrail policies, each with its
Cypher and the answer it gives on the committed Acme store.

The dashboard's Guardrails panel runs every policy live on the hosted read-only store and
shows the answer recorded here when the endpoint does not answer.

Run from the repository root:

    uv run python scripts/export_policies.py
"""

from __future__ import annotations

import json
from pathlib import Path

from foothold import policies
from foothold.store import open_store

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "stores" / "acme.rl"
OUT = ROOT / "web" / "public" / "data" / "policies.json"
COLUMNS = ("subject", "target", "detail", "finding")


def build() -> dict:
    with open_store(STORE, readonly=True) as db:
        results = policies.run(db, policies.select([]))
    out = []
    for r in results:
        d = r.as_dict()
        rows = [[v.get(c) for c in COLUMNS] for v in r.violations]
        d["fallback"] = {"columns": list(COLUMNS), "rows": rows}
        d.pop("violations")
        out.append(d)
    return {"store": "stores/acme.rl", "policies": out}


def main() -> None:
    OUT.write_text(json.dumps(build(), indent=1) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
