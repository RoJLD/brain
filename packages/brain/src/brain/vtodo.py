"""The owner's tasks as an iCalendar file (wi-brain-tasks-interop's export; RFC 5545 VTODO), for a calendar or a task
application to read: ``brain agenda --ics FILE``. Read-only: it writes that file and nothing in a store, and nothing
comes back from the application; a task is ticked in the brain, and the next export says so. The adapters of a service
(CalDAV, Todoist, TickTick) are not here.

The mapping is docs/formats.md's (« Task fields »), its contract. What RFC 5545 asks beyond it:

- **DTSTART and DUE have the same type, DUE is the later** (3.8.2.3). A ``start`` takes the type of the ``due``; one
  that is not before it is not written as DTSTART. Whenever DTSTART does not say ``start`` exactly, ``X-BRAIN-START``
  does.
- **An RRULE is written only when an application repeats the task as the brain does** (:func:`_repeats_from`): the
  brain moves the first of ``due``, ``scheduled`` and ``start`` to the rule's next day (brain.tasks ``occurrence``), an
  application repeats DTSTART and keeps the length to DUE (3.8.5.3). So under a rule that names days, or goes by months
  or years, that date is itself on the rule's days, the same day in UTC; under a monthly one it is not after the 28th
  (RFC 5545 skips a shorter month, the brain takes its last day), under a yearly one not 29 February. It is DTSTART,
  unless it is a ``due``: DTSTART is then the ``start``, else the occurrence before (a bin due every Monday
  starts the Monday before), and the occurrences are equally spaced (a rent due on the 1st of each month would drift
  from the second repeat on). Otherwise the task is written with its own dates alone.
- ``X-BRAIN-EVERY`` always holds ``every`` as written, and the next occurrence reaches the file once the store holds it.
- **COMPLETED is a UTC time** (3.8.2.1): the day a task was closed, at noon.
- **A file holds one component at least** (3.6): with no task, none is written.

A closed task has no RRULE: its next occurrence is another item of the store, which carries it.

**What is left out**, and said (the file leaves the brain in clear): the projects under a class floor of confidential or
stricter (brain.scopes ``withheld``), an unregistered one inside such a project's root, every store they list or whose
nearest root is theirs, where another project lists it, and the items they keep in another project's store
(brain.hosted), counted; a store config.json classes as confidential or stricter (brain.jsonld ``store_class``, as
``brain graph export``); those an agent's session does not see (brain.agenda ``unseen``); a second task with an id
already written (an id is a UID); a task whose status VTODO has no word for (:data:`STATUS`). One put aside
(``deferred``) has none either: it is not exported, and that is no news. **Nothing at all is written** while the brain's
strict checks find an error in config.json's classes, the registry or the scope tree (:func:`_trusted`; an unknown key
is one, in every mode): a class or a place that is not understood would protect nothing. Nor is it while a store of the
scope does not parse (``broken``), or is not here and the export before holds tasks that no store read holds
(:func:`lost`): a whole file would give way to a partial one.
"""

from __future__ import annotations

import contextlib
import io
import re
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import yaml

from . import agenda, classes, config, faults, gestures, graph, hosted, jsonld, projects, resume, schema, scopes, tasks

PRODID = "-//brain//brain agenda --ics//EN"
FOLD = 75   # octets a line holds at most, its line break left out (3.1)
STATUS = {"todo": "NEEDS-ACTION", "doing": "IN-PROCESS", "blocked": "NEEDS-ACTION", "done": "COMPLETED",
          "dropped": "CANCELLED", "pending": "NEEDS-ACTION", "reached": "COMPLETED"}
OPEN = ("todo", "doing", "blocked", "pending")
ASIDE = "deferred"   # put aside: left out by rule, where another status with no word is said
PRIORITY = {"P0": 1, "P1": 3, "P2": 5, "P3": 7}
HEAD = ("BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}")   # what an export starts with, and no other calendar


# --- content lines ----------------------------------------------------------------------------------------------------

