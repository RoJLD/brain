"""The machine's test-worker pool (wi-brain-test-semaphore; spec-brain-parallel-lots G7, the owner's PL-3 of
2026-11-24): the test suites running at once on one machine take their pytest-xdist workers from one pool, counted in
workers (``-n``), not in suites, so that seven suites at ``-n 12`` on sixteen logical processors no longer start
together (the 2026-11-24 evidence: process creation failing with 0xC0000142 while the memory guard read the machine as
fine; a test took 432 ms with 3 sessions or fewer, 779 ms with 13 or more).

- **The pool**: config.json ``usage.guard.test_workers`` workers (absent or null: the machine's logical processors,
  ``os.cpu_count()``; 0: no pool, nothing is taken nor waited for).
- **A holder**: one file per run, ``<BRAIN_HOME>/locks/tests/<token>.json``, naming its pid (and when that process
  started, so that a pid the OS gave to another process since is told apart), its agent session, its workers, the
  workers it asked for, when it started and what it runs. ``brain test`` holds its slot while pytest runs and removes
  the file in a ``finally``; ``brain gate`` and ``brain ship`` run ``brain test``, so they take theirs through it, and
  ``brain ship``'s full suite every N takes its own (half the logical processors, 8 at most; one once
  they were not free for five minutes).
- **Taking**: under a short claim lock (brain.filelock's, ``locks/tests-claim.lock``), the live holders are read, the
  stale ones reclaimed (their pid gone: a run killed before its ``finally``), and the run takes what it asked for when
  that many workers are free. When fewer are free it **shrinks**: it takes what is free once that is at least half of
  what it asked for (its ``-n`` lowered to it); otherwise it **waits**, says who holds each slot (session, pid, start,
  workers), and tries again every :data:`POLL` seconds, saying the holders again when they change and every
  :data:`SAY_EVERY` seconds, until its wait ends (:class:`Timeout`). A run that asks for more than the pool is capped
  to the pool.
- **Counting a run**: ``-n N`` is N workers; ``-n auto`` (or ``logical``) the logical processors (pytest-xdist may
  start fewer: counted high, never low); no ``-n`` or ``-n 0`` one process, one worker.
- **Failing open**: a pool that cannot be used (BRAIN_HOME on a network share, a folder that cannot be written) runs
  the tests without a slot, said once; a test run is never blocked by a broken lock folder.

Standard library only (and brain.filelock, brain.shutdown).
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import filelock

FOLDER = "tests"          # <BRAIN_HOME>/locks/tests: one holder file per run
CLAIM = "tests-claim"     # <BRAIN_HOME>/locks/tests-claim.lock: held while a run reads the holders and writes its own
CLAIM_TTL = 30.0
CLAIM_WAIT = 10.0         # seconds a taker waits for the claim lock before it counts as a busy round
POLL = 2.0                # seconds between two tries while waiting for workers
SAY_EVERY = 60.0          # seconds between two reminders of who holds the slots while the holders stay the same
FORMAT = 1                # the holder record's version


class Timeout(Exception):
    """No slot freed before the wait ended; ``holders`` are the live holders last read."""

    def __init__(self, wanted: int, total: int, holders: list[dict], waited: float):
        self.wanted, self.total, self.holders, self.waited = wanted, total, holders, waited
        held = sum(_workers(h) for h in holders)
        super().__init__(f"no test slot of {wanted} worker(s) freed in {int(waited)} s ({held} of {total} held)")


@dataclass
class Slot:
    """A run's workers taken from the pool; :meth:`release` (or the context manager) gives them back."""
    path: Path | None
    workers: int
    wanted: int
    total: int
    waited: float = 0.0                                    # the rounds that found no slot free: the wait for one
    reclaimed: list[dict] = field(default_factory=list)   # the stale holders this taker removed
    took: float = 0.0                                      # the whole take, the claim that took the slot included
    note: str = ""                                         # why the run holds no slot (the pool off or unusable)

    @property
    def shrunk(self) -> bool:
        return self.path is not None and self.workers < self.wanted

    def release(self) -> None:
        if self.path is None:
            return
        with contextlib.suppress(FileNotFoundError):
            try:
                filelock.retry(self.path.unlink)
            except OSError:   # a file Windows will not delete now: marked released, the next taker removes it
                with contextlib.suppress(OSError):
                    rec = _read(self.path)
                    if rec:
                        tmp = self.path.with_name(f".{self.path.stem}.released.tmp")
                        tmp.write_text(json.dumps({**rec, "released": True}) + "\n", encoding="utf-8")
                        filelock.retry(os.replace, tmp, self.path)
        self.path = None

    def to_json(self) -> dict:
        return {"workers": self.workers, "wanted": self.wanted, "total": self.total, "waited": round(self.waited, 1),
                "shrunk": self.shrunk, "held": self.path is not None, "reclaimed": len(self.reclaimed),
                "note": self.note}

    def __enter__(self) -> Slot:
        return self

    def __exit__(self, *exc) -> None:
        self.release()


