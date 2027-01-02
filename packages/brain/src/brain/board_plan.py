"""The plan's trees and network (wi-brain-tui-tree-views, UX-11 and UX-13; wi-brain-tui-pert-view, VIZ-3): the queue's
entries over what each holds up, the startable items over what each opens, and the network of each milestone's open items
(brain.pert). Read from the queue, milestones, frontier and plan panels' own data, nothing recomputed. ``brain queue
--tree`` and ``brain milestone pert`` print the same.
"""

from __future__ import annotations

from . import boards, forecast, pert, planviews, queue, resume

DEPTH = 3   # the frontier's tree: how many steps forward


def _sym(kind: str) -> str:
    return {"milestone": "milestone " if planviews.words() else "◆ ", "item": ""}[kind]


def held(x: dict, project: str, key: str) -> dict:
    """A node of what an entry holds up: an open item, or a pending milestone with its median and what a day of waiting
    costs it."""
    if x.get("type") == "Milestone":
        words = [_sym("milestone") + str(x["id"])]
        words += [f"p50 {x['p50']}"] if x.get("p50") else []
        words += [f"slips {x['slip']:g} d per day of waiting"] if x.get("slip") else []
        opens = {"panel": "milestones", "row": {"id": x["id"], "project": project}}
    else:
        words = [f"{x.get('priority') or '-'} {x['id']}"]
        words += [str(x["title"])] if x.get("title") else []
        words += [f"slack {x['slack_days']:g} d"] if x.get("slack_days") is not None else []
        opens = {"panel": "frontier", "row": {"id": x["id"], "project": project}}
    return boards.node(f"{key}/{x['id']}", "milestone" if x.get("type") == "Milestone" else "item", "  ".join(words), id=x["id"], project=project,
                       open=opens)


def entry(e: dict, project: str) -> dict:
    """A queue entry over what waits on it."""
    key = f"{project}:{e['id']}"
    score = f"{e['score']:g}" if e.get("score") is not None else "-"
    label = f"{score}  {e['kind']}  {e['title']}" + (f"  -> {e['recommended']}" if e.get("recommended") else "")
    label += f"  ({e['unblocks']} held up)" if e.get("unblocks") else ""
    return boards.node(key, "entry", label, [held(x, project, key) for x in e.get("held") or []], id=e["id"],
                       project=project, fold=len(e.get("held") or []) > 8, tags=["blocking"] if e.get("blocking") else [],
                       style="bad" if e.get("blocking") else "", open={"panel": "queue", "row": {**e, "project": project}})


def queue_trees(groups: list[dict]) -> dict:
    """The queue's document as two trees: by band, by project (``groups``: brain.queue.collect's)."""
    rows = [(g["project"], e) for g in groups for e in g.get("entries") or []]
    rows.sort(key=lambda x: (x[1].get("order") is None, x[1].get("order") or 0, -(x[1].get("score") or 0)))

    def group(key: str, name: str, found: list) -> dict:
        return boards.node(key, "group", f"{name} ({len(found)})", [entry(e, p) for p, e in found], style="head")
    bands = [group(f"band:{b}", queue.BAND_NAMES[b], got) for b in queue.BANDS
             if (got := [x for x in rows if (x[1].get("band") or "later") == b])]
    projs = [group(f"project:{p}", p, [x for x in rows if x[0] == p]) for p in dict.fromkeys(p for p, _ in rows)]
    return {"band": bands, "project": projs}


def read_queue(cp) -> dict:
    groups = (cp.panels.get("queue") or {}).get("projects") or []
    return {"projects": [{"project": cp.scope, "trees": queue_trees(groups)}],
            "entries": sum(len(g.get("entries") or []) for g in groups)}


def _critical(fc: dict | None) -> set[str]:
    return {i for m in (fc or {}).get("milestones") or [] for i in (m.get("chain") or {}).get("items") or []}


