"""The ``brain usage --by`` tables that read the ledger's rows alone (wi-brain-token-ledger; split out of brain.cost by
wi-brain-engine-debt, batch 7): by part of the sessions (phase, tool, command, skill), by session, by family, by
workflow run, by day and by week. brain.cost.table_of picks the builder of a dimension, adds the item and session
dimensions that read the backlog, and sorts the rows.

Every builder takes ``total``, the window's cost (its shares' denominator), and returns the rows unsorted, but the
time tables, in time order. A family is the sessions under one root of the parent chain (``parent``: child session ->
parent session, brain.usage.link_families)."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from . import usage

TOP = 10   # rows per table (brain usage --top, brain cost audit --top)
SEQ_SESSIONS = 3  # a sequence in this many sessions is a script candidate
SOURCE_DIMS = ("provider", "harness", "account")   # where a session ran (brain.provenance)
PART_DIMS = {"phase": "phases", "tool": "tools", "command": "commands", "skill": "skills"}   # --by -> a row's field
TIME_DIMS = ("day", "week")


def by_part(rows: list[dict], field_: str, total: float) -> list[dict]:
    """A part of the sessions (the rows' ``field_``: phases, tools, commands, skills): each key's cost per session and
    its calls."""
    per: dict[str, list[float]] = {}
    calls: Counter = Counter()
    for r in rows:
        for k, v in (r.get(field_) or {}).items():
            per.setdefault(k, []).append(v.get("cost") or 0.0)
            calls[k] += v.get("calls") or v.get("messages") or 0
    out = []
    for k, xs in per.items():
        q = usage.quantiles(xs)
        out.append({"key": k, "share": q["total"] / total, "unit": "session", **q, "calls": calls[k]})
    return out


def by_session(parent: dict[str, str], rows: list[dict], total: float) -> list[dict]:
    """--by session: one row per session, with its project, class, kind, title, items, peak, budget and parent."""
    return [{"key": r["session_id"][:8], "total": r.get("cost") or 0, "share": (r.get("cost") or 0) / total,
             "project": r["project"], "cls": (r.get("brief") or {}).get("class") or "-",
             "kind": r.get("kind"), "title": r.get("title") or r.get("branch") or "",
             "items": r.get("served") or [], "peak": (r.get("context") or {}).get("peak"),
             "budget": (r.get("brief") or {}).get("budget"), "active_s": r.get("active_s") or 0,
             "parent": parent.get(r["session_id"], "")[:8]} for r in rows]


def root(parent: dict[str, str], sid: str) -> str:
    """The session at the top of ``sid``'s parent chain (a cycle stops the climb)."""
    seen = set()
    while sid in parent and sid not in seen:
        seen.add(sid)
        sid = parent[sid]
    return sid


def by_family(parent: dict[str, str], every: list[dict], rows: list[dict], total: float) -> list[dict]:
    """--by family: the sessions grouped by the root of their parent chain, its title read from ``every`` (the whole
    ledger); ``in_window`` when the root itself is in ``rows``."""
    ids = {r["session_id"] for r in rows}
    fam: dict[str, list[dict]] = {}
    for r in rows:
        fam.setdefault(root(parent, r["session_id"]), []).append(r)
    titles = {r["session_id"]: r.get("title") or r.get("branch") or "" for r in every}
    out = []
    for k, rs in fam.items():
        q = usage.quantiles([r.get("cost") or 0 for r in rs])
        out.append({"key": k[:8], "share": q["total"] / total, "unit": "session", **q,
                    "title": titles.get(k, ""), "in_window": k in ids})
    return out


def _workflow_row(run: str, w: dict, r: dict, total: float) -> dict:
    """One workflow run of the session ``r``: its cost, share, agents, session, phases (costliest first) and output."""
    phases = sorted((w.get("phases") or {}).items(), key=lambda kv: -(kv[1].get("cost") or 0))
    return {"key": run, "total": w.get("cost") or 0.0, "share": (w.get("cost") or 0.0) / total,
            "agents": w.get("agents") or 0, "session": r["session_id"][:8], "project": r["project"],
            "title": r.get("title") or r.get("branch") or "", "start": w.get("start") or "",
            "phases": [[k, v.get("count") or 0, round(v.get("cost") or 0.0, 4)] for k, v in phases],
            "output": w.get("output") or 0}


def by_workflow(rows: list[dict], since: str, until: str, total: float) -> list[dict]:
    """--by workflow: one row per workflow run that has a day in [since, until)."""
    return [_workflow_row(run, w, r, total) for r in rows
            for run, w in ((r.get("agents") or {}).get("workflows") or {}).items() if usage.in_window(w, since, until)]


def week(day: str) -> str:
    """A day's ISO week, as YYYY-Www."""
    y, w, _ = datetime.fromisoformat(day).isocalendar()
    return f"{y}-W{w:02d}"


def by_time(rows: list[dict], dim: str, since: str, until: str, total: float) -> list[dict]:
    """--by day or week: the days of the sessions in [since, until), by bucket, in time order, each with its costliest
    project (``top``)."""
    buckets: dict[str, dict] = {}
    for r in rows:
        for d, v in (r.get("days") or {}).items():
            if (since and d < since) or (until and d >= until):
                continue
            b = buckets.setdefault(d if dim == "day" else week(d), {
                "total": 0.0, "output": 0, "messages": 0, "sessions": set(), "projects": Counter()})
            b["total"] += v.get("cost") or 0
            b["output"] += v.get("output") or 0
            b["messages"] += v.get("messages") or 0
            b["sessions"].add(r["session_id"])
            b["projects"][r["project"]] += v.get("cost") or 0
    out = [{"key": k, "total": round(b["total"], 4), "share": b["total"] / total, "output": b["output"],
            "messages": b["messages"], "sessions": len(b["sessions"]),
            "top": b["projects"].most_common(1)[0][0] if b["projects"] else ""} for k, b in buckets.items()]
    return sorted(out, key=lambda x: x["key"])
