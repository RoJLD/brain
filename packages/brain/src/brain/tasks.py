"""The task fields (wi-brain-task-fields, spec-brain-career-life 5.3): the props that make a WorkItem or a Milestone
a task of its owner's, their grammar, their check and a recurring task's next occurrence. docs/formats.md (« Task
fields ») is their contract and their mapping to Obsidian Tasks and RFC 5545 VTODO.

- ``due``: a day (``YYYY-MM-DD``), or a day and a time with its zone (``YYYY-MM-DDTHH:MM[:SS]`` then ``Z`` or
  ``+HH:MM``): when it is due. It is the deadline's prop (brain.gates), so ``brain task`` writes ``due_source: owner``
  beside it;
- ``scheduled``: a day, when the owner plans to do it;
- ``start``: a day, or a day and a time with its zone: not before;
- ``every``: a recurrence, a subset of RRULE (:func:`parse_every`), the rest refused with its reason;
- ``area``: an area id (lowercase letters, digits and ``-``);
- ``context``: where or with what, ``@words`` separated by spaces or commas (``@phone @home``);
- ``waiting_for``: a person or an event the task waits on (GTD's waiting-for), free text on one line.

**Where they are checked.** On a task: a WorkItem or a Milestone whose kinds take the owner's clause of done (the
``life`` pack's, brain.typologies.OWNER: its ``props.typology``, else its project's ``lifecycle.typologies``), or that
carries ``every``. On any other node they are props like any other: a store that used ``start`` or ``context`` for
something else before them reads as it did (brain.gates and brain.forecast keep reading ``due`` as a deadline).

**Readers tolerate, writers refuse** (GP-1). A value outside the grammar is a note in read mode and an error in strict
mode (CI), so a later engine may widen ``every``; ``brain task`` writes none, and ``brain task done`` refuses to
write the next occurrence of a recurrence it does not read. An unknown prop is kept, as every prop of the store.

**Recurrence.** ``brain task done`` closes the task and writes its next occurrence as a new item (no rewrite of
history): the same title, task fields and kinds, ``recurs_from`` naming the one done, the same ``part_of``
milestones. Its dates move together: the first of ``due``, ``scheduled`` and ``start`` (the anchor) to the first day
the rule gives after it that is after today (a missed occurrence is skipped, never written; a plain monthly or
yearly rule keeps the anchor's day of the month, a shorter month taking its last day), the others by as many days; a task with no date is scheduled on the rule's first day after today. Its id is the task's, its trailing day
replaced by the new one.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from . import graph, schema, typologies

FIELDS = ("due", "scheduled", "start", "every", "area", "context", "waiting_for")
DATES = ("due", "scheduled", "start")   # in this order: the anchor of a recurrence is the first one given
TYPES = ("WorkItem", "Milestone")
OPEN = ("todo", "doing", "blocked")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MOMENT = re.compile(r"^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:\d{2})$")
NAIVE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?$")
AREA = re.compile(r"^[a-z][a-z0-9-]*$")
CONTEXT = re.compile(r"^@[^\s,@]+$")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
UNITS = {"day": "daily", "week": "weekly", "month": "monthly", "year": "yearly"}
WAITING_MAX = 200
SOURCE = "owner"   # the due_source of a due the owner gave (brain task)
KEPT = ("typology", "priority", "priority_reason", "module", "modules_secondary", "due_source")   # a next occurrence's


class TaskError(ValueError):
    """A task field brain task refuses to write, or a task it cannot close as asked."""


# --- the grammar -------------------------------------------------------------------------------------------------

def day_of(value) -> date | None:
    """The day of a ``due``, ``scheduled`` or ``start`` value (a YAML date, a day, a day and a time), None when it
    holds none."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text) if DAY.match(text) else None
    except ValueError:
        return None


