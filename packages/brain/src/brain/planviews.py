"""The plan views of the cockpit's Milestones tab (wi-brain-tui-plan-tree; spec-brain-plan-views §3.1, §3.2 and §3.6;
VIZ-1, VIZ-2): the Tree, the backlog's WBS on two axes, read at zero token from the graph and the forecast's
``<BRAIN_HOME>/forecast/<project>/latest.json``, never recomputed.

  milestones  era > milestone (> its sub-milestones) > item: the eras first, then « (no era) » with the milestones of
              no era, then « (no milestone) » with the open items of no thematic milestone (a wave's alone included,
              wi-brain-forecast-two-parents);
  waves       era > wave > item: a wave is a milestone of kind wave (brain.waves), in its release's order, then
              « (no wave) » with the open items of no wave. A pending wave's open items sit in its lots, in rounds
              (wi-brain-tui-waves, §3.2: ``brain wave plan``'s brain.lots, items that share no file but hot ones, at
              the rounds' size in force), each lot named by its round, its number and the chain of its first items;
              the rest after them, the items carried in first; an item shows its PR (``props.pr``), the session
              working on it (a live session whose report names it, ``sessions_of``) and the wave it was carried from.

An open item says what it waits on (« after wi-x »), its prerequisites read as ``brain next`` reads them
(:func:`linked`; wi-brain-prerequisites-read-alike): each in the store that holds it, an engine change met only once the
pinned release holds it. A row without that mark is an item brain next holds for no prerequisite, unless the heading
says that they could not be read.

``only`` keeps the P0 and P1 items and what holds them (the app's ``f``).

A milestone's row: its items done out of its live items, counted through its sub-milestones
(``resume.Store.milestone_items``), its bar, its p10-p90 from the forecast (« reached » and its day once reached; held
undated by a gate, why). An item's row: its state (``●`` doing, ``○`` todo, ``⊘`` blocked, ``◌`` deferred, ``✓`` done),
its priority, its gates (``⧗`` a pending DDR, ``⚑`` an owner's action, ``⇢`` another project, ``⊘`` undated, why) and
its own band. Done items fold under « ✓ N done », so the open ones come first. The glyphs carry the meaning without
colour (NO_COLOR); the legacy console (``TERM=linux``) gets words (UX-13). No forecast: « no forecast yet: brain
forecast ».

The axes are data (``brain.cockpit.MODES``): ``tree(st, fc, axis)`` gives the nodes ``{key, kind, id, name, ...,
children}`` the Textual ``Tree`` shows (brain.tui) and ``lines`` prints (``brain tui --once --tab milestones --view
tree [--axis waves]``), from the same function.
"""

from __future__ import annotations

import os
from datetime import date

from . import forecast, projects, resume, sessions, waves

AXES = ("milestones", "waves")
URGENT = ("P0", "P1")   # the f filter's priorities
AT_ONCE = 3          # brain.lots.AT_ONCE (imported late: brain.lots reaches brain.cockpit, which imports this module)
WAVE, ERA = "wave", "era"
GUIDE = 4            # the columns a level indents: the Tree's guide and the text's « ├── »
NAME_W = 40          # a root's name column; each level takes GUIDE off it
BAR_W = 10
WIDE = 120           # under it the bar is left out
STATES = {"doing": "●", "todo": "○", "blocked": "⊘", "deferred": "◌", "done": "✓", "dropped": "✗"}
PRIORITY = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
STATE_ORDER = {"doing": 0, "todo": 1, "blocked": 2, "deferred": 3}
GATES = {"ddr": ("⧗", "DDR"), "action": ("⚑", "action"), "outside": ("⇢", "other project"),
         "undated": ("⊘", "undated")}


def words() -> bool:
    """The legacy console (``TERM=linux``): words instead of glyphs (UX-13)."""
    return os.environ.get("TERM") == "linux"


def _kind(n: dict) -> str:
    return str((n.get("props") or {}).get("kind") or "")


def _md(day: str) -> str:
    try:
        d = date.fromisoformat(str(day)[:10])
    except ValueError:
        return ""
    return f"{d:%b} {d.day}"


