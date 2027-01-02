"""The network of a milestone's or a wave's open items (wi-brain-tui-pert-view, VIZ-3): a layered graph of their
``depends_on``, each item at the rank of its longest chain of predecessors, with its early and late start and its float
in working hours, and the critical chain marked. Read from the graph and the last ``brain forecast``'s latest.json,
never recomputed: an item's hours are that forecast's median for it. ``brain milestone pert`` prints it, ``--dot`` gives
Graphviz's text.

**The float is the network's**: how long an item can slip before the last item of the milestone does, if every item had
a session of its own. The forecast's own critical chain also counts the sessions there are, and the two may differ: an
item both call critical is marked ``◆``, one only the network does ``◇``.

Without an item's hours (no forecast, an undated item) the network still has its ranks; its hours, and the floats that
need them, are null, never zero.
"""

from __future__ import annotations

from . import planpath, planviews, resume

V = 1
LANES = 120                     # under it, a tree
WORDS = {"critical": "* ", "network": "+ ", "arrow": " -> "}
GLYPHS = {"critical": "◆ ", "network": "◇ ", "arrow": " ─▶ "}


def _members(st: resume.Store, mid: str) -> list[str]:
    return sorted({e["from"] for e in st.edges if e.get("type") == "part_of" and e.get("to") == mid
                   and (st.nodes.get(e["from"]) or {}).get("type") == "WorkItem"
                   and st.status(e["from"]) in resume.WORK_OPEN})


def _cut(before: dict[str, set[str]]) -> dict[str, set[str]]:
    """``before`` without the arcs inside a cycle (``brain check`` refuses one; a store may still hold it): a network has
    an order."""
    after: dict[str, set[str]] = {n: set() for n in before}
    for n, bs in before.items():
        for b in bs:
            after[b].add(n)
    group = {n: i for i, c in enumerate(planpath._sccs(sorted(before), after)) for n in c}
    return {n: {b for b in bs if group[b] != group[n]} for n, bs in before.items()}


def network(st: resume.Store, fc: dict | None, mid: str) -> dict:
    """``{v, id, title, hours, critical, cycle, nodes: [{id, title, status, priority, rank, before, after, hours, early,
    late, float, network_critical, critical}]}`` of the open items part of ``mid``, by rank then early start. ``hours``:
    the chain's length, null when an item of the network has none."""
    ids = _members(st, mid)
    inside = set(ids)
    raw = {n: {e["to"] for e in st.edges if e.get("type") == "depends_on" and e.get("from") == n and e.get("to") in inside
               and e["to"] != n} for n in ids}
    before = _cut(raw)
    after: dict[str, set[str]] = {n: {m for m in ids if n in before[m]} for n in ids}
    said = {x["id"]: x for x in (fc or {}).get("items") or [] if isinstance(x, dict)}
    hours = {n: ((said.get(n) or {}).get("hours") or {}).get("p50") for n in ids}
    block = next((m for m in (fc or {}).get("milestones") or [] if m.get("id") == mid), {})
    chain = set((block.get("chain") or {}).get("items") or [])
    order = _sorted(ids, before, after)
    rank = {n: 0 for n in ids}
    for n in order:
        rank[n] = 1 + max((rank[b] for b in before[n]), default=0)
    timed = bool(ids) and all(isinstance(h, (int, float)) for h in hours.values())
    early, late, end = _times(order, before, after, hours) if timed else ({}, {}, None)
    nodes = []
    for n in sorted(ids, key=lambda n: (rank[n], early.get(n, 0.0), n)):
        node = st.nodes[n]
        slack = round(late[n] - early[n], 1) if timed else None
        nodes.append({"id": n, "title": " ".join(str(node.get("title") or "").split()), "status": st.status(n),
                      "priority": resume._priority(node), "rank": rank[n], "before": sorted(before[n]),
                      "after": sorted(after[n]), "hours": hours[n], "early": round(early[n], 1) if timed else None,
                      "late": round(late[n], 1) if timed else None, "float": slack,
                      "network_critical": timed and slack == 0, "critical": n in chain})
    return {"v": V, "id": mid, "title": " ".join(str((st.nodes.get(mid) or {}).get("title") or "").split()),
            "hours": round(end, 1) if end is not None else None, "critical": [n["id"] for n in nodes if n["critical"]],
            "cycle": raw != before, "nodes": nodes}


def _sorted(ids: list[str], before: dict, after: dict) -> list[str]:
    left = {n: len(before[n]) for n in ids}
    out = [n for n in ids if not left[n]]
    for n in out:
        for m in sorted(after[n]):
            left[m] -= 1
            if not left[m]:
                out.append(m)
    return out


def _times(order: list[str], before: dict, after: dict, hours: dict) -> tuple[dict, dict, float]:
    early: dict[str, float] = {}
    for n in order:
        early[n] = max((early[b] + hours[b] for b in before[n]), default=0.0)
    end = max(early[n] + hours[n] for n in order)
    late: dict[str, float] = {}
    for n in reversed(order):
        late[n] = min((late[a] for a in after[n]), default=end) - hours[n]
    return early, late, end