def text(value) -> str:
    """A TEXT value (3.3.11): backslash, semicolon, comma and line break escaped, the other control characters left
    out."""
    out = str(value).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    out = re.sub(r"\r\n|\r|\n", r"\\n", out)
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", out)


def fold(line: str) -> str:
    """A content line cut at 75 octets, never inside a character, each part after the first led by a space (3.1)."""
    parts, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > FOLD:
            parts.append(cur)
            cur, size = " ", 1
        cur, size = cur + ch, size + n
    return "\r\n".join([*parts, cur])


def _day(value: date) -> str:
    return f"{value.year:04d}{value.month:02d}{value.day:02d}"   # strftime's %Y pads no year on some platforms


def _stamp(moment: datetime) -> str:
    utc = moment.astimezone(timezone.utc)
    return f"{_day(utc)}T{utc:%H%M%S}Z"


def _dated(name: str, value: date) -> str:
    """A date property: ``DUE:20270115T090000Z``, or ``DUE;VALUE=DATE:20270115`` for a day."""
    return f"{name}:{_stamp(value)}" if isinstance(value, datetime) else f"{name};VALUE=DATE:{_day(value)}"


# --- the dates --------------------------------------------------------------------------------------------------------

def _when(props: dict, field: str) -> date | None:
    """A task field's date: a day, or a time in the zone it was written in; None without one or outside the grammar."""
    value = props.get(field)
    if value in (None, "") or tasks.when_error(field, value):
        return None
    if isinstance(value, str) and tasks.MOMENT.match(value.strip()):
        value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if isinstance(value, datetime) and _utc_day(value) is not None:
        return value
    return tasks.day_of(value)   # a day, or a time with no UTC (the calendar's first and last days): its day


def _utc_day(value: date) -> date | None:
    """The day of ``value`` in UTC, None when the calendar has none."""
    try:
        return value.astimezone(timezone.utc).date() if isinstance(value, datetime) else value
    except OverflowError:
        return None


def _start(props: dict) -> date | None:
    """The ``start`` as DTSTART: in the type of the ``due`` (the day it was written with; a day's midnight, in the
    due's zone) and before it; None otherwise."""
    start, due = _when(props, "start"), _when(props, "due")
    if start is None or due is None:
        return start
    if isinstance(start, datetime) and not isinstance(due, datetime):
        start = start.date()
    elif isinstance(due, datetime) and not isinstance(start, datetime):
        start = datetime.combine(start, time(), due.tzinfo)
        if _utc_day(start) is None:
            return None
    return start if start < due else None


# --- the recurrence ---------------------------------------------------------------------------------------------------

def _in_step(rule: tasks.Rule, at: date) -> bool:
    """Whether an application and the brain both repeat ``rule`` from ``at``: any date for a rule of days or weeks that
    names no day; else a date with the same day in UTC, one the rule names, that every month (the 28th at most) or
    every year (no 29 February) holds."""
    if rule.unit in ("day", "week") and not rule.weekdays:
        return True
    day = at.date() if isinstance(at, datetime) else at
    if _utc_day(at) != day:
        return False
    if rule.weekdays:
        return day.weekday() in rule.weekdays
    if rule.unit == "month":
        return day.day == (rule.monthday or day.day) and day.day <= 28
    return (day.month, day.day) != (2, 29)


def _spacing(rule: tasks.Rule) -> int:
    """The days between two occurrences of ``rule``, 0 when they are not equally spaced (months, years, several days of a
    week)."""
    if rule.unit not in ("day", "week") or len(rule.weekdays) > 1:
        return 0
    return rule.interval * (7 if rule.unit == "week" else 1)


