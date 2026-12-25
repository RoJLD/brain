"""The owner's agenda (wi-brain-life-agenda, spec-brain-career-life 5.6): what is overdue, due and scheduled, then the
next actions by area, read from the tasks of the stores (brain.tasks) at zero token, writing nothing. ``brain today``,
``brain agenda [--week]`` and the cockpit's Agenda tab (brain.agendatab) show it, per store and per sphere. The weekly
review (brain.lifereview) and the calendar file (brain.vtodo) read the same projects through :func:`collect`.

**What is on it.** The open tasks, and nothing else: a WorkItem or a Milestone whose kinds take the owner's clause of
done, or that recurs (brain.tasks ``is_task``). A code item with a ``due`` is a deadline of the work (brain.gates), not
the owner's agenda; and a task is not a decision, so ``brain queue`` does not list it.

**Where a task goes** (:func:`place`): the first of these that holds, so each is listed once.

- ``overdue``: its due day is before the first day of the window;
- ``due``: its due day is in the window (today, or seven days with ``--week``);
- ``scheduled``: its scheduled day is in the window, or before it (a plan missed stays on the list);
- ``waiting``: it waits on a person or an event (``waiting_for``);
- ``held``: it is blocked, or not started (``todo``) and behind an item that is not done, in its store or another's;
- ``later``: it is scheduled, or starts, after the window;
- ``next``: the rest: it can be done now, grouped by area (an area is an id as written: no project lists its areas yet).

``waiting``, ``held`` and ``later`` are counted, never dropped in silence. A milestone is no action: it appears by its
dates only. A due with a time and a zone falls on the reader's day (this machine's timezone). A date outside the
grammar (docs/formats.md, « Task fields ») is named; its task goes by the day the value starts with, else as if it had
none.

**Who sees what (LIFE-3).** The owner's own terminal and cockpit see every sphere. An agent's session (brain.gestures)
sees no project of the personal sphere (brain.scopes ``personal``: the sphere ``personal``, or a class floor of
confidential or stricter) but the one it works in, nor a store of that sphere that another project lists too,
nor the items a project of it keeps in another one's store (brain.hosted): :func:`unseen` holds what is left out, and the commands and the tab say how many, never which.

A project's sphere (:func:`sphere_of`) is the top node above it in the scope tree, ``global`` for one placed under none.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, tzinfo
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:   # imported where it is used: it loads the plan's modules, which the hooks do without
    from . import hosted

from . import chain, config, crossstore, decisions, faults, gestures, projects, resume, scopes, tasks, typologies

V = 1
WEEK = 7
BUCKETS = ("overdue", "due", "scheduled", "next", "waiting", "held", "later")
LISTED = BUCKETS[:4]            # what the commands list, and the tab by default; the others are counted
DUE = ("overdue", "due")        # what the scope selector counts
WORDS = {"overdue": "overdue", "due": "due", "scheduled": "scheduled", "next": "next action(s)",
         "waiting": "waiting on someone", "held": "blocked or behind another item", "later": "later"}
MILESTONE_CLOSED = ("reached", "dropped", "done", "deferred")   # deferred: put aside; a work item: brain.tasks.OPEN
PRIORITIES = ("P0", "P1", "P2", "P3")
NO_AREA = "(no area)"
UNRESOLVED = "not read: a hosted project's backlog cannot be resolved (brain check --all)"
OUTSIDE = "a store outside the project's folder"
NOT_HERE = "not on this machine"
NO_GRAPH = "no graph to read here, its tasks are unknown"   # never « nothing »: a hosted project, a store missing here
WIDTH = 118


# --- one task -------------------------------------------------------------------------------------------------------

def today() -> date:
    """The reader's day: the engine's clock (brain.faults) in this machine's timezone."""
    return faults.now().astimezone().date()


def local_day(value, tz: tzinfo | None = None) -> date | None:
    """The day a task field's date falls on for the reader (``tz``: this machine's when None): a time with a zone is
    converted, a day is itself, and one whose time does not exist goes by the day it starts with; None when it
    holds none."""
    moment = value
    if isinstance(value, str) and tasks.MOMENT.match(value.strip()):
        try:
            moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:   # T25:00Z
            return tasks.day_of(value)
    if isinstance(moment, datetime) and moment.tzinfo is not None:
        try:
            return moment.astimezone(tz).date()
        except OverflowError:   # the calendar's first or last day (a « never »): the day as written
            return moment.date()
    return tasks.day_of(value)