def folder() -> Path:
    from . import shutdown
    return shutdown.locks_dir() / FOLDER


def logical() -> int:
    """The machine's logical processors (1 when the OS does not say)."""
    return os.cpu_count() or 1


def total(lim: dict | None = None) -> int:
    """The pool's size: ``usage.guard.test_workers`` from ``lim`` (brain.governor's limits), else the logical
    processors; 0 is no pool."""
    value = (lim or {}).get("test_workers")
    if value is None:
        return logical()
    return max(int(value), 0)


def configured(cwd: str = "") -> int:
    """The pool's size from the config that governs ``cwd`` (brain.governor.settings, cached): the logical processors
    when the config cannot be read."""
    from . import governor
    try:
        return total(governor.settings(cwd)["limits"])
    except Exception:   # noqa: BLE001 - a config that does not load leaves the default pool
        return logical()


def wanted(workers: str | int | None) -> int:
    """The workers a run's ``-n`` asks for: N; auto or logical, the logical processors; none or 0, one process."""
    w = str(workers if workers is not None else "").strip().lower()
    if w in ("auto", "logical"):
        return logical()
    try:
        return max(int(w), 1)
    except ValueError:
        return 1


def _workers(holder: dict) -> int:
    n = holder.get("workers")
    return n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read(f: Path) -> dict:
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _stale(holder: dict, f: Path) -> bool:
    """A holder whose process is gone (or is now another); an empty or unreadable file past filelock's grace."""
    if not holder:
        try:
            return time.time() - f.stat().st_mtime > filelock.GRACE
        except OSError:
            return False
    pid = holder.get("pid")
    if holder.get("released") or not isinstance(pid, int) or isinstance(pid, bool):
        return True
    return not filelock.pid_alive(pid, str(holder.get("pstart") or ""))


def holders(where: Path | None = None, reclaimed: list[dict] | None = None) -> list[dict]:
    """The live holders, oldest first; a stale one's file is removed (and appended to ``reclaimed``)."""
    d = where or folder()
    try:
        files = sorted(d.glob("*.json"))
    except OSError:
        return []
    out = []
    for f in files:
        h = _read(f)
        if _stale(h, f):
            with contextlib.suppress(OSError):
                filelock.retry(f.unlink)
                if reclaimed is not None:
                    reclaimed.append(h or {"file": f.name})
            continue
        if h:
            out.append(h)
    return sorted(out, key=lambda h: (str(h.get("started") or ""), str(h.get("token") or "")))


def held(hs: list[dict]) -> int:
    return sum(_workers(h) for h in hs)


def describe(h: dict) -> str:
    """One holder in words: its session, pid, start, workers and what it runs."""
    who = f"session {h['session']}" if h.get("session") else "no agent session"
    asked = h.get("wanted")
    of = f" (asked {asked})" if isinstance(asked, int) and asked != _workers(h) else ""
    what = f": {h['what']}" if h.get("what") else ""
    return f"{who}, pid {h.get('pid', '?')}, since {h.get('started') or '?'}, {_workers(h)} worker(s){of}{what}"


def lines(size: int, hs: list[dict]) -> list[str]:
    """The pool and who holds each slot (``brain test --slots``, a waiting run's message)."""
    if size <= 0:
        return ["test workers: no pool (usage.guard.test_workers is 0): suites run without a slot"]
    head = (f"test workers: {held(hs)} of {size} held, {max(size - held(hs), 0)} free "
            f"(usage.guard.test_workers; {folder().as_posix()})")
    return [head] + [f"  {describe(h)}" for h in hs]


