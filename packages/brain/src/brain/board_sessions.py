"""The Sessions tab's Families view (wi-brain-tui-family-view, wi-brain-tui-workflows): each session under the one that
started it, each workflow under the session that launched it with its phases and agents, read from the sessions panel and
the workflows' own files (brain.workflowruns) at zero token. ``brain usage --by tree`` holds the same families' cost over
any period."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import boards, usage, workflowruns

STATES = ("asking", "running", "waiting", "drain", "stale", "idle", "ended")
GLYPHS = {"asking": "?", "running": "●", "waiting": "◔", "stale": "!", "idle": "○", "ended": "✓", "done": "✓"}
STYLE = {"asking": "ask", "running": "good", "waiting": "", "stale": "warn", "idle": "", "ended": "dim", "done": "dim"}


def _mark(state: str) -> str:
    from . import planviews
    return state if planviews.words() else f"{GLYPHS.get(state, '·')} {state}"


def state_of(r: dict) -> str:
    """A session's state as its row shows it: ``waiting`` on a background task, ``drain`` for a master past 80 %."""
    from . import cockpit
    return cockpit.shown_state(r)


def _below(r: dict, kids: dict, seen: set) -> list[dict]:
    """Every session started under ``r``, each once: a cycle of the parents is cut."""
    out = []
    for c in kids.get(r["key"], []) if r.get("key") else []:
        if c["session_id"] not in seen:
            seen.add(c["session_id"])
            out += [c, *_below(c, kids, seen)]
    return out


def _session(r: dict, kids: dict, runs: dict, total: float, seen: set) -> dict:
    from . import cockpit
    seen.add(r["session_id"])
    below = _below(r, kids, {r["session_id"]})
    cost = sum(x.get("cost_usd") or 0 for x in [r, *below])
    words = [_mark(state_of(r)), cockpit.session_text(r), r.get("role") or "solo", r["project"]]
    if r.get("ctx_pct") is not None:
        words.append(f"ctx {cockpit.ctx_text(r)}")
    if r.get("step"):
        words.append(r["step"])
    if cost:
        words.append(usage.usd(cost) + (f" ({cost / total:.0%} of these sessions)" if total else ""))
    if below:
        by = Counter(state_of(x) for x in below)
        words.append("children " + ", ".join(f"{by[s]} {s}" for s in STATES if by[s]))
    words.append(str(r.get("title") or r.get("branch") or ""))
    children = [_session(c, kids, runs, total, seen) for c in kids.get(r["key"], []) if c["session_id"] not in seen
                ] if r.get("key") else []
    return boards.node(f"session:{r['session_id']}", "session", "  ".join(w for w in words if w),
                       [*(_workflow(w, r) for w in runs.get(r["session_id"], [])), *children], id=r["session_id"],
                       project=r["project"], style=STYLE[state_of(r)], open={"panel": "sessions", "row": r},
                       tags=["open"] if state_of(r) != "ended" else [])


def _workflow(w: dict, r: dict) -> dict:
    from . import cockpit
    wrote = workflowruns.wrote_text(w)
    key = f"workflow:{r['session_id']}:{w['run']}"
    agents = [boards.node(f"{key}:{m['id']}", "agent", f"{_mark(m['state'])}  {m['label'] or m['id']}  {m['phase']}  "
                          f"{cockpit.tokens(m['tokens'])} tok", style=STYLE[m["state"]],
                          tags=[] if m["state"] == "done" else ["open"]) for m in w["members"]]
    label = (f"{_mark(w['state'])}  workflow {w['run']}  {w['done']}/{w['agents']} agents done  "
             f"{cockpit.tokens(w['tokens'])} tok" + (f"  wrote {wrote}" if wrote else ""))
    lines = [f"{p['phase']}: {p['done']} of {p['agents']} agents done" for p in w["phases"]]
    return boards.node(key, "workflow", label, agents, project=r["project"], style=STYLE[w["state"]], fold=True,
                       tags=[] if w["state"] == "done" else ["open"],
                       detail=[["Phases", lines], ["Wrote", [wrote or "no PR, comment or push command seen"]],
                               ["Launched by", [f"{cockpit.session_text(r)}: {r.get('title') or ''}"]]],
                       action=_stop(w, r) if w["state"] != "done" else None)


