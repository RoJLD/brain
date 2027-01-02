"""The account's lift of the usage guard (wi-brain-usage-allow-across-machines): with config.json
``usage.guard.allow_scope: "account"``, ``brain usage allow`` typed on one machine also lifts, on the brain's other
machines, the checks that measure the account's quota (:data:`brain.governor.ACCOUNT`), and ``--hours 0`` ends them
there. Standard library and git only.

**The line, ``brain.allow/v1``.** One JSON object per line of ``streams/allow/owner.jsonl`` on the machine's branch of
the seat stream (brain.stream): ``v`` (1), ``kind`` (``allow``), ``at`` (UTC, to the millisecond), ``machine``,
``account`` (the alias of that machine's default seat, '' when it declares none), ``checks`` (each check it lifts,
critical, wave_quota or warn, with its allows: when each was typed and its end, ``[{"at": ..., "until": ...}]``; empty:
the lift is ended), ``reason``, and ``sig``, the signature of brain.msg over the rest under a namespace of its own
(:data:`NAMESPACE`), so that no signed message is ever a lift. Each line says the whole of the account's lift, so the
newest alone decides (its ``at``; an end wins a tie): an older line that arrives late changes nothing.

**What counts for nothing**: a line unsigned, badly signed, of a machine whose key config.json does not declare, on
another machine's branch, malformed, of a later ``v``, of another account than this machine's when both are known,
dated more than :data:`SLACK` ahead, or that ends before it starts. Each line is judged alone: a broken one never stops
the reading of the others. An allow holds :data:`MOST` after it was typed at most, whatever the line claims, and one
carried by a later line keeps its own times: an allow never renews another. The signatures that fail are counted
(:data:`TRIES` per machine): past them, a lift older than what could not be judged is not believed.

**An end is never undone.** Each machine keeps the time of every end it has read or that was typed on it, in
``<BRAIN_HOME>/usage/allow-ended.jsonl`` (:func:`ended`): an allow typed no later than the newest counts for nothing
here, whatever becomes of the end's line, of its machine's key or of its branch, and whichever line carries it: a
machine that has not read the end may still send that allow with a newer one. A time more than SLACK ahead (a clock
that was wrong) is kept as soon as it is read (the :data:`AHEAD` newest of a reading) and waits for its hour: an allow
typed meanwhile stops then, and the command says so (:meth:`Account.stops`).

**Beside this machine's allow.json** (brain.governor), whose ``account`` then says these checks as the line does, and
``account_of`` whose they are: a machine whose default seat names another account since ignores them. The account's
newest word decides in its place when it is as new.

**The hook** (:class:`Account`) looks only when one of these checks holds, for :data:`LOOK` seconds, its git calls and
its wait included. It reads the newest line from ``<BRAIN_HOME>/stream/<key>/allow.json`` (derived: rebuilt from the
stream once a push or a fetch moved it, or the declared keys changed) and checks its signature again; an ordinary look
runs no git. When the last fetch is a minute old it starts a detached one (the SessionStart hook's), at most once a
minute, and waits :data:`WAIT` seconds for it at most, only if the call would be stopped. A ledger that another process
holds locked adds its own wait: :data:`KEEP` for an end noted here, brain.timing's for each line of the guards ledger,
as in any decision. Whatever fails leaves this machine's allow.json and the ends it knows to decide, as with the
``machine`` scope.

**The trust**: a session may use its machine's signing key, so the signature proves the machine, never the owner. What
keeps a lift the owner's is what keeps allow.json theirs: the guards refuse ``brain usage allow`` to a session, and a
write that names one of these files (:func:`brain.governor.owners_file`; docs/guards.md says what passes); no other
command writes this line, and :func:`allow` sends nothing from an agent's session.
"""

from __future__ import annotations

import contextlib
import json
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, governor, machine, msg, paths, provenance, stream, timing

V = 1
KIND = "allow"                       # the stream's kind: streams/allow/
WRITER = "owner"                     # one writer per machine: the owner's terminal
NAMESPACE = "brain-allow"            # the sshsig namespace: a message's signature (brain-msg) verifies no lift
FIELDS = ("v", "kind", "at", "machine", "account", "checks", "reason", "sig")
LIFT_FIELDS = ("at", "until")        # of each allow of a check
MOST = timedelta(hours=24)           # a check never stays lifted longer than this after it was allowed
SLACK = timedelta(minutes=5)         # two machines' clocks apart: a line dated further ahead makes no sense yet
REASON_MAX = 200
TRIES = 20                           # the signatures that may fail per machine at a rebuild, the newest lines first
AHEAD = 20                           # the lifts dated ahead that one --hours 0 ends, the ends that one reading keeps
                                     # and, by the hook, those dated ahead: the newest first
