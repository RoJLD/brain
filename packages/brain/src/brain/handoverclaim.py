"""A coordinator's hand-over note taken by one successor (wi-brain-unattended-successor-start): ``brain handover write
--successor-task``, ``brain handover claim`` and ``brain handover task-prompt``. Standard library and brain only, no
network, zero token.

The desktop app starts a session only in a turn the owner typed, so a coordinator at its threshold can only propose
its successor as a card. The owner chose another gesture: a scheduled task of the app with a Manual schedule, which
the owner creates once and the coordinator fires (the app's ``run_scheduled_task``) after writing its note. Its run is
a fresh session with a fixed prompt (:func:`task_prompt`): it knows neither who fired it nor which note it takes over.
This module is the hand-off between the two:

- :func:`offer` writes the note (brain.succession.write_note) and records it as offered to the task the coordinator
  is about to fire; :func:`withdraw` takes an offer back when the note is written again without a task;
- :func:`claim` gives the newest offered note to the session that runs it, once: of two runs, exactly one gets it. A
  note not offered is never taken that way (every note of before this module is one, and a run fired with nothing to
  take must stop at once), nor the session's own, nor one offered more than :data:`OFFER_S` ago. The same session
  asking again gets the same note (a context compacted, a command run twice). ``note`` names one, offered or not: the
  successor started from the card takes its note by name, so that a run fired later finds nothing;
- one successor per coordinator: a note written again by a coordinator whose note was claimed (the next day's is
  another file) is not offered again, and is refused to another session.

The record is ``<BRAIN_HOME>/handover/successions.json`` (``v`` 1, brain.stateio), changed under one lease lock
(brain.filelock, ``handover-claim``: a holder that died is broken)::

    {"v": 1, "notes": {"<note's file name>": {"from": <the writer's app id>, "task": <the task's id>,
                       "successor": <the name written>, "offered_at": <UTC>,
                       "claim": {"host_id", "session", "machine", "at"}}}}

A row without ``claim`` is offered, one without ``offered_at`` was claimed by name. A record that cannot be read, or
that a newer brain wrote, refuses every claim: started afresh, it would give a note twice.

What the app does is not assumed here. Nobody has checked yet whether ``run_scheduled_task`` passes outside a turn
the owner typed, nor whether the run may start sessions of its own, so :data:`NEXT` tells the run to propose a card
where a start is refused. The app records no parent for the run: the guard does not read it as the predecessor's
successor (brain.guards: remote_control, archive), so it leaves that session's archive and Remote Control to the
owner.
"""

from __future__ import annotations

import os
import re
import stat
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import config, filelock, guards, paths, sessions, stateio, succession, timing

V = 1
STATE = "successions.json"
LOCK = "handover-claim"
LOCK_TTL = 60.0    # seconds: on another host's clock only (a holder on this one is judged by its process)
LOCK_WAIT = 30.0   # how long a claim waits for another one to finish
OFFER_S = guards.HANDOVER_NOTE_S   # an offer holds as long as the guard reads the note as a hand-over's
TASK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")   # the app's task id: a folder name
NONE = 3           # brain handover claim's exit when no note waits (1: the one named is another session's)


class Taken(succession.SuccessionError):
    """The note named was claimed by another session, which ``by`` describes."""

    def __init__(self, name: str, by: str):
        self.name, self.by = name, by
        super().__init__(f"{name} was already taken {by}: one successor per coordinator")


def folder() -> Path:
    return paths.brain_home() / guards.HANDOVER_DIR


def state_file() -> Path:
    return folder() / STATE


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _epoch(text: object) -> float | None:
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()


# --- the record ---

def _shape(data: dict) -> str:
    """Why a record on disk cannot be trusted: what this module writes always has ``notes``, each row its writer, and
    a claim names its session. Read as « nobody took it », a damaged one would give a note twice."""
    rows = data.get("notes")
    if not isinstance(rows, dict) or not all(isinstance(r, dict) and r.get("from") for r in rows.values()):
        return "notes is not an object of rows that each name their writer"
    claims = [r["claim"] for r in rows.values() if "claim" in r]
    return "" if all(isinstance(c, dict) and (c.get("host_id") or c.get("session")) for c in claims) else \
        "a claim names no session"