def _props(node: dict) -> dict:
    return node["props"] if isinstance(node.get("props"), dict) else {}


def _open(node: dict) -> bool:
    status = str(node.get("status") or "")
    return status not in MILESTONE_CLOSED if node.get("type") == "Milestone" else status in tasks.OPEN


def _stopped(node: dict, unmet: bool) -> str:
    """What stops an undated task: ``waiting`` (on a person or an event), ``held`` (blocked, or behind an item not
    done), '' when nothing does."""
    if _props(node).get("waiting_for") not in (None, ""):
        return "waiting"
    return "held" if unmet or node.get("status") == "blocked" else ""


def place(node: dict, first: date, last: date, unmet: bool = False,
          tz: tzinfo | None = None) -> tuple[str, date | None]:
    """(its bucket, the day that goes with it) for an open task in the window ``first`` to ``last``; ('', None) for a
    milestone with no date. ``unmet``: something it depends on is not done."""
    props = _props(node)
    due, scheduled, start = (local_day(props.get(k), tz) for k in tasks.DATES)
    if due and due <= last:
        return ("overdue" if due < first else "due"), due
    if scheduled and scheduled <= last:
        return "scheduled", scheduled
    if node.get("type") == "Milestone":
        ahead = due or scheduled
        return ("later" if ahead else ""), ahead
    stopped = _stopped(node, unmet)
    if stopped:
        return stopped, due
    ahead = scheduled or (start if start and start > last else None)
    return ("later", ahead) if ahead else ("next", due)


def _text(value) -> str:
    """A field as text, on one line ('' without one)."""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return "" if value is None else " ".join(str(value).split())


def _row(node: dict, bucket: str, day: date | None, first: date) -> dict:
    props = _props(node)
    return {"id": str(node["id"]), "title": _text(node.get("title")) or str(node["id"]), "type": node.get("type"),
            "status": str(node.get("status") or ""), "bucket": bucket, "day": day.isoformat() if day else "",
            "late_days": (first - day).days if day and day < first else 0,
            "priority": _text(props.get("priority")), "area": _text(props.get("area")),
            "context": tasks.contexts(props.get("context")),
            **{k: _text(props.get(k)) for k in ("due", "scheduled", "start", "every", "waiting_for")}}


def order(r: dict) -> tuple:
    """A row's place: its bucket, then its day (the next actions: their area, those without one last), its priority, its
    due day, its id."""
    lead = r["area"] if r["bucket"] == "next" else r["day"]
    p = r["priority"]
    return (BUCKETS.index(r["bucket"]), not lead, lead, p if p in PRIORITIES else "P9", r["due"] or "9999", r["id"])


# --- one project ----------------------------------------------------------------------------------------------------

def open_tasks(nodes: Iterable[dict], cat: typologies.Catalog, lifecycle=None) -> list[dict]:
    """The open tasks among ``nodes`` (brain.tasks ``is_task``)."""
    return [n for n in nodes if n.get("id") and _open(n) and tasks.is_task(n, cat, lifecycle)]


def _held(found: list[dict], st: resume.Store, elsewhere: Callable[[], dict[str, str]]) -> set[str]:
    """The tasks of ``found`` not started yet and behind an item that is not done. ``elsewhere`` gives the statuses of
    the other stores' items, read only when an edge names one."""
    waits = chain.prerequisites(st.edges)
    behind = {n["id"]: chain.unmet(waits.get(n["id"], ()), st.status) for n in found if n.get("status") == "todo"}
    if any(t not in st.nodes for ts in behind.values() for t in ts):
        other = elsewhere()
        behind = {i: chain.unmet(ts, lambda t: st.status(t) if t in st.nodes else other.get(t, ""))
                  for i, ts in behind.items()}
    return {i for i, ts in behind.items() if ts}


def rows(st: resume.Store, cat: typologies.Catalog, lifecycle, first: date, days: int = 1, tz: tzinfo | None = None,
         elsewhere: Callable[[], dict[str, str]] = dict) -> tuple[list[dict], list[str]]:
    """(the rows of one project's open tasks, in order; the ids whose dates are outside the grammar). ``elsewhere``:
    the statuses of the other stores' items (a prerequisite can be another project's)."""
    last, found = first + timedelta(days=days - 1), open_tasks(st.nodes.values(), cat, lifecycle)
    held, out, unread = _held(found, st, elsewhere), [], []
    for n in found:
        props = _props(n)
        bucket, day = place(n, first, last, n["id"] in held, tz)
        if bucket:
            out.append(_row(n, bucket, day, first))
        if any(props.get(k) not in (None, "") and tasks.when_error(k, props[k]) for k in tasks.DATES):
            unread.append(str(n["id"]))
    return sorted(out, key=order), sorted(unread)