def heading(fc: dict | None) -> str:
    """What the forecast says of the dates: its day and its calibration, or that there is none."""
    if not fc:
        return "no forecast yet: brain forecast"
    cal = (fc.get("calibration") or {})
    tag = ("calibrated" if cal.get("state") == "calibrated" else
           f"UNCALIBRATED ({cal.get('judged', 0)} of {cal.get('needed', forecast.CALIBRATED_MIN)} judged)")
    return f"ranges p10–p90 {tag}, forecast of {str(fc.get('as_of') or '')[:16].replace('T', ' ')} UTC"


def _calibrated(fc: dict | None) -> bool:
    return bool(fc) and (fc.get("calibration") or {}).get("state") == "calibrated"


def _when_milestone(m: dict, fc: dict | None) -> str:
    """A milestone's dates: reached and its day, the forecast's range, or why it has none."""
    if m.get("status") == "reached":
        return f"reached {_md(str((m.get('props') or {}).get('reached') or ''))}".strip()
    f = _forecast_of(m["id"], fc)
    if not f:
        return ""
    if f.get("shown") == "undated":
        return _undated(f)
    return forecast.span(f, _calibrated(fc)) if f.get("dates") else ("all done" if not f.get("open") else "no date")


def _undated(f: dict) -> str:
    """Why the forecast gives a milestone no date: its own gate, or its items it cannot date."""
    if f.get("held"):
        return f"undated: {forecast.gate_kind(f['held'])}"
    n = len(f.get("undated") or [])
    return f"undated: {n} item(s) not dated" if n else "undated"


def _item_forecast(fc: dict | None) -> tuple[dict, dict]:
    if not fc:
        return {}, {}
    items = {i["id"]: i for i in fc.get("items") or [] if i.get("id")}
    undated = {u["id"]: u.get("why") or "" for u in (fc.get("gates") or {}).get("undated") or [] if u.get("id")}
    return items, undated


def _item(st: resume.Store, nid: str, items: dict, undated: dict, cal: bool, project: str) -> dict:
    n = st.nodes.get(nid) or {}
    props = n.get("props") or {}
    status = str(n.get("status") or "")
    prio = str(props.get("priority") or "") or (f"{props['priority_proposed']}?" if props.get("priority_proposed")
                                                 else "")
    gates, when = _item_when(status, props, items.get(nid) or {}, undated.get(nid), cal)
    return {"key": f"{project}:{nid}", "kind": "item", "id": nid, "project": project, "name": nid,
            "title": str(n.get("title") or ""), "state": status, "priority": prio, "gates": gates, "when": when,
            "children": []}


def _item_when(status: str, props: dict, f: dict, why: str | None, cal: bool) -> tuple[list[str], str]:
    """An item's gates and band: done and its day; undated and why (``why``: the forecast's reason); its range."""
    gates = (["ddr"] if f.get("ddr") else []) + (["action"] if f.get("action") else [])
    if status == "done":
        return gates, f"done {_md(str(props.get('done') or ''))}".strip()
    if why is not None:
        kind = forecast.gate_kind(why)
        return gates + ["outside" if kind == "after another project" else "undated"], f"undated: {kind}"
    if f.get("dates"):
        return gates, forecast.span({"dates": f["dates"], "shown": forecast._shown(f.get("days"))}, cal)
    return gates, ""


def _item_order(x: dict) -> tuple:
    """Doing first, then todo, blocked, deferred; by priority; an item carried in before the others of its state."""
    p = x["priority"].rstrip("?")
    return (STATE_ORDER.get(x["state"], 9), not x.get("carried"), PRIORITY.get(p, 8), x["priority"].endswith("?"),
            x["id"])


