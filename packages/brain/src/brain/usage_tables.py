"""The ``brain usage --by`` tables that read the ledger's rows alone (wi-brain-token-ledger; split out of brain.cost by
wi-brain-engine-debt, batch 7): by part of the sessions (phase, tool, command, skill), by session, by family, by
workflow run, by day and by week. brain.cost.table_of picks the builder of a dimension, adds the item and session
dimensions that read the backlog, and sorts the rows.

Every builder takes ``total``, the window's cost (its shares' denominator), and returns the rows unsorted, but the
time tables, in time order. A family is the sessions under one root of the parent chain (``parent``: child session ->
parent session, brain.usage.link_families); --by tree keeps its levels, each one's own cost apart from its subtree's.

--by wave and --by version (wi-brain-cost-rollup-wave-version) share each session's cost between the waves it served
(:func:`shares`): the waves of its items (brain.waves: the wave that holds each now), else, for a session that served no
item (a coordination, a review), the wave its title names, else its sub-sessions' waves by their cost (those that
served an item first: a coordinator's successor is its sub-session too), else the ones of the session that started it.
An item's whole cost is in the wave that holds it now, whatever wave it was carried from; a coordinator's lot weighs
more than a relay's lots, which its successor's look like; the shares read the sessions of the scope asked. A session's shares add up to one, so a table's rows add up to the window's cost: what no
wave holds (:data:`NO_WAVE`) and what cannot be attributed (:data:`UNKNOWN`) are rows of their own.

A session may have several rows: the ledger's key is a transcript, and one that changed folder has two."""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime

from . import usage

TOP = 10   # rows per table (brain usage --top, brain cost audit --top)
SEQ_SESSIONS = 3  # a sequence in this many sessions is a script candidate
SOURCE_DIMS = ("provider", "harness", "account")   # where a session ran (brain.provenance)
PART_DIMS = {"phase": "phases", "tool": "tools", "command": "commands", "skill": "skills"}   # --by -> a row's field
TIME_DIMS = ("day", "week")
WAVE_DIMS = ("wave", "version")
TOKENS = ("input", "output", "cache_read", "cache_write")
NO_WAVE = ("", "(no wave)")          # (project, wave) of an item that no wave holds
UNKNOWN = ("", "(not attributed)")   # of a session with no item, whose wave nothing says
NO_RELEASE = "(waves without a release)"
DROPPED = "(dropped waves)"       # they ship as nothing: their number is another wave's
# a wave a session's title names: its id, or its number after the word (« wave 12 », « vague s12 »)
_WAVE_RE = re.compile(r"\b(wave-[a-z0-9][\w.-]*\w)|\b(?:wave|vague)\s+#?s?(\d{1,3})(?![\w-]|\.\d)", re.I)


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


def _level(rs: list[dict]) -> dict:
    """What one session (its rows) spent itself: its main thread's cost and tokens (``own``) apart from its sub-agents'
    (``agents``); its active time and failed commands, which the ledger counts for both together."""
    cost = sum(r.get("cost") or 0.0 for r in rs)
    main = sum(r["main_cost"] if isinstance(r.get("main_cost"), (int, float)) else r.get("cost") or 0.0 for r in rs)
    own, subs = (Counter({k: sum((r.get(f) or {}).get(k) or 0 for r in rs) for k in TOKENS})
                 for f in ("tokens", "sub_tokens"))
    return {"cost": {"own": main, "agents": cost - main}, "tokens": {"own": own, "agents": subs},
            "active_s": sum(r.get("active_s") or 0 for r in rs), "sessions": 1 if rs else 0,
            "fails": sum((v or {}).get("fails") or 0 for r in rs for v in (r.get("tools") or {}).values())}