def networks(st: resume.Store, fc: dict | None, ids: list[str] | None = None) -> list[dict]:
    """The networks of ``ids``, else of every pending milestone and wave that has an open item, the largest first."""
    given = ids if ids is not None else [m["id"] for m in st.of_type("Milestone")
                                         if m.get("status") not in ("reached", "dropped")]
    nets = [network(st, fc, m) for m in given]
    return nets if ids is not None else sorted((n for n in nets if n["nodes"]), key=lambda n: (-max(
        x["rank"] for x in n["nodes"]), -len(n["nodes"]), n["id"]))


def find(st: resume.Store, ref: str, project: str = "") -> str | None:
    """The milestone ``ref`` names: its id, its id without ``ms-`` or the project's name, or a wave's short name."""
    if (st.nodes.get(ref) or {}).get("type") == "Milestone":
        return ref
    short = {m["id"].removeprefix("ms-").removeprefix(f"{project}-"): m["id"] for m in st.of_type("Milestone")}
    return short.get(ref) or planviews.linked(st, project)[0].resolve(ref)


# --- in text ---

def _h(x: float | None) -> str:
    return "-" if x is None else f"{x:g} h"


def _mark(n: dict, sym: dict) -> str:
    return sym["critical"] if n["critical"] else sym["network"] if n["network_critical"] else "  "


def _short(nid: str, project: str) -> str:
    return nid.removeprefix("wi-").removeprefix(f"{project}-")


def heading(net: dict) -> str:
    n = len(net["nodes"])
    ranks = max((x["rank"] for x in net["nodes"]), default=0)
    return (f"{net['id']}: {n} open item{'s' if n != 1 else ''}, {ranks} rank{'s' if ranks != 1 else ''}, "
            + (f"longest chain {_h(net['hours'])}" if net["hours"] is not None else "no hours for every item (brain "
               "forecast)") + ("; a cycle of depends_on left out (brain check names it)" if net["cycle"] else ""))


def lines(net: dict, width: int = LANES, project: str = "", plain: bool = False) -> list[str]:
    """The network in text: from ``LANES`` columns its ranks side by side, under it a tree of who waits on whom; then the
    items tied to no other."""
    sym = WORDS if plain else GLYPHS
    tied = [n for n in net["nodes"] if n["before"] or n["after"]]
    loose = [n for n in net["nodes"] if not n["before"] and not n["after"]]
    out = [heading(net)]
    if tied:
        out += _lanes(tied, width, project, sym) if width >= LANES else _tree(tied, width, project, sym)
    if loose:
        names = ", ".join((_mark(n, sym).strip() + " " + _short(n["id"], project)).strip() for n in loose)
        out.append(f"  in parallel, tied to no other ({len(loose)}): {names}"[:max(width, 40)])
    return out


def _facts(n: dict) -> str:
    return f"{_h(n['hours'])}, from {_h(n['early'])} to {_h(n['late'])}, float {_h(n['float'])}" if n["early"] is not None \
        else _h(n["hours"])


def _lanes(nodes: list[dict], width: int, project: str, sym: dict) -> list[str]:
    ranks = max(n["rank"] for n in nodes)
    col = max(28, (width - 2) // ranks)
    shown = max(1, (width - 2) // col)   # the ranks that fit; the next ones go under them
    out = []
    for first in range(1, ranks + 1, shown):
        cols = [[n for n in nodes if n["rank"] == r] for r in range(first, min(first + shown, ranks + 1))]
        out.append("  " + "".join(f"rank {first + i}".ljust(col) for i in range(len(cols))).rstrip())
        for row in range(max(map(len, cols))):
            cells = [c[row] if row < len(c) else None for c in cols]
            for part in (lambda n: _mark(n, sym) + _short(n["id"], project) + (sym["arrow"].rstrip() if n["after"] else ""),
                         lambda n: "    " + _facts(n),
                         lambda n: "    after " + ", ".join(_short(b, project) for b in n["before"]) if n["before"] else ""):
                text = "".join(_fit(part(n) if n else "", col - 1).ljust(col) for n in cells).rstrip()
                if text:
                    out.append("  " + text)
    return out


def _fit(text: str, room: int) -> str:
    return text if len(text) <= room else text[:max(0, room - 1)] + "…"


def _tree(nodes: list[dict], width: int, project: str, sym: dict) -> list[str]:
    by, out, seen = {n["id"]: n for n in nodes}, [], set()

    def draw(n: dict, depth: int) -> None:
        again = n["id"] in seen
        seen.add(n["id"])
        text = "  " * (depth + 1) + _mark(n, sym) + _short(n["id"], project)
        out.append(_fit(text + (" (above)" if again else f"  {_facts(n)}"), max(width, 40)))
        for a in () if again else n["after"]:
            draw(by[a], depth + 1)
    for n in nodes:
        if not n["before"]:
            draw(n, 0)
    return out


def dot(net: dict, project: str = "") -> str:
    """The network as Graphviz's text, left to right, the critical items drawn bold."""
    def q(text: str) -> str:
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    rows = [f"digraph {q(net['id'])} {{", "  rankdir=LR;", "  node [shape=box];"]
    for n in net["nodes"]:
        label = f"{_short(n['id'], project)}\n{_h(n['hours'])}, float {_h(n['float'])}"
        bold = ", style=bold" if n["critical"] or n["network_critical"] else ""
        rows.append(f"  {q(n['id'])} [label={q(label).replace(chr(10), chr(92) + 'n')}{bold}];")
    rows += [f"  {q(b)} -> {q(n['id'])};" for n in net["nodes"] for b in n["before"]]
    return "\n".join([*rows, "}"])