def linked(st: resume.Store, project: str) -> tuple[waves.Plan, str]:
    """(the plan of ``st``, its prerequisites read as brain next reads them (brain.ready.link), what could not be read,
    '' when all was). The root and the stores of ``project``, found by its name (:func:`_registered`), say which other
    stores and which pinned release to read. A name no registry holds, or a registry that cannot be read, leaves the
    store's own reading, and says so: the tree is drawn whatever they say. A store where nothing waits reads neither
    another store nor git. Read again when the project's own files change (the cockpit watches those alone)."""
    from . import ready
    plan = waves.build(st.nodes, st.edges)
    if not any(plan.deps.values()):
        return plan, ""
    alone = "prerequisites read in this store alone"
    try:
        p = _registered(project)
        if p is None:
            return plan, f"{alone} ({project or 'it'} is not in the registry)"
        for store in projects.stores_of(p):
            ready.link(plan, p.root, store, plan.gate)   # the gate read once
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - brain check says why: a panel never goes down with it
        return waves.build(st.nodes, st.edges), f"{alone} ({type(exc).__name__}: {' '.join(str(exc).split())[:80]})"
    said = plan.gate.error if plan.gate is not None else ""
    return plan, f"engine releases not checked ({said}): a merged change counts as met" if said else ""


def _registered(project: str) -> projects.Project | None:
    """The project of that name: in this machine's registry, else in the one of the brain this command runs in, else
    that brain itself when it has no registry; None when none has it."""
    from . import paths
    p = projects.load().get(project)
    if p is None and project:
        root = paths.find_root()
        here = projects.for_root(root)
        p = projects.load(root).get(project) or (here if here.name == project else None)
    return p


def _after(plan: waves.Plan, nid: str) -> str:
    """What an open item waits on, in brain next's words: its open prerequisites, then those merged in the engine that
    the pinned release does not hold; '' when nothing holds it."""
    if plan.status(nid) not in waves.OPEN:
        return ""
    from . import lots   # here: brain.lots reaches brain.cockpit, which imports this module
    late = plan.unreleased(nid)
    still = [d for d in dict.fromkeys(plan.blockers(nid)) if d not in late]
    return ", ".join([*still, *([lots._unreleased(late)] if late else [])])


def _links(st: resume.Store, axis: str, plan: waves.Plan) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """({milestone: the work items directly part of it}, {milestone: the milestones part of it}), in one pass; on the
    waves axis an open item carried out of a closed wave sits in the wave it is in now (brain.waves' ``wave_of``)."""
    items: dict[str, set[str]] = {}
    subs: dict[str, set[str]] = {}
    for e in st.edges:
        src, dst = e.get("from"), e.get("to")
        if e.get("type") != "part_of" or (st.nodes.get(dst) or {}).get("type") != "Milestone":
            continue
        kind = (st.nodes.get(src) or {}).get("type")
        if kind == "WorkItem":
            items.setdefault(dst, set()).add(src)
        elif kind == "Milestone":
            subs.setdefault(dst, set()).add(src)
    if axis == "waves":   # done or open: a carried item is in the wave it went to (brain.waves' items_of)
        for n in st.of_type("WorkItem"):
            if (n.get("props") or {}).get("carried_to"):
                now = plan.wave_of(n["id"])
                for w in plan.planned(n["id"]):
                    items.get(w, set()).discard(n["id"])
                if now:
                    items.setdefault(now, set()).add(n["id"])
    return items, subs


class _Ctx:
    """What building one project's tree on one axis reads: the store, the forecast and the links."""

    def __init__(self, st: resume.Store, fc: dict | None, axis: str, project: str,
                 at_once: int = AT_ONCE, plan: waves.Plan | None = None) -> None:
        self.st, self.fc, self.axis, self.project, self.at_once = st, fc, axis, project, at_once
        self.items, self.undated = _item_forecast(fc)
        self.cal = _calibrated(fc)
        self.plan = plan if plan is not None else linked(st, project)[0]   # the lots read its depends_on too
        self.members, self.subs = _links(st, axis, self.plan)
        self.order = {w: k for k, w in enumerate(self.plan.waves)}   # brain.waves' order: its sequence, else release
        self.seen: set[str] = set()

    def keep(self, n: dict) -> bool:
        """The milestones of the axis: waves on the waves axis, the others on the milestones axis; eras on both."""
        return (_kind(n) == WAVE) == (self.axis == "waves") or _kind(n) == ERA

    def sub_milestones(self, mid: str) -> list[str]:
        return sorted(s for s in self.subs.get(mid, ()) if (self.st.nodes.get(s) or {}).get("status") != "dropped"
                      and self.keep(self.st.nodes[s]) and s not in self.seen)

    def item(self, nid: str) -> dict:
        node = _item(self.st, nid, self.items, self.undated, self.cal, self.project)
        node["after"] = _after(self.plan, nid)
        if self.axis == "waves":   # its PR and the wave it was carried from (wi-brain-tui-waves)
            came = self.plan.carried_in(nid)
            pr = " ".join(str(((self.st.nodes.get(nid) or {}).get("props") or {}).get("pr") or "").split())
            node.update(pr=pr[:40], carried=self.plan.label(came) if came else "")
        return node


