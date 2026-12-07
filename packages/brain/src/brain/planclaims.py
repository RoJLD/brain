"""The planner reads claims (wi-brain-claims-planner; spec-brain-multi-seat § 3.2, MS-2, MS-3, MS-5): ``brain next``,
``brain wave plan`` and ``brain brief`` skip an item another worker holds and say who holds it and until when, from
brain.claims' cached list (one ``git fetch`` of ``refs/claims/*``, cached a minute). Zero token.

The claims are read on the planning repo's remote ``origin`` (:data:`REMOTE`, ``brain claim``'s default): a claim
taken with ``brain claim --remote R`` on another remote is not seen by the planner.

**Off** (config.json ``coordination.claims`` off, or unset with one seat or none on this machine: brain.claims.mode),
nothing is read and the text the three commands print is unchanged; their ``--json`` gains additive keys only
(``claims`` with ``mode`` off on ``brain next`` and ``brain wave plan``, ``claim`` empty on ``brain brief``).

**On**, each claim of the project is one of:

- **held**: its lease runs and another worker holds it, another seat or another session of this seat (two sessions
  of one seat are two workers, as ``brain claim`` counts them): the item is out of the startable ones, the quick wins,
  the quick-win slot's candidates and the lots, listed apart as claimed (seat, lot, until when); ``brain brief`` on it
  refuses (exit 1);
- **stale**: its lease has run out: the item is planned as before, its line says whose claim it was and that
  ``brain claim --break ITEM`` takes it down before a lot claims it;
- **this session's**: planned as before, said.

**Unreadable** (claims on, and the remote cannot be read, the planning repo is not a git checkout, or the remote is
public): ``brain next`` and ``brain wave plan`` plan read-only, so they show the plan **degraded**: every item as if
unclaimed, and a line that says the claims could not be read and why; ``brain brief``, which starts a lot, fails
closed (exit 2) with the reason, as brain.claims does.

The marks go on :class:`brain.waves.Plan` (``claims``), which ``waves.next_report`` and ``lots.plan`` read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import claims

REMOTE = "origin"   # the planning repo's remote the claims live on (brain claim's default)
TEXT_MAX = 100      # a field another seat wrote, as the planner prints it
MARKS = str.maketrans({"`": "'", "*": "."})   # the Markdown a field may not carry into a brief


def clean(text: object, n: int = TEXT_MAX, md: bool = True) -> str:
    """A claim's field as one line: whitespace and control characters folded to one space, at most ``n`` characters,
    and with ``md`` a backtick and an asterisk turned to an apostrophe and a dot (another seat wrote it: never a
    newline, a code span or emphasis into a brief's Markdown, nor an escape sequence into a terminal's line; an error
    of git's, ``md`` false, keeps its ``refs/claims/*``)."""
    folded = "".join(ch if ch.isprintable() else " " for ch in str(text or ""))
    folded = folded.translate(MARKS) if md else folded
    folded = " ".join(folded.split())
    return folded if len(folded) <= n else folded[: n - 3] + "..."


@dataclass
class View:
    """The project's claims as the planner reads them."""
    mode: str = "off"
    why: str = ""
    project: str = ""
    seat: str = ""        # this session's seat ('' when none: no claim is this session's)
    session: str = ""     # this session's id ('' when unknown: no claim is this session's)
    read_at: str = ""
    error: str = ""       # claims on and not read: why (the plan degraded, brain brief refuses)
    rows: list[claims.Claim] = field(default_factory=list)   # the project's claims
    now: datetime | None = None

    @property
    def on(self) -> bool:
        return self.mode == "on"

    @property
    def state(self) -> str:
        """``off``, ``read`` or ``unreadable``."""
        return "off" if not self.on else "unreadable" if self.error else "read"

    def kind(self, c: claims.Claim) -> str:
        """``mine`` (this session's), ``stale`` (its lease ran out) or ``held`` (another worker's, live)."""
        if self.seat and self.session and c.seat == self.seat and c.session == self.session:
            return "mine"
        return "stale" if c.stale(self.now) else "held"

    def marks(self) -> dict[str, dict]:
        """Each claimed item's mark: {kind, seat, lot, session, branch, at, lease_until}, its fields cleaned."""
        return {c.item: {"kind": self.kind(c), "seat": clean(c.seat) or "an unknown seat", "lot": clean(c.lot),
                         "session": clean(c.session), "branch": clean(c.branch), "at": clean(c.at),
                         "lease_until": clean(c.lease_until) or "?"}
                for c in self.rows}

    def of(self, kind: str) -> list[str]:
        return sorted(i for i, m in self.marks().items() if m["kind"] == kind)

    def as_dict(self) -> dict:
        """--json's ``claims``: mode, why, state, read_at, error, held, stale, mine (each item: its mark)."""
        m = self.marks()
        return {"mode": self.mode, "why": self.why, "state": self.state, "remote": REMOTE if self.on else "",
                "read_at": self.read_at, "error": self.error,
                **{k: {i: v for i, v in sorted(m.items()) if v["kind"] == k} for k in ("held", "stale", "mine")}}

    def lines(self, only: set[str] | None = None) -> list[str]:
        """The plan's lines on its claims (``only``: these items' alone, a wave's): none when off; the degraded line
        when they could not be read."""
        if not self.on:
            return []
        if self.error:
            return [f"Claims could not be read ({clean(self.error, 300, md=False)}): the plan is shown degraded, any item may "
                    "be held by another worker; brain brief refuses until they can be read (fail closed)"]
        held, stale, m = self.of("held"), self.of("stale"), self.marks()
        if only is not None:
            held, stale = [i for i in held if i in only], [i for i in stale if i in only]
        out = [f"Claims (read {self.read_at} on {REMOTE}): {len(held)} held by another worker, skipped"
               + (f"; {len(stale)} stale" if stale else "")]
        out += [f"  {i}: {note(m[i], i)}" for i in held + stale]
        return out


def note(mark: dict | None, item: str = "") -> str:
    """An item's claim as a row says it: held (by whom, its lot, until when), stale (the command that breaks it), or
    this session's; '' without a claim."""
    if not mark:
        return ""
    lot = f", lot {mark['lot']}" if mark.get("lot") else ""
    if mark["kind"] == "mine":
        return f"claimed by this session{lot}"
    if mark["kind"] == "stale":
        return (f"stale claim of {mark['seat']}{lot}, its lease ran out {mark['lease_until']}: brain claim --break "
                f"{item or 'ITEM'} before a lot claims it")
    return f"claimed by {mark['seat']}{lot}, until {mark['lease_until']}"


def read(root: Path | None, store: Path, project: str, *, fresh: bool = False, now: datetime | None = None,
         env=None) -> View:
    """The project's claims (brain.claims.listing: cached a minute unless ``fresh``), or the view off, or
    unreadable with the reason. Never raises for a claim it cannot read: read-only planning shows it degraded."""
    from . import config, faults, sessions
    env = os.environ if env is None else env
    on, why = claims.mode(config.load(root).data)
    v = View(mode=on, why=why, project=project, now=now or faults.now())
    if not v.on:
        return v
    try:
        v.seat = claims.my_seat(env)
    except claims.ClaimError:
        v.seat = ""   # no seat: no claim is this session's
    v.session = sessions.here(env)["session"]
    if not project:
        v.error = "no project named: the claims are read per project"
        return v
    try:
        st = claims.planning_store(store, REMOTE, root)
        rows, v.read_at = claims.listing(st, fresh=fresh, now=v.now)
    except claims.ClaimError as exc:
        v.error = str(exc)
        return v
    except (OSError, ValueError) as exc:   # never a crash of the plan: degraded, said
        v.error = f"{type(exc).__name__}: {exc}"
        return v
    v.rows = [c for c in rows if c.project == project]
    return v


def mark(plan, view: View | None):
    """``plan`` (brain.waves.Plan) with the view's marks: the items another worker holds are skipped by its readers."""
    if view is not None and view.on and not view.error:
        plan.claims = view.marks()
    return plan