def frontier_tree(st: resume.Store, rows: list[dict], project: str, fc: dict | None = None,
                  depth: int = DEPTH) -> list[dict]:
    """Each startable item over what it opens, ``depth`` steps forward: the open items that wait on it (marked when they
    wait on something else too) and the pending milestones it is part of. A node already drawn is named again with « see
    above », its branch not repeated."""
    from . import cockpit
    down, critical, seen = cockpit.downstream(st), _critical(fc), set()
    waits: dict[str, set[str]] = {}
    for e in st.edges:
        if e.get("type") in ("depends_on", "gated_by"):
            waits.setdefault(e["from"], set()).add(e["to"])

    def after(nid: str) -> list[str]:
        ids = [x for x in down.get(nid, ()) if cockpit._is_open(st, x)]
        return sorted(ids, key=lambda x: (st.nodes[x]["type"] == "Milestone", *cockpit._rank(cockpit._priority(st.nodes[x])), x))

    def one(nid: str, key: str, left: int, from_: str) -> dict:
        n = st.nodes[nid]
        milestone = n["type"] == "Milestone"
        again = nid in seen
        seen.add(nid)
        others = [w for w in waits.get(nid, ()) if w != from_ and cockpit._is_open(st, w)] if from_ else []
        mark = ("critical " if planviews.words() else "◆ ") if nid in critical else ""
        words = [_sym("milestone") + nid if milestone else f"{mark}{cockpit._priority(n) or '-'} {nid}"]
        words.append("(see above)" if again else " ".join(str(n.get("title") or "").split()))
        if others and not again:
            words.append(f"waits on {len(others)} more")
        kids = [] if again or not left else after(nid)
        children = [one(k, f"{key}/{k}", left - 1, nid) for k in kids]
        if not again and not left and (more := after(nid)):
            words.append(f"... {len(more)} more behind it")
        return boards.node(key, "milestone" if milestone else "item", "  ".join(words), children, id=nid, project=project,
                           fold=bool(from_ and children), tags=["critical"] if nid in critical else [],
                           style="bad" if nid in critical else "dim" if again else "",
                           open={"panel": "milestones" if milestone else "frontier", "row": {"id": nid, "project": project}})
    return [one(r["id"], f"{project}:{r['id']}", depth, "") for r in rows if r["id"] in st.nodes]


def read_frontier(cp) -> dict:
    out = []
    for g in (cp.panels.get("frontier") or {}).get("projects") or []:
        st = cp.stores.get(g["project"])
        if st is not None:
            out.append({"project": g["project"], "trees": {"opens": frontier_tree(
                st, g.get("items") or [], g["project"], forecast.load_latest(g["project"]))}})
    return {"projects": out}


def read_pert(cp) -> dict:
    return {"projects": [{"project": p.name, "networks": pert.networks(cp.stores[p.name], forecast.load_latest(p.name))}
                         for p in cp.found if p.name in cp.stores]}


def pert_lines(data: dict, width: int) -> list[str]:
    """Each milestone whose open items wait on one another, drawn; the others, whose items are all parallel, counted."""
    out, groups = [], data.get("projects") or []
    for g in groups:
        tied = [n for n in g["networks"] if any(x["before"] for x in n["nodes"])]
        out += [g["project"]] if len(groups) > 1 and g["networks"] else []
        for n in tied:
            out += [*([""] if out else []), *pert.lines(n, width, g["project"], planviews.words())]
        loose = len(g["networks"]) - len(tied)
        if loose:
            out += ["", f"{loose} more milestone{'s' if loose > 1 else ''} with open items that wait on no other of it "
                        "(brain milestone pert ID)"]
    return out


def icebox_rows(st: resume.Store, today=None) -> list[dict]:
    """What was put aside (status ``deferred``): items and ideas, since when, why, the trigger that would bring each back,
    and how many open nodes wait on it: what pushes to thaw it."""
    from datetime import datetime, timezone

    from . import cockpit, ranking
    today = today or datetime.now(timezone.utc)
    down, ranker, rows = cockpit.downstream(st), ranking.Ranker(st.nodes, st.edges), []
    for n in st.nodes.values():
        if n.get("status") != "deferred" or n.get("type") not in ("WorkItem", "Idea"):
            continue
        props = n.get("props") or {}
        aside = props.get("deferred") if isinstance(props.get("deferred"), dict) else {"why": props.get("deferred")}
        since = str(props.get("deferred_on") or aside.get("since") or "")[:10]
        trigger = props.get("trigger") or props.get("triggers") or props.get("revisit") or props.get("thaw") or ""
        rows.append({"id": n["id"], "type": n["type"], "priority": cockpit._priority(n),
                     "title": " ".join(str(n.get("title") or "").split()), "since": since,
                     "age_days": cockpit._days(since, today) if since else None, "why": str(aside.get("why") or ""),
                     "trigger": str(trigger), "unblocks": cockpit.unblocks(st, n["id"], down),
                     "score": ranker.score(n["id"]).score if n["type"] == "WorkItem" else None})
    return rows