def _short(mid: str, project: str) -> str:
    for pre in (f"ms-{project}-", "ms-", f"era-{project}-", f"wave-{project}-"):
        if mid.startswith(pre):
            return mid[len(pre):]
    return mid


def _milestone(c: _Ctx, mid: str) -> dict:
    st, project, fc = c.st, c.project, c.fc
    n = st.nodes[mid]
    # a wave counts the items in it now (one carried out of it counts in the wave it went to); else through its subs
    of = c.members.get(mid, ()) if _kind(n) == WAVE and c.axis == "waves" else st.milestone_items(mid)
    live = [i for i in of if st.status(i) != "dropped"]
    kind = _kind(n) or "milestone"
    node = {"key": f"{project}:{mid}", "kind": kind, "id": mid, "project": project, "name": _name(c, n, kind),
            "title": str(n.get("title") or ""), "state": str(n.get("status") or ""),
            "done": sum(1 for i in live if st.status(i) == "done"), "items": len(live),
            "when": _when_milestone(n, fc), "gates": _milestone_gates(mid, fc), "p10": _p10(mid, fc), "children": []}
    c.seen.add(mid)
    node["children"] = _children(c, mid, kind == WAVE and c.axis == "waves" and node["state"] == "pending")
    return node


def _children(c: _Ctx, mid: str, lots_: bool) -> list[dict]:
    """A milestone's sub-milestones in their order, then its own items: in its lots (``lots_``: a pending wave on the
    waves axis), else in their order; the done ones folded."""
    subs = [_milestone(c, s) for s in c.sub_milestones(mid) if s not in c.seen]
    own = [c.item(i) for i in sorted(c.members.get(mid, ())) if c.st.status(i) != "dropped"]
    return sorted(subs, key=lambda x: _milestone_order(x, c)) + (
        _wave_children(c, mid, own) if lots_ else _items_folded(own, c.project, mid))


def _wave_children(c: _Ctx, wid: str, rows: list[dict]) -> list[dict]:
    """A pending wave's open items in its lots (brain.lots, as ``brain wave plan`` cuts them), then the rest in their
    order (the items carried in first), the done ones folded."""
    by_id = {r["id"]: r for r in rows}
    out, placed = [], set()
    for rnd, lot in _lots(c, wid):
        kids = [by_id[i] for i in lot.items if i in by_id]
        placed.update(lot.items)
        out.append({"key": f"{c.project}:{wid}:lot-{lot.n}", "kind": "lot", "id": "", "project": c.project,
                    "round": rnd, "lot": lot.n, "name": _lot_name(rnd, lot.n, kids), "chain": _chain(kids),
                    "checked": lot.checked, "children": kids})
    return out + _items_folded([r for r in rows if r["id"] not in placed], c.project, wid)


def _lots(c: _Ctx, wid: str) -> list[tuple]:
    """[(round, lot)] of the wave's open items, numbered in the rounds' order (brain.lots.plan's, without its guards'
    readings)."""
    from . import lots   # here: brain.lots reaches brain.cockpit, which imports this module
    units = lots.units_of(c.plan, c.st, wid)
    if not units:
        return []
    found, _ = lots.lots_of(units, lots.params_of(None).ceiling)   # config.json wave_plan, as brain wave plan
    out = [(r, lot) for r, group in enumerate(lots.rounds_of(found, units, c.at_once), 1) for lot in group]
    for n, (_, lot) in enumerate(out, 1):
        lot.n = n
    return out


