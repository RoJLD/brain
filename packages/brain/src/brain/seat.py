"""The seat (wi-brain-seat-identity; spec-brain-multi-seat § 3.1, OW-2): where an agent works, ``{machine, harness,
account}``, written ``<machine>/<harness>/<account>``. Zero token, standard library only.

  machine   this machine's name (brain.machine.name: ``$BRAIN_MACHINE``, else the host name).
  harness   the tool that runs the session (``claude-code``, ``cursor``...), a name ``[a-z0-9-]``.
  account   an alias the owner chooses for the account (brain.provenance.safe_alias: never an e-mail address, never
            an account id), with its ``provider`` and ``plan``.

**Where the seats are declared.** ``<BRAIN_HOME>/machine.json`` holds an additive ``seats`` list, each entry
``{account, harness, provider, plan, default}``: the accounts that work on this machine. The **default seat** is
the entry marked ``default`` (else the only one); a session takes it when nothing else says. ``BRAIN_SEAT`` picks
another: an account alias, ``<harness>/<account>`` or the whole ``<machine>/<harness>/<account>`` (a seat of another
machine is refused). Which accounts exist and on which machine is the owner's: ``brain seat set`` prints the plan,
``--apply`` writes machine.json, outside an agent's shell only (brain.detail.refused).

**Where the seat is stamped.** A session record's ``account`` and ``seat`` (brain.provenance, which reads
:func:`current`), a quota reading's ``account`` (brain.quota.observe). The account of a session, the first that
gives one: what its snapshot captured, ``BRAIN_ACCOUNT``, the seat ``BRAIN_SEAT`` names, this machine's default
seat, then config.json ``usage.accounts`` (the entry in force on the session's day). An old row without a seat reads
as this machine's default seat (:func:`of_row`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import machine, provenance

ENV = "BRAIN_SEAT"
FIELDS = ("account", "harness", "provider", "plan", "default")   # a machine.json seats entry's keys
# <machine>/<harness>/<account>, matched whole (sr.schema.json seat): the account an alias (provenance.ALIAS_RE)
SEAT_RE = re.compile(rf"[a-z0-9-]{{1,40}}/{provenance.NAME_RE.pattern}/{provenance.ALIAS_RE.pattern}", re.S)


class SeatError(ValueError):
    """A seat that cannot be declared or picked (an alias that is not one, a seat of another machine...)."""


@dataclass(frozen=True)
class Seat:
    machine: str
    harness: str
    account: str
    provider: str = ""
    plan: str = ""
    default: bool = False

    def __str__(self) -> str:
        return f"{self.machine}/{self.harness}/{self.account}"

    def entry(self) -> dict:
        """Its machine.json ``seats`` entry (the machine is the file's own)."""
        out = {"account": self.account, "harness": self.harness}
        out.update({k: v for k, v in (("provider", self.provider), ("plan", self.plan)) if v})
        return {**out, **({"default": True} if self.default else {})}


def _harness(value) -> str:
    v = value.strip().lower() if isinstance(value, str) else ""
    return v if provenance.NAME_RE.fullmatch(v) else ""


def text(machine_name: str, harness: str, account: str) -> str:
    """The seat's string form, '' when one of its parts is unknown or not one (an alias that is not one)."""
    m, h, a = machine.normalize(machine_name), _harness(harness), provenance.safe_alias(account)
    return f"{m}/{h}/{a}" if m and h and a else ""


def _load(f: Path | None = None) -> dict:
    try:
        data = json.loads((f or machine.machine_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _entry(r) -> Seat | None:
    """A machine.json seats entry read, None when its account is not an alias or its harness not a name."""
    if not isinstance(r, Mapping) or not provenance.safe_alias(r.get("account")):
        return None
    h = provenance.HARNESS if r.get("harness") in (None, "") else _harness(r.get("harness"))
    if not h:
        return None
    return Seat(machine.name(), h, r["account"], provenance._name(r.get("provider")), provenance._plan(r.get("plan")),
                r.get("default") is True)


def declared(data: Mapping | None = None) -> list[Seat]:
    """This machine's seats from machine.json's ``seats`` (``data`` when given): the entries whose account is an
    alias and whose harness is a name (``claude-code`` when it gives none), one per (harness, account); the default
    is the entry marked ``default`` (the first so marked), else the only entry."""
    rows = (data if data is not None else _load()).get("seats")
    out: list[Seat] = []
    for r in rows if isinstance(rows, list) else []:
        s = _entry(r)
        if s is not None and not any((o.harness, o.account) == (s.harness, s.account) for o in out):
            out.append(s)
    marked = next((i for i, s in enumerate(out) if s.default), None)
    if marked is None and len(out) == 1:
        marked = 0
    return [Seat(s.machine, s.harness, s.account, s.provider, s.plan, i == marked) for i, s in enumerate(out)]


def default(seats: list[Seat] | None = None) -> Seat | None:
    """This machine's default seat, None when it declares none (or several and marks none)."""
    return next((s for s in (declared() if seats is None else seats) if s.default), None)


def pick(name: str, seats: list[Seat], harness: str = "") -> Seat:
    """The seat ``name`` (``BRAIN_SEAT``'s value) picks among ``seats``: an account alias (the one of ``harness`` if
    several), ``<harness>/<account>`` or ``<machine>/<harness>/<account>``. SeatError when it names none, or a
    seat of another machine."""
    parts = name.strip().split("/")
    if len(parts) == 3:
        if machine.normalize(parts[0]) != machine.name():
            raise SeatError(f"{ENV}={name}: a seat of {parts[0]}, not of this machine ({machine.name()})")
        parts = parts[1:]
    if len(parts) == 2:
        hit = [s for s in seats if s.harness == _harness(parts[0]) and s.account == parts[1]]
    elif len(parts) == 1:
        hit = [s for s in seats if s.account == parts[0]]
        hit = [s for s in hit if s.harness == harness] or hit if harness else hit
    else:
        hit = []
    if not hit:
        raise SeatError(f"{ENV}={name}: no such seat in {machine.machine_file().as_posix()} (brain seat lists them)")
    return hit[0]


def current(env: Mapping | None = None, harness: str = "", seats: list[Seat] | None = None) -> tuple[Seat | None, str]:
    """(the session's seat, where it comes from): the seat ``BRAIN_SEAT`` picks (``env``, the session's own; None:
    no environment read), else the default seat; (None, why) when there is none. A ``BRAIN_SEAT`` that picks none
    is no seat (said in the why), never the default: a session that asked for a seat never takes another's."""
    seats = declared() if seats is None else seats
    name = (env or {}).get(ENV) if env is not None else ""
    if name:
        try:
            return pick(str(name), seats, harness), ENV
        except SeatError as exc:
            return None, str(exc)
    d = default(seats)
    if d is not None and (not harness or d.harness == harness):
        return d, "default"
    if not seats:
        return None, f"no seat declared in {machine.machine_file().as_posix()} (brain seat set)"
    return None, "no default seat for this harness" if d is not None else "several seats and none is the default"


def of_row(row: Mapping, seats: list[Seat] | None = None) -> str:
    """The seat of a session record or a reading: its own ``seat`` when it is one, else this machine's default seat
    (an old row, from before seats), '' without one."""
    own = row.get("seat")
    if isinstance(own, str) and SEAT_RE.fullmatch(own):
        return own
    d = default(seats)
    return str(d) if d is not None else ""


# --- brain seat set: a plan, then an apply ---

@dataclass(frozen=True)
class Change:
    file: Path
    before: list[dict]
    after: list[dict]
    what: str

    def as_dict(self) -> dict:
        return {"file": self.file.as_posix(), "what": self.what, "before": self.before, "after": self.after,
                "changed": self.before != self.after}

    def line(self) -> str:
        if self.before == self.after:
            return f"{self.what}: nothing to change in {self.file.as_posix()}"
        return f"{self.what} in {self.file.as_posix()}"


def plan(account: str, harness: str = "", provider: str = "", plan_label: str = "", make_default: bool = False,
         remove: bool = False) -> Change:
    """The change ``brain seat set`` would make to machine.json's ``seats``: the seat (``harness``, default
    ``claude-code``; ``account`` an alias) added or updated (provider, plan, default), or removed. SeatError for an
    alias that is not one, a harness that is not a name, a seat to remove that is not there."""
    h = _checked(account, harness, provider, plan_label)
    before = [s.entry() for s in declared()]
    key = (h, account)
    old = next((e for e in before if (e["harness"], e["account"]) == key), None)
    where = f"{machine.name()}/{h}/{account}"
    if remove:
        if old is None:
            raise SeatError(f"{h}/{account}: no such seat on {machine.name()}")
        after = [e for e in before if e is not old]
        orphan = old.get("default") and len(after) > 1   # one left is the default by itself; several: none is
        return Change(machine.machine_file(), before, after, f"remove the seat {where}" + (
            "; it was the default and no other is: mark one with --default" if orphan else ""))
    new = _merged(old or {}, Seat(machine.name(), h, account, provenance._name(provider),
                                  provenance._plan(plan_label), make_default or not before))
    after = [new if (e["harness"], e["account"]) == key else _undefault(e, make_default) for e in before]
    after += [] if old else [new]
    what = f"{'update' if old else 'add'} the seat {where}" + (" (the default)" if new.get("default") else "")
    return Change(machine.machine_file(), before, after, what)


def _merged(old: dict, given: Seat) -> dict:
    """The entry ``given`` names, what it leaves empty kept from ``old`` (an update keeps what it does not name)."""
    return Seat(given.machine, given.harness, given.account, given.provider or old.get("provider", ""),
                given.plan or old.get("plan", ""), given.default or bool(old.get("default"))).entry()


def _undefault(entry: dict, other_is_default: bool) -> dict:
    return {k: v for k, v in entry.items() if k != "default"} if other_is_default else entry


def _checked(account: str, harness: str, provider: str, plan_label: str) -> str:
    """The harness's name once each value is one (SeatError for the first that is not)."""
    h = _harness(harness or provenance.HARNESS)
    for bad, why in ((not provenance.safe_alias(account), f"{account!r}: an alias (letters, digits, '.', '-', '_'; "
                                                          "never an e-mail address or an account id)"),
                     (not h, f"{harness!r}: a harness name ([a-z0-9-])"),
                     (provider and not provenance._name(provider), f"{provider!r}: a provider name ([a-z0-9-])"),
                     (plan_label and not provenance._plan(plan_label),
                      f"{plan_label!r}: a plan's label (no '@', no account id, 40 characters at most)")):
        if bad:
            raise SeatError(why)
    return h


def apply(change: Change) -> None:
    """machine.json's ``seats`` replaced by the plan's, every other key kept (written atomically). SeatError when
    machine.json changed since the plan, cannot be written, or holds no identity (a doubt on it: brain doctor). The
    entries declared() cannot read (an alias that is not one, a harness that is not a name) are kept as they were."""
    from . import config, stateio

    if not _load(change.file).get("name"):   # no first sight yet: written first, so the identity keeps its local id
        machine.identity(config.load().data)
    data = _load(change.file)
    if not data.get("name"):   # a doubt wrote no first sight: seats alone would stand for an identity forever
        raise SeatError(f"{change.file.as_posix()} holds no first sight of this machine (a doubt on its identity): "
                        "brain doctor says which; seats once it is cleared")
    if [s.entry() for s in declared(data)] != change.before:
        raise SeatError(f"{change.file.as_posix()} changed since the plan: run brain seat set again")
    rows = data.get("seats")
    unread = [r for r in rows if _entry(r) is None] if isinstance(rows, list) else []
    data["seats"] = change.after + unread
    data.setdefault("v", machine.V)
    try:
        stateio.write_atomic(change.file, json.dumps(data, indent=1) + "\n")
    except OSError as exc:
        raise SeatError(f"{change.file.as_posix()}: {exc}") from exc