def when_error(field: str, value, day_only: bool | None = None) -> str:
    """Why ``value`` is not a ``field`` of the grammar ('' when it is): a day, or (unless ``day_only``, by default for
    ``scheduled``) a day and a time with its zone."""
    day_only = field == "scheduled" if day_only is None else day_only
    if isinstance(value, datetime):
        if day_only:
            return f"{field} is a day (YYYY-MM-DD), not a time"
        return "" if value.tzinfo is not None else f"{field}: a time carries its zone (Z or +HH:MM)"
    if isinstance(value, date):
        return ""
    text = value.strip() if isinstance(value, str) else ""
    if DAY.match(text):
        return "" if day_of(text) else f"{field} {text!r} is no day of the calendar"
    if MOMENT.match(text) and not day_only:
        try:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return f"{field} {text!r} is no time of the calendar"
        return ""
    if day_only:
        return f"{field} {_shown(value)} is a day (YYYY-MM-DD)"
    if NAIVE.match(text):
        return f"{field} {text!r}: a time carries its zone (Z or +HH:MM)"
    return f"{field} {_shown(value)} is a day (YYYY-MM-DD) or a day and a time with its zone (YYYY-MM-DDTHH:MM+01:00)"


@dataclass(frozen=True)
class Rule:
    """A recurrence of the subset: every ``interval`` ``unit``s, on ``weekdays`` (weekly) or ``monthday`` (monthly)."""
    unit: str                         # day, week, month, year
    interval: int = 1
    weekdays: tuple[int, ...] = ()    # 0 Monday .. 6 Sunday: a weekly rule on given days
    monthday: int = 0                 # 1..31: a monthly rule on a given day (a shorter month: its last day)

    def rrule(self) -> str:
        """The RFC 5545 RRULE it stands for (docs/formats.md's VTODO mapping)."""
        parts = [f"FREQ={UNITS[self.unit].upper()}"]
        if self.interval > 1:
            parts.append(f"INTERVAL={self.interval}")
        if self.weekdays:
            parts.append("BYDAY=" + ",".join(WEEKDAYS[d][:2].upper() for d in self.weekdays))
        if self.monthday:
            parts.append(f"BYMONTHDAY={self.monthday}")
        return ";".join(parts)


def parse_every(value) -> Rule:
    """The recurrence of ``every``: ``daily``, ``weekly``, ``monthly``, ``yearly``; ``weekly:mon`` or
    ``weekly:mon,thu``; ``monthly:N`` (1 to 31); ``every N days``, ``weeks``, ``months`` or ``years`` (``every week``
    too). Anything else raises TaskError with its reason (an RRULE, a time of day, an end, a word it does not know)."""
    text = " ".join(value.split()).lower() if isinstance(value, str) else ""
    if not text:
        raise TaskError(f"every {_shown(value)}: a recurrence (daily, weekly:mon, monthly:1, every 3 days)")
    if text.startswith(("freq=", "rrule:")):
        raise TaskError(f"every {value!r}: an RRULE is written in the subset (daily, weekly:mon, monthly:1, every 3 "
                        "days), which docs/formats.md maps to RRULE")
    if text in UNITS.values():
        return Rule(next(u for u, w in UNITS.items() if w == text))
    m = re.fullmatch(r"weekly:([a-z,]+)", text)
    if m:
        days = [d for d in m.group(1).split(",") if d]
        if not days or any(d not in WEEKDAYS for d in days):
            raise TaskError(f"every {value!r}: weekly names days among {', '.join(WEEKDAYS)}")
        return Rule("week", weekdays=tuple(sorted({WEEKDAYS.index(d) for d in days})))
    m = re.fullmatch(r"monthly:(-?\d+)", text)
    if m:
        n = int(m.group(1))
        if not 1 <= n <= 31:
            raise TaskError(f"every {value!r}: monthly names a day of the month, 1 to 31 (a shorter month takes its "
                            "last day)")
        return Rule("month", monthday=n)
    m = re.fullmatch(r"every (?:(\d+) )?(day|week|month|year)s?", text)
    if m:
        n = int(m.group(1) or 1)
        if n < 1:
            raise TaskError(f"every {value!r}: at least every 1 {m.group(2)}")
        return Rule(m.group(2), interval=n)
    if re.search(r"\b(hours?|minutes?|seconds?|hourly)\b", text):
        raise TaskError(f"every {value!r}: a task recurs by days at least (a time of day is its due's)")
    if re.search(r"\b(until|times|count)\b", text):
        raise TaskError(f"every {value!r}: a recurrence has no end in the subset (drop the task to end it)")
    raise TaskError(f"every {value!r} is not in the subset: daily, weekly, monthly, yearly, weekly:mon[,thu], "
                    "monthly:N, every N days|weeks|months|years")