def _lot_name(rnd: int, n: int, kids: list[dict]) -> str:
    return f"round {rnd} · lot {n} ({len(kids)})"


def _chain(kids: list[dict], n: int = 3) -> str:
    """A lot's first items in its order: « wi-a P1 → wi-b P2 → … »."""
    head = " → ".join(f"{k['id']} {k['priority'] or '-'}" for k in kids[:n])
    return head + (" → …" if len(kids) > n else "")


def _name(c: _Ctx, n: dict, kind: str) -> str:
    """An era by its id, a wave by its release (written or computed, brain.waves) and id (« 0.6.0 (wave-s7) »), a
    milestone by its short id."""
    mid = n["id"]
    if kind == ERA:
        return mid
    if kind == WAVE:
        release = c.plan.label(mid)
        return f"{release} ({mid})" if release and release != mid else mid
    return _short(mid, c.project)


def _forecast_of(mid: str, fc: dict | None) -> dict:
    return next((x for x in (fc or {}).get("milestones") or [] if x.get("id") == mid), None) or {}


def _milestone_gates(mid: str, fc: dict | None) -> list[str]:
    return list(_forecast_of(mid, fc).get("gates") or [])


def _p10(mid: str, fc: dict | None) -> str:
    return str((_forecast_of(mid, fc).get("dates") or {}).get("p10") or "")


def _milestone_order(x: dict, c: _Ctx) -> tuple:
    """Waves in brain.waves' order (their sequence, else their release); else the pending ones by the forecast's p10
    (undated after), the reached last."""
    if x["kind"] == WAVE:
        return (0, c.order.get(x["id"], len(c.order)), "", x["id"])
    return (1 + (x["state"] == "reached"), 0, x.get("p10") or "9999", x["id"])


def _items_folded(rows: list[dict], project: str, parent: str) -> list[dict]:
    """The open items first, in their order, then the done ones folded under « ✓ N done »."""
    open_ = sorted((r for r in rows if r["state"] != "done"), key=_item_order)
    done = sorted((r for r in rows if r["state"] == "done"), key=lambda r: r["id"])
    if done:
        open_.append({"key": f"{project}:{parent}:done", "kind": "done", "id": "", "project": project,
                      "name": f"{len(done)} done", "fold": True, "children": done})
    return open_


def tree(st: resume.Store, fc: dict | None, axis: str = "milestones", project: str = "",
         at_once: int = AT_ONCE, plan: waves.Plan | None = None) -> list[dict]:
    """The roots of one project's tree on ``axis`` (``AXES``): its eras, then the group of no era, then the open items
    of no milestone (of no wave, on the waves axis); each node ``{key, kind, id, project, name, ..., children}``,
    ``fold`` on the groups the tree shows folded; ``at_once`` the lots a round holds (the waves axis); ``plan`` what
    :func:`linked` gave, when already read."""
    if axis not in AXES:
        raise ValueError(f"{axis}: one of {', '.join(AXES)}")
    c = _Ctx(st, fc, axis, project, at_once, plan)
    ms = {m["id"]: m for m in st.of_type("Milestone") if m.get("status") != "dropped"}
    roots = [_milestone(c, e["id"]) for e in sorted((m for m in ms.values() if _kind(m) == ERA), key=lambda m: m["id"])]
    what = "wave" if axis == "waves" else "milestone"
    rows = _no_era(c, ms)
    if rows:
        roots.append(_group(project, "(no era)", f"{what}(s)", rows, fold=False))
    stray = _stray(c, ms)
    if stray:
        roots.append(_group(project, f"(no {what})", "open item(s)", stray, fold=True))
    return roots