def due_count(nodes: Iterable[dict], cat: typologies.Catalog, lifecycle, first: date, tz: tzinfo | None = None) -> int:
    """How many open tasks are overdue or due on ``first``: the scope selector's count."""
    return sum(place(n, first, first, tz=tz)[0] in DUE for n in open_tasks(nodes, cat, lifecycle))


def counts(found: Iterable[dict]) -> dict[str, int]:
    """The rows by bucket, every bucket named."""
    out = dict.fromkeys(BUCKETS, 0)
    for r in found:
        out[r["bucket"]] += 1
    return out


# --- the scope: which projects, in which sphere ---------------------------------------------------------------------

def sphere_of(tree: scopes.Tree, name: str) -> str:
    """The top node above project ``name`` in the scope tree (itself when it holds others), ``global`` for a project
    placed under none."""
    above = tree.chain(name)
    return above[-1] if above else name if tree.children(name) else scopes.GLOBAL


def unseen(root: Path | None = None, cwd: Path | None = None) -> scopes.Sphere:
    """The projects and the stores this caller does not see (LIFE-3): none in the owner's own terminal; in an agent's
    session, those of the personal sphere but the project it works in (the one that holds ``cwd``), its stores where
    they are registered (:func:`_left_out`)."""
    if not gestures.agent_session():
        return scopes.NO_SPHERE
    from . import workspace
    here = workspace.session_project(cwd or Path.cwd())
    mine = here.name if here else ""
    names = scopes.personal_sphere(root).names - {mine}
    return scopes.Sphere(names, frozenset(_stores_of(projects.load(root), names)), mine)


def _stores_of(reg: dict[str, projects.Project], names: frozenset[str]) -> set[str]:
    """The registry's stores that belong to a project of ``names``. A store belongs to the project that lists it; when
    several do, to the one that lists it first (its main store) and whose root holds it (the nearest root), either
    one weighing the same: on a tie it belongs to each, so that a doubt hides a store and never shows one."""
    roots, listed = {n: p.root.resolve() for n, p in reg.items()}, {}
    for n, p in reg.items():
        for i, s in enumerate(projects.stores_of(p)):
            listed.setdefault(Path(s).resolve(), {}).setdefault(n, i == 0)
    out = set()
    for s, by in listed.items():
        near = max((len(roots[n].parts) for n in by if s.is_relative_to(roots[n])), default=0)
        claim = {n: first + (s.is_relative_to(roots[n]) and len(roots[n].parts) == near) for n, first in by.items()}
        if any(n in names and c == max(claim.values()) for n, c in claim.items()):
            out.add(projects._norm(s))
    return out


def _left_out(store: Path, without: scopes.Sphere) -> bool:
    """Whether the caller does not see ``store``, itself or, in a linked worktree, what it is in the main checkout
    (where the registry names it: :func:`brain.projects.places`)."""
    return without is not scopes.NO_SPHERE and any(without.holds(x) for x in projects.places(store))


def seen(p: projects.Project, without: scopes.Sphere) -> projects.Project:
    """``p`` with the stores the caller sees (projects ``stores_of``: its root's own when it lists none): one of the
    personal sphere is left out where another project lists it."""
    stores = [s for s in projects.stores_of(p) if not _left_out(s, without)]
    return p if stores == p.stores else replace(p, stores=stores)


def missing(p: projects.Project, session: bool = False) -> list[str]:
    """The stores of ``p`` that hold no graph here, as its root names them: their tasks are unknown, not none. In an
    agent's ``session`` one outside the project's root is not named (:data:`OUTSIDE`): in a linked worktree its path is
    not the registered one, and may name a project of the personal sphere."""
    gone = [s for s in p.stores if not (s / "nodes").is_dir()]
    return [s.relative_to(p.root).as_posix() if s.is_relative_to(p.root) and ".." not in s.parts
            else OUTSIDE if session else str(s) for s in gone]


def listed(stores: Iterable[Path]) -> None:
    """OSError when the nodes of one of ``stores`` cannot be listed: Path.glob takes such a folder for an empty one."""
    for s in stores:
        if (s / "nodes").is_dir():
            os.listdir(s / "nodes")