def _repeats_from(rule: tasks.Rule, props: dict) -> date | None:
    """The DTSTART from which an application repeats the task as the brain does; None when there is none."""
    anchor = next((k for k in tasks.DATES if _when(props, k)), "")   # what the brain moves (brain.tasks occurrence)
    at = _when(props, anchor)
    if at is None or not _in_step(rule, at):
        return None
    if anchor != "due":
        return at
    start, gap = _start(props), _spacing(rule)
    if not gap or (start and _in_step(rule, start)):
        return start if gap else None
    try:
        before = at - timedelta(days=gap)
    except OverflowError:   # a due on the calendar's first days
        return None
    return before if _utc_day(before) else None


# --- one task ---------------------------------------------------------------------------------------------------------

def _dates(props: dict, is_open: bool) -> list[str]:
    start, due, planned = (_when(props, k) for k in ("start", "due", "scheduled"))
    recurs = is_open and props.get("every") not in (None, "") and not tasks.field_errors(props)[0]
    rule = tasks.parse_every(props["every"]) if recurs else None   # outside the grammar, the brain repeats nothing
    repeats = _repeats_from(rule, props) if rule else None
    first = repeats or _start(props)
    out = [_dated("DTSTART", first)] if first else []
    out += [_dated("DUE", due)] if due else []
    out += [f"RRULE:{rule.rrule()}"] if rule and repeats else []
    out += [_dated("X-BRAIN-SCHEDULED", planned)] if planned else []
    out += [_dated("X-BRAIN-START", start)] if start and start != first else []
    return out + ([f"X-BRAIN-EVERY:{text(agenda._text(props['every']))}"] if props.get("every") else [])


def _status(node: dict, props: dict) -> list[str]:
    status = str(node.get("status"))
    if status in OPEN:
        return ["STATUS:IN-PROCESS" if agenda._text(props.get("waiting_for")) else f"STATUS:{STATUS[status]}"]
    day = tasks.day_of(props.get("done" if status == "done" else status))
    closed = [f"COMPLETED:{_day(day)}T120000Z"] if day and STATUS[status] == "COMPLETED" else []
    return [f"STATUS:{STATUS[status]}", *closed]


def component(node: dict, stamp: datetime) -> list[str]:
    """One task's VTODO, a content line each, not folded."""
    props = agenda._props(node)
    waits, area = agenda._text(props.get("waiting_for")), agenda._text(props.get("area"))
    labels = ([area] if area else []) + tasks.contexts(props.get("context"))
    out = ["BEGIN:VTODO", f"UID:{text(node['id'])}", f"DTSTAMP:{_stamp(stamp)}",
           f"SUMMARY:{text(agenda._text(node.get('title')) or node['id'])}", *_status(node, props),
           *_dates(props, str(node.get("status")) in OPEN)]
    rank = PRIORITY.get(agenda._text(props.get("priority")))
    out += [f"PRIORITY:{rank}"] if rank else []
    out += [f"CATEGORIES:{','.join(text(x) for x in labels)}"] if labels else []
    out += [f"X-BRAIN-WAITING-FOR:{text(waits)}"] if waits else []
    return [*out, "END:VTODO"]


# --- what may leave the brain -----------------------------------------------------------------------------------------

def _open_stores(cfg: config.Config, p: projects.Project, kept: scopes.Sphere, roots: list[tuple[str, Path]]) \
        -> list[Path]:
    """The stores of ``p`` that may leave the brain in clear: none of a withheld project (``kept``), listed by it or
    nearer to its root (``roots``) than to ``p``'s, none whose declared class is confidential or stricter."""
    def theirs(store: Path) -> bool:   # p's own root beside, for one read in a worktree; one doubt is enough
        return any(near & kept.names and p.name not in near
                   for near in projects.nearest(store, [*roots, (p.name, p.root.resolve())]))
    return [s for s in projects.stores_of(p) if not agenda._left_out(s, kept) and not theirs(s)
            and not jsonld.refusal(*jsonld.store_class(cfg, s, ""), ceiling="private")]