def _no_era(c: _Ctx, ms: dict[str, dict]) -> list[dict]:
    """The milestones of the axis under no era nor any other of its milestones, in their order."""
    held = {s for m, ss in c.subs.items() if m in ms and c.keep(ms[m]) for s in ss}
    rows = [_milestone(c, m["id"]) for m in sorted(ms.values(), key=lambda m: m["id"])
            if m["id"] not in c.seen and _kind(m) != ERA and c.keep(m) and m["id"] not in held]
    return sorted(rows, key=lambda x: _milestone_order(x, c))


def _stray(c: _Ctx, ms: dict[str, dict]) -> list[dict]:
    """The open items in no milestone of the axis, in their order."""
    homed = {i for m in ms.values() if c.keep(m) for i in c.members.get(m["id"], ())}
    return sorted((c.item(n["id"]) for n in c.st.of_type("WorkItem")
                   if n.get("status") in (*resume.WORK_OPEN, "deferred") and n["id"] not in homed), key=_item_order)


def _group(project: str, name: str, unit: str, children: list[dict], fold: bool) -> dict:
    """A group named by ``name`` and the count of its children in ``unit`` (« (no era)  2 wave(s) »)."""
    return {"key": f"{project}:{name}", "kind": "group", "id": "", "project": project, "base": name, "unit": unit,
            "name": f"{name}  {len(children)} {unit}", "fold": fold, "children": children}


def collect(st: resume.Store, fc: dict | None, project: str, at_once: int = AT_ONCE) -> dict:
    """One project's part of the cockpit's ``plan`` panel: the forecast's heading and the tree on each axis
    (``at_once``: the lots a round holds, the caps in force, brain.lots.caps_in_force). What could not be read of the
    prerequisites is said in the heading, which the app and its text twin both show."""
    from . import ready
    plan, unread = linked(st, project)   # once for both axes: it reads other stores and git
    unread = ready.plain(unread).replace("[", "(").replace("]", ")")   # « [Errno 2] »: the app reads markup in a heading
    return {"project": project, "forecast": "; ".join(x for x in (heading(fc), unread) if x),
            "as_of": (fc or {}).get("as_of"),
            "trees": {a: tree(st, fc, a, project, at_once, plan) for a in AXES}}


def only(nodes: list[dict], levels: tuple[str, ...] = URGENT) -> list[dict]:
    """The nodes that hold an item of ``levels`` (a proposed priority counts), those items alone under them; a lot's,
    a group's and the done items' counts, and a lot's chain, of what they still hold."""
    out = []
    for n in nodes:
        if n["kind"] == "item":
            if n["priority"].rstrip("?") in levels:
                out.append(n)
            continue
        kids = only(n["children"], levels)
        if kids:
            out.append(_recounted({**n, "children": kids}))
    return out


def _recounted(n: dict) -> dict:
    """A container's name (and a lot's chain) from the children it holds now."""
    kids = n["children"]
    if n["kind"] == "lot" and "round" in n:
        return {**n, "name": _lot_name(n["round"], n["lot"], kids), "chain": _chain(kids)}
    if n["kind"] == "done":
        return {**n, "name": f"{len(kids)} done"}
    if n["kind"] == "group" and "unit" in n:
        return {**n, "name": f"{n['base']}  {len(kids)} {n['unit']}"}
    return n


def sessions_of(panel: dict | None) -> dict[str, str]:
    """{item: the live session working on it}: a live session's report names the items of its brief and its work
    (brain.sessions.build_report); the first one met wins."""
    out: dict[str, str] = {}
    for r in (panel or {}).get("rows") or []:
        if not sessions.is_live(str(r.get("state") or "")):
            continue
        for i in (r.get("report") or {}).get("items") or []:
            out.setdefault(str(i), str(r.get("name") or sessions.short(str(r.get("host_id") or "")))[:24])
    return out


# --- the labels, shared by the Textual Tree and the text twin ---

def bar(done: int, total: int, width: int = BAR_W) -> str:
    full = round(width * done / total) if total else 0
    return "█" * full + "░" * (width - full)


def _glyph(state: str, plain: bool) -> str:
    return state if plain else STATES.get(state, "·")