def _tree_row(sid: str, r: dict, level: dict, kids: list[dict], total: float) -> dict:
    """A session's row of --by tree: its ``level`` with its children's rows (``kids``) summed at theirs."""
    tokens = {**level["tokens"], "children": sum((sum(k["tokens"].values(), Counter()) for k in kids), Counter())}
    cost = {**level["cost"], "children": sum(k["total"] for k in kids)}
    whole = sum(cost.values())
    return {"key": sid[:8], "session": sid, "title": r.get("title") or r.get("branch") or "",
            "project": r.get("project") or "", "total": whole, "share": whole / total, "cost": cost, "tokens": tokens,
            "active_s": level["active_s"] + sum(k["active_s"] for k in kids),
            "fails": level["fails"] + sum(k["fails"] for k in kids),
            "sessions": level["sessions"] + sum(k["sessions"] for k in kids)}


def by_tree(parent: dict[str, str], every: list[dict], rows: list[dict], total: float) -> list[dict]:
    """--by tree: the sessions in tree order, the costliest first at each level, each with its ``depth``, its ``parent``
    and what its subtree spent, split into its own, its sub-agents' and its children's. A session outside the window
    that started one inside it keeps its place, with nothing of its own (``in_window`` false). The roots' totals, as
    the rows' own and sub-agents' costs, add up to the window's cost; a cycle of the parents is cut."""
    ids: dict[str, list[dict]] = {}
    for r in rows:
        ids.setdefault(r["session_id"], []).append(r)
    known = {r["session_id"]: r for r in every}
    kids: dict[str, list[str]] = {}
    keep: dict[str, None] = {}
    for sid in ids:   # each session and its ancestors
        while sid not in keep:
            keep[sid] = None
            if sid not in parent:
                break
            sid = parent[sid]
    for sid in keep:
        kids.setdefault(parent.get(sid, ""), []).append(sid)
    seen: set[str] = set()

    def walk(sid: str, depth: int, up: str) -> list[dict]:
        seen.add(sid)
        below = [walk(k, depth + 1, sid) for k in kids.get(sid, []) if k not in seen]
        below.sort(key=lambda b: (-b[0]["total"], b[0]["session"]))
        me = _tree_row(sid, known.get(sid) or {}, _level(ids.get(sid, [])), [b[0] for b in below], total)
        return [{**me, "depth": depth, "parent": up, "in_window": sid in ids}, *(x for b in below for x in b)]

    trees = [walk(s, 0, "") for s in kids.get("", [])]
    trees += [walk(root(parent, s), 0, "") for s in keep if s not in seen]   # a cycle: from one of its sessions
    return [x for t in sorted(trees, key=lambda t: (-t[0]["total"], t[0]["session"])) for x in t]


# --- by wave, by version ---

def named_wave(title: str, plans: dict, project: str = "") -> tuple[str, str] | None:
    """(project, wave) a title names, when one project's plan holds it, or its own project's (``project``):
    « Coordinator (wave 12) » -> wave-s12."""
    for m in _WAVE_RE.finditer(str(title or "")):
        ref = m.group(1).lower() if m.group(1) else f"wave-s{int(m.group(2))}"
        hits = [(name, wid) for name, plan in plans.items() for wid in [plan.resolve(ref)] if wid]
        own = [h for h in hits if h[0] == project]
        if len(own or hits) == 1:
            return (own or hits)[0]
    return None


def _normal(weights: Counter) -> dict:
    whole = sum(weights.values())
    return {k: v / whole for k, v in weights.items()} if whole > 0 else {}