def _doubts(cfg: config.Config, root: Path | None) -> list[str]:
    """What the brain's own checks refuse, read strictly wherever it runs, in config.json, its classes, its registry and
    its scope tree: a class or a place written so is passed over by every reader, so what it protects cannot be told."""
    out = [cfg.error] if cfg.error else []
    # strictly: an unknown key is a mistyped classes: or parent: as much as a newer brain's; in silence: what a check
    # only notes may name a project of the personal sphere to an agent's session, and brain check says it to the owner
    with schema.strictly(), contextlib.redirect_stderr(io.StringIO()):
        try:
            if cfg.file is not None:   # without one the defaults apply: they declare nothing
                out += schema.validate("config", cfg.data, schema.STRICT)[0] + config.repeated_errors(cfg)
            return out + classes.stores(cfg)[1] + _registry_doubts(cfg, root) + scopes.check(root, cfg)[0]
        except (OSError, ValueError, yaml.YAMLError) as exc:
            return [*out, f"{type(exc).__name__}: {' '.join(str(exc).split())[:200]}"]


def _registry_doubts(cfg: config.Config, root: Path | None) -> list[str]:
    """The registry's errors; one that is missing beside a scope tree, or holds no project, is one too. A brain with
    neither declares no class floor: nothing is in doubt."""
    f = projects.registry_file(root)
    if f is None:
        tree, named = scopes.scopes_file(cfg), cfg.data.get("registry")
        beside = tree.name if tree and tree.is_file() else ""
        if not beside and named:   # written in the file, the default name too: cfg.data holds no default
            beside = f"{config.FILE}, which names {named}"
        return [f"{projects.REGISTRY} is missing beside {beside}"] if beside else []
    if not f.is_file() or not projects.raw(root):
        return [f"{f.name} is missing, or holds no project"]
    return projects.check(root)


def _trusted(root: Path | None) -> config.Config:
    """config.json, once nothing in it nor in the scope tree is in doubt; ClassError otherwise: no class is guessed."""
    cfg = config.load(root)
    doubts = _doubts(cfg, root)
    if doubts:
        why = "" if gestures.agent_session() else f" ({doubts[0]})"   # its words may name a project of any sphere
        raise classes.ClassError(f"the classes, the registry and the scope tree hold {len(doubts)} error(s){why}: what is "
                                 "confidential cannot be told (BRAIN_STRICT=1 brain check --all)")
    return cfg


def _slices(names: Iterable[str], root: Path | None) -> list[agenda.Slice]:
    """The items the hosted projects among ``names`` keep in another project's store (brain.hosted): the host's own
    class says nothing of them. ClassError when one cannot be resolved."""
    try:
        return agenda.slices(names, root)
    except hosted.HostedError as exc:
        why = "" if gestures.agent_session() else f" ({exc})"
        raise classes.ClassError(f"a hosted project's backlog cannot be resolved{why}: what is confidential cannot be told "
                                 "(BRAIN_STRICT=1 brain check --all)") from None


def _may_leave(projs: list[projects.Project], root: Path | None) \
        -> tuple[list[projects.Project], dict[str, list[Path]], list[agenda.Slice]]:
    """(``projs`` with the stores that may leave the brain, {what is kept: a project, or « 1 store(s) of » one: its
    stores}, the slices of the other stores that are kept). Every store a withheld project lists is kept, wherever
    another one lists it and whether or not the registry loads that project. A project the caller does not see passes as
    it is: the agenda counts it, and nothing names it."""
    cfg = _trusted(root)
    tree, reg, without = scopes.load(root, cfg), projects.declared(root), agenda.unseen(root)
    unseen = without.names
    names = frozenset(n for n in {*reg, *tree.nodes, *(p.name for p in projs)} if scopes.withheld(tree, n))
    kept = scopes.Sphere(names, frozenset(projects._norm(Path(s).resolve()) for n in names & set(reg)
                                          for s in projects.stores_of(reg[n])))
    # what each look hides has its own list: a personal project's checkout in a confidential root opens nothing
    roots, out, said = projects.roots(root, names), [], {}
    among = projects.roots(root, unseen, without.here) if unseen else roots
    for p in projs:
        every = projects.stores_of(p)
        mine = every if projects.holder(p, among, unseen) in unseen else [] if projects.holder(p, roots, names) in names \
            else _open_stores(cfg, p, kept, roots)
        if mine:
            out.append(p if mine == every else replace(p, stores=mine))
        if len(mine) < len(every):
            what = f"{len(every) - len(mine)} store(s) of {p.name}" if mine else p.name
            said[what] = [s for s in every if s not in mine]
    return out, said, _slices(names | unseen, root)