def label(node: dict, depth: int = 0, width: int = WIDE, plain: bool | None = None,
          working: dict[str, str] | None = None) -> str:
    """A node's row, its columns aligned at ``depth`` (each level indents ``GUIDE``): a milestone's name, counts, bar
    (from ``WIDE`` columns) and dates; an item's state, priority, id, gates and band, then (the waves axis) the wave it
    was carried from, its PR and the session ``working`` on it ({item: session}, ``sessions_of``), then what it waits
    on; a lot's round, number and chain; a group's name."""
    plain = words() if plain is None else plain
    name_w = max(12, NAME_W - GUIDE * depth)
    kind = node["kind"]
    if kind == "group":
        return node["name"]
    if kind == "done":
        return ("done " if plain else "✓ ") + node["name"]
    if kind == "lot":
        return f"{node['name']}  {node['chain']}" + ("" if node["checked"] else "  (surface unknown: unchecked)")
    if kind == "item":
        return _item_label(node, name_w, plain, (working or {}).get(node["id"], ""))
    return _milestone_label(node, name_w, width, plain)


def _item_label(node: dict, name_w: int, plain: bool, session: str = "") -> str:
    gates = " ".join((g if plain else GATES[g][0] + " " + GATES[g][1]) for g in node["gates"])
    head = f"{_glyph(node['state'], plain)} {node['priority'] or '-':<3} {node['name']}"
    text = f"{head:<{name_w + 12}}  {node['state']:<8} {gates}".rstrip()
    extra = [x for x in (node["when"],
                         node.get("carried") and ("carried from " if plain else "↩ ") + node["carried"],
                         node.get("pr") and f"PR {node['pr']}", session and f"session {session}",
                         node.get("after") and f"after {node['after']}") if x]   # last: a long one is what gets cut
    return "  ".join([text, *extra])


def _milestone_label(node: dict, name_w: int, width: int, plain: bool) -> str:
    mark = ("reached " if plain else "✓ ") if node["state"] == "reached" else ""
    counts = f"{node['done']:>3}/{node['items']:<3}"
    cols = [f"{mark}{node['name']}"[:name_w].ljust(name_w), counts]
    if width >= WIDE:
        share = round(100 * node["done"] / node["items"]) if node["items"] else 0
        cols.append(f"{share:>3} %" if plain else bar(node["done"], node["items"]))
    cols.append(node["when"])
    if node.get("gates"):
        cols.append(("gate " if plain else "⧗ ") + ", ".join(node["gates"]))
    return "  ".join(c for c in cols if c).rstrip()


def lines(panel: dict | None, axis: str = "milestones", width: int = WIDE, plain: bool | None = None,
          working: dict[str, str] | None = None) -> list[str]:
    """The text twin: the heading, then each project's tree drawn with ``├──`` and ``└──``; a folded group shows its
    row alone (the done items, the items of no milestone); ``working`` as ``label``'s."""
    plain = words() if plain is None else plain
    groups = (panel or {}).get("projects") or []
    out = [f"Milestones · Tree · axis: {axis}"]
    for g in groups:
        if "error" in g:
            out.append(f"  {g['project']}: error: {g['error']}")
            continue
        head = f"  {g['project']}: {g['forecast']}" if len(groups) > 1 else f"  {g['forecast']}"
        out.append(head)
        nodes =(g.get("trees") or {}).get(axis) or []

        def walk(ns: list[dict], prefix: str, depth: int) -> None:
            for k, n in enumerate(ns):
                last = k == len(ns) - 1
                fold = n.get("fold") and n["children"]
                arrow = ("+ " if fold else "- " if n["children"] else "  ") if plain else (
                    "▸ " if fold else "▾ " if n["children"] else "")
                branch = ("`-- " if last else "|-- ") if plain else ("└── " if last else "├── ")
                text = f"{prefix}{branch}{arrow}{label(n, depth, width, plain, working)}"
                out.append(text[:width].rstrip())
                if n["children"] and not fold:
                    walk(n["children"], prefix + ("    " if last else ("|   " if plain else "│   ")), depth + 1)
        walk(nodes, "  ", 0)
    if not groups:
        out.append("  no project read yet")
    return out