def next_day(rule: Rule, after: date, day: int = 0) -> date:
    """The first day after ``after`` that ``rule`` gives, ``after`` being one of its days (its phase); ``day``, the
    day of the month a plain monthly or yearly rule keeps (its anchor's: 31 stays 31 after a 30-day month), else
    ``after``'s."""
    if rule.unit == "day":
        return after + timedelta(days=rule.interval)
    if rule.unit == "week":
        if not rule.weekdays:
            return after + timedelta(weeks=rule.interval)
        later = [d for d in rule.weekdays if d > after.weekday()]
        if later:   # another of its days this week
            return after + timedelta(days=later[0] - after.weekday())
        monday = after - timedelta(days=after.weekday()) + timedelta(weeks=rule.interval)
        return monday + timedelta(days=rule.weekdays[0])
    months = rule.interval * (12 if rule.unit == "year" else 1)
    if rule.unit == "month" and rule.monthday:
        this = date(after.year, after.month, min(rule.monthday, calendar.monthrange(after.year, after.month)[1]))
        if this > after:   # its day of this month is still ahead
            return this
    y, m = divmod(after.month - 1 + months, 12)
    year, month = after.year + y, m + 1
    want = rule.monthday or day or after.day
    return date(year, month, min(want, calendar.monthrange(year, month)[1]))


def field_errors(props: dict, areas=None) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the task fields of ``props``: a field outside its grammar is an error; an area that
    ``areas`` (a list of the project's areas, when a caller has one) does not hold is a warning."""
    errors: list[str] = []
    warnings: list[str] = []
    for field in DATES:
        if props.get(field) not in (None, ""):
            why = when_error(field, props[field])
            if why:
                errors.append(why)
    if props.get("every") not in (None, ""):
        try:
            parse_every(props["every"])
        except TaskError as exc:
            errors.append(str(exc))
    area = props.get("area")
    if area not in (None, ""):
        if not (isinstance(area, str) and AREA.match(area)):
            errors.append(f"area {_shown(area)} is an area id (lowercase letters, digits and '-')")
        elif isinstance(areas, list) and areas and area not in areas:
            warnings.append(f"area {area!r} is not one of the project's areas ({', '.join(map(str, areas))})")
    ctx = props.get("context")
    if ctx not in (None, "") and not contexts(ctx):
        errors.append(f"context {_shown(ctx)} is one or more @words (@phone @home)")
    wait = props.get("waiting_for")
    if wait not in (None, "") and not (isinstance(wait, str) and "\n" not in wait.strip()
                                       and len(wait) <= WAITING_MAX):
        errors.append(f"waiting_for is one line of text, {WAITING_MAX} characters at most")
    return errors, warnings


def contexts(value) -> list[str]:
    """The contexts of a ``context`` value (a string of @words, or a list of them), [] when it is not one."""
    if isinstance(value, list):
        words = value
    elif isinstance(value, str):
        words = value.replace(",", " ").split()
    else:
        words = []
    return [w for w in words] if words and all(isinstance(w, str) and CONTEXT.match(w) for w in words) else []


def _shown(value) -> str:
    text = repr(value)
    return text if len(text) <= 60 else text[:57] + "..."


# --- which nodes are tasks -----------------------------------------------------------------------------------------

def is_task(node: dict, cat: typologies.Catalog, lifecycle=None) -> bool:
    """Whether ``node`` is a task: a WorkItem or a Milestone whose kinds take the owner's clause of done, or that
    carries ``every``."""
    if node.get("type") not in TYPES:
        return False
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    return props.get("every") not in (None, "") or owned(props, cat, lifecycle)


def owned(props: dict, cat: typologies.Catalog, lifecycle=None) -> bool:
    """Whether an item of ``props`` is the owner's to close: it takes the owner's clause of done (a life item,
    brain.typologies.OWNER) and no clause a PR or a later engine's evidence proves, by its ``props.typology``, else
    ``lifecycle``'s typologies (in a project of kinds software and life, an item that says no kind of its own is a
    code item)."""
    typs, _ = typologies.item_typologies(props, lifecycle)
    kinds = {c.evidence for c in typologies.item_clauses(cat, typs) if c.evidence}
    return kinds == {typologies.OWNER}


def check(store: Path, cat: typologies.Catalog, lifecycle=None, strict: bool | None = None,
          notes: list[str] | None = None) -> tuple[list[str], list[str]]:
    """``brain check``'s (errors, warnings) on the task fields of the store's tasks (its curated files): a field
    outside its grammar a note in read mode and an error in strict mode (CI). No warning yet: the project's list of
    areas is a later item's (an area is an id)."""
    lc = lifecycle if isinstance(lifecycle, dict) else {}
    errors: list[str] = []
    warnings: list[str] = []
    for _, node in sorted(graph.node_index(store, generated=False).values(), key=lambda fn: str(fn[1].get("id"))):
        if not is_task(node, cat, lc):
            continue
        errs, warns = field_errors(node.get("props") or {})
        for e in errs:
            errors += schema.tolerate(f"task {node['id']}: {e} (docs/formats.md, « Task fields »)", strict, notes)
        warnings += [f"task {node['id']}: {w}" for w in warns]
    return errors, warnings


# --- what brain task writes ------------------------------------------------------------------------------------------

def slug(title: str, prefix: str = "wi-", width: int = 48) -> str:
    """An id from a title: its letters folded to ASCII, lower case, each run of other characters one '-'."""
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii").lower()
    words = re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:width].rstrip("-")
    return prefix + (words or "task")