def _stop(w: dict, r: dict) -> dict:
    """What the Stop key runs: a message to the session, the only program that can stop its own workflow."""
    who = r.get("host_id") or r["session_id"]
    return {"label": "Stop", "ref": w["run"], "project": r["project"],
            "steps": [["brain", "msg", "send", "--to", f"session:{who}", "--subject", f"stop workflow {w['run']}",
                       "--body", f"The owner asks you to stop the workflow {w['run']} now (TaskStop), and to say what it "
                       "had finished."]],
            "plan": ["A workflow runs inside the session that launched it: nothing outside can end it. This asks that "
                     "session to, in a message it reads at its next turn."]}


def read(cp) -> dict:
    """The families of the sessions panel: along ``master`` each root session with all it started, along ``project`` the
    same under their project."""
    rows = list((cp.panels.get("sessions") or {}).get("rows") or [])
    reader = cp.kept.setdefault("workflows", workflowruns.Reader())
    runs = {}
    files = {Path(f).stem: Path(f) for f in cp.sessions.seen}   # the transcripts the panel has just read
    for r in rows:
        f = files.get(r["session_id"])
        if f is not None and (got := reader.runs(f)):
            runs[r["session_id"]] = got
    by_key = {r["key"]: r for r in rows if r.get("key")}
    order = {s: i for i, s in enumerate(STATES)}
    rows.sort(key=lambda r: (order.get(state_of(r), 9), r["age_s"]))
    kids: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("parent_key") in by_key and by_key[r["parent_key"]] is not r:
            kids.setdefault(r["parent_key"], []).append(r)
    total = sum(r.get("cost_usd") or 0 for r in rows)
    seen: set[str] = set()
    top = [r for r in rows if r.get("parent_key") not in by_key]
    nodes = [(r["project"], _session(r, kids, runs, total, seen)) for r in top]
    nodes += [(r["project"], _session(r, kids, runs, total, seen)) for r in rows if r["session_id"] not in seen]
    projects = [boards.node(f"project:{p}", "group", f"{p}  {len(ns)} famil{'ies' if len(ns) > 1 else 'y'}", ns,
                            style="head") for p in dict.fromkeys(p for p, _ in nodes)
                for ns in [[n for q, n in nodes if q == p]]]
    return {"projects": [{"project": cp.scope, "trees": {"master": [n for _, n in nodes], "project": projects}}],
            "sessions": len(rows), "workflows": sum(map(len, runs.values()))}


def heading(data: dict) -> str:
    n = data.get("workflows") or 0
    return f"{data.get('sessions', 0)} sessions" + (f", {n} workflow{'s' if n > 1 else ''}" if n else "")


BOARDS = (boards.Tree(
    "families", {"en": "Families", "fr": "Familles"}, read, "tick",
    {"what": "Each session under the one that started it, with what its family costs (its share of the sessions shown) and "
             "its children by state; each workflow under the session that launched it: its agents done, its tokens, the "
             "PRs, comments and pushes its agents asked for, each agent with its phase. Sorted by state: asking, running, "
             "waiting (its turn ended on a background task), drain (a master past 80 % of its budget), stale, idle, ended. Keys: g by master or by project, f the "
             "sessions not ended, ←/→ fold, Enter the detail, x asks the session to stop the workflow under the cursor.",
     "from": "the sessions panel, and each workflow's journal and agents' transcripts beside its session's "
             "(brain.workflowruns)",
     "read": "with the sessions, while this view is shown; a transcript from where it was last read",
     "detail": "brain sessions tree; brain usage --by tree; brain usage --by workflow"},
    "No session wrote its transcript in the last 24 h", axes={"master": "master > children", "project":
                                                              "project > master > children"},
    only=("open",), heading=heading),)