def read_icebox(cp) -> dict:
    return {"projects": [{"project": p.name, "rows": icebox_rows(cp.stores[p.name])} for p in cp.found
                         if p.name in cp.stores]}


def _push(r: dict) -> tuple:
    return (-r["unblocks"], -(r["score"] or 0), r["priority"] or "P9", -(r["age_days"] or 0), r["id"])


BOARDS = (
    boards.Table("icebox", {"en": "Icebox", "fr": "Congélateur"}, read_icebox, "graph",
                 ("P", "Unblocks", "Score", "Aside", "Id", "Title", "Back when"),
                 lambda r: tuple(map(boards.cell, (r["priority"], r["unblocks"], r["score"], f"{r['age_days']} d" if r[
                     "age_days"] is not None else "", r["id"], r["title"], r["trigger"]))),
                 {"push": _push, "age": lambda r: -(r["age_days"] or 0), "priority": lambda r: (r["priority"] or "P9", r["id"])},
                 {"what": "What was put aside: the items and ideas whose status is deferred, those that open items or pending "
                          "milestones wait on first, then by score. Enter: why it was put aside and what would bring it "
                          "back.",
                  "from": "the graph's deferred nodes, their props deferred_on, trigger and deferred",
                  "read": "when a graph file changes, while this view is shown",
                  "detail": "brain items --status deferred; brain tui --view icebox"},
                 "Nothing is put aside in {scope}", "Title",
                 filters={"type": (boards.ALL, "WorkItem", "Idea"), "waited": (boards.ALL, "yes")},
                 keep={"waited": lambda r, v: r["unblocks"] > 0},
                 sort_columns={"Unblocks": "push", "Aside": "age", "P": "priority"},
                 detail=lambda r: [["Put aside", [f"since {r['since'] or 'no date'}", r["why"]]],
                                   ["What would bring it back", [r["trigger"] or "no trigger written"]],
                                   ["What waits on it", [f"{r['unblocks']} open items and pending milestones"]]]),
    boards.Tree("qtree", {"en": "Queue", "fr": "File"}, read_queue, "graph",
                {"what": "What waits on {owner}, each entry over what it holds up: band > entry > the open items (priority, "
                         "slack) and the pending milestones (◆, their median, the days each slips per day of waiting). "
                         "The entries are the list's, in its order; the milestones' dates are the last forecast's. Keys: "
                         "g by band or by project, f the blocking ones, ←/→ fold, Enter the detail.",
                 "from": "the queue panel (brain.queue.collect, its held)", "read": "with the queue",
                 "detail": "brain queue --tree; brain queue --explain"},
                "Nothing waits on {owner} in {scope}", axes={"band": "band > entry > what it holds up",
                                                             "project": "project > entry > what it holds up"},
                only=("blocking",), heading=lambda d: f"{d.get('entries', 0)}"),
    boards.Tree("ftree", {"en": "Frontier", "fr": "Frontier"}, read_frontier, "graph",
                {"what": f"Each startable item over what finishing it opens, {DEPTH} steps forward: the open items that wait "
                         "on it (« waits on 2 more »: it is not enough alone), the pending milestones it is part of (◆). A "
                         "node already drawn says « see above ». Red and ◆ before an item: on a milestone's critical chain in "
                         "the last forecast. Keys: f the critical ones, ←/→ fold, Enter the detail.",
                 "from": "the graph (depends_on, gated_by, part_of) and the forecast's latest.json",
                 "read": "when a graph file or the forecast changes",
                 "detail": "brain tui --once --tab frontier --view tree; brain next --explain"},
                "No startable item in {scope}", axes={"opens": "item > what it opens"}, only=("critical",),
                heading=lambda d: f"{sum(len(g['trees']['opens']) for g in d['projects'])} startable"),
    boards.Page("pert", {"en": "Milestones", "fr": "Jalons"}, read_pert, "graph",
                {"what": "The network of each pending milestone's open items: their depends_on left to right, each at the rank "
                         "of its longest chain, with its hours, its early and late start and its float (how long it can slip "
                         "before the milestone does, if every item had a session). ◆ the forecast's critical chain, ◇ the "
                         "network's. Under 120 columns, a tree.",
                 "from": "the graph and the last brain forecast's hours (brain.pert), never recomputed",
                 "read": "when a graph file or the forecast changes",
                 "detail": "brain milestone pert [ID] [--dot] [--json]"},
                "No pending milestone with an open item in {scope}", lines=pert_lines,
                heading=lambda d: "network"),
)