def _load() -> stateio.State:
    """The record, ``notes`` always there; refused when it cannot be read whole (nothing is set aside)."""
    st = stateio.load(state_file(), known=V, check=_shape, aside=False)
    if not st.writable:
        why = st.refusal().removesuffix("nothing written").rstrip(":; ")
        raise succession.SuccessionError(f"{why}; no note is given while who took which is unknown")
    st.data.setdefault("notes", {})
    return st


@contextmanager
def _locked():
    """The record, read and changed by one process at a time; the caller saves it."""
    lock = filelock.Lock(LOCK, LOCK_TTL, what="brain handover claim (who took which note)")
    try:
        lock.acquire(wait=LOCK_WAIT)
    except (filelock.Held, filelock.LockError) as exc:
        raise succession.SuccessionError(str(exc)) from exc
    try:
        yield _load()
    except stateio.StateError as exc:
        raise succession.SuccessionError(str(exc)) from exc
    except OSError as exc:   # the record's write refused by the system: nothing changed
        raise succession.SuccessionError(f"{state_file()} cannot be written ({exc})") from exc
    finally:
        lock.release()


def rows() -> dict[str, dict]:
    """Every note of the record, for a reader (no lock): {note's name: its row}."""
    return _load().data["notes"]


# --- who asks, who has it ---

def _own_ids(who: dict, env=None) -> set[str]:
    """Every app id the session may have written its own note under: the one it claims with, and its environment's
    even where the app's file names another transcript for it (brain.sessions.host_for)."""
    return {who["host_id"], sessions.here(env)["host_id"]} - {""}


def _who(host: str | None, env=None) -> dict:
    """The session that claims: its app id (``host``, else its environment's) and its transcript's id; one is enough
    (whether a scheduled run carries the app's id is not documented)."""
    if host:
        if not sessions.HOST_RE.match(host):
            raise succession.SuccessionError(f"{host!r} is not an app id (local_<uuid>)")
        return {"host_id": host, "session": ""}
    who = {"host_id": sessions.host_for(env=env), "session": sessions.here(env)["session"]}
    if not any(who.values()):
        raise succession.SuccessionError("no session: run it in the session that takes over, or pass --id "
                                         "local_<uuid>")
    return who


def _same(a: dict, b: dict) -> bool:
    """Whether two records name one session: its app id when both have one, else its transcript's."""
    key = "host_id" if a.get("host_id") and b.get("host_id") else "session"
    return bool(a.get(key)) and a.get(key) == b.get(key)


def by(row: dict) -> str:
    """Who claimed a row and when, for a person."""
    c = row.get("claim") or {}
    return f"by {c.get('host_id') or c.get('session') or 'an unnamed session'} at {c.get('at') or 'an unknown time'}"


def _claimed_of(notes: dict, frm: str) -> tuple[str, dict] | None:
    """The claimed note of the coordinator ``frm`` (name, row), None when none is."""
    return next(((n, r) for n, r in sorted(notes.items()) if frm and r.get("from") == frm and r.get("claim")), None)


def _one_writer(name: str, frm: str, notes: dict) -> None:
    """Refuse a note whose name is, in the record, another coordinator's: one row would hold two successions."""
    other = (notes.get(name) or {}).get("from")
    if other and other != frm:
        raise succession.SuccessionError(f"{name} is {other}'s note in {STATE}, not {frm}'s: one name, one coordinator")


# --- the predecessor's side ---

def taken(host: str | None = None, env=None) -> str:
    """Who took over from the session, for a person ('' when nobody did)."""
    if not state_file().exists():
        return ""
    done = _claimed_of(rows(), succession.own_id(host, env))
    return f"{done[0]} was taken {by(done[1])}" if done else ""


def offer(body: str, task: str, *, host: str | None = None, successor: str = "", now: float | None = None,
          env=None) -> Path:
    """Write the session's hand-over note and offer it to the run of the app's scheduled task ``task``; its earlier
    offers are withdrawn. Refused, nothing written, when a session took over from this one already, or when the note's
    name is another coordinator's in the record (two of one name on one day, the first one's file removed)."""
    if not TASK_RE.match(task or ""):
        raise succession.SuccessionError(f"{task!r} is not a scheduled task's id (list_scheduled_tasks gives it)")
    now = time.time() if now is None else now
    host = succession.own_id(host, env)
    with _locked() as st:
        notes = st.data["notes"]
        done = _claimed_of(notes, host)
        if done:
            raise Taken(done[0], by(done[1]))
        _one_writer(succession.note_path(host, now=now).name, host, notes)
        f = succession.write_note(body, host=host, successor=successor, now=now, env=env)
        for name in [n for n, r in notes.items() if r.get("from") == host]:
            del notes[name]
        notes[f.name] = {"from": host, "task": task, "successor": successor, "offered_at": _iso(now)}
        stateio.save(st)
    return f


