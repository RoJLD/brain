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
stricter (brain.scopes ``withheld``), an unregistered one inside such a project's root, every store they list, where
another project lists it too, and the items they keep in another project's store (brain.hosted), counted; a store config.json classes as confidential or stricter (brain.jsonld
``store_class``, as ``brain graph export``); those an agent's session does not see (brain.agenda ``unseen``); a second
task with an id already written (an id is a UID). A task put aside (``deferred``) has no VTODO status: it is not
exported. **Nothing at all is written** while the brain's strict checks find an error in config.json's classes, the
registry or the scope tree (:func:`_trusted`; an unknown key is one, in every mode): a class or a place that is not
understood would protect nothing. Nor is it while a store of the scope does not parse (``broken``): a whole file would
give way to a partial one.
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

from . import agenda, classes, config, faults, gestures, hosted, jsonld, paths, projects, schema, scopes, tasks

PRODID = "-//brain//brain agenda --ics//EN"
FOLD = 75   # octets a line holds at most, its line break left out (3.1)
STATUS = {"todo": "NEEDS-ACTION", "doing": "IN-PROCESS", "blocked": "NEEDS-ACTION", "done": "COMPLETED",
          "dropped": "CANCELLED", "pending": "NEEDS-ACTION", "reached": "COMPLETED"}
OPEN = ("todo", "doing", "blocked", "pending")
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

def _open_stores(cfg: config.Config, p: projects.Project, kept: scopes.Sphere) -> list[Path]:
    """The stores of ``p`` that may leave the brain in clear: none of a withheld project (``kept``), none whose declared
    class is confidential or stricter."""
    return [s for s in projects.stores_of(p) if not agenda._left_out(s, kept)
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
                out += schema.validate("config", cfg.data, schema.STRICT)[0]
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
        if not beside and named not in (None, "", config.DEFAULTS["registry"]):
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


def _slices(reg: dict[str, projects.Project], names: Iterable[str], root: Path | None) -> list[hosted.Scope]:
    """The items the hosted projects among ``names`` keep in another project's store (brain.hosted): the host's own
    class says nothing of them. ClassError when one cannot be resolved."""
    try:
        return [hosted.scope_of(reg[n], root) for n in sorted(names) if n in reg and reg[n].backlog is not None]
    except hosted.HostedError:
        raise classes.ClassError("a hosted project's backlog cannot be resolved: what is confidential cannot be told "
                                 "(BRAIN_STRICT=1 brain check --all)") from None


def _may_leave(projs: list[projects.Project], root: Path | None) \
        -> tuple[list[projects.Project], list[str], list[hosted.Scope]]:
    """(``projs`` with the stores that may leave the brain, what is kept: a project, or « 1 store(s) of » one, the slices
    of the other stores that are kept). Every store a withheld project lists is kept, wherever another one lists it and
    whether or not the registry loads that project. A project the caller does not see passes as it is: the agenda counts
    it, and nothing names it."""
    cfg = _trusted(root)
    tree, reg, unseen = scopes.load(root, cfg), projects.declared(root), agenda.unseen(root).names
    names = frozenset(n for n in {*reg, *tree.nodes, *(p.name for p in projs)} if scopes.withheld(tree, n))
    kept = scopes.Sphere(names, frozenset(projects._norm(Path(s).resolve()) for n in names & set(reg)
                                          for s in projects.stores_of(reg[n])))
    out, said = [], []
    for p in projs:
        every, whose = projects.stores_of(p), projects.holder(p, root)
        mine = every if whose in unseen else [] if whose in names else _open_stores(cfg, p, kept)
        if mine:
            out.append(p if mine == every else replace(p, stores=mine))
        if len(mine) < len(every):
            said.append(f"{len(every) - len(mine)} store(s) of {p.name}" if mine else p.name)
    return out, said, _slices(reg, names | unseen, root)


# --- the file ---------------------------------------------------------------------------------------------------------

def _part(read: agenda.Read, slices: list[hosted.Scope]) -> dict:
    """The tasks of a project the file holds: those whose status VTODO has a word for, but the ones a withheld project
    keeps in one of its stores (``slices``), counted."""
    at = {projects._norm(x) for s in read.project.stores for x in (s.resolve(), paths.main_twin(s.resolve()))}
    held = [s for s in slices if projects._norm(s.store.resolve()) in at]
    found = [n for _, n in sorted(read.store.nodes.items()) if str(n.get("status")) in STATUS
             and tasks.is_task(n, read.cat, read.project.lifecycle)]
    mine = [n for n in found if not any(s.keep(n) for s in held)]
    return {"tasks": mine, "tasks_kept": len(found) - len(mine)}


def collect(projs: Iterable[projects.Project], root: Path | None = None) -> dict:
    """What the file holds and what it does not: ``{tasks, left_out, stores_left_out, kept, twice, unread, errors,
    seen, broken}``. ``broken``: the projects whose store is here and does not parse. ``left_out`` and ``stores_left_out``: how many projects and stores this caller does not see; ``kept``: what
    its class keeps in the brain; ``errors``: {why: the projects not read whole}; ``seen``: how many were looked at.
    ClassError when what is confidential cannot be told (:func:`_trusted`)."""
    may, kept, slices = _may_leave(list(projs), root)
    doc = agenda.collect(may, root, more=lambda read: _part(read, slices))
    out: dict = {"tasks_kept": sum(p.get("tasks_kept", 0) for p in doc["projects"]),
                 "tasks": [], "left_out": doc["left_out"], "kept": kept, "twice": [], "unread": [], "errors": {},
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
    out += [f"{doc['tasks_kept']} task(s) left out: they are a project's that stays in the brain, hosted in this store"] \
        if doc["tasks_kept"] else []
    out += [f"left out, their class keeps them in the brain (brain scopes, brain classes): {', '.join(doc['kept'])}"] \
        if doc["kept"] else []
    out += [f"not read, {why}: {', '.join(names)}" for why, names in doc["errors"].items()]
    out += [f"left out, their id is already another task's: {', '.join(doc['twice'])}"] if doc["twice"] else []
    out += [f"with a field outside its grammar (docs/formats.md, « Task fields »): {', '.join(doc['unread'])}"] \
        if doc["unread"] else []
    return out