def shares(rows: list[dict], parent: dict[str, str], place, plans: dict) -> dict[str, dict[tuple, float]]:
    """{session: {(project, wave): its share}}, each session's adding up to one; ``place(item)``: the wave of an item
    it served, None when none holds it. ``rows`` is the whole ledger: a window never changes a session's waves."""
    cost, served, titles = Counter(), {}, {}
    for r in rows:   # a session's rows: each one's cost on the items it served
        sid, ids = r["session_id"], r.get("served") or []
        cost[sid] += r.get("cost") or 0.0
        waves = served.setdefault(sid, Counter())
        for i in ids:
            waves[place(i) or NO_WAVE] += ((r.get("cost") or 0.0) or 1e-9) / len(ids)
        titles.setdefault(sid, []).append((r.get("title") or "", r.get("project") or ""))
    kids: dict[str, list[str]] = {}
    for child, up in parent.items():
        kids.setdefault(up, []).append(child)
    direct: dict[str, dict] = {}
    for sid, waves in served.items():
        if waves:
            direct[sid] = _normal(waves)
        elif at := next(filter(None, (named_wave(t, plans, p) for t, p in titles[sid])), None):
            direct[sid] = {at: 1.0}
    below: dict[str, dict] = {}

    def up_from(sid: str, seen: frozenset) -> dict:
        """The waves of a session: its own when something says them, else those of the sub-sessions that served an item,
        by their cost; without one, of those whose title says it; without one, the others' (a coordinator's successor is
        its sub-session: its waves are not)."""
        if sid in direct:
            return direct[sid]
        if sid not in below:
            sums: Counter = Counter()
            mine = [k for k in kids.get(sid, []) if k not in seen and k in cost]
            for k in [k for k in mine if served.get(k)] or [k for k in mine if k in direct] or mine:
                for at, part in up_from(k, seen | {sid}).items():
                    sums[at] += part * (cost[k] or 1e-9)
            below[sid] = _normal(sums)
        return below[sid]

    out: dict[str, dict] = {}
    for sid in cost:
        got, at, seen = up_from(sid, frozenset({sid})), sid, {sid}
        while not got and at in parent and parent[at] not in seen:   # the session that started it, then the one above
            at = parent[at]
            seen.add(at)
            got = up_from(at, frozenset({at})) if at in cost else {}
        out[sid] = got or {UNKNOWN: 1.0}
    return out


def by_wave(rows: list[dict], dim: str, part: dict[str, dict], place, plans: dict,
            total: float) -> list[dict]:
    """--by wave or version: ``rows``' costs by the waves they served (``part`` and ``place``: :func:`shares`), what the items cost
    (``on_items``) apart from the sessions that served no item (``itemless``: coordination, reviews). A version is the
    release its waves shipped as, else the one they are planned as; the dropped waves ship as none."""
    out: dict[tuple, dict] = {}
    having = {r["session_id"] for r in rows if r.get("served")}   # a session with an item, whichever of its rows says it
    for r in rows:
        for at, share in part[r["session_id"]].items():
            name, wid = at
            plan = plans.get(name)
            key = wid if dim == "wave" or plan is None else DROPPED if plan.status(wid) == "dropped" else \
                plan.shipped(wid) or NO_RELEASE
            g = out.setdefault((name, key), {
                "key": key, "project": name, "total": 0.0, "on_items": 0.0, "itemless": 0.0, "output": 0.0,
                "active_s": 0.0, "sessions": set(), "items": set(), "waves": set()})
            cost = share * (r.get("cost") or 0.0)
            g["total"] += cost
            g["on_items" if r["session_id"] in having else "itemless"] += cost
            g["output"] += share * sum((r.get(f) or {}).get("output") or 0 for f in ("tokens", "sub_tokens"))
            g["active_s"] += share * (r.get("active_s") or 0)
            g["sessions"].add(r["session_id"])
            g["items"] |= {i for i in r.get("served") or [] if (place(i) or NO_WAVE) == at}
            g["waves"] |= {wid} if plan else set()
    return [_wave_row(g, dim, plans.get(g["project"]), total) for g in out.values()]


def _wave_row(g: dict, dim: str, plan, total: float) -> dict:
    """A group of :func:`by_wave` as a row: a wave with its release, status and title, a version with its waves."""
    waves = sorted(g["waves"], key=plan.waves.index) if plan else []
    said = {"waves": waves} if dim == "version" else {
        "release": "" if plan.status(waves[0]) == "dropped" else plan.shipped(waves[0]), "status": plan.status(waves[0]),
        "title": " ".join(str(plan.nodes[waves[0]].get("title") or "").split())} if waves else {}
    return {**g, **said, "waves": waves, "items": len(g["items"]), "sessions": len(g["sessions"]),
            "share": g["total"] / total, "output": int(g["output"]), "active_s": int(g["active_s"])}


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