def free_id(index: dict, nid: str) -> str:
    """``nid``, else ``nid-2``, ``nid-3``...: the first no node of the store answers to (its id or an alias)."""
    def taken(x: str) -> bool:
        return x in index or bool(graph.answering(index, x))
    if not taken(nid):
        return nid
    n = 2
    while taken(f"{nid}-{n}"):
        n += 1
    return f"{nid}-{n}"


def given(**fields) -> dict:
    """The task fields as given to brain task (blanks left out; ``context`` as @words separated by one space),
    ``due_source: owner`` beside a due; TaskError on a field outside the grammar (a writer refuses, whatever the
    mode)."""
    props = {k: (v.strip() if isinstance(v, str) else v) for k, v in fields.items() if k in FIELDS
             and v not in (None, "") and not (isinstance(v, str) and not v.strip())}
    if isinstance(props.get("context"), str):
        props["context"] = " ".join(props["context"].replace(",", " ").split())
    errors, _ = field_errors(props)
    if errors:
        raise TaskError("; ".join(errors))
    if "due" in props:
        props["due_source"] = SOURCE
    return props


@dataclass
class Occurrence:
    """The next occurrence of a recurring task: its id, its props, its anchor field and the day it moved to."""
    id: str
    props: dict
    anchor: str
    day: date


def occurrence(node: dict, index: dict, today: date) -> Occurrence | None:
    """The next occurrence of ``node`` once done, None without ``every``; TaskError when a task field is outside the
    grammar (this engine does not read it: brain update, or brain item set to fix it)."""
    props = node.get("props") if isinstance(node.get("props"), dict) else {}
    if props.get("every") in (None, ""):
        return None
    errors, _ = field_errors(props)
    if errors:
        raise TaskError(f"{node['id']}: {'; '.join(errors)}: its next occurrence would not be written (brain update, "
                        "or brain item set to fix it)")
    rule = parse_every(props["every"])
    anchor = next((k for k in DATES if day_of(props.get(k))), "")
    base = day_of(props[anchor]) if anchor else today
    day = next_day(rule, base, base.day)
    while day <= today:   # the occurrences missed are skipped, never written
        day = next_day(rule, day, base.day)
    out = {k: props[k] for k in FIELDS + KEPT if props.get(k) not in (None, "")}
    for k in DATES:
        if k in out:
            out[k] = _moved(out[k], day - base)
    if not anchor:
        anchor, out["scheduled"] = "scheduled", day.isoformat()
    out["recurs_from"] = node["id"]
    stem = re.sub(r"-\d{4}-\d{2}-\d{2}(?:-\d+)?$", "", str(node["id"]))
    return Occurrence(free_id(index, f"{stem}-{day.isoformat()}"), out, anchor, day)


def _moved(value, shift: timedelta) -> str:
    """A day, or a day and a time, moved by ``shift`` and written as text (its zone kept)."""
    if isinstance(value, (date, datetime)):
        return (value + shift).isoformat()
    text = value.strip()
    if DAY.match(text):
        return (date.fromisoformat(text) + shift).isoformat()
    m = MOMENT.match(text)
    moment = datetime.fromisoformat(text.replace("Z", "+00:00")) + shift
    out = moment.isoformat(timespec="seconds" if m and m.group(4) else "minutes")
    return out.replace("+00:00", "Z") if text.endswith("Z") else out
