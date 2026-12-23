"""The owner's tasks as an iCalendar file (wi-brain-tasks-interop's export; RFC 5545 VTODO), for a calendar or a task
application to read: ``brain agenda --ics FILE``. Read-only: it writes that file and nothing in a store, and nothing
comes back from the application; a task is ticked in the brain, and the next export says so. The adapters of a service
(CalDAV, Todoist, TickTick) are not here.

The mapping is docs/formats.md's (« Task fields »), its contract. What RFC 5545 asks beyond it:

- **DTSTART and DUE have the same type, DUE is the later** (3.8.2.3). A ``start`` takes the type of the ``due``; one
  that is not before it is not written as DTSTART. Whenever DTSTART does not say ``start`` exactly, ``X-BRAIN-START``
  does.
- **A recurring component has a DTSTART in step with its rule** (3.8.2.4, 3.8.5.3). It is the first of these that is in
  step: the ``start``; without a due, the ``scheduled`` day; with one, the occurrence before it (a bin due every
  Monday starts the Monday before). With none, the task is written without its RRULE; so is one that repeats on the
  29th to the 31st, which RFC 5545 skips in a shorter month where the brain takes the last day.
- **Each repeat has the first one's length**, from DTSTART to DUE (3.8.5.3). A due whose occurrences are not equally
  spaced (a rent due on the 1st of each month, a class every Monday and Thursday) would drift from the second repeat
  on: such a task is written without its RRULE too, its own dates right. ``X-BRAIN-EVERY`` always holds ``every`` as
  written, and the next occurrence reaches the file once the store holds it.
- **COMPLETED is a UTC time** (3.8.2.1): the day a task was closed, at noon.
- **A file holds one component at least** (3.6): with no task, none is written.

A closed task has no RRULE: its next occurrence is another item of the store, which carries it.

**What is left out**, and said: the projects under a class floor of confidential or stricter (the file leaves the brain
in clear), those an agent's session does not see (brain.agenda ``unseen``), a second task with an id already written (an
id is a UID), a field outside its grammar. A task put aside (``deferred``) has no VTODO status: it is not exported.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from . import agenda, classes, config, faults, projects, tasks

PRODID = "-//brain//brain agenda --ics//EN"
FOLD = 75   # octets a line holds at most, its line break left out (3.1)
STATUS = {"todo": "NEEDS-ACTION", "doing": "IN-PROCESS", "blocked": "NEEDS-ACTION", "done": "COMPLETED",
          "dropped": "CANCELLED", "pending": "NEEDS-ACTION", "reached": "COMPLETED"}
OPEN = ("todo", "doing", "blocked", "pending")
PRIORITY = {"P0": 1, "P1": 3, "P2": 5, "P3": 7}
BEGIN = "BEGIN:VCALENDAR"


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


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _dated(name: str, value: date) -> str:
    """A date property: ``DUE:20270115T090000Z``, or ``DUE;VALUE=DATE:20270115`` for a day."""
    return f"{name}:{_stamp(value)}" if isinstance(value, datetime) else f"{name};VALUE=DATE:{value:%Y%m%d}"


# --- the dates --------------------------------------------------------------------------------------------------------

def _when(props: dict, field: str) -> date | None:
    """A task field's date: a day, or a time in UTC; None without one or outside the grammar."""
    value = props.get(field)
    if value in (None, "") or tasks.when_error(field, value):
        return None
    if isinstance(value, str) and tasks.MOMENT.match(value.strip()):
        value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    try:
        return value.astimezone(timezone.utc) if isinstance(value, datetime) else tasks.day_of(value)
    except OverflowError:   # the calendar's first or last day: the day as written
        return tasks.day_of(value)


def _like(value: date, due: date | None) -> date:
    """``value`` in the type of ``due``: a day at midnight UTC beside a time, a time's day beside a day."""
    if due is None or isinstance(value, datetime) == isinstance(due, datetime):
        return value
    return value.date() if isinstance(value, datetime) else datetime.combine(value, time(), timezone.utc)


def _in_step(rule: tasks.Rule, day: date) -> bool:
    """Whether ``rule`` repeats from ``day`` the same way for an application and for the brain: ``day`` is one the rule
    names, and one every month holds (the 29th to the 31st: RFC 5545 skips a shorter month, the brain takes its last
    day), or every year (29 February)."""
    if rule.weekdays:
        return day.weekday() in rule.weekdays
    if rule.unit == "month":
        return day.day == (rule.monthday or day.day) and day.day <= 28
    return rule.unit != "year" or (day.month, day.day) != (2, 29)


def _spacing(rule: tasks.Rule) -> int:
    """The days between two occurrences of ``rule``, 0 when they are not equally spaced (months, years, several days of a
    week)."""
    if rule.unit not in ("day", "week") or len(rule.weekdays) > 1:
        return 0
    return rule.interval * (7 if rule.unit == "week" else 1)


