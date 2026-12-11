"""Export the committed demo scan as one JSON file for the web app.

Run from the repository root:

    uv run python scripts/export_site_data.py            # writes web/public/data/acme.json

The file holds everything `foothold view` shows (foothold.view.collect), plus
`stats` (numbers the landing page quotes) and `pr_example` (the pull request
diff that scripts/demo_diff.sh reproduces). Stores are opened read-only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from foothold.store import open_store
from foothold.view import collect

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "stores" / "acme.rl"
HISTORY = ROOT / "stores" / "acme-history.rl"
OUT = ROOT / "web" / "public" / "data" / "acme.json"


def _route(side: dict) -> list[str]:
    hops = side.get("hops") or []
    if not hops:
        return [side["foothold"]["name"], side["jewel"]["name"]]
    return [hops[0]["src"]["name"]] + [h["dst"]["name"] for h in hops]


def pr_example(root: Path = ROOT) -> dict:
    """Run scripts/demo_diff.sh --json and keep what the pull request mock shows."""
    env = {**os.environ, "PYTHON": sys.executable, "DO_NOT_TRACK": "1"}
    done = subprocess.run(
        ["bash", "scripts/demo_diff.sh", "--json"],
        cwd=root, env=env, capture_output=True, text=True, check=False,
    )
    if done.returncode not in (0, 1):  # 1 means "paths opened", which is the point
        raise RuntimeError(f"demo_diff.sh failed: {done.stderr.strip()}")
    d = json.loads(done.stdout)
    rows = []
    for kind in ("opened", "changed", "closed"):
        for change in d[kind]:
            side = change["head"] or change["base"]
            rows.append(
                {
                    "kind": kind,
                    "id": change["id"],
                    "foothold": side["foothold"]["name"],
                    "jewel": side["jewel"]["name"],
                    "verdict": side["verdict"],
                    "route": _route(side),
                    "reasons": change.get("reasons") or [],
                }
            )
    return {
        "opened": len(d["opened"]),
        "closed": len(d["closed"]),
        "changed": len(d["changed"]),
        "unchanged": d["unchanged"],
        "broken_flows": d["broken_flows"],
        "rows": rows,
    }


def stats(data: dict) -> dict:
    plan = data.get("plan") or {}
    findings = data["findings"]
    return {
        "routes": len(findings),
        # Every route, not only the best one per (foothold, crown jewel) pair.
        "all_routes": sum(f["alternatives"] + 1 for f in findings),
        "reachable": sum(1 for f in findings if f["verdict"] == "reachable"),
        "unknown": sum(1 for f in findings if f["verdict"] == "unknown"),
        "closed_by_plan": len(plan.get("closed") or []),
        "plan_patches": len(plan.get("steps") or []),
        "lines_changed": plan.get("lines_changed", 0),
        "flows": len(data["flows"]),
        "flows_broken": len(plan.get("broken_flows") or []),
        "nodes": len(data["graph"]["nodes"]),
        "edges": len(data["graph"]["edges"]),
    }


def build() -> dict:
    with open_store(STORE, readonly=True) as db, open_store(HISTORY, readonly=True) as hdb:
        data = collect(db, hdb)
    data["stats"] = stats(data)
    data["pr_example"] = pr_example()
    return data


def dumps(data: dict) -> str:
    return json.dumps(data, default=str, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


MEETINGS = ROOT / "fixtures" / "acme" / "meetings"
MEETINGS_STORE = "stores/acme-meetings.rl"


def build_meetings() -> tuple[dict, dict]:
    """meetings.json and pulse.json, from the Acme store and the Acme call transcripts. Built
    in a temporary copy so the result depends only on committed inputs."""
    import tempfile

    from foothold import meetings, pulse

    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "acme-meetings.rl"
        ms = meetings.load(MEETINGS)
        meetings.write(STORE, ms, store)
        with open_store(store, readonly=True) as db:
            p = pulse.as_json(db, MEETINGS_STORE)
    for m in ms:  # repository-relative paths, whatever the working directory
        m.source = Path(m.source).resolve().relative_to(ROOT).as_posix()
        if m.audio and not (ROOT / "web" / "public" / m.audio.lstrip("/")).is_file():
            m.audio = None  # no recording committed for this call
    m = meetings.as_json(ms, MEETINGS_STORE)
    m["summary"]["accepted_unrecorded"] = p["summary"]["by_category"].get(
        "unrecorded_acceptance", 0
    )
    return m, p


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(dumps(build()), encoding="utf-8")
    print(f"wrote {args.out}")
    meetings_json, pulse_json = build_meetings()
    for name, data in (("meetings.json", meetings_json), ("pulse.json", pulse_json)):
        path = args.out.parent / name
        path.write_text(dumps(data), encoding="utf-8")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