def _record(token: str, workers: int, want: int, what: str) -> dict:
    pid = os.getpid()
    return {"format": FORMAT, "pid": pid, "pstart": filelock.proc_start(pid), "session": filelock.session(),
            "host": filelock.host(), "workers": workers, "wanted": want, "started": _now(), "what": what,
            "token": token}


def _claim(d: Path, want: int, floor: int, size: int, what: str, reclaimed: list[dict],
           claim_wait: float = CLAIM_WAIT) -> tuple[Path | None, int, list[dict]]:
    """Under the claim lock: (the holder file written, its workers, the live holders) or (None, 0, the holders)."""
    lock = filelock.Lock(CLAIM, CLAIM_TTL, folder=d.parent, what="the test pool's claim")
    try:
        lock.acquire(wait=max(0.0, min(CLAIM_WAIT, claim_wait)))
    except filelock.Held:
        return None, 0, holders(d)
    try:
        hs = holders(d, reclaimed)
        free = size - held(hs)
        if free < floor:
            return None, 0, hs
        n = min(want, free)
        token = secrets.token_hex(8)
        path = d / f"{token}.json"
        tmp = d / f".{token}.tmp"
        tmp.write_text(json.dumps(_record(token, n, want, what)) + "\n", encoding="utf-8")
        filelock.retry(os.replace, tmp, path)
        return path, n, hs
    finally:
        lock.release()


def _unusable(d: Path) -> str:
    """Why the pool's folder cannot hold the lock ('' when it can, created): a network share, a folder not writable."""
    try:
        if filelock.on_network(d.parent):
            raise filelock.LockError(f"{d.parent} is on a network share or a WSL or FUSE mount")
        d.mkdir(parents=True, exist_ok=True)
    except (OSError, filelock.LockError) as exc:
        return f"the pool cannot be used here ({exc}): no slot taken"
    return ""


def _say_waiting(say, want: int, floor: int, size: int, hs: list[dict]) -> None:
    """A waiting run's message: what it waits for, the pool, and who holds each slot."""
    say(f"waiting for {floor if floor < want else want} test worker(s)"
        + (f" ({want} asked, at least {floor} to start)" if floor < want else "") + "; " + lines(size, hs)[0])
    for h in hs:
        say(f"  {describe(h)}")


def take(want: int, size: int, *, wait: float | None = None, what: str = "", shrink: bool = True, say=None,
         where: Path | None = None, clock=time.monotonic, sleep=time.sleep) -> Slot:
    """``want`` workers from a pool of ``size``: a :class:`Slot` once they (or, with ``shrink``, at least half of
    them) are free; :class:`Timeout` after ``wait`` seconds (None: no end). ``say`` takes each waiting message. A pool
    of 0, or one that cannot be used, gives a slot that holds nothing (its ``note`` says why)."""
    want = max(int(want), 1)
    if size <= 0:
        return Slot(None, want, want, 0, note="no pool (usage.guard.test_workers is 0)")
    asked, want = want, min(want, size)
    floor = max(1, math.ceil(want / 2)) if shrink else want
    d = where or folder()
    unusable = _unusable(d)
    if unusable:
        return Slot(None, asked, asked, size, note=unusable)
    start = tried = clock()   # tried: when this round began
    reclaimed: list[dict] = []
    seen, last_said = None, None
    while True:
        try:
            left = CLAIM_WAIT if wait is None else wait - (tried - start)
            path, n, hs = _claim(d, want, floor, size, what, reclaimed, left)
        except (OSError, filelock.LockError) as exc:
            return Slot(None, asked, asked, size, note=f"the pool cannot be used here ({exc}): no slot taken")
        waited = clock() - start
        if path is not None:
            # the wait is the rounds that found no slot, not the claim that took one: its lock and files alone took
            # a green run past 1 s on a loaded Windows runner ("1 s waited for a test slot", wi-brain-windows-ci-flakes)
            return Slot(path, n, asked, size, tried - start, reclaimed, took=waited)
        keys = [(h.get("token"), _workers(h)) for h in hs]   # said first: a wait that ends at once says it too
        if say is not None and (keys != seen or last_said is None or clock() - last_said >= SAY_EVERY):
            _say_waiting(say, want, floor, size, hs)
            seen, last_said = keys, clock()
        if wait is not None and waited >= wait:
            raise Timeout(want, size, hs, waited)
        pause = POLL if wait is None else max(0.0, min(POLL, wait - waited))
        sleep(pause)
        tried = clock()