FETCH_EVERY = 60.0                   # seconds between two fetches the hook starts
# A fetch noted a moment ago may be stamped a hair after time.time(), which on Windows before Python 3.13 moves by
# 15.6 ms steps, coarser than the file's stamp: that much ahead is now. Further ahead, the clock was set back and the
# note says nothing. brain.guards' CLOCK_SKEW_S, written again here: importing guards would slow the hook by 0.1 s.
CLOCK_SKEW = 2.0
WAIT = 3.0                           # seconds the hook waits for one, when the call would be stopped
LOOK = 5.0                           # seconds the hook gives the look, its git calls and that wait included
KEEP = 0.5                           # seconds the hook waits for the lock of the ends' file, then writes without it
REMOTE_KEPT = 3600.0                 # seconds the hook keeps the remote's URL git gave
SEND_TIMEOUT = 15                    # seconds the command gives its fetch, then its push
LONG_AGO = datetime(1970, 1, 1, tzinfo=timezone.utc)

Lift = tuple[str, datetime, datetime]   # one allow of one check: the check, when it was typed, its end


# --- times ---

def _trim(t: datetime) -> datetime:
    """``t`` in UTC, to the millisecond a line keeps."""
    t = t.astimezone(timezone.utc)
    return t.replace(microsecond=t.microsecond // 1000 * 1000)


def _when(text) -> datetime | None:
    """The time ``text`` says, None for anything else, a date no calendar holds included."""
    try:
        t = governor._dt(text)
        return _trim(t) if t else None
    except (OverflowError, ValueError):
        return None


def _ms(t: datetime) -> str:
    t = _trim(t)
    return f"{t:%Y-%m-%dT%H:%M:%S}.{t.microsecond // 1000:03d}Z"


def _utc(t: datetime) -> str:
    return f"{t:%Y-%m-%d %H:%M} UTC"


def _until(ends: dict[str, datetime], verb: str = "") -> str:
    """``critical, warn until 2026-11-04 11:00 UTC``: the checks that end together said once."""
    by: dict[str, list[str]] = {}
    for c, t in ends.items():
        by.setdefault(_utc(t), []).append(c)
    return "; ".join(f"{', '.join(checks)}{verb} until {t}" for t, checks in by.items())


# --- the lifts ---

def _ends(lifts) -> dict[str, datetime]:
    """{check: until when ``lifts`` lift it}."""
    return {c: max(t for k, _, t in lifts if k == c) for c in governor.ACCOUNT if any(k == c for k, _, _ in lifts)}


def _kept(lifts) -> list[Lift]:
    """``lifts`` without those a later allow of the same check makes useless. A longer one stays beside a later one: an
    allow never shortens a lift, and an end typed between the two ends the first only."""
    out: list[Lift] = []
    for c, at, until in sorted(set(lifts), key=lambda x: x[1:], reverse=True):
        if until > _ends(out).get(c, LONG_AGO):
            out.append((c, at, until))
    return out


def _data(lifts) -> dict[str, list[dict[str, str]]]:
    """``lifts`` as a line's ``checks`` and allow.json's ``account`` say them."""
    return {c: [dict(zip(LIFT_FIELDS, (_ms(at), _ms(t)))) for k, at, t in lifts if k == c] for c in _ends(lifts)}


# --- the line ---

@dataclass(frozen=True)
class Word:
    """What a line says: typed on ``machine`` at ``at``, the allows it carries; none: the lift is ended."""
    machine: str
    at: datetime
    lifts: list[Lift]
    reason: str = ""
    account: str = ""


def parse(rec) -> Word | None:
    """A line as the word it says, None when it counts for nothing; its signature and the time it is dated ahead of now
    are not judged here."""
    try:
        return _parse(rec)
    except Exception:   # noqa: BLE001 - one broken line (a date past the calendar's) never stops the others
        return None


def _parse(rec) -> Word | None:
    if not isinstance(rec, dict) or type(rec.get("v")) is not int or rec["v"] != V or rec.get("kind") != KIND:
        return None
    at, checks, account = _when(rec.get("at")), rec.get("checks"), rec.get("account", "")
    if at is None or not isinstance(rec.get("machine"), str) or not isinstance(checks, dict) or \
            (account != "" and not provenance.safe_alias(account)):
        return None
    lifts = [(c, _when(row["at"]), _when(row["until"]))    # never memory, sessions, brainstorms
             for c in governor.ACCOUNT for row in checks.get(c, ())]
    if checks and (not lifts or any(made is None or t is None or not made <= at < t for _, made, t in lifts)):
        return None
    reason = rec["reason"] if isinstance(rec.get("reason"), str) else ""
    return Word(rec["machine"], at, [(c, made, min(t, made + MOST)) for c, made, t in lifts],
                " ".join(reason.split())[:REASON_MAX], account)


def _signed(rec: dict) -> bool:
    """Whether a line carries what may be its machine's signature: one that does not costs no check."""
    sig = rec.get("sig")
    return isinstance(sig, dict) and isinstance(sig.get("data"), str) and sig.get("key") == f"machine:{rec['machine']}"


def _verified(rec: dict, keys: dict) -> bool:
    try:
        return msg.verify(rec, rec["machine"], keys, namespace=NAMESPACE)[0] == "verified"
    except Exception:   # noqa: BLE001 - as in parse: this line alone counts for nothing
        return False


def _same_account(theirs: str | None, ours: str) -> bool:
    return not theirs or not ours or theirs == ours


def _scan(st: stream.Store, keys: dict, account: str, now: datetime, known: list[datetime], every: bool) -> dict:
    """The lines that decide, as they were written, each None without one: ``line``, the newest that counts and whose
    signature verifies; ``ahead``, the newest dated more than SLACK ahead. And {when an end is dated: its machine}, the
    AHEAD newest of each: ``past`` (one of ``known``, the ends this machine has kept, is not checked again) and
    ``ends``, those dated ahead (all of them with ``every``); with ``every``, ``later``: when each lift dated ahead is
    dated, unless an end of the same time is there already, and ``clocks``: {a time dated ahead: the machine whose clock
    gave it}, a lift's before that of the end that covers it."""
    found = [(w, rec) for m, _, rec in stream.records(st, KIND).lines
             if m in keys and (w := parse(rec)) and _signed(rec) and _same_account(w.account, account)]
    found.sort(key=lambda x: (x[0].at, not x[0].lifts, x[0].machine), reverse=True)
    out: dict = {"line": None, "ahead": None, "past": {}, "ends": {}, "later": [], "clocks": {}}
    failed: Counter = Counter()
    over = set()     # the times dated ahead that are settled: an end is there, or one is to be sent
    hidden = False   # a newer line than this one could not be judged: only an end is believed from here
    for w, rec in found:
        ahead = w.at > now + SLACK
        enough = (not every or len(out["later"]) >= AHEAD) if w.lifts else not every and len(out["ends"]) >= AHEAD
        if ahead and out["ahead"] and enough or \
                not ahead and out["line"] and (w.lifts or len(out["past"]) >= AHEAD):
            continue
        if not ahead and out["line"] and w.at in known:
            out["past"][w.at] = w.machine
        elif failed[w.machine, ahead] >= TRIES:
            hidden = hidden or not ahead
        elif hidden and w.lifts:
            continue
        elif not _verified(rec, keys):
            failed[w.machine, ahead] += 1
        elif ahead:
            out["ahead"] = out["ahead"] or rec
            if not w.lifts:
                out["ends"].setdefault(w.at, w.machine)
                out["clocks"].setdefault(w.at, w.machine)
            else:
                out["clocks"][w.at] = w.machine
                if w.at not in over:
                    out["later"].append(w.at)
            over.add(w.at)
        else:
            out["line"] = out["line"] or rec
            if not w.lifts:
                out["past"].setdefault(w.at, w.machine)
    return out


# --- what this machine keeps ---

def _ended_times() -> list[datetime]:
    try:
        lines = governor.ended_file().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            rec = json.loads(ln)
        except (ValueError, RecursionError):
            continue
        if isinstance(rec, dict) and (at := _when(rec.get("at"))):
            out.append(at)
    return out


def ended(now: datetime) -> datetime | None:
    """When the account's lift was last ended, as far as this machine has known: an allow not newer counts for nothing.
    A time more than SLACK ahead of ``now`` (typed under a wrong clock) is left out until its hour."""
    return max((t for t in _ended_times() if t <= now + SLACK), default=None)


def typed(override: dict | None, now: datetime, account: str) -> list[Lift]:
    """What allow.json lifts of the checks of ``account``, this machine's: its ``account``, nothing when that is for
    another one (``account_of``), else (written with the ``machine`` scope) its checks under its own times. One allowed
    more than SLACK ahead of ``now``, or at no time, is older than any other word."""
    if not isinstance(override, dict) or not _same_account(override.get("account_of"), account):
        return []
    part = override.get("account")
    if not isinstance(part, dict):
        part = {c: [override] for c in governor.ACCOUNT if c in governor.lifted_checks(override)}
    out = []
    for c in governor.ACCOUNT:
        for row in part.get(c) if isinstance(part.get(c), list) else []:
            if isinstance(row, dict) and (until := _when(row.get("until"))):
                at = _when(row.get("at"))
                out.append((c, at if at and at <= now + SLACK else LONG_AGO, until))
    return out


def _alias() -> str:
    """The account of this machine's default seat (brain.seat), '' when it declares none."""
    from . import seat
    d = seat.default()
    return d.account if d else ""


def _mtime(f: Path) -> float | None:
    try:
        return f.stat().st_mtime
    except OSError:
        return None


class Account:
    """The account's lift as this machine reads it, for one decision (``hook``: in LOOK seconds, the stream's store
    never made) or one command; opened at the first look."""

    def __init__(self, cwd: str, override: dict | None, now: datetime, hook: bool = True):
        self.cwd, self.now, self.override, self.hook = cwd, now, override, hook
        self.root: Path | None = None
        self.cfg_data: dict = {}
        self.keys: dict[str, dict] = {}
        self.account = ""
        self.st: stream.Store | None = None   # None: no stream that syncs here
        self.word: Word | None = None         # the newest line that counts
        self.ahead: Word | None = None        # the newest dated ahead of now
        self.later: list[datetime] = []       # a command's: when each lift dated ahead is dated (_scan)
        self.clocks: dict[datetime, str] = {}   # a command's: whose clock gave each time dated ahead (_scan)
        self.seen = None                      # state.json's stat when the lines were read
        self.opened = self.failed = False
        self.end_at: float | None = None      # when the hook's look is over (time.monotonic)

    # --- reading ---

    def _time(self):
        """What is left of the look, for the git calls of a block."""
        return stream.within(None if self.end_at is None else self.end_at - time.monotonic())

    def open(self) -> None:
        """The declared keys, the account, the stream's store, the newest line."""
        self.opened = True
        self.end_at = time.monotonic() + LOOK if self.hook else None
        cfg = config.load(Path(self.cwd) if self.cwd else None)
        self.root = cfg.file.parent if cfg.file is not None else None
        self.cfg_data = cfg.data if isinstance(cfg.data, dict) else {}
        self.account = _alias()
        self.keys = msg.declared_keys(self.cfg_data)[0]
        if not self.keys:
            return
        try:
            st = stream.open_store(self.root, self.cfg_data, url=self._url() if self.hook else None,
                                   create=not self.hook)
        except stream.StreamError:   # a public remote: brain usage allow says so
            return
        self.st = st if st.sync else None
        self.read(fresh=not self.hook)   # the derived file keeps one line dated ahead: a command wants them all

    def _url(self) -> str:
        """The remote's URL as git gave it, kept while the repo's own configuration did not move, an hour at most."""
        name = stream.settings(self.cfg_data).get("remote")
        key = [str(self.root), name, governor._stat(self.root / ".git" / "config") if self.root else None]
        f = paths.brain_home() / "cache" / "allow-remote.json"
        kept = governor._read_json(f)
        if isinstance(kept, dict) and kept.get("key") == key and isinstance(kept.get("url"), str) and \
                isinstance(kept.get("at"), (int, float)) and 0 <= time.time() - kept["at"] < REMOTE_KEPT:
            return kept["url"]
        with self._time():
            url = stream.remote_url(self.root, self.cfg_data)
        if url:
            self._keep(f, {"key": key, "url": url, "at": time.time()})
        return url

    @staticmethod
    def _keep(f: Path, data: dict) -> None:
        """A derived file written whole; one that cannot be is made again at the next look."""
        with contextlib.suppress(OSError):
            governor._write_whole(f, data)

    def read(self, fresh: bool = False) -> None:
        """The newest line, from the derived file while nothing moved since it was written (``fresh``: never)."""
        self.word, self.ahead, self.later, self.clocks = None, None, [], {}
        if self.st is None:
            return
        self.seen = governor._stat(self.st.home / "state.json")
        if not (self.st.repo / "HEAD").is_file():
            return   # nothing was ever read here
        f = self.st.home / "allow.json"
        key = [self.seen, {m: k["sign"] for m, k in sorted(self.keys.items())}, self.account]
        kept = governor._read_json(f)
        kept = kept if isinstance(kept, dict) and kept.get("v") == V else {}
        if fresh or kept.get("key") != key:
            kept = self._rebuild(f, key, kept.get("line"))
        words = sorted((w for w in map(self._judged, (kept.get("line"), kept.get("ahead"))) if w),
                       key=lambda w: (w.at, not w.lifts))
        now = [w for w in words if w.at <= self.now + SLACK]
        self.word, self.ahead = now[-1] if now else None, words[-1] if words and words[-1] not in now else None
        if self.word and not self.word.lifts:
            self.remember({self.word.at: self.word.machine})

    def _judged(self, rec) -> Word | None:
        """A line of the derived file, judged again: anything may have written it."""
        w = parse(rec)
        return w if w and w.machine in self.keys and _same_account(w.account, self.account) and \
            _verified(rec, self.keys) else None

    def _rebuild(self, f: Path, key: list, before) -> dict:
        """The derived file written again; a lift of another machine that still holds, or an end, read for the first
        time is a line of the guards ledger."""
        with self._time():
            found = _scan(self.st, self.keys, self.account, self.now, _ended_times(), not self.hook)
        self.later, self.clocks = found["later"], found["clocks"]
        self.remember({**found["ends"], **found["past"]})
        data = {"v": V, "key": key, "line": found["line"], "ahead": found["ahead"]}
        self._keep(f, data)
        w = parse(found["line"])
        # hooks that run at once may each write this line: it says what was read, and no lock is worth the wait here
        if w and found["line"] != before and w.machine != self.st.machine and w.at > self.now - MOST and \
                ((lifts := self._live(w.lifts)) or not w.lifts):
            self._ledger(w, "allowed" if lifts else "ended", self.reason(w), lifts)
        return data

    def remember(self, ends: dict[datetime, str]) -> bool:
        """The time of each end ({when: its machine}) kept here for good (:func:`ended`), an older one than those known
        too: the newest may be of a clock put right since. Written at once: the file's lock is waited for once. False
        when they cannot be written."""
        known = _ended_times() if ends else []
        new = [at for at in sorted(ends) if at not in known]
        try:
            if new:
                timing.append_text(governor.ended_file(), "".join(
                    timing.line({"v": V, "at": _ms(at), "machine": ends[at]}) for at in new),
                    timeout=KEEP if self.hook else None)
        except OSError as exc:
            _log("governor account end", exc)
            return False
        return True

    def _ledger(self, w: Word, decision: str, reason: str, lifts: list[Lift]) -> None:
        """A line of the guards ledger for ``w``, a word of another machine, and ``lifts``, what it lifts here."""
        ends = _ends(lifts)
        governor._ledger({"check": "allow", "decision": decision, **({"why": "ended"} if decision == "ended" else {}),
                          "from": w.machine, "checks": list(ends), "since": _ms(w.at),
                          "until": _ms(max(ends.values(), default=w.at)),
                          **({"ends": {c: _ms(t) for c, t in ends.items()}} if len(set(ends.values())) > 1 else {}),
                          "reason": reason})

    def reason(self, w: Word) -> str:
        """The reason a line gives, screened as a message's subject is."""
        return "(reason held back)" if msg.screen_text(w.reason, self.cfg_data) else w.reason

    # --- what is lifted now ---

    def _live(self, lifts, *others: datetime | None) -> list[Lift]:
        """Those of ``lifts`` not over yet and typed after the newest end known here, and after ``others``."""
        since = max((t for t in (ended(self.now), *others) if t), default=None)
        return [x for x in lifts if x[2] > self.now and (since is None or x[1] > since)]

    def mine(self) -> list[Lift]:
        """What this machine's allow.json still lifts: not what the account's newest word or an end, as new as it,
        decides."""
        return self._live(typed(self.override, self.now, self.account), self.word and self.word.at)

    def carried(self) -> list[Lift]:
        """What the newest line still lifts."""
        return self._live(self.word.lifts if self.word else [])

    def stops(self, lifts) -> dict | None:
        """The first end dated ahead that will stop ``lifts`` before their own end, once this machine's clock is SLACK
        from it: ``at``, ``until`` (when it stops them), ``minutes`` ahead of this clock, ``machine``, whose clock gave
        it ('' when that is not known, or this one). None when none does."""
        at = min((t for t in _ended_times() if t > self.now + SLACK), default=None)
        if at is None or max(_ends(lifts).values(), default=LONG_AGO) <= at - SLACK:
            return None
        who = self.clocks.get(at, "")
        return {"at": _ms(at), "until": _ms(at - SLACK), "minutes": int((at - self.now).total_seconds() // 60),
                "machine": "" if who == machine.name() else who}

    # --- deciding ---

    def _safe(self, do, *args):
        """``do(*args)``. When it fails, the failure goes to errors.log and it is asked again with no stream: this
        machine's allow.json and the ends it knows then decide alone."""
        try:
            if not self.opened:
                self.open()
            return do(*args)
        except (Exception, SystemExit) as exc:
            _log("governor account lift", exc)
            self.st = self.word = self.ahead = None
            self.opened = self.failed = True
            return do(*args)

    def lifted_by(self, check: str, fetch: bool = True, wait: bool = True) -> dict | None:
        """What lifts ``check`` (one of brain.governor.ACCOUNT) now, as its ledger line says it, None when nothing
        does. ``fetch``: a fetch may be started; ``wait``: and waited for, when the call would be stopped."""
        return self._safe(self._lifted_by, check, fetch, wait)

    def _lifted_by(self, check: str, fetch: bool, wait: bool) -> dict | None:
        how = self._how(check)
        if not fetch or self.st is None:
            return how
        try:
            left = self._fetch()
            if how is None and wait and left > 0 and self._came(left):
                self.read()
                how = self._how(check)
        except (Exception, SystemExit) as exc:   # what was read stands
            _log("governor account fetch", exc)
        return how

    def _how(self, check: str) -> dict | None:
        if check in _ends(self.mine()):
            return {"by": "allow"}
        held = [x for x in self.carried() if x[0] == check]
        if not held:
            return None
        w, (_, since, until) = self.word, max(held, key=lambda x: x[2])
        lift = {"from": w.machine, "since": _ms(since), "until": _ms(until), "reason": self.reason(w)}
        return {"by": "allow", **({"lift": lift} if w.machine != self.st.machine else {})}

    def _fetch(self) -> float:
        """Starts a fetch when one is due: another machine is declared, and none was read nor asked for in the last
        minute (noted first: one that fails is not tried again at once). The seconds to wait for the one that runs,
        this call's or another's made meanwhile; 0 when none does."""
        if self.root is None or not set(self.keys) - {self.st.machine}:
            return 0.0
        note = self.st.home / "allow-fetch"
        asked, done = _mtime(note), _mtime(self.st.home / "state.json")
        ago = time.time() - asked if asked is not None else None
        if ago is not None and -CLOCK_SKEW <= ago < FETCH_EVERY:
            return max(0.0, WAIT - max(ago, 0.0)) if done is None or done < asked else 0.0
        age = stream.fetched_age(self.st)
        if age is not None and 0 <= age < FETCH_EVERY:
            return 0.0
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("", encoding="utf-8")
        msg.spawn_fetch([str(self.root)])
        return WAIT

    def _came(self, left: float) -> bool:
        """Whether a fetch noted its end in the stream's state within ``left`` seconds."""
        end = time.monotonic() + left
        end = end if self.end_at is None else min(end, self.end_at)
        while time.monotonic() < end:
            if governor._stat(self.st.home / "state.json") != self.seen:
                return True
            time.sleep(0.05)
        return False

    # --- saying it ---

    def note(self) -> str:
        """The sentence a refusal or a question of a quota check adds: another machine's lift that leaves this check,
        or its end in the last day; '' without one."""
        return self._safe(self._note)

    def _note(self) -> str:
        w = self.word
        if not w or w.machine == self.st.machine:
            return ""
        if lifted := _ends(self.carried()):
            return f" The account's lift does not cover it: {self._words(w, lifted)}."
        if not w.lifts and w.at > self.now - MOST:
            return f" The account's lift was {self._words(w)}."
        return ""

    def line(self) -> str:
        """The account's checks lifted now, in words, for ``brain usage guard``."""
        return self._safe(self._line)

    def _line(self) -> str:
        out = []
        if self.failed or self.st is None:
            out.append(("not read (ledger/errors.log)" if self.failed else "no stream to read (coordination.stream)")
                       + ": this machine's override alone decides")
        mine, lifted = _ends(self.mine()), _ends(self.carried())
        mine = {c: t for c, t in mine.items() if c not in lifted or t > lifted[c]}
        lifted = {c: t for c, t in lifted.items() if c not in mine}
        if mine:
            out.append(f"{_until(mine)}, on this machine only")
        if lifted or (self.word and not self.word.lifts and not mine):
            out.append(self._words(self.word, lifted))
        return "; ".join(out) or "none"

    def _words(self, w: Word, lifted: dict | None = None) -> str:
        why = f" ({reason})" if (reason := self.reason(w)) else ""
        if not w.lifts:
            return f"ended on {w.machine} at {_utc(w.at)}{why}"
        return f"{_until(lifted or _ends(w.lifts))}, from {w.machine}{why}"

    # --- brain usage allow (brain.governor.allow asks the first two) ---

    def still(self, old: dict | None) -> dict | None:
        """This machine's override without the account's checks no longer in force, None when nothing is left of it: an
        allow adds to what still holds, never to what was ended elsewhere or has reached its own end."""
        held = governor.lifted_checks(old)
        own = [c for c in held if c not in governor.ACCOUNT]
        live = {c: t for c, t in _ends(self.carried() + self.mine()).items() if c in held}
        if not own and not live:
            return None
        return {**old, "checks": own + list(live), **({} if own else {"until": governor._iso(max(live.values()))})}

    def part(self, names, until: datetime) -> dict:
        """allow.json's ``account`` once ``names`` are allowed until ``until``: what it lifts already, each allow under
        its own times, and the account's checks among ``names``. What the newest line lifts beside them is added once
        it is known whether they were sent (:func:`allow`); an allow of this machine's checks alone never adds it."""
        at = self.stamp()
        return _data(_kept(self.mine() + [(c, at, until) for c in _of_account(names)]))

    def stamp(self) -> datetime:
        """Now, or just after the newest word or end known here when its machine's clock is ahead: what the owner
        types comes after what this machine has read, and no allow it carries is later than its line."""
        known = [t + timedelta(milliseconds=1) for t in (self.word and self.word.at, ended(self.now)) if t]
        return max([_trim(self.now), *known, *(at for _, at, _ in self.mine())])

    def end_times(self) -> list[datetime]:
        """When an end typed now is dated: now, or as the newest word known here (an end wins a tie); and as each lift
        dated ahead by another clock, which would hold once this one reaches it."""
        at = max(t for t in (_trim(self.now), self.word and self.word.at, ended(self.now)) if t)
        return [at, *sorted(self.later)]

    def merged(self, names, hours: float, at: datetime) -> list[Lift]:
        """What a line sent at ``at`` carries: ``names`` for ``hours``, and what is in force, each allow with the time
        it was typed (an end not read here may have ended it) and its own end, MOST later at most."""
        until = at + max(min(timedelta(hours=hours), MOST), timedelta(milliseconds=1))   # never the shape of an end
        lifts = self.carried() + [(c, made, min(t, made + MOST)) for c, made, t in self.mine()]
        return [x for x in _kept(lifts + [(c, at, until) for c in _of_account(names)]) if x[2] > at]


def _of_account(names) -> list[str]:
    """The account's checks that lifting ``names`` lifts (critical, warn too)."""
    lifted = governor.lifted_checks({"checks": list(names or [])})
    return [c for c in governor.ACCOUNT if c in lifted]


def _log(what: str, exc: BaseException) -> None:
    from .capture import _log_error
    _log_error(what, exc)


# --- brain usage allow -----------------------------------------------------------------------------------------------

def allow(cwd: str, hours: float, reason: str = "", checks=None, now: datetime | None = None) -> tuple[dict, dict]:
    """``brain usage allow`` with the ``account`` scope: (brain.governor.allow's record, written first; what became of
    the account's part). That part: ``sent``; ``checks``, the account's checks lifted now, each with its end, as sent,
    else as they hold here; ``machines``, which will see it; ``why`` it was not sent; ``named``: whether there was
    anything to send; ``stops``, the end dated ahead that will stop them sooner (:meth:`Account.stops`)."""
    now = now or governor._now()
    governor._names(checks, hours)   # a check it never lifts is refused before anything is written
    look, why = Account(cwd, governor.override_until(now), now, hook=False), ""
    try:
        look.open()
    except (Exception, SystemExit) as exc:   # the owner's allow holds here whatever the stream says
        look.st, look.word, look.ahead, look.later, look.clocks = None, None, None, [], {}
        look.failed, why = True, f"{type(exc).__name__}: {exc}"
    held = look.carried()
    theirs = look.word if held and look.word.machine != look.st.machine else None
    names = _of_account(checks)
    said = {"sent": False, "named": bool(names) or hours <= 0, "checks": {}, "machines": [], "why": why,
            "account": look.account}
    if hours <= 0:   # every time, not the first that fails
        said["kept"] = look.remember(dict.fromkeys(look.end_times(), machine.name()))
    rec = governor.allow(hours, reason, look.now, checks, account=look)
    if theirs and hours <= 0:
        look._ledger(theirs, "ended", reason, held)   # another machine's lift, ended here
    if said["named"] and not why:
        try:
            _send(look, said, rec, names, hours, reason)
        except (Exception, SystemExit) as exc:   # said, never raised: the allow holds here already
            said["why"] = str(exc) or type(exc).__name__
    if hours > 0:
        look.override = rec
        held = _kept(look.carried() + look.mine())
        live = _ends(held)
        rec["checks"] = [c for c in rec["checks"] if c not in governor.ACCOUNT or c in live]
        if said["named"]:
            said["checks"] = {c: _ms(t) for c, t in live.items()}
            if held and not said["sent"]:
                _as_lifted(rec, held)   # what is said to hold here does, whatever becomes of another machine's line
            if stops := look.stops(held):
                said["stops"] = stops
        elif live:
            said["in_force"] = look.line()
    return rec, said


def _send(look: Account, said: dict, rec: dict, names: list, hours: float, reason: str) -> None:
    """The word signed, appended to this machine's stream and pushed; ``said`` and allow.json (``rec``) brought up to
    what was sent."""
    from . import vault
    vault.human_only("sending the account's lift")
    me = machine.name()
    undeclared = "" if me in look.keys else (f"config.json declares no key for {me} (coordination.stream.keys): brain "
                                             "msg key init, then brain msg key add")
    if look.st is None:
        if not undeclared:
            stream.open_store(look.root, look.cfg_data)   # a public remote says so itself
        raise msg.MsgError(undeclared or "the stream does not sync: no remote, or coordination.stream.sync is not on")
    try:
        said["read"] = stream.fetch(look.st, timeout=SEND_TIMEOUT).fetched
    except (stream.StreamError, OSError):
        said["read"] = False   # what this machine last read stands
    said["read"] = said["read"] or not set(look.keys) - {me}   # with no other machine, no lift was missed
    look.read(fresh=True)
    if look.ahead and look.ahead.lifts and look.ahead.machine != me:
        gap = (look.ahead.at - look.now).total_seconds()
        said["ahead"] = {"machine": look.ahead.machine, "minutes": int(gap // 60)}
    if hours > 0:
        at = look.stamp()
        words = [(at, look.merged(names, hours, at))]
        _hold(rec, {"account": look.part(names, look.now + timedelta(hours=hours))})   # after what it brought
    else:
        words = [(at, []) for at in look.end_times()]   # again: what the fetch brought may be newer
        said["kept"] = look.remember({at: me for at, _ in words}) and said["kept"]
    if undeclared:   # said once what the fetch brought is ended here, or held beside this allow
        raise msg.MsgError(undeclared)
    held = bool(msg.screen_text(reason, look.cfg_data))
    lines = []
    for at, lifts in words:
        ln = {"v": V, "kind": KIND, "at": _ms(at), "machine": me, "account": look.account, "checks": _data(lifts),
              "reason": "" if held else " ".join(reason.split())[:REASON_MAX]}
        ln["sig"] = msg.sign(ln, me, NAMESPACE)
        if not _verified(ln, look.keys):
            raise msg.MsgError(f"the signing key config.json declares for {me} is not this machine's (brain msg key)")
        lines.append(ln)
    for ln in lines:
        stream.append(look.st, KIND, WRITER, ln, f"allow: {', '.join(ln['checks']) or 'ended'}")
    governor._unlink(look.st.home / "allow.json")   # derived: the next look finds the new line
    said.update(machines=sorted(set(look.keys) - {me}), reason_held_back=held)
    if hours > 0:
        look.word = parse(lines[0])
        _as_lifted(rec, look.word.lifts)   # as the line says it: this machine holds nothing the others do not
    try:
        sync = stream.push(look.st, timeout=SEND_TIMEOUT)
        said.update(sent=sync.pushed, why=sync.error or sync.skipped)
    except stream.StreamError as exc:
        said["why"] = str(exc)
    if not said["sent"]:
        said["why"] += "; the next push carries it: brain msg push"


def _as_lifted(rec: dict, lifts: list[Lift]) -> None:
    """allow.json with ``lifts`` as its account part. It lasts until their last end, or, when it lifts checks of this
    machine's own too, until theirs, which ``lifts`` do not lengthen here. (An allow of its own checks typed later does
    keep the file's end when that is the later one, as any allow: brain.governor.allow.)"""
    own, ends = [c for c in rec["checks"] if c not in governor.ACCOUNT], _ends(lifts)
    _hold(rec, {"checks": own + list(ends), **({} if own else {"until": governor._iso(max(ends.values()))}),
                "account": _data(lifts)})


def _hold(rec: dict, new: dict) -> None:
    """``rec``, allow.json's, with ``new``, written again."""
    rec.update(new)
    try:
        governor._write_whole(governor.allow_file(), rec)
    except OSError as exc:   # it was written a moment ago: what it says then stands
        _log("governor account lift", exc)


def told(said: dict, hours: float) -> str:
    """What became of the account's part: the line ``brain usage allow`` prints for it."""
    who = f"account {said['account']}:" if said.get("account") else "account:"
    if not said["named"]:
        return (f"{who} nothing to send: these checks measure this machine only"
                + (f"; in force: {said['in_force']}" if said.get("in_force") else ""))
    lifted = _until({c: _when(t) for c, t in said["checks"].items()}, " lifted")
    stops = ""
    if end := said.get("stops"):
        stops = (f"; it holds until {_utc(_when(end['until']))} at most: an end is dated {_utc(_when(end['at']))}, "
                 f"{end['minutes']} min ahead of this machine's clock"
                 + (f", by {end['machine']}'s: check both" if end["machine"] else ": check the clocks")
                 + ", and type it again then")
    # an end whose fetch failed, sent or not: what was dated ahead and not read has no end of its own
    unread = ("; the other machines' lifts could not be read first: one made on a clock ahead of this machine's may "
              "still hold, type it again once the remote answers") if hours <= 0 and said.get("read") is False else ""
    if not said["sent"]:
        if hours > 0:
            return f"{who} {lifted}; not sent, it holds on this machine only ({said['why']}){stops}"
        kept = "it holds on this machine only" if said.get("kept") else \
            f"nor kept here ({governor.ended_file()} cannot be written): another machine's lift still holds"
        return f"{who} the end not sent, {kept} ({said['why']}){unread}"
    seen = ", ".join(said["machines"])
    out = (f"{who} {lifted or 'the lift ended'}; "
           + (f"sent, {seen} will see it at their next fetch" if seen else
              "sent, but config.json declares no other machine (coordination.stream.keys)"))
    if seen and not said["read"]:
        out += unread or "; the other machines' lifts could not be read first: this lift replaces theirs"
    if ahead := said.get("ahead"):
        out += (f"; {ahead['machine']}'s clock is {ahead['minutes']} min ahead of this machine's, by its last lift"
                + (", which decides there: check both clocks" if hours > 0 else ": check both"))
    return out + stops + ("; the reason was held back" if said.get("reason_held_back") else "")