def _elsewhere(root: Path | None, stores: Iterable[Path], without: scopes.Sphere) -> dict[str, str]:
    """{id: status} of the other stores' nodes the edges of ``stores`` name; not those of a store the caller does not
    see, whose item then holds the task that waits on it."""
    out: dict[str, str] = {}
    for s in stores:
        others = [(label, o) for label, o in crossstore._others(root, s) if not _left_out(o, without)]
        for nid, n in (crossstore._foreign_nodes(root, s, others) or {}).items():
            out.setdefault(nid, str(n.get("status") or ""))
    return out


@dataclass(frozen=True)
class Read:
    """One project as :func:`collect` read it, for what a caller adds to its part (``more``): ``project`` holds the
    stores the caller sees, ``store`` their graph, ``rows`` the agenda's, ``elsewhere`` the statuses of the other
    stores' items, ``hidden`` the items of these stores that are left out (:func:`split`): to count, never to show."""
    project: projects.Project
    store: resume.Store
    rows: list[dict]
    cat: typologies.Catalog
    first: date
    elsewhere: Callable[[], dict[str, str]]
    hidden: dict[str, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class Slice:
    """The items a hosted project keeps in its host's stores (brain.hosted): the ``scope`` that selects them, and every
    place where they may be read, whether or not a graph is there now. ``roots``: those of the registry's entries
    (:func:`brain.projects.roots`)."""
    scope: hosted.Scope
    places: frozenset[str]
    roots: frozenset[Path] = frozenset()

    def named(self, p: projects.Project) -> bool:
        """Whether the registry names the folder ``p`` is read from. Its place says so, not its name: a folder of a
        registered checkout has the checkout's (brain.resume ``project_for``)."""
        return p.registered and not self.roots.isdisjoint(projects.places(p.root))

    def every(self, p: projects.Project) -> bool:
        """Whether any store of ``p`` may hold them: ``p`` is the host, or a folder the registry does not name, which
        may be another copy of the host's (a second clone, a registry read from a worktree)."""
        return p.name == self.scope.owner or not self.named(p)

    def within(self, p: projects.Project) -> bool:
        """Whether ``p`` may show them: every store of it may, or one is a store of the host."""
        return self.every(p) or bool(self.places & _places(p))


def _places(p: projects.Project) -> frozenset[str]:
    """The places of ``p``'s stores (:func:`_place`)."""
    return frozenset(x for s in projects.stores_of(p) for x in _place(s))


def _place(store: Path) -> frozenset[str]:
    """The places of a store: as listed, and what it is in the main checkout (:func:`brain.projects.places`)."""
    return frozenset(map(projects._norm, projects.places(store)))


def slices(names: Iterable[str], root: Path | None) -> list[Slice]:
    """The items the hosted projects among ``names`` keep in another project's store, for a read that leaves these
    projects out: the host shows them as its own. A host with no graph at its registered place keeps its slice: another
    of its stores, or a linked worktree, may hold them; one that nothing reads changes nothing. HostedError when a
    backlog cannot be resolved."""
    from . import hosted
    reg, roots, out = projects.declared(root), frozenset(r for _, r in projects.roots(root)), []
    for p in (reg[n] for n in sorted(names) if n in reg and reg[n].backlog is not None):
        scope = hosted.scope_of(p, root, present=False)
        host = reg.get(scope.owner)
        out.append(Slice(scope, frozenset({projects._norm(scope.store.resolve())}) | (_places(host) if host else set()),
                         roots))
    return out


def split(p: projects.Project, st: resume.Store, held: Iterable[Slice]) -> tuple[resume.Store, dict[str, dict]]:
    """(the graph of ``p``'s stores without the items ``held`` keeps in them, these items by id). In a project that only
    shares a store with the host, an item is looked for in that store alone: one of its own that the slice's ``where``
    also describes is its own. An id that several stores hold is left out when one of its copies is, whichever the graph
    shows. The graph keeps the edges to what is left out."""
    mine = [(s, s.every(p)) for s in held if s.within(p)]
    copies = _copies(p) if mine else {}
    out = {i: n for i, n in st.nodes.items()
           if any(s.scope.keep(c) and (every or at & s.places) for s, every in mine
                  for at, c in copies.get(i, [(s.places, n)]))}
    return (resume.Store({i: n for i, n in st.nodes.items() if i not in out}, st.edges) if out else st), out


def _copies(p: projects.Project) -> dict[str, list[tuple[frozenset[str], dict]]]:
    """{id: (the places of a store of ``p`` that holds it, the item there), for each}."""
    out: dict[str, list[tuple[frozenset[str], dict]]] = {}
    for s in projects.stores_of(p):
        if (s / "nodes").is_dir():
            at = _place(s)
            for i, n in resume._nodes(s).items():
                out.setdefault(i, []).append((at, n))
    return out


def _project(p: projects.Project, st: resume.Store | None, sphere: str, cat: typologies.Catalog, first: date,
             days: int, root: Path | None, without: scopes.Sphere, more: Callable[[Read], dict] | None = None,
             held: Iterable[Slice] | None = ()) -> dict:
    """One project's part: its rows, or why its store is not read (the others are still shown), its stores that hold no
    graph here (``missing``) and how many the caller does not see (``left_out``), as of its tasks (``tasks_left_out``:
    the items ``held`` keeps; None when these cannot be told), then what ``more`` adds to it."""
    from . import status
    mine = seen(p, without)
    base = {"project": p.name, "sphere": sphere, "rows": [], "unread": [], "error": "", "missing": [],
            "left_out": len(projects.stores_of(p)) - len(mine.stores), "tasks_left_out": 0}
    if held is None:
        return {**base, "error": UNRESOLVED}
    if not p.root.is_dir():   # whatever was read of it before it left
        return {**base, "error": NOT_HERE}
    base["missing"] = missing(mine, without is not scopes.NO_SPHERE)
    if mine.stores and len(base["missing"]) == len(mine.stores):
        return {**base, "error": NO_GRAPH}
    try:
        listed(mine.stores)
        whole, hidden = split(mine, st if st is not None and mine is p else status._store(mine), held)
        base["tasks_left_out"] = len(open_tasks(hidden.values(), cat, p.lifecycle))

        @cache   # read once, whoever asks: the rows, then each goal of the review
        def elsewhere() -> dict[str, str]:   # an item left out of this graph holds a task until it is done, as any
            return {**_elsewhere(root, mine.stores, without),
                    **{i: str(n.get("status") or "") for i, n in hidden.items()}}
        found, unread = rows(whole, cat, p.lifecycle, first, days, elsewhere=elsewhere)
        added = more(Read(mine, whole, found, cat, first, elsewhere, hidden)) if more else {}
    except Exception as exc:  # noqa: BLE001 - one broken store never hides the others: its error is its own line
        return {**base, "error": f"{type(exc).__name__}: {' '.join(str(exc).split())[:200]}"}
    return {**base, "rows": found, "unread": unread, **added}


def _unseen_items(without: scopes.Sphere, root: Path | None) -> list[Slice] | None:
    """The items of the projects the caller does not see that another project's store holds, None when they cannot be
    told: no project is then read (fail closed)."""
    from . import hosted
    try:
        return slices(without.names, root) if without.names else []
    except hosted.HostedError:
        return None


def collect(projs: Iterable[projects.Project], root: Path | None = None, days: int = 1,
            stores: dict[str, resume.Store] | None = None, first: date | None = None,
            more: Callable[[Read], dict] | None = None) -> dict:
    """The agenda of ``projs`` over ``days`` from ``first`` (today): ``{v, from, to, days, left_out, projects}``, each
    project with its sphere, its rows, the ids whose dates are not read and its error. ``stores``: their graphs when
    already read (the cockpit's). ``more``: the keys a caller adds to each project it could read, from what was read of
    it."""
    projs, first = list(projs), first or today()
    tree, cat = scopes.load(root), typologies.load(config.load(root))
    without = unseen(root)
    held = _unseen_items(without, root)
    among = projects.roots(root, without.names, without.here) if without.names else []
    found = [_project(p, (stores or {}).get(p.name), sphere_of(tree, p.name), cat, first, days, root, without, more,
                      held)
             for p in projs if not (without.names and projects.holder(p, among, without.names) in without.names)]
    return {"v": V, "from": first.isoformat(), "to": (first + timedelta(days=days - 1)).isoformat(), "days": days,
            "left_out": len(projs) - len(found), "projects": found}


def spheres(doc: dict) -> list[dict]:
    """The document grouped as it is shown: each sphere with its counts and its projects, in the projects' order."""
    out: dict[str, list[dict]] = {}
    for p in doc["projects"]:
        out.setdefault(p["sphere"], []).append(p)
    return [{"sphere": s, "counts": counts(r for p in ps for r in p["rows"]), "projects": ps} for s, ps in out.items()]


# --- text -----------------------------------------------------------------------------------------------------------

def said(c: dict[str, int], buckets: Iterable[str] = LISTED) -> str:
    """« 1 overdue, 2 due »: the buckets that hold something; '' when none does."""
    return ", ".join(f"{c[b]} {WORDS[b]}" for b in buckets if c[b])


def _facts(r: dict) -> str:
    """What a line adds after the title: how late, its other date, its recurrence, contexts and who it waits on."""
    parts = [f"{r['late_days']} d late"] if r["late_days"] else []
    parts += [f"due {r['due']}"] if r["due"] and r["bucket"] not in DUE else []
    parts += [f"every: {r['every']}"] if r["every"] else []
    parts += [" ".join(r["context"])] if r["context"] else []
    parts += [f"waits on {r['waiting_for']}"] if r["waiting_for"] else []
    parts += ["blocked"] if r["status"] == "blocked" else []
    return f" ({'; '.join(parts)})" if parts else ""


def _line(r: dict, indent: str, width: int) -> str:
    day = f"{r['day']}  " if r["bucket"] != "next" else ""
    area = f"[{r['area']}] " if r["area"] and r["bucket"] != "next" else ""
    head = f"{indent}{day}{r['priority'] or '--'}  {r['id']}: "
    return head + decisions._short(f"{area}{r['title']}{_facts(r)}", max(width - len(head), 24))


def _bucket_lines(found: list[dict], bucket: str, width: int) -> list[str]:
    mine = [r for r in found if r["bucket"] == bucket]
    if not mine:
        return []
    if bucket != "next":
        return [f"  {WORDS[bucket]}:", *(_line(r, "    ", width) for r in mine)]
    out = ["  next actions:"]
    for area in dict.fromkeys(r["area"] for r in mine):
        out += [f"    {area or NO_AREA}:", *(_line(r, "      ", width) for r in mine if r["area"] == area)]
    return out


NOTHING = "nothing overdue, due or scheduled, no next action"


def left_out(n: int, what: str = "project(s)") -> str:
    """How many the caller does not see, never which."""
    return f"{n} {what} of the personal sphere left out"


def _project_lines(p: dict, width: int) -> list[str]:
    c = counts(p["rows"])
    out = [f"{p['sphere']} / {p['project']}: {p['error'] or said(c) or NOTHING}"]
    for b in LISTED:
        out += _bucket_lines(p["rows"], b, width)
    also = said(c, BUCKETS[len(LISTED):])
    out += [f"  not listed: {also}"] if also else []
    return out + gaps(p)


def gaps(p: dict) -> list[str]:
    """What a project's lists cannot show: its stores with no graph here, those left out, the dates not read."""
    out = [f"  no graph to read at {', '.join(p['missing'])}: its tasks are unknown"] if p["missing"] else []
    out += [f"  {left_out(p['left_out'], 'store(s)')}"] if p["left_out"] else []
    out += [f"  {left_out(p['tasks_left_out'], 'task(s)')}"] if p["tasks_left_out"] else []
    out += [f"  dates not read (docs/formats.md, « Task fields »): {', '.join(p['unread'])}"] if p["unread"] else []
    return out


AWAY = (NOT_HERE, NO_GRAPH)


def _shown(p: dict) -> bool:
    """Whether a project among several has something to say: a task, a date not read, a store that is broken, missing or
    left out. One not here at all, or with no graph, is named on the last lines (:data:`AWAY`), unless a store of it
    is left out: that is said too."""
    if p["error"] in AWAY:
        return bool(p["left_out"])
    return any(p[k] for k in ("rows", "unread", "left_out", "tasks_left_out", "missing", "error"))


def lines(doc: dict, width: int = WIDTH) -> list[str]:
    """The text ``brain today`` and ``brain agenda`` print: the window and the totals, then each sphere's projects that
    hold a task (the project itself when the scope is one)."""
    window = doc["from"] if doc["days"] == 1 else f"{doc['from']} to {doc['to']}"
    total = said(counts(r for p in doc["projects"] for r in p["rows"]))
    out = [f"agenda {window}: {total or NOTHING}"]
    one = len(doc["projects"]) == 1
    away = {} if one else {why: [p["project"] for p in doc["projects"] if p["error"] == why and not _shown(p)]
                           for why in AWAY}
    for p in (p for s in spheres(doc) for p in s["projects"] if one or _shown(p)):
        out += ["", *_project_lines(p, width)]
    last = [f"{why}: {', '.join(names)}" for why, names in away.items() if names]
    return out + (["", *last] if last else [])