def withdraw(host: str | None = None, env=None) -> list[str]:
    """Take back the session's offers no session claimed (its note written again without a task: the successor is
    started another way); the notes' names."""
    if not state_file().exists():
        return []
    host = succession.own_id(host, env)
    with _locked() as st:
        notes = st.data["notes"]
        gone = [n for n, r in notes.items() if r.get("from") == host and not r.get("claim")]
        for name in gone:
            del notes[name]
        if gone:
            stateio.save(st)
    return gone


# --- the successor's side ---

def _unfit(f: Path, frm: str) -> str:
    """Why the file ``f`` is not a note of the coordinator ``frm`` to take over ('' when it is)."""
    try:
        s = f.lstat()
    except OSError:
        return "its file is gone"
    if not stat.S_ISREG(s.st_mode):
        return "it is not a regular file"
    if s.st_size > guards.HANDOVER_MAX:
        return f"it is over {guards.HANDOVER_MAX} bytes"
    return "" if succession.first_id(f) == frm else f"it is no longer {frm}'s"


def _closed(name: str, row: dict, notes: dict, own: set[str], now: float) -> str:
    """Why a run does not take the note of ``row`` on its own ('' when it may)."""
    if row.get("claim"):
        return f"already taken {by(row)}"
    if row.get("from") in own:
        return "this session's own"
    at = _epoch(row.get("offered_at"))
    if at is None:
        return "not offered"
    if now - at > OFFER_S:
        return f"offered at {row['offered_at']}, over {OFFER_S // 3600} h ago (--note takes it by name)"
    done = _claimed_of(notes, str(row.get("from") or ""))
    return f"{done[0]} of the same coordinator was taken {by(done[1])}" if done else \
        _unfit(folder() / name, str(row.get("from") or ""))


def _named(note: str) -> Path:
    """The hand-over note ``note`` names (a file name, or a path in the hand-over folder), as the folder spells it:
    one note has one name in the record whatever the case or the spelling asked."""
    given = Path(note) if Path(note).name != note else folder() / note
    try:
        found = next((f for f in sorted(folder().glob("*.md")) if not f.is_symlink() and os.path.samefile(f, given)),
                     None)
    except OSError:
        found = None
    if found is None:
        raise succession.SuccessionError(f"{note} is not a hand-over note of {folder()}")
    return found


def _by_name(note: str, notes: dict, who: dict, own: set[str]) -> str:
    """The name of the note ``note`` asks for, its row made when it was never offered; :class:`Taken` when another
    session has it, or another note of the same coordinator."""
    f = _named(note)
    frm = succession.first_id(f)
    why = _unfit(f, frm) if frm else "it names no coordinator's app id"
    if why:
        raise succession.SuccessionError(f"{f}: {why}")
    if frm in own:
        raise succession.SuccessionError(f"{f} is this session's own note: its successor takes it")
    _one_writer(f.name, frm, notes)
    done = (f.name, notes[f.name]) if notes.get(f.name, {}).get("claim") else _claimed_of(notes, frm)
    if done and not _same(done[1]["claim"], who):
        raise Taken(done[0], by(done[1]))
    notes.setdefault(f.name, {"from": frm})
    return f.name


def _newest(notes: dict, who: dict, own: set[str], now: float) -> tuple[str, list[dict]]:
    """(the note the session has already, else the newest one it may take, '' without any; then why each is not)."""
    names = sorted(notes, key=lambda n: (_epoch(notes[n].get("offered_at")) or 0.0, n), reverse=True)
    mine = [n for n in names if _same(notes[n].get("claim") or {}, who)]
    if mine:
        return max(mine, key=lambda n: str(notes[n]["claim"].get("at"))), []
    why = {n: _closed(n, notes[n], notes, own, now) for n in names}
    name = next((n for n in names if not why[n]), "")
    return name, [] if name else [{"note": n, "why": why[n]} for n in names]