def _rule(props: dict) -> tasks.Rule | None:
    """The recurrence an application can repeat rightly, None without one: one it cannot (its dues would drift), or
    outside the grammar."""
    try:
        rule = tasks.parse_every(props["every"]) if props.get("every") not in (None, "") else None
    except tasks.TaskError:
        return None
    return rule if rule and (_when(props, "due") is None or _spacing(rule)) else None


def _first(props: dict, rule: tasks.Rule | None) -> date | None:
    """DTSTART: the start, before the due and in its type; for a recurring task, a date in step with its rule."""
    start, due = _when(props, "start"), _when(props, "due")
    found = [start]
    if rule:
        try:
            found.append(_when(props, "scheduled") if due is None else due - timedelta(days=_spacing(rule)))
        except OverflowError:   # a due on the calendar's first days
            pass
    for value in (_like(v, due) for v in found if v is not None):
        if (due is None or value < due) and (rule is None or _in_step(rule, value)):
            return value
    return None


# --- one task ---------------------------------------------------------------------------------------------------------

def _dates(props: dict, is_open: bool) -> list[str]:
    start, due, planned = (_when(props, k) for k in ("start", "due", "scheduled"))
    rule = _rule(props) if is_open else None
    first = _first(props, rule)
    if rule and first is None:   # nothing it repeats from: the occurrence alone
        rule, first = None, _first(props, None)
    out = [_dated("DTSTART", first)] if first else []
    out += [_dated("DUE", due)] if due else []
    out += [f"RRULE:{rule.rrule()}"] if rule else []
    out += [_dated("X-BRAIN-SCHEDULED", planned)] if planned else []
    out += [_dated("X-BRAIN-START", start)] if start and start != first else []
    return out + ([f"X-BRAIN-EVERY:{text(agenda._text(props['every']))}"] if props.get("every") else [])


def _status(node: dict, props: dict) -> list[str]:
    status = str(node.get("status"))
    if status in OPEN:
        return ["STATUS:IN-PROCESS" if agenda._text(props.get("waiting_for")) else f"STATUS:{STATUS[status]}"]
    day = tasks.day_of(props.get("done" if status == "done" else status))
    closed = [f"COMPLETED:{day:%Y%m%d}T120000Z"] if day and STATUS[status] == "COMPLETED" else []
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


# --- the file ---------------------------------------------------------------------------------------------------------

def _part(read: agenda.Read) -> dict:
    """The tasks of a project the file holds: those whose status VTODO has a word for."""
    return {"tasks": [n for _, n in sorted(read.store.nodes.items()) if str(n.get("status")) in STATUS
                      and tasks.is_task(n, read.cat, read.project.lifecycle)]}


def collect(projs: Iterable[projects.Project], root: Path | None = None) -> dict:
    """What the file holds and what it does not: ``{tasks, left_out, confidential, twice, unread, errors, seen}``.
    ``left_out``: the projects this caller does not see; ``confidential``: those whose class floor keeps them in the
    brain; ``errors``: {why: the projects not read whole}; ``seen``: how many were looked at. ClassError when the floors cannot be read: none is guessed."""
    projs, cfg = list(projs), config.load(root)
    kept = {p.name for p in projs if classes.RANK.get(classes.floor(cfg, p.name)[0], 0) >= classes.RANK["confidential"]}
    unseen = agenda.unseen(root).names
    doc = agenda.collect([p for p in projs if p.name not in kept or p.name in unseen], root, more=_part)
    out: dict = {"tasks": [], "left_out": doc["left_out"], "confidential": sorted(kept - unseen), "twice": [],
                 "unread": [], "errors": {}, "seen": len(doc["projects"])}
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
    lines = [BEGIN, "VERSION:2.0", f"PRODID:{PRODID}", *(x for n in nodes for x in component(n, stamp)),
             "END:VCALENDAR"]
    return "".join(f"{fold(x)}\r\n" for x in lines)


def replaceable(path: Path) -> bool:
    """Whether ``path`` may be written: it does not exist, or is an iCalendar file (an export before)."""
    if not path.exists():
        return True
    if not path.is_file():
        return False
    with path.open("rb") as fh:
        return fh.read(len(BEGIN)) == BEGIN.encode()


def notes(doc: dict) -> list[str]:
    """What the file does not hold, a line each."""
    out = [agenda.left_out(doc["left_out"])] if doc["left_out"] else []
    out += [f"left out, their class keeps them in the brain: {', '.join(doc['confidential'])}"] \
        if doc["confidential"] else []
    out += [f"not read, {why}: {', '.join(names)}" for why, names in doc["errors"].items()]
    out += [f"left out, their id is already another task's: {', '.join(doc['twice'])}"] if doc["twice"] else []
    out += [f"with a field outside its grammar (docs/formats.md, « Task fields »): {', '.join(doc['unread'])}"] \
        if doc["unread"] else []
    return out
