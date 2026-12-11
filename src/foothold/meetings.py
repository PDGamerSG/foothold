"""Security calls, linked to the graph.

A team decides a lot about access in calls: "the PassRole fix is done", "accept the
changed-files risk for now", "rotate the runner keys next sprint". Those decisions rarely reach
the configuration. This module reads call transcripts (written by `foothold meetings
transcribe` from a recording, or by hand), finds the jobs, roles, credentials, people and
crown jewels each sentence names, and writes them into a copy of a scan's Relate store:

    (:Meeting)<-[:SAID_IN]-(:Utterance)-[:MENTIONS]->(any scanned node)
    (:Utterance)-[:SPOKEN_BY]->(:Identity)
    (:Utterance)-[:CLAIMS_CLOSED]->(node)      a sentence that says a fix is done
    (:Utterance)-[:DISCUSSES]->(:Finding)      a sentence about a route

Pulse (`foothold pulse`) then asks the graph which of those claims the scan contradicts.

Transcript format (JSON): {"title", "date": "YYYY-MM-DD", "language", "attendees": [names],
"audio": optional path, "utterances": [{"speaker", "start": "HH:MM:SS", "text"}]}. Hindi,
English and code-mixed Hinglish are all read: identifiers stay in English in code-mixed speech,
and the claim words are matched in both.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foothold.store import copy_store, open_store, query

# Which scanned nodes a sentence can name, by label, in order of preference when two share a
# word (Priya the person before priya the IAM user).
LINKABLE = [
    "Identity",
    "Credential",
    "Job",
    "Principal",
    "Resource",
    "Agent",
    "McpServer",
    "Action",
    "Finding",
]
# Crown jewels are on every route to them: naming one says which route, not which hop.
NOT_A_HOP = {"Resource"}

CLAIMS = [
    # (claim, pattern). The first that matches wins: "accept" before "fix kar denge".
    (
        "accepted",
        r"\baccept\w*|\brehne do\b|\bchalne do\b|\bexception\b|\brisk le(te)? (hain|lenge)\b",
    ),
    (
        "planned",
        r"\b(kar|kara|hata|band kar|rotate kar|pin kar|fix kar)\s?(denge|dunga|dungi|do|enge|"
        r"na hai|lenge)\b|\bkarenge\b|\bnext sprint\b|\bwill (fix|remove|rotate|pin)\b|\btodo\b",
    ),
    (
        "closed",
        r"\bfix(ed)?\b.*\b(ho gaya|ho gayi|kar diya|kar di|done)\b|\bfixed\b"
        r"|\bhata (diya|di|diye)\b"
        r"|\bremove(d)? kar (diya|di|diye)\b|\bremoved\b|\bband kar (diya|di)\b|\bclosed\b"
        r"|\brotate kar (diya|di|diye)\b|\brotate(d)? kar (diye|diya) hain\b|\brotated\b"
        r"|\bscope kar (diya|di)\b|\bpin kar (diya|di)\b",
    ),
]
_CLAIMS = [(c, re.compile(p, re.I)) for c, p in CLAIMS]


@dataclass
class Utterance:
    id: str
    speaker: str
    start: str
    text: str
    claim: str | None = None
    identity: str | None = None
    mentions: list[dict] = field(default_factory=list)
    discusses: list[str] = field(default_factory=list)
    contradicts: list[str] = field(default_factory=list)
    accepts: list[str] = field(default_factory=list)


@dataclass
class Meeting:
    id: str
    title: str
    date: str
    language: str
    attendees: list[str]
    source: str
    audio: str | None
    utterances: list[Utterance]


def _id(prefix: str, *parts: str) -> str:
    return f"{prefix}-" + hashlib.sha1("\x1f".join(parts).encode()).hexdigest()[:6]


def claim_of(text: str) -> str | None:
    for claim, rx in _CLAIMS:
        if rx.search(text):
            return claim
    return None


def load(folder: str | Path) -> list[Meeting]:
    """Every transcript in folder (*.json), oldest first."""
    folder = Path(folder)
    out = []
    for path in sorted(folder.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        mid = _id("M", doc["date"], doc["title"])
        utts = [
            Utterance(
                id=_id("U", mid, str(i), u["text"]),
                speaker=u["speaker"],
                start=u.get("start", ""),
                text=u["text"].strip(),
                claim=claim_of(u["text"]),
            )
            for i, u in enumerate(doc.get("utterances", []))
            if u.get("text", "").strip()
        ]
        out.append(
            Meeting(
                id=mid,
                title=doc["title"],
                date=doc["date"],
                language=doc.get("language", ""),
                attendees=list(doc.get("attendees", [])),
                source=path.as_posix(),
                audio=doc.get("audio"),
                utterances=utts,
            )
        )
    return sorted(out, key=lambda m: (m.date, m.title))


# --- Linking ---------------------------------------------------------------------------------


def _aliases(label: str, key: str, name: str | None) -> set[str]:
    """The words a person would use for a node in a call."""
    out: set[str] = set()
    name = name or ""
    if label == "Identity":
        if key == "github:anyone":
            out |= {"any github user", "koi bhi github user", "anyone on github"}
        elif key.startswith("maintainer:"):
            out.add(key.rsplit("/", 1)[-1])  # changed-files, aws-helper
        else:
            out.add(key)
            first = name.split(" (", 1)[0].strip()
            if first:
                out.add(first)
                if "build" in first.lower():
                    out |= {"build box", "build-runner", "self-hosted runner"}
    elif label == "Credential":
        out.add(key)
    elif label == "Job":
        wf = key.rsplit("/", 1)[-1].split("#", 1)[0]  # preview.yml
        out |= {wf, wf.rsplit(".", 1)[0] + " job"}
    elif label == "Principal":
        if "/" in key and len(name) > 3:
            out.add(name)
    elif label == "Resource":
        out.add(name)
        if name.endswith("customer-data"):
            out |= {"customer data", "customer data bucket"}
        if name == "db-password":
            out |= {"database password", "db password"}
    elif label in ("Agent", "McpServer"):
        out.add(name.split(" in ", 1)[0])
    elif label == "Action":
        out.add(key.split("@", 1)[0])
    elif label == "Finding":
        out.add(key)
    return {a for a in out if len(a) >= 3}


def lexicon(db) -> list[tuple[re.Pattern, dict]]:
    """(pattern, node) pairs, longest alias first, one node per alias."""
    seen: dict[str, dict] = {}
    for label in LINKABLE:
        for row in query(db, f"MATCH (n:{label}) RETURN n.key AS key, n.name AS name"):
            name = row["name"] or row["key"]
            if label == "Job":
                name = row["key"].rsplit("/", 1)[-1]  # preview.yml#build
            node = {"key": row["key"], "name": name, "label": label}
            for alias in _aliases(label, row["key"], row["name"]):
                seen.setdefault(alias.lower(), node)
    pairs = sorted(seen.items(), key=lambda kv: -len(kv[0]))
    return [
        (re.compile(r"(?<![\w/-])" + re.escape(alias) + r"(?![\w-])", re.I), node)
        for alias, node in pairs
    ]


def mentions(text: str, lex: list[tuple[re.Pattern, dict]]) -> list[dict]:
    """Nodes a sentence names, in order of first appearance; a longer alias claims its span."""
    taken: list[tuple[int, int]] = []
    hits: list[tuple[int, dict]] = []
    for rx, node in lex:
        for m in rx.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            taken.append((m.start(), m.end()))
            hits.append((m.start(), node))
    out, keys = [], set()
    for _, node in sorted(hits, key=lambda h: h[0]):
        if node["key"] not in keys:
            keys.add(node["key"])
            out.append(node)
    return out


def _routes(db) -> dict[str, dict]:
    rows = query(
        db,
        "MATCH (f:Finding)-[s:STEP]->(n) RETURN f.key AS f, f.verdict AS verdict, "
        "f.jewel AS jewel, n.key AS n",
    )
    out: dict[str, dict] = {}
    for r in rows:
        f = out.setdefault(r["f"], {"verdict": r["verdict"], "jewel": r["jewel"], "steps": set()})
        f["steps"].add(r["n"])
    accepted = {r["f"] for r in query(db, "MATCH ()-[:ACCEPTS]->(f:Finding) RETURN f.key AS f")}
    for k, f in out.items():
        f["accepted"] = k in accepted
    return out


def link(db, meetings: list[Meeting]) -> list[Meeting]:
    """Fill each utterance's mentions, speaker identity, and the findings it discusses,
    contradicts (says closed, still reachable) or accepts."""
    lex = lexicon(db)
    routes = _routes(db)
    for m in meetings:
        for u in m.utterances:
            u.mentions = mentions(u.text, lex)
            who = mentions(u.speaker, lex)
            u.identity = next((n["key"] for n in who if n["label"] == "Identity"), None)
            hops = {n["key"] for n in u.mentions if n["label"] not in NOT_A_HOP}
            jewels = {n["key"] for n in u.mentions if n["label"] == "Resource"}
            named = {n["key"] for n in u.mentions if n["label"] == "Finding"}
            for fid, f in sorted(routes.items()):
                on_route = fid in named or (
                    hops & f["steps"] and (not jewels or f["jewel"] in jewels)
                )
                if not on_route:
                    continue
                u.discusses.append(fid)
                if u.claim == "closed" and f["verdict"] == "reachable":
                    u.contradicts.append(fid)
                if u.claim == "accepted":
                    u.accepts.append(fid)
    return meetings


# --- Store -----------------------------------------------------------------------------------


def write(store: str | Path, meetings: list[Meeting], out: str | Path) -> dict[str, int]:
    """Copy store to out and add the meetings to it. Returns counts."""
    out = Path(out)
    if out.exists():
        out.unlink()
    copy_store(store, out)
    counts = {"meetings": 0, "utterances": 0, "mentions": 0}
    with open_store(out) as db:
        link(db, meetings)
        for m in meetings:
            query(
                db,
                "CREATE (:Meeting {key: $key, title: $title, date: $date, language: $lang, "
                "attendees: $att, source: $src, audio: $audio})",
                {
                    "key": m.id,
                    "title": m.title,
                    "date": m.date,
                    "lang": m.language,
                    "att": m.attendees,
                    "src": m.source,
                    "audio": m.audio or "",
                },
            )
            counts["meetings"] += 1
            for i, u in enumerate(m.utterances):
                query(
                    db,
                    "MATCH (m:Meeting {key: $m}) CREATE (u:Utterance {key: $key, speaker: $sp, "
                    "start: $start, text: $text, claim: $claim, n: $n})-[:SAID_IN]->(m)",
                    {
                        "m": m.id,
                        "key": u.id,
                        "sp": u.speaker,
                        "start": u.start,
                        "text": u.text,
                        "claim": u.claim or "",
                        "n": i,
                    },
                )
                counts["utterances"] += 1
                if u.identity:
                    query(
                        db,
                        "MATCH (u:Utterance {key: $u}), (p:Identity {key: $p}) "
                        "CREATE (u)-[:SPOKEN_BY]->(p)",
                        {"u": u.id, "p": u.identity},
                    )
                for node in u.mentions:
                    query(
                        db,
                        f"MATCH (u:Utterance {{key: $u}}), (n:{node['label']} {{key: $k}}) "
                        "CREATE (u)-[:MENTIONS]->(n)",
                        {"u": u.id, "k": node["key"]},
                    )
                    counts["mentions"] += 1
                    if u.claim == "closed" and node["label"] not in NOT_A_HOP:
                        query(
                            db,
                            f"MATCH (u:Utterance {{key: $u}}), (n:{node['label']} {{key: $k}}) "
                            "CREATE (u)-[:CLAIMS_CLOSED]->(n)",
                            {"u": u.id, "k": node["key"]},
                        )
                for fid in u.discusses:
                    query(
                        db,
                        "MATCH (u:Utterance {key: $u}), (f:Finding {key: $f}) "
                        "CREATE (u)-[:DISCUSSES]->(f)",
                        {"u": u.id, "f": fid},
                    )
    return counts


def as_json(meetings: list[Meeting], store: str) -> dict[str, Any]:
    """The web app's meetings.json."""
    utts = [u for m in meetings for u in m.utterances]
    identities: dict[str, str | None] = {}
    for m in meetings:
        for u in m.utterances:
            identities.setdefault(u.speaker, u.identity)
    return {
        "store": store,
        "summary": {
            "meetings": len(meetings),
            "utterances": len(utts),
            "mentions": sum(len(u.mentions) for u in utts),
            "contradictions": sum(1 for u in utts if u.contradicts),
            "accepted_unrecorded": 0,  # filled by pulse.as_json's caller
        },
        "meetings": [
            {
                "id": m.id,
                "title": m.title,
                "date": m.date,
                "language": m.language,
                "attendees": [{"name": a, "identity": identities.get(a)} for a in m.attendees],
                "source": m.source,
                "audio": m.audio,
                "utterances": [
                    {
                        "id": u.id,
                        "speaker": u.speaker,
                        "identity": u.identity,
                        "start": u.start,
                        "text": u.text,
                        "claim": u.claim,
                        "mentions": u.mentions,
                        "contradicts": u.contradicts,
                        "accepts": u.accepts,
                    }
                    for u in m.utterances
                ],
            }
            for m in meetings
        ],
    }
