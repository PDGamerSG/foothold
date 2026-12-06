"""Render published fleet summaries as one static HTML page.

The input is what `foothold fleet list` returns: one dict per snapshot, newest first.
The page needs no server and no script, so it can be built once (for example on
Render, with read-only Neo4j credentials at build time) and served as a static file.
"""

from __future__ import annotations

from collections import defaultdict
from html import escape

COUNTS = (
    ("reachable_findings", "Reachable paths", "bad"),
    ("unknown_findings", "Unknown paths", "warn"),
    ("findings_with_accepted_fixes", "Paths with a tested fix", "good"),
    ("passing_flows", "Intended flows kept", "good"),
    ("broken_flows", "Intended flows broken", "bad"),
)

STYLE = """
:root { --bg:#f6f5f2; --panel:#fff; --ink:#1d1c1a; --muted:#6b6862; --line:#e3e0da;
  --bad:#b8322a; --warn:#9a6a00; --good:#23784a;
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
@media (prefers-color-scheme: dark) { :root { --bg:#161615; --panel:#1f1f1d; --ink:#ecebe7;
  --muted:#a29f98; --line:#34332f; --bad:#f07a6f; --warn:#e0b44a; --good:#5cc28a; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 var(--sans); }
.wrap { max-width:1080px; margin:0 auto; padding:0 24px; }
header { background:var(--panel); border-bottom:1px solid var(--line); padding:18px 0 14px; }
.brand { font-weight:700; font-size:18px; }
.meta { color:var(--muted); font-size:13px; }
section { background:var(--panel); border:1px solid var(--line); border-radius:10px;
  padding:18px 20px; margin:24px 0; }
h2 { margin:0 0 4px; font-size:17px; }
.stats { display:flex; gap:28px; flex-wrap:wrap; margin:14px 0; }
.stat b { display:block; font-size:24px; font-variant-numeric:tabular-nums; line-height:1.2; }
.stat span { color:var(--muted); font-size:13px; }
.bad { color:var(--bad); } .warn { color:var(--warn); } .good { color:var(--good); }
table { width:100%; border-collapse:collapse; font-size:13px; }
th, td { text-align:right; padding:6px 8px; border-top:1px solid var(--line);
  font-variant-numeric:tabular-nums; }
th:first-child, td:first-child, th:last-child, td:last-child { text-align:left; }
th { color:var(--muted); font-weight:600; }
code { font-family:var(--mono); font-size:12px; }
.trend { margin:8px 0 4px; }
.trend svg { width:100%; height:64px; display:block; }
.legend { color:var(--muted); font-size:12px; }
.empty { color:var(--muted); }
footer { color:var(--muted); font-size:12px; padding:8px 0 48px; }
a { color:inherit; }
"""


def _trend(rows: list[dict]) -> str:
    """Reachable paths (red) and paths with a tested fix (green), oldest to newest."""
    if len(rows) < 2:
        return ""
    width, height, pad = 600, 64, 6
    keys = ("reachable_findings", "findings_with_accepted_fixes")
    top = max(max((r.get(k) or 0) for r in rows for k in keys), 1)
    step = (width - 2 * pad) / (len(rows) - 1)

    def line(key: str, color: str) -> str:
        span = height - 2 * pad
        pts = " ".join(
            f"{pad + i * step:.1f},{height - pad - (r.get(key) or 0) / top * span:.1f}"
            for i, r in enumerate(rows)
        )
        return (
            f'<polyline points="{pts}" fill="none" stroke="var(--{color})" '
            'stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>'
        )

    return (
        '<div class="trend">'
        f'<svg viewBox="0 0 {width} {height}" preserveAspectRatio="none" role="img" '
        'aria-label="Reachable paths and paths with a tested fix, by revision">'
        f"{line('reachable_findings', 'bad')}{line('findings_with_accepted_fixes', 'good')}"
        "</svg>"
        '<div class="legend"><span class="bad">&#9632;</span> reachable paths '
        '<span class="good">&#9632;</span> paths with a tested fix, oldest revision first</div>'
        "</div>"
    )


def _project(name: str, rows: list[dict]) -> str:
    latest = rows[0]
    stats = "".join(
        f'<div class="stat"><b class="{cls if latest.get(key) else ""}">'
        f"{int(latest.get(key) or 0)}</b><span>{escape(label)}</span></div>"
        for key, label, cls in COUNTS
    )
    head = "".join(f"<th>{escape(label)}</th>" for _, label, _ in COUNTS)
    body = "".join(
        "<tr>"
        f"<td><code>{escape(str(r.get('revision', '')))}</code></td>"
        + "".join(f"<td>{int(r.get(key) or 0)}</td>" for key, _, _ in COUNTS)
        + f"<td>{escape(str(r.get('published_at') or '')[:19].replace('T', ' '))}</td>"
        "</tr>"
        for r in rows
    )
    return (
        f"<section><h2>{escape(name)}</h2>"
        f'<div class="meta">Latest revision <code>{escape(str(latest.get("revision", "")))}'
        f"</code>, {len(rows)} published</div>"
        f'<div class="stats">{stats}</div>'
        f"{_trend(list(reversed(rows)))}"
        f"<table><thead><tr><th>Revision</th>{head}<th>Published (UTC)</th></tr></thead>"
        f"<tbody>{body}</tbody></table></section>"
    )


def render(snapshots: list[dict], generated_at: str = "") -> str:
    by_project: dict[str, list[dict]] = defaultdict(list)
    for snap in snapshots:  # newest first, as fleet list returns them
        by_project[str(snap.get("project", ""))].append(snap)
    sections = "".join(_project(p, rows) for p, rows in sorted(by_project.items()))
    if not sections:
        sections = '<section class="empty">No scan summaries have been published yet.</section>'
    when = f" Built {escape(generated_at)}." if generated_at else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>Foothold fleet</title><style>{STYLE}</style></head><body>"
        '<header><div class="wrap"><div class="brand">Foothold fleet</div>'
        '<div class="meta">Aggregate scan counts published to Neo4j with '
        "<code>foothold fleet publish</code>. Evidence, names and patches stay in each "
        f"project's local Relate store.{when}</div></div></header>"
        f'<main class="wrap">{sections}</main>'
        '<footer class="wrap">Each row is one published revision. '
        '<a href="./">Open the Acme scan viewer</a>.</footer>'
        "</body></html>"
    )