# --- the file ---------------------------------------------------------------------------------------------------------

def _part(read: agenda.Read, slices: list[agenda.Slice]) -> dict:
    """The tasks of a project the file holds: those whose status VTODO has a word for (``no_word``: the ids of the
    others), but the ones a withheld project keeps in one of its stores (``slices``), whose ids are ``tasks_kept``.
    ``ids``: every item of its stores, to tell a task gone from one not read (:func:`lost`)."""
    def ours(nodes: Iterable[dict], word: bool = True) -> list[dict]:
        return [n for n in sorted(nodes, key=lambda n: str(n["id"])) if str(n.get("status")) != ASIDE
                and (str(n.get("status")) in STATUS) == word and tasks.is_task(n, read.cat, read.project.lifecycle)]
    st, held = agenda.split(read.project, read.store, slices)
    held = {**read.hidden, **held}
    return {"tasks": ours(st.nodes.values()), "tasks_kept": [n["id"] for n in ours(held.values())],
            "no_word": [f"{n['id']} ({agenda._text(n.get('status')) or 'none'})"
                        for n in ours(st.nodes.values(), word=False)],
            "ids": [*read.store.nodes, *read.hidden]}


def collect(projs: Iterable[projects.Project], root: Path | None = None) -> dict:
    """What the file holds and what it does not: ``{tasks, left_out, stores_left_out, kept, tasks_kept, twice, no_word,
    unread, errors, seen, broken, away, unnamed, ids}``. ``broken``: the projects whose store is here and does not
    parse. ``left_out`` and ``stores_left_out``: how many projects and stores this caller does not see; ``kept``: what
    its class keeps in the brain; ``tasks_kept``: how many tasks are a withheld project's, each once, however many projects list
    its store; ``unnamed``: whether a folder the registry does not name was read, where these may be its own;
    ``no_word``: the tasks whose status VTODO has no word for; ``errors``: {why: the projects not read whole}; ``away``:
    whether one of them is not here, a hosted project aside (its items are its host's to miss); ``seen``: how many were
    looked at; ``ids``: every item of the stores read, the kept ones' included, never shown. ClassError when what is
    confidential cannot be told (:func:`_trusted`)."""
    projs = list(projs)
    may, kept, slices = _may_leave(projs, root)
    hosts = {p.name for p in projs if p.backlog is None}
    doc = agenda.collect(may, root, more=lambda read: _part(read, slices))
    out: dict = {"tasks_kept": len({i for p in doc["projects"] for i in p.get("tasks_kept", [])}),
                 "tasks": [], "left_out": doc["left_out"], "kept": list(kept), "twice": [], "unread": [], "errors": {},
                 "no_word": list(dict.fromkeys(x for p in doc["projects"] for x in p.get("no_word", []))),
                 "ids": {i for p in doc["projects"] for i in p.get("ids", [])}.union(*map(_ids, kept.values())),
                 "away": any(p["project"] in hosts and (p["error"] in agenda.AWAY or p["missing"])
                             for p in doc["projects"]),
                 "unnamed": any(not s.named(p) for s in slices for p in projs),
                 "stores_left_out": sum(p["left_out"] for p in doc["projects"]), "seen": len(doc["projects"]),
                 "broken": [p["project"] for p in doc["projects"] if p["error"] and p["error"] not in agenda.AWAY]}
    ids: set[str] = set()
    for p in doc["projects"]:
        if p["error"] or p["missing"]:
            why = p["error"] or f"no graph to read at {', '.join(p['missing'])}, its tasks are unknown"
            out["errors"].setdefault(why, []).append(p["project"])
        for n in p.get("tasks", []):
            if n["id"] in ids:
                out["twice"].append(f"{p['project']}/{n['id']}")
                continue
            ids.add(n["id"])
            out["tasks"].append(n)
            if tasks.field_errors(agenda._props(n))[0]:
                out["unread"].append(n["id"])
    return out