def claim(note: str | None = None, *, host: str | None = None, now: float | None = None, env=None) -> dict:
    """Give this session one hand-over note: the one ``note`` names, else the one it has already, else the newest
    offered: {claimed, again, note, from, child, task, successor, offered_at, claimed_at, skipped}. ``claimed`` is
    False when no note waits, ``skipped`` then saying why each one does not ({note, why}); ``child``: the app records
    the note's writer as the session that started this one; :class:`Taken` when ``note`` is another session's."""
    now = time.time() if now is None else now
    who = _who(host, env)
    own = {host} if host else _own_ids(who, env)
    with _locked() as st:
        notes = st.data["notes"]
        name, skipped = _newest(notes, who, own, now) if note is None else (_by_name(note, notes, who, own), [])
        if not name:
            return {"claimed": False, "again": False, "note": "", "skipped": skipped}
        row = notes[name]
        again = bool(row.get("claim"))
        why = _unfit(folder() / name, row["from"])   # a note it has already: the file removed, its name reused since
        if why:
            raise succession.SuccessionError(f"{name}, which this session took over from {row['from']}: {why}")
        if not again:
            row["claim"] = {**who, "machine": timing.host(), "at": _iso(now)}
            stateio.save(st)
    child = bool(who["host_id"]) and sessions.app_meta(who["host_id"]).get("parent") == row["from"]
    return {"claimed": True, "again": again, "note": (folder() / name).as_posix(), "from": row["from"], "child": child,
            "task": row.get("task") or "", "successor": row.get("successor") or "",
            "offered_at": row.get("offered_at") or "", "claimed_at": row["claim"].get("at") or "", "skipped": []}


# --- what a person and a session read ---

def task_prompt() -> str:
    """The fixed prompt of the owner's Manual scheduled task, pasted once: all that may change is in the claim's own
    output, so that a new engine never asks the owner to paste it again. Its first line carries ``ultracode`` (on at
    every hand-over) and asks for a coordinator (brain.succession.ROOT_WORDS)."""
    return """\
ultracode: you are the next Brain coordinator, started by the owner's Manual scheduled task.

1. Before anything else, run this one command: brain handover claim
2. Exit 0: it gave this session one hand-over note. Read the note it names, then follow the steps it prints.
3. Exit 3: no note waits for a successor. Say so in one line and stop: start nothing and read nothing more.
4. Any other exit: say what the command printed and stop. Never pick a note yourself.
"""


NEXT = """\
next:
  1. Read that note whole: it is your mandate{name}. Its next steps are yours.
  2. Tell {frm} you took over (SendMessage, signed with your own local_ id), so that it stops and its children report
     to you.
  3. {archive}
  4. Start your lots as the note says. Where the app refuses a start in a turn {owner} did not type, propose a card and
     go on with what needs none: a refusal is the app's rule, never to be worked around."""


ARCHIVE = """\
Leave its archive and its Remote Control to {owner}: the app does not record it as the session that started you,
     so the guard does not read you as its successor. Say it in your report rather than asking for it."""
CHILD_ARCHIVE = "It started you: archive it as your brief says, once none of its children blocks."


def lines(r: dict) -> list[str]:
    """A claim's result, for the session that asked."""
    if not r["claimed"]:
        return ["no hand-over note waits for a successor: nothing to take over, stop here"] + \
            [f"  {s['note']}: {s['why']}" for s in r["skipped"][:5]]
    task = f", offered to the task {r['task']} at {r['offered_at']}" if r["task"] else ""
    head = f"{'yours' if r['again'] else 'claimed':<13}{r['note']}"
    name, owner = f" as {r['successor']}" if r["successor"] else "", config.name_of()
    return [head, f"{'from':<13}{r['from']}{task}",
            *NEXT.format(name=name, frm=r["from"], owner=owner,
                         archive=CHILD_ARCHIVE if r["child"] else ARCHIVE.format(owner=owner)).splitlines()]


def listing(notes: dict[str, dict], now: float | None = None) -> list[str]:
    """Each note of the record, the last offered first: waiting, too old, or who took it."""
    now = time.time() if now is None else now
    out = []
    for n in sorted(notes, key=lambda k: (str(notes[k].get("offered_at") or (notes[k].get("claim") or {}).get("at")),
                                          k), reverse=True):
        r = notes[n]
        why = _closed(n, r, notes, set(), now)
        out.append(f"{n}  task {r.get('task') or '-'}  {why or 'waits for its successor'}")
    return out or ["no hand-over note was offered or taken"]