def _ids(stores: Iterable[Path]) -> set[str]:
    """The ids the ``stores`` hold; none of one that does not load."""
    out: set[str] = set()
    for s in stores:
        with contextlib.suppress(*graph.unreadable()):
            out |= set(resume._nodes(s))
    return out


def lost(doc: dict, path: Path, root: Path | None) -> list[str]:
    """The tasks of the export at ``path``, by UID, that would leave it though nothing says they are gone: a project or
    a store of the scope is not here (``away``), and no store of the registry on this machine holds them, in the scope
    or out of it. [] when every store was read, or without an export. A session is told how many: it can tell from it
    whether an id it already guesses is in a store it does not see, never an id nor whose it is."""
    if not doc["away"] or not path.exists():
        return []
    old = re.sub(r"\r?\n[ \t]", "", path.read_bytes().decode("utf-8", errors="replace"))   # unfolded (3.1)
    gone = set(re.findall(r"(?m)^UID:([^\r\n]*)", old)) - {text(i) for i in doc["ids"]}
    if gone:
        gone -= {text(i) for i in _ids(s for p in projects.declared(root).values() for s in projects.stores_of(p))}
    return sorted(gone)


def render(nodes: Iterable[dict], stamp: datetime | None = None) -> str:
    """The iCalendar object of ``nodes``, each line folded and ended by CRLF."""
    stamp = stamp or faults.now()
    lines = [*HEAD, *(x for n in nodes for x in component(n, stamp)), "END:VCALENDAR"]
    return "".join(f"{fold(x)}\r\n" for x in lines)


def replaceable(path: Path) -> bool:
    """Whether ``path`` may be written: it does not exist, or is an export before (:data:`HEAD`). Another application's
    calendar, and a file that cannot be read, may not."""
    head = "\n".join(HEAD).encode()
    try:
        if not path.exists():
            return True
        with path.open("rb") as fh:
            return fh.read(len(head) + len(HEAD)).replace(b"\r\n", b"\n").startswith(head)
    except OSError:
        return False


def mode(path: Path) -> int:
    """The permissions of the file written: those of the export it replaces, else the owner's alone."""
    return path.stat().st_mode & 0o777 if path.exists() else 0o600


def notes(doc: dict) -> list[str]:
    """What the file does not hold, a line each."""
    out = [agenda.left_out(doc["left_out"])] if doc["left_out"] else []
    out += [agenda.left_out(doc["stores_left_out"], "store(s)")] if doc["stores_left_out"] else []
    why = ("they may be a project's that stays in the brain, hosted in a copy of this folder (register the folder to "
           "export its own)" if doc["unnamed"] else "they are a project's that stays in the brain, hosted in this store")
    out += [f"{doc['tasks_kept']} task(s) left out: {why}"] if doc["tasks_kept"] else []
    out += [f"left out, their class keeps them in the brain (brain scopes, brain classes): {', '.join(doc['kept'])}"] \
        if doc["kept"] else []
    out += [f"not read, {why}: {', '.join(names)}" for why, names in doc["errors"].items()]
    out += [f"left out, their id is already another task's: {', '.join(doc['twice'])}"] if doc["twice"] else []
    out += [f"left out, a calendar has no word for their status: {', '.join(doc['no_word'])}"] if doc["no_word"] else []
    out += [f"with a field outside its grammar (docs/formats.md, « Task fields »): {', '.join(doc['unread'])}"] \
        if doc["unread"] else []
    return out
