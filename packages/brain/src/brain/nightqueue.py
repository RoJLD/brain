"""``brain night``: the night queue, v1 (wi-brain-night-queue-v1), at zero token. The lots a coordinator prepared in
the evening run one by one, unattended, each a headless Claude Code session (``claude -p``); what they push is merged
only under the standing merge authorization; the run stops at the first failure or at the weekly quota's stop; a
digest says in the morning what merged, what waits on the owner and what failed.

**How a session starts unattended** (the lot's first check, 2026-12-11). The desktop app starts a session only in a
turn its owner typed, so the night cannot go through it. The Claude Code CLI can: ``claude -p PROMPT --output-format
json`` runs one turn headless and prints one JSON result (``is_error``, ``total_cost_usd``, ``session_id``,
``usage``), ``--session-id`` names the session and ``--resume`` gives it another turn. It needs the machine's own
Claude Code login: a machine whose sessions borrow the desktop app's (a remote host the app drives over SSH) has none,
and ``claude -p`` answers ``Not logged in`` at no cost. The run never types, reads or stores a key: it reads ``claude
auth status`` and refuses to start without a login; logging the machine in (``claude auth login``, or ``claude
setup-token``) is the owner's gesture, in their own terminal.

**The queue**: ``<BRAIN_HOME>/night/queue.json`` (``{"v": 1, "lots": [...]}``, brain.stateio), written by ``brain
night add`` and ``remove`` and by the run itself, each edit under the lock ``night-queue`` (two writers at once keep
both their edits), one entry per lot in its order: ``id`` (its item), ``cwd`` (the lot's worktree, made by
the evening coordinator), ``brief`` (the brief file the session reads), ``kind`` (``lot`` or ``coordinator``),
``budget`` (its context budget in tokens), and optionally ``model`` and ``effort``. A lot that ran leaves the queue
(the digest keeps it); one that failed, or that the run never reached, stays for the morning.

**The plan** (:func:`plan`, ``brain night plan`` and ``brain night run`` without ``--apply``): the launcher (found,
its version, logged in), the weekly quota against its stop, whether merges are on, and each lot ready or not (its
brief and its worktree exist, its budget in range), with the command it would run. Nothing is started.

**The run** (:func:`run`, ``brain night run --apply``: an owner gesture (brain.gestures, the guard refuses it to a
session) or their scheduled task's, and :func:`refused` while any session marker is set; one run at a time, the
lock ``night``; :class:`Interrupted` on SIGTERM or SIGHUP, as Ctrl+C, stops the running session's tree and writes the
digest; each run named by :func:`run_id`). For each ready lot, in order:

1. the quota (:func:`effective_quota`): the week's reading plus the night's own spend since it, at the ledger's
   calibrated $ per %, at ``night.quota_stop`` % or more (default 85, the standing ADR's stop), or unknown (no
   reading, one older than :data:`QUOTA_MAX_AGE`, one older than :data:`QUOTA_FRESH` with no conversion), stops the
   run before the lot (fail closed);
2. the lot's session: ``claude -p`` in its worktree, told to read its brief and, when it stops, to write its result
   file (``<BRAIN_HOME>/night/runs/<run id>/<id>.result.json``: ``status`` done, continue or failed, its ``prs``,
   ``one_way_door``). ``continue`` gives it another turn (``--resume``) while its context, read from the turn's last
   API call, stays under ``night.restart_at`` of its budget (default 0.6) and its turns under ``night.max_turns``. At
   the threshold a **coordinator** writes its hand-over note in one more turn and a fresh session, its successor,
   carries on from the note (at most ``night.max_restarts`` times); a **lot** stops there, checkpointed, for the
   morning to expand. An error, a timeout, an exit code other than 0, a turn with no result file or ``failed`` is a
   failure: the run stops. A turn that met the account's usage limit, or found the machine's login ended
   (:func:`no_more_turns`), is no failure of the lot: the run stops for the ``quota``, or ``blocked`` until the owner
   logs in, and the lot stays queued. Each session starts with the ways to merge denied (:data:`NO_MERGE`) and with the
   night's marker, under which the engine's own merges refuse (brain.nightmark), and what its turn left running is
   stopped (:func:`default_runner`);
3. the merge gate (brain.nightgate), per PR of the result: held for the morning when its lot stopped checkpointed,
   when it is a draft or not open, when gh lists 100 files or more, when it touches a one-way door (a
   contract lock, a schema, a licence, a version, tag or pin PR, a ``Contract:`` line, the lot's own word,
   ``night.hold`` globs), when ``night.merge`` is off (the default), or off the declared merger; else that PR alone is
   merged: ``brain merge-ready`` (the standing ADR's conditions: the review stamp with no finding open but a
   low filed as an item, every CI
   check green at the head, the public check's stamp), then ``gh pr merge --match-head-commit``, never ``brain ship
   --run``. A PR the gate refuses is held; a merge that did not land stops the run.

Only a PR the lot made is gated (from its worktree's own repo and the branch it was on when the night began,
a commit made on that branch since), only in ``night.repos``; one the lot merged itself is flagged (a one-way door there stops the run). 
GitHub is asked too which pull requests of that branch were merged since the night began, however the lot ended, and again
after each later lot: one that its result does not name, or that the gate had held, or an open one whose auto-merge is
armed, is in the digest and stops the run (:func:`_merges_of`). A lot whose brief or worktree changed since the night
began, or that cannot be watched so, is skipped (:class:`Origins`). A lot that
ran to its end leaves the queue before its PRs are gated (it never runs twice). The digest (:func:`write_digest`), ``<BRAIN_HOME>/night/digest-<run id>.json`` (``v``
1, every string through brain.secretscan) and its Markdown beside it, is written
at each turn's start (the lot's row ``running``), after each lot and at the end, a crash included (its stop
``crash``): one with no end is a run still going, or killed outright, and its first line says so; ``brain night
digest`` prints the latest. v1 is bounded: one machine, one lot at a time; the scheduled task that
starts it is planned and applied apart (wi-brain-night-test-phase), never by this module.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Callable

from . import config, filelock, nightmark, paths, proctree, stateio

V = 1
KINDS = ("lot", "coordinator")
DEFAULTS = {"claude": "", "merge": False, "quota_stop": 85.0, "restart_at": 0.6, "max_restarts": 3,
            "max_turns": 20, "lot_timeout_minutes": 240, "permission_mode": "", "hold": [], "repos": []}
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
BOUNDS = {"quota_stop": (1.0, 100.0), "restart_at": (0.1, 0.95), "max_restarts": (0, 10), "max_turns": (1, 100),
          "lot_timeout_minutes": (5, 1440)}
PERMISSION_MODES = ("acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan")
BUDGET_MIN, BUDGET_MAX = 50_000, 1_000_000
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
PROBE_TIMEOUT = 30
# A weekly reading the night's own spend is added to may be this old (an evening's reading covers the night); without
# a calibrated conversion the reading alone counts only within the governor's freshness window (its pace runs past a
# reading for that long at most): past either, the quota is unknown and the night stops (fail closed)
QUOTA_MAX_AGE = timedelta(hours=12)
QUOTA_FRESH = timedelta(minutes=60)   # brain.governor.DEFAULTS fresh_minutes
RUN_LOCK = "night"   # one run at a time: brain night run holds it from its start to its digest
QUEUE_LOCK, QUEUE_LOCK_TTL, QUEUE_LOCK_WAIT = "night-queue", 30, 30   # seconds; an edit of the queue file
# what a night's session may not run, whatever its permission mode: the night's own gate merges (brain.nightgate). gh pr
# merge, its -R before either word or none; gh api on a pull's /merge, a repo's /merges, its main branch, and graphql, which
# can read a merge from a file; brain ship, which queues for the merger or is it, brain decision answer and brain views
# --pr, which merge their own PR; a push to the main branch. A rule reads the command's whole text, a PR's body included: each
# starts with the program and names its options, so that ordinary work is not refused for its words, and some spellings
# get past (a quoted « main », git.exe, a variable, an alias, a script). The engine's own commands refuse by themselves in a
# night's session, however they are called (brain.nightmark): theirs are the plain spellings alone, told before the call, and
# an engine called by its path, maybe one from before the marker (with an option before the verb it still gets past: a rule
# for it would refuse a journal's text). brain views --pr --no-merge merges nothing, and passes. For git and gh these rules
# are all there is. The gate flags a merged PR that the lot's result names
_GH = [" pr merge*", " -R* pr merge*", " --repo* pr merge*", " pr -R* merge", " pr -R* merge *", " pr --repo* merge",
       " pr --repo* merge *", " api *pulls/*/merge*", " api */merges*", " api *git/refs/heads/main*",
       " api *git/refs/heads/master*", " api *graphql*"]
_BRAIN = [" ship*", " decision answer*", " views --pr"]
_PROGRAMS = ("brain", "brain.exe", "python -m brain", "python3 -m brain")
_BASH_PATHS = ("/*/brain", "/*/brain.exe", "/*/python -m brain", "/*/python3 -m brain", "/*/python.exe -m brain")
_PWSH_PATHS = ("& *brain.exe'", "& *python.exe' -m brain", "C:*brain.exe", "C:*python.exe -m brain")
_GIT = [f" push*{form}" for b in ("main", "master") for form in (f" {b}", f" {b} *", f":{b}*", f"+{b}*", f"heads/{b}*")]
_GIT_C = [f" -C * push* origin {ref}" for b in ("main", "master") for ref in (f"{b}*", f"+{b}*", f"*:{b}", f"*heads/{b}")]
_DENIED = {"Bash": ((("gh", "gh.exe", "/*/gh*"), _GH), (("git", "/*/git*"), _GIT),
                    (("git",), _GIT_C), (_PROGRAMS + _BASH_PATHS, _BRAIN)),
           "PowerShell": ((("gh", "gh.exe", "& *gh.exe*"), _GH), (("git", "& *git.exe*"), _GIT),
                          (("git",), _GIT_C), (_PROGRAMS + _PWSH_PATHS, _BRAIN))}
NO_MERGE = tuple(f"{shell}({program}{rest})" for shell, denied in _DENIED.items() for programs, rests in denied
                 for program in programs for rest in rests)


class NightError(RuntimeError):
    pass


@dataclass
class Result:
    rc: int
    out: str = ""
    err: str = ""
    timed_out: bool = False
    left: list = field(default_factory=list)   # the programs it left running, stopped after it, or with it at its bound
    spared: list = field(default_factory=list)   # those left running that may be a stack's (brain.proctree.Tree.spared)


Runner = Callable[..., Result]   # (argv, cwd, timeout, env=None) -> Result


def default_runner(argv: list, cwd: Path | None, timeout: float, env: dict | None = None) -> Result:
    """Run ``argv`` with no shell and no stdin, bounded by ``timeout`` seconds; past it the whole process tree is
    stopped (brain.proctree), so a session's tools do not run on. One that ends by itself gets the same,
    :data:`LEFT_WAIT` seconds later: a tool left in the background would run on beside the next lot. A stack's own
    program (:func:`_stays`) runs on. The output goes to files, not to pipes: one that a leftover holds open would keep
    a finished turn waiting to its bound. On Windows, this process killed outright (the task's time limit) takes the
    tree with it, a stack the lot brought up in that turn included."""
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            tree = proctree.Tree([str(a) for a in argv], cwd=str(cwd) if cwd else None, stdout=out, stderr=err,
                                 stdin=subprocess.DEVNULL, env=env, ends_with_me=True, **group)
        except OSError as exc:
            return Result(127, "", str(exc))
        with tree:
            stays = _stays()
            try:
                rc = _wait(tree.child, timeout)
                said = _text(out), _text(err)   # before what it left is waited for: that may write there too
                return Result(rc, *said, left=tree.sweep(LEFT_WAIT, stays), spared=tree.spared())
            except subprocess.TimeoutExpired:
                with _shielded():
                    ran = {name for pid, (_, name, _) in tree.left(stays).items() if pid != tree.child.pid}
                    tree.kill(KILL_WAIT, stays)
                return Result(124, _text(out), _text(err), timed_out=True, spared=tree.spared(),
                              left=sorted(ran - {"conhost.exe"}, key=str.lower))
            except BaseException as exc:   # Ctrl+C, or a signal the command turned into Interrupted: no session runs on
                with _shielded():
                    tree.kill(KILL_WAIT, stays)
                exc.spared = tree.spared()   # for the digest: nothing is returned
                raise


def _wait(p: subprocess.Popen, timeout: float) -> int:
    """``p.wait(timeout)``, a second at a time: on Windows a signal is not seen while one waits."""
    end = time.monotonic() + timeout
    while True:
        try:
            return p.wait(timeout=max(0.0, min(1.0, end - time.monotonic())))
        except subprocess.TimeoutExpired:
            if time.monotonic() >= end:
                raise


def _text(f) -> str:
    f.seek(0)
    return f.read().decode("utf-8", "replace").replace("\r\n", "\n")


def _stays() -> Callable[[str], bool]:
    """Whether a program's file is one that a stack of the registry starts to keep running (``detach: true``, a desktop
    app): a lot that brought a stack up does not take it down. For Windows, whose job holds a stack too; on Linux a stack
    is started without the mark (brain.stacks) and never seen. Never a shell's or an interpreter's file, which would keep
    any script. The registry is read at the first question: most turns leave nothing."""
    kept: set[str] | None = None

    def stays(file: str) -> bool:
        nonlocal kept
        if kept is None:
            from . import stacks
            try:
                starts = [stacks._resolve(s.start) for s in stacks.load().values() if s.detach]
            except Exception:  # noqa: BLE001 - a registry that cannot be read keeps nothing
                starts = []
            kept = {os.path.normcase(os.path.realpath(a[0])) for a in starts if a and not _runs_any(a[0])}
        return os.path.normcase(os.path.realpath(file)) in kept and not _runs_any(file)
    return stays


def _runs_any(file: str) -> bool:
    """``file``, or what it links to, is a shell or an interpreter (python3.12 as python)."""
    from . import depprobes
    names = [Path(f).name.lower().removesuffix(".exe") for f in (file, os.path.realpath(file))]
    return any(n in depprobes.REFUSED or n.rstrip("0123456789.-") in depprobes.REFUSED for n in names)


class Interrupted(BaseException):
    """SIGTERM or SIGHUP during a night run (``brain night run --apply`` turns them into this, as Ctrl+C is a
    KeyboardInterrupt): the running session's tree is stopped and the digest written with the stop ``crash``."""


KILL_WAIT = 10   # seconds a killed session is waited for
LEFT_WAIT = 630   # seconds what a turn left running has to end by itself: a session's end starts the engine's own jobs,
# detached, and none is cut while brain night runs (the memory's sync: 300 s at most for another session's to end,
# 300 s for its own, brain.memory.DEFAULT_TIMEOUT); a turn that left nothing does not wait
SHIELDED = ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")


@contextlib.contextmanager
def _shielded():
    """A second Ctrl+C or SIGTERM while the session's tree is being stopped is ignored, so the kill always finishes
    (the main thread only: a signal is the main thread's); the handlers come back after."""
    old = {}
    if threading.current_thread() is threading.main_thread():
        for name in SHIELDED:
            sig = getattr(signal, name, None)
            if sig is not None:
                with contextlib.suppress(OSError, ValueError):
                    old[sig] = signal.signal(sig, signal.SIG_IGN)
    try:
        yield
    finally:
        for sig, handler in old.items():
            with contextlib.suppress(OSError, ValueError, TypeError):
                signal.signal(sig, handler)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- settings -------------------------------------------------------------------------------------------------------

def settings(cfg: config.Config | None = None) -> dict:
    """config.json ``night``, each key checked: a value of another type or out of its bounds is the default (brain
    check reports it against the schema)."""
    cfg = cfg or config.load()
    raw = cfg.data.get("night") if isinstance(cfg.data.get("night"), dict) else {}
    out = dict(DEFAULTS)
    out.update({k: _bounded(raw.get(k), lo, hi, DEFAULTS[k]) for k, (lo, hi) in BOUNDS.items()})
    from . import runmodes
    out.update(runmodes.night_overrides(cfg))   # run_modes.night's quota_stop and handover_at win over night's
    out["merge"] = raw.get("merge") if isinstance(raw.get("merge"), bool) else DEFAULTS["merge"]
    out["claude"] = _claude_of(raw.get("claude"), cfg.root)
    out["permission_mode"] = raw.get("permission_mode") if raw.get("permission_mode") in PERMISSION_MODES else ""
    hold = raw.get("hold") if isinstance(raw.get("hold"), list) else []
    out["hold"] = [g for g in hold if isinstance(g, str) and g.strip()]
    repos = raw.get("repos") if isinstance(raw.get("repos"), list) else []
    out["repos"] = [r for r in repos if isinstance(r, str) and REPO_RE.match(r)]
    return out


def _bounded(v, lo: float, hi: float, default):
    """``v`` as the default's type when it is a number within [lo, hi], else the default."""
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi
    return type(default)(v) if ok else default


def _claude_of(v, root: Path) -> str:
    """config.json ``night.claude`` as a path: absolute, ~, or relative to config.json's folder; '' when unset."""
    if not isinstance(v, str) or not v.strip():
        return ""
    p = Path(v.strip()).expanduser()
    return str(p if p.is_absolute() else root / p)


# --- the queue ------------------------------------------------------------------------------------------------------

def night_dir() -> Path:
    return paths.brain_home() / "night"


def queue_file() -> Path:
    return night_dir() / "queue.json"


def _check_queue(data: dict) -> str:
    lots = data.get("lots", [])
    if not isinstance(lots, list) or not all(isinstance(x, dict) for x in lots):
        return "lots is not a list of objects"
    return ""


def load_queue(aside: bool = True) -> stateio.State:
    return stateio.load(queue_file(), known=V, check=_check_queue, aside=aside)


def lots_of(state: stateio.State) -> list[dict]:
    return [x for x in state.data.get("lots", []) if isinstance(x, dict)]


def _save(state: stateio.State, lots: list[dict]) -> None:
    if not state.writable:
        raise NightError(f"{state.path}: not writable here ({state.status}{': ' + state.why if state.why else ''})")
    state.path.parent.mkdir(parents=True, exist_ok=True)
    stateio.save(state, {**state.data, "lots": lots}, indent=1, ensure_ascii=False)


def make_lot(lot_id: str, cwd: str, brief: str, kind: str = "lot", budget: int = 400_000, model: str = "",
             effort: str = "", now: datetime | None = None) -> dict:
    """A queue entry, checked: an id an item's, an absolute worktree and brief, a known kind, a budget in range."""
    if not ID_RE.match(lot_id or ""):
        raise NightError(f"{lot_id!r}: a lot's id is its item's id ([A-Za-z0-9._-], 100 characters at most)")
    if kind not in KINDS:
        raise NightError(f"{kind!r}: a kind is one of {', '.join(KINDS)}")
    if not isinstance(budget, int) or isinstance(budget, bool) or not BUDGET_MIN <= budget <= BUDGET_MAX:
        raise NightError(f"{budget!r}: a context budget is {BUDGET_MIN} to {BUDGET_MAX} tokens")
    for what, p in (("cwd", cwd), ("brief", brief)):
        if not p or not Path(p).expanduser().is_absolute():
            raise NightError(f"{what} {p!r}: an absolute path")
    lot = {"id": lot_id, "kind": kind, "cwd": str(Path(cwd).expanduser()), "brief": str(Path(brief).expanduser()),
           "budget": budget, "added": iso(now or _now())}
    lot.update({k: v for k, v in (("model", model), ("effort", effort)) if v})
    return lot


def _edit(change: Callable[[list[dict]], "list[dict] | None"]) -> None:
    """The queue's lots replaced by ``change(lots)`` (None: nothing written), read and written under one lock: of two
    writers at once, a session's ``brain night add`` and the run that takes a lot out, neither loses the other's edit.
    :class:`NightError` when another writer holds it for :data:`QUEUE_LOCK_WAIT` seconds. Where no lock can be trusted
    (a BRAIN_HOME on a network share), the edit is made without it and that is said."""
    lock = filelock.Lock(QUEUE_LOCK, QUEUE_LOCK_TTL, what="brain night (the queue file)")
    try:
        lock.acquire(wait=QUEUE_LOCK_WAIT)
    except filelock.Held as exc:
        raise NightError(f"{exc}: the queue was not changed") from exc
    except filelock.LockError as exc:
        print(f"brain night: warning: the queue is edited without its lock, one writer at a time ({exc})",
              file=sys.stderr)
    try:
        state = load_queue()
        lots = change(lots_of(state))
        if lots is not None:
            _save(state, lots)
    finally:
        left = lock.release()
        if left:
            print(f"brain night: warning: {left}", file=sys.stderr)


def add(lot: dict) -> int:
    """Queue ``lot`` at the end (one entry per id: an id queued again is replaced in place); its place, from 1."""
    place = 0

    def put(lots: list[dict]) -> list[dict]:
        nonlocal place
        i = next((i for i, x in enumerate(lots) if x.get("id") == lot["id"]), len(lots))
        lots[i:i + 1] = [lot]
        place = i + 1
        return lots
    _edit(put)
    return place


def remove(lot_id: str) -> bool:
    found = False

    def drop(lots: list[dict]) -> "list[dict] | None":
        nonlocal found
        kept = [x for x in lots if x.get("id") != lot_id]
        found = len(kept) < len(lots)
        return kept if found else None
    _edit(drop)
    return found


# --- the launcher, the quota ----------------------------------------------------------------------------------------

def claude_path(st: dict) -> str:
    """config.json ``night.claude``, else ``claude`` on the PATH; '' when neither is found."""
    if st.get("claude"):
        p = Path(st["claude"]).expanduser()
        return str(p) if p.is_file() else ""
    return shutil.which("claude") or ""


def launcher(st: dict, runner: Runner = default_runner) -> dict:
    """The launcher as this machine has it: its path, its version, and whether it is logged in (``claude auth
    status``: read, never a key typed or stored)."""
    path = claude_path(st)
    out = {"path": path, "version": "", "logged_in": False, "auth": "", "why": ""}
    if not path:
        out["why"] = ("no claude CLI found: install Claude Code, or set config.json night.claude to its path"
                      + (f" ({st['claude']} is not a file)" if st.get("claude") else ""))
        return out
    v = runner([path, "--version"], None, PROBE_TIMEOUT)
    out["version"] = (v.out.strip().splitlines() or [""])[0] if v.rc == 0 else ""
    a = runner([path, "auth", "status"], None, PROBE_TIMEOUT)
    try:
        status = json.loads(a.out) if a.out.strip() else {}
    except ValueError:
        status = {}
    if not isinstance(status, dict):
        status = {}
    out["logged_in"] = status.get("loggedIn") is True
    out["auth"] = str(status.get("authMethod") or "")
    if not out["logged_in"]:
        out["why"] = ("the claude CLI is not logged in on this machine (claude auth status): the owner logs it in, "
                      "in their own terminal (claude auth login, or claude setup-token); the night never types a key")
    return out


def quota_now(now: datetime | None = None) -> dict:
    """The weekly window as the usage governor reads it (brain.governor.quota_now: the newest reading in force, the
    last forecast's percent, its pace for an hour at most): {pct, how, at, resets, usd_per_pct (the ledger's
    calibrated conversion, None until calibrated)}; pct None when no reading of the week is in force.
    :func:`effective_quota` judges its age and adds the night's own spend."""
    from . import governor
    now = now or _now()
    q = governor.quota_now(now, dict(governor.DEFAULTS))
    week = q["windows"].get("week")
    if not week:
        return {"pct": None, "how": "no reading of the weekly window in force (brain usage quota --observe)"}
    return {"pct": week["pct"], "how": week["how"], "resets": week.get("resets"), "at": week.get("at"),
            "usd_per_pct": q.get("usd_per_pct")}


def effective_quota(q: dict, spend: list, now: datetime) -> dict:
    """The weekly percent the night stops on: the reading (``q``, :func:`quota_now`'s) plus what the night's own
    turns cost since it, converted by the ledger's calibrated $ per % (each turn's ``total_cost_usd`` is at API
    prices, as the conversion is), for a reading up to :data:`QUOTA_MAX_AGE` old; without a conversion, the reading
    alone while it is fresher than the governor's window (:data:`QUOTA_FRESH`); else unknown, which stops the
    night: a percent that cannot move with the night's spend never reaches the stop."""
    at = _parse_iso(q.get("at"))
    if q.get("pct") is None or at is None:
        return {**q, "pct": None, "how": q.get("how") or "no reading time"}
    age = now - at
    rate = q.get("usd_per_pct")
    spent = sum(c for t, c in spend if t >= at)
    if isinstance(rate, (int, float)) and not isinstance(rate, bool) and rate > 0 and age <= QUOTA_MAX_AGE:
        return {**q, "pct": round(q["pct"] + spent / rate, 1), "spent_usd": round(spent, 2),
                "how": f"{q.get('how')} + the night's own ${spent:.2f} since the reading at ${rate:.2f}/%"}
    if age <= QUOTA_FRESH:
        return {**q, "spent_usd": round(spent, 2)}
    why = "no calibrated conversion" if not rate else f"older than {QUOTA_MAX_AGE.total_seconds() / 3600:g} h"
    return {**q, "pct": None, "how": f"the newest weekly reading ({q.get('at')}) is {int(age.total_seconds() // 60)} "
                                     f"min old, {why}: the night's own spend cannot be added to it; note a fresh "
                                     "reading (brain usage quota --observe)"}


def _parse_iso(text) -> datetime | None:
    if not isinstance(text, str) or not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def quota_stop(st: dict, q: dict) -> str:
    """Why the quota stops the night ('' when it does not): at or over the stop, or unknown or too old (fail
    closed)."""
    if q.get("pct") is None:
        return f"the weekly quota is unknown: {q.get('how')}"
    if q["pct"] >= st["quota_stop"]:
        return f"the weekly quota is at {q['pct']:g} % (the night stops from {st['quota_stop']:g} %)"
    return ""


# --- the plan -------------------------------------------------------------------------------------------------------

def lot_problems(lot: dict) -> list[str]:
    why = []
    if not ID_RE.match(str(lot.get("id") or "")):
        why.append("no valid id")
    if lot.get("kind", "lot") not in KINDS:
        why.append(f"kind {lot.get('kind')!r} unknown")
    b = lot.get("budget")
    if not isinstance(b, int) or isinstance(b, bool) or not BUDGET_MIN <= b <= BUDGET_MAX:
        why.append(f"budget {b!r} out of {BUDGET_MIN}-{BUDGET_MAX}")
    if not Path(str(lot.get("brief") or "")).is_file():
        why.append(f"no brief at {lot.get('brief')}")
    if not Path(str(lot.get("cwd") or "")).is_dir():
        why.append(f"no worktree at {lot.get('cwd')}")
    return why


def base_argv(st: dict, lot: dict, path: str) -> list[str]:
    """The headless session's command, its prompt or ``--resume`` added by the caller: one JSON result, nobody to
    answer a permission prompt (denied), ``gh pr merge`` denied in both shells, the lot's model and effort."""
    argv = [path or "claude", "-p", "--output-format", "json", "--permission-prompts", "none",
            "--disallowedTools", ",".join(NO_MERGE),   # takes several values: another option always follows it
            "--name", f"night-{lot.get('id')}"]
    if st.get("permission_mode"):
        argv += ["--permission-mode", st["permission_mode"]]
    if lot.get("model"):
        argv += ["--model", str(lot["model"])]
    if lot.get("effort"):
        argv += ["--effort", str(lot["effort"])]
    return argv


def _empty() -> str:
    return f"the queue is empty ({queue_file()}): brain night add"


def nothing_to_do(d: dict) -> bool:
    """Whether a run's digest says that an empty queue alone kept it from starting: no failure to report."""
    return not d.get("lots") and (d.get("stop") or {}).get("detail") == _empty()


def plan(st: dict, lots: list[dict], launch: dict, q: dict, now: datetime | None = None,
         origins: dict[str, Origins] | None = None) -> dict:
    """What a run would do now, nothing started: the blocks that keep it from starting, each lot ready or not (with
    ``origins``, :func:`read_origins`'s, one that the night cannot watch is not)."""
    now = now or _now()
    blocks = [w for w in (launch.get("why"), quota_stop(st, q)) if w]
    rows = []
    for lot in lots:
        why = lot_problems(lot)
        if not why and origins is not None:
            why = [w for w in (origins.get(lot["id"], Origins()).unwatched(),) if w]
        rows.append({"id": lot.get("id"), "kind": lot.get("kind", "lot"), "budget": lot.get("budget"),
                     "cwd": lot.get("cwd"), "ready": not why, "why": why,
                     "argv": base_argv(st, lot, launch.get("path", "")) + ["--session-id", "<uuid>", "<prompt>"]})
    if not lots:
        blocks.append(_empty())
    elif not any(r["ready"] for r in rows):
        blocks.append("no lot of the queue is ready: " + "; ".join(f"{r['id']}: {', '.join(r['why'])}" for r in rows))
    return {"v": V, "at": iso(now), "launcher": launch, "quota": q, "quota_stop": st["quota_stop"],
            "merge": st["merge"], "restart_at": st["restart_at"], "lots": rows, "blocks": blocks, "ok": not blocks}


def render_plan(p: dict) -> list[str]:
    la = p["launcher"]
    q = p["quota"]
    out = [f"night plan at {p['at']}",
           f"  launcher  {la.get('path') or '-'} {la.get('version') or ''}".rstrip()
           + ("  logged in" if la.get("logged_in") else "  NOT logged in"),
           f"  quota     {'unknown' if q.get('pct') is None else str(q['pct']) + ' %'} (stop at {p['quota_stop']:g} %)",
           f"  merges    {'on: under the standing authorization (brain merge-ready, one PR at a time)' if p['merge'] else 'off: every PR held for the morning (night.merge)'}",
           f"  restart   at {p['restart_at']:g} of a lot's context budget"]
    for i, r in enumerate(p["lots"], 1):
        out.append(f"  {i}. {r['id']} [{r['kind']}, {r['budget']}] " + ("ready" if r["ready"] else
                                                                        "NOT ready: " + "; ".join(r["why"])))
    out += [f"  BLOCKED: {b}" for b in p["blocks"]] or ["  ready to run (brain night run --apply, the owner's)"]
    return out


# --- a lot's session ------------------------------------------------------------------------------------------------

RESULT_SPEC = ('write {result} as JSON: {{"v": 1, "status": "done" | "continue" | "failed", "prs": [{{"repo": '
               '"OWNER/NAME", "number": N}}], "one_way_door": true | false, "note": "one line"}} - done once your '
               'PRs are pushed, continue when work is left for another turn, failed when you cannot go on; '
               'one_way_door true when a PR touches a persisted format, a schema, a public contract, a CLI or config '
               'key, a licence, a version, tag or pin')


def lot_prompt(lot: dict, result: Path) -> str:
    return (f"Night lot {lot['id']} (brain night, unattended: nobody answers a question tonight; a question waits "
            f"for the morning). Read your brief in full: {lot['brief']}. Carry it out as it says, within its context "
            f"budget of {lot['budget']} tokens. Never merge, force-push or amend: the night queue merges under the "
            f"standing authorization. When you stop, " + RESULT_SPEC.format(result=result) + ".")


def continue_prompt(lot: dict, result: Path) -> str:
    return f"Continue night lot {lot['id']} from where you stopped. When you stop, " + \
        RESULT_SPEC.format(result=result) + "."


def handover_prompt(lot: dict, result: Path, note: Path, pct: float | None) -> str:
    where = f"reached {pct:.0f} % of your budget" if pct is not None else "cannot be measured"
    return (f"Your context {where}. Write your hand-over note to {note} (what is done, "
            f"what is left, how to resume), then " + RESULT_SPEC.format(result=result) + " with status continue, "
            "and stop.")


def successor_prompt(lot: dict, result: Path, note: Path, n: int) -> str:
    return (f"Night coordinator {lot['id']}, successor {n} (brain night, unattended). Read your predecessor's "
            f"hand-over note in full: {note}, then your mandate's brief: {lot['brief']}. Carry on from the note, "
            f"within a context budget of {lot['budget']} tokens. Never merge, force-push or amend. When you stop, "
            + RESULT_SPEC.format(result=result) + ".")


def context_tokens(result: dict) -> int | None:
    """The session's context at the end of the turn: the last API call's input (fresh, cache read and cache
    written) plus its output; without per-call usage, the turn's whole usage (every call's sum: an overstatement,
    so the threshold comes early, never late); None when the result gives no usage at all."""
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    its = usage.get("iterations")
    last = its[-1] if isinstance(its, list) and its and isinstance(its[-1], dict) else usage
    keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
    vals = [last.get(k) for k in keys if isinstance(last.get(k), (int, float)) and not isinstance(last.get(k), bool)]
    return sum(int(v) for v in vals) if vals else None


def read_result(f: Path) -> dict:
    """The result file a turn wrote: {} when there is none or it cannot be read."""
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def prs_of(res: dict) -> list[dict]:
    out = []
    for p in res.get("prs") or []:
        if isinstance(p, dict) and isinstance(p.get("repo"), str) and re.match(r"^[\w.-]+/[\w.-]+$", p["repo"]) \
                and isinstance(p.get("number"), int) and not isinstance(p.get("number"), bool) and p["number"] > 0:
            out.append({"repo": p["repo"], "number": p["number"]})
    return out


def spared_line(names: list[str]) -> str:
    return (f"left running, not stopped (a stack's or not, their environment does not say): {', '.join(names)}"
            if names else "")


@dataclass
class LotRun:
    id: str
    kind: str
    state: str = "running"      # done, checkpoint, failed, stopped (no turn can run: the quota, an ended login)
    why: str = ""
    stop: str = field(default="quota", repr=False)   # the night's stop when no turn can run: quota or blocked
    wall: str = field(default="", repr=False)        # why no turn can run, for a lot that was done when it met it
    sessions: list[str] = field(default_factory=list)
    turns: int = 0
    restarts: int = 0
    cost_usd: float = 0.0
    context: int | None = None
    # the night's spend, shared by its lots: (when, $) per turn, which effective_quota adds to the reading
    spend: list = field(default_factory=list, repr=False)
    clock: Callable[[], datetime] = field(default=_now, repr=False)
    # its worktree's before the night's first session, for the gate (Origins): its branch, that branch's commit, its repo
    branch: str = field(default="", repr=False)
    base: str = field(default="", repr=False)
    repo: str = field(default="", repr=False)
    prs: list[dict] = field(default_factory=list)
    one_way_door: bool = False
    note: str = ""
    left: list[str] = field(default_factory=list)   # the programs its turns left running, stopped after each
    spared: list[str] = field(default_factory=list)   # those that may be a stack's, not stopped: said in its why

    def to_json(self) -> dict:
        why = "; ".join(x for x in (self.why, spared_line(self.spared)) if x)
        return {"id": self.id, "kind": self.kind, "state": self.state, "why": why, "sessions": self.sessions,
                "turns": self.turns, "restarts": self.restarts, "cost_usd": round(self.cost_usd, 4),
                "context": self.context, "prs": self.prs, "one_way_door": self.one_way_door, "note": self.note,
                **({"left_running": self.left} if self.left else {})}


# How a turn that ended on an error says that no turn can run now. ``api_error`` names it in Claude Code's own words (the
# CLI's list of them); else its text, from its start only, as Claude Code writes it: a lot whose own words speak of a
# limit or of a login has met neither
NO_TURN_ERRORS = {"usage_limit_reached": "quota",
                  **dict.fromkeys(("no_credential", "authentication_failed", "provider_credentials",
                                   "invalid_credential_header", "gateway_signin_required", "gateway_session_expired",
                                   "api_key_auth_disabled", "org_disabled_credential"), "blocked")}
NO_TURN_TEXTS = (
    ("quota", re.compile(r"\s*(?:you[\u2019']ve (?:hit|reached) your (?:[^\n.]{1,60} )?(?:limit|budget)\b"
                         r"|you[\u2019']re out of usage credits|your \S{1,40} is out of usage\b|(?:claude (?:ai )?)?usage limit reached)", re.I)),
    ("blocked", re.compile(r"\s*(?:not logged in\b|invalid api key\b|failed to authenticate\b|please run /login\b)", re.I)))
NO_TURN_SAID = {"quota": "the account's usage limit is reached",
                "blocked": "Claude Code's login on this machine ended: the owner logs it in, in their own terminal "
                           "(claude auth login)"}


def no_more_turns(res: dict, err: str = "") -> str:
    """Why no turn can run after one that ended on an error (``res`` its JSON result, ``err`` its stderr when it
    printed none): ``quota``, the account's usage limit; ``blocked``, a login that ended; '' when neither is said, a
    failure of the turn itself (an overload, a 429 with no limit named)."""
    named = NO_TURN_ERRORS.get(str(res.get("api_error") or ""))
    if named:
        return named
    text = str(res.get("result") or "") if res else (err.strip().splitlines() or [""])[-1]
    said = next((stop for stop, pattern in NO_TURN_TEXTS if pattern.match(text)), "")
    return said or ("blocked" if res.get("api_error_status") == 401 else "")


def _turn(argv: list, cwd: Path, timeout: float, runner: Runner, result_file: Path, run: LotRun) -> dict | None:
    """One headless turn: its JSON result read, its cost added; None on an error, ``run`` failed, or stopped when no
    turn can run now (:func:`no_more_turns`)."""
    try:
        result_file.unlink()
    except OSError:
        pass
    r = runner(argv, cwd, timeout, env=nightmark.environment())   # the session's alone: the gate's commands merge
    run.turns += 1
    run.left += [name for name in r.left if name not in run.left]
    run.spared += [name for name in r.spared if name not in run.spared]
    if r.timed_out:
        run.state, run.why = "failed", f"the turn passed its bound of {timeout / 60:g} min"
        return None
    res = _json_result(r.out)
    _count(res, run)
    if r.rc != 0 or not res or res.get("is_error"):
        said = str(res.get("result") or res.get("api_error") or "")
        detail = _clean(said)[:300] or _clean(r.err.strip())[-300:]   # cleaned whole: half a secret matches no pattern
        stop = no_more_turns(res, r.err)
        if stop:
            run.state, run.stop, run.why = "stopped", stop, f"{NO_TURN_SAID[stop]}: {detail}"
        else:
            run.state, run.why = "failed", f"the session failed (exit {r.rc}): {detail or 'no JSON result'}"
        return None
    run.context = context_tokens(res)
    return res


def _json_result(out: str) -> dict:
    """The JSON object a command printed: the whole output (``brain merge-ready --json`` prints it indented, over several
    lines), else its last line (``claude -p --output-format json`` after any other line); {} when there is none."""
    text = out.strip()
    for chunk in (text, text.splitlines()[-1] if text else ""):
        try:
            res = json.loads(chunk) if chunk else None
        except ValueError:
            continue
        if isinstance(res, dict):
            return res
    return {}


def _count(res: dict, run: LotRun) -> None:
    """A turn's cost (the lot's, and the night's spend with its time) and session id added to the lot's run."""
    cost = res.get("total_cost_usd")
    usd = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else 0.0
    run.cost_usd += usd
    run.spend.append((run.clock(), usd))
    sid = str(res.get("session_id") or "")
    if sid and sid not in run.sessions:
        run.sessions.append(sid)


@dataclass(frozen=True)
class Origins:
    """What a lot is watched by, read before the night's first session, which could change it: in memory alone."""
    branch: str = ""    # the branch its worktree is on, '' for a detached head
    base: str = ""      # that branch's commit
    remote: str = ""    # its origin's URL
    config: dict | None = None  # git's configuration there (:func:`_git_config`), None when it cannot be read
    files: dict | str = ""      # its files (:func:`_files`), or why they cannot be compared
    brief: str = ""     # its brief's sha256
    repo: str = ""      # its origin's owner/name

    def unwatched(self) -> str:
        """Why the night cannot tell which pull requests the lot merges, so does not run it ('' when it can)."""
        return "its worktree is on no branch, or git cannot read it" if not (self.branch and self.base) else \
            "its worktree's git configuration cannot be read" if self.config is None else \
            self.files or "its worktree's status cannot be read" if isinstance(self.files, str) else \
            "its worktree's origin is not readable as a GitHub repo (its URL, then gh repo view)" if not self.repo else ""


def _git(lot: dict, runner: Runner) -> Callable[..., "str | None"]:
    """git in the lot's worktree, with no hook, no monitor and no index written; None on an error."""
    def git(*args: str) -> str | None:
        r = runner(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
                    "-C", str(lot["cwd"]), *args], paths.brain_home(), 60)
        return r.out.strip("\n") if r.rc == 0 and not r.timed_out else None   # a status starts with a space
    return git


def _sha(*parts: str | bytes) -> str:
    h = hashlib.sha256()
    for p in parts:
        raw = p.encode("utf-8", "surrogatepass") if isinstance(p, str) else p
        h.update(b"%d:" % len(raw) + raw)
    return h.hexdigest()


def _git_config(lot: dict, runner: Runner) -> dict[str, str] | None:
    """{key: its values in one hash} of git's configuration in the lot's worktree, but what another lot's push and gh
    write there for every worktree of the repo: the other branches' keys, and ``remote.*.gh-resolved``. It can name
    programs that git status runs (a filter): compared before it."""
    git = _git(lot, runner)
    said, own = git("config", "--list", "-z"), f"branch.{git('rev-parse', '--abbrev-ref', 'HEAD')}."
    if said is None:
        return None
    out: dict[str, str] = {}
    for x in said.split("\0"):
        key = x.split("\n")[0]
        if x and (x.startswith(own) or not (x.startswith("branch.") or key.endswith(".gh-resolved"))):
            out[key] = _sha(out.get(key, ""), x)   # a key can have several values, in their order
    return out


def _key_name(key: str) -> str:
    """A configuration key as the digest may name it: a URL in it (``url.<base>.insteadOf``) can hold a login."""
    return f"{key.split('.')[0]}.(a URL).{key.rsplit('.', 1)[-1]}" if "://" in key else key


# what a session loads from its folder, ignored by git or not
LOADED = ("CLAUDE*.md", ".mcp.json", ".claude/*.json", ".claude/*.md", *(f".claude/{d}/**/*" for d in
                                                                         ("agents", "commands", "hooks", "rules", "skills")))


def _content(f: Path) -> tuple[str, str]:
    """(a file's contents in one hash, read in parts, '' when it cannot be read: a database held open; its size and
    time)."""
    h, at = hashlib.sha256(), f.stat()
    stamp = f"{at.st_size} {at.st_mtime_ns}"
    try:
        with f.open("rb") as fh:
            for part in iter(lambda: fh.read(1 << 20), b""):
                h.update(part)
    except OSError:
        return "", stamp
    return h.hexdigest(), stamp


def _statuses(status: str) -> dict[str, str]:
    """{path: its two letters} of ``git status --porcelain -z``; a rename's old name, which follows it, is said with
    the new one."""
    out, parts = {}, iter(status.split("\0"))
    for x in parts:
        if x:
            out[x[3:]] = x[:2] + (f" {next(parts, '')}" if set(x[:2]) & {"R", "C"} else "")
    return out


def _another_repo(top: Path, staged: dict[str, str], status: dict[str, str]) -> str:
    """The first folder of the worktree whose files git says nothing of ('' without one): a submodule checked out, or
    whose folder holds something though it is not; a repository git does not track; one made over tracked files."""
    links = [n for n, how in staged.items() if how.startswith("160000 ")]
    for n in links:
        with contextlib.suppress(OSError):   # a gitlink whose folder is not there
            if any((top / n).iterdir()):
                return n
    untracked = [n for n, how in status.items() if how == "??" and n.endswith("/")]   # every file is listed, else
    folders = {d for n in staged if n not in links for d in PurePosixPath(n).parents} - {PurePosixPath(".")}
    return next(iter([*untracked, *(str(d) for d in sorted(folders) if (top / d / ".git").exists())]), "")


def _files(lot: dict, runner: Runner) -> dict[str, tuple] | str:
    """{path: (what git says of it, its contents (:func:`_content`))} of the worktree's files, whatever folder of it is
    the lot's: the tracked ones as git has them; those that differ from its commit, the untracked and ignored ones,
    those a session loads and what hides a file from git by their contents too; a folder ignored whole (a build, a
    virtual environment) by its name alone. Else why they cannot be compared."""
    top = _git(lot, runner)("rev-parse", "--show-toplevel")
    git = _git({"cwd": top}, runner) if top else lambda *_a: None
    said = [git("ls-files", "-s", "-z"), git("ls-files", "-v", "-z")]   # -z: a path is never quoted
    said.append(git("status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching",
                    "--ignore-submodules=all") if None not in said else None)
    if None in said:
        return "its worktree's status cannot be read"
    root, cwd, staged = Path(top).resolve(), Path(lot["cwd"]).resolve(), {}
    for x in filter(None, said[0].split("\0")):   # several lines for a file in conflict
        how, _tab, name = x.partition("\t")
        staged[name] = f"{staged[name]}, {how}" if name in staged else how
    flags = {x[2:]: x[0] for x in said[1].split("\0") if x}
    status = _statuses(said[2])
    inner = _another_repo(root, staged, status)
    if inner:
        return f"a submodule or another repository is in its worktree ({inner}): git says nothing of its files"
    folders = {root, *(d for d in (cwd, *cwd.parents) if root in d.parents)}
    loaded = {f for d in folders for pattern in LOADED for f in d.glob(pattern)}
    hidden = git("rev-parse", "--git-path", "info/exclude")
    read = {n: root / n for n in status} | {f.relative_to(root).as_posix(): f for f in loaded} | (
        {".git/info/exclude": root / hidden} if hidden else {})
    out = {n: (staged.get(n, ""), flags.get(n, ""), status.get(n, ""), None) for n in {*staged, *flags, *status, *read}}
    for n, f in read.items():
        with contextlib.suppress(OSError, ValueError):
            if f.is_file():
                out[n] = (*out[n][:3], _content(f))
    return out


def _same_file(a: tuple | None, b: tuple | None) -> bool:
    """Whether a file is the same at two readings: by its contents, by its size and time when either could not read it."""
    if a is None or b is None or a[:3] != b[:3] or None in (a[3], b[3]):
        return a == b
    return a[3][0] == b[3][0] if a[3][0] and b[3][0] else a[3][1] == b[3][1]


def _some(names: list[str]) -> str:
    """The first few names, for the digest."""
    return ", ".join(sorted(names)[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def _origins(lot: dict, runner: Runner) -> Origins:
    """The lot's :class:`Origins` as they are now, but its ``repo``."""
    git = _git(lot, runner)
    branch = git("rev-parse", "--abbrev-ref", "HEAD") or ""
    try:
        brief = hashlib.sha256(Path(lot["brief"]).read_bytes()).hexdigest()
    except OSError:
        brief = ""
    return Origins("" if branch == "HEAD" else branch, git("rev-parse", "HEAD") or "",
                   git("remote", "get-url", "origin") or "",
                   _git_config(lot, runner), _files(lot, runner), brief)


def read_origins(lots: list[dict], runner: Runner = default_runner) -> dict[str, Origins]:
    """{id: its :class:`Origins`} of each ready lot. An origin whose URL names no GitHub repo (an SSH host's alias) is
    named by gh, which reads the machine's ssh configuration, in the worktree: before any session, never after."""
    from . import public
    out = {}
    for lot in lots:
        if lot_problems(lot):
            continue
        o = _origins(lot, runner)
        repo = public.repo_slug(o.remote)
        if o.remote and not repo:
            v = runner(["gh", "repo", "view", "--json", "nameWithOwner,url"], Path(lot["cwd"]), 60)
            named = _json_result(v.out) if v.rc == 0 else {}
            # another host's repo (GitHub Enterprise) would be asked about on github.com, under the same name
            repo = str(named.get("nameWithOwner") or "") if str(named.get("url")).startswith("https://github.com/") else ""
            # gh names the folder's default repo, an upstream before origin: only origin's own is the lot's
            if not re.search(rf"[:/]{re.escape(repo)}(?:\.git)?/?$", o.remote, re.I):
                repo = ""
        out[lot["id"]] = dataclasses.replace(o, repo=repo if REPO_RE.match(repo or "") else "")
    return out


def _not_as_queued(lot: dict, then: Origins | None, runner: Runner) -> str:
    """Why a lot does not run though it is ready: the night cannot watch it, or a session before it changed what it runs
    on ('' when it runs)."""
    if then is None:
        return "not ready when the night began, made ready since: the next night runs it"
    config = _git_config(lot, runner)
    if config != then.config:   # first: another git command could run what it names
        was, is_ = then.config or {}, config or {}
        keys = [_key_name(k) for k in {*was, *is_} if was.get(k) != is_.get(k)]
        return f"its git configuration changed since the night began ({_some(keys)}): look at it before another night"
    now = dataclasses.replace(_origins(lot, runner), repo=then.repo)
    if now.brief != then.brief:
        return "its brief changed since the night began: read it before another night"
    return then.unwatched() or _moved(then, now)


def _moved(then: Origins, now: Origins) -> str:
    """What of a lot's worktree changed since the night began, as the digest says it ('' when nothing did)."""
    what = [f"its {said}" for name, said in (("branch", "branch"), ("base", "commit"), ("remote", "origin"))
            if getattr(then, name) != getattr(now, name)]
    if isinstance(now.files, str):
        what.append(now.files)
    else:
        names = [n for n in {*then.files, *now.files} if not _same_file(then.files.get(n), now.files.get(n))]
        what += [_some(names)] if names else []
    return f"its worktree changed since the night began ({'; '.join(what)}): look at it before another night" \
        if what else ""


def run_lot(lot: dict, st: dict, path: str, out_dir: Path, runner: Runner = default_runner,
            quota: Callable[[], dict] = quota_now, say: Callable[[str], None] = lambda _l: None,
            spend: list | None = None, clock: Callable[[], datetime] = _now, live: dict | None = None,
            tick: Callable[[str], None] = lambda _sid: None, origins: Origins = Origins()) -> LotRun:
    """Run one lot to its end (:data:`LotRun` states); the coordinator's restart at its threshold included. Each
    turn's cost goes to ``spend`` (the night's), stamped by ``clock``; ``live["run"]`` is the run while it goes, and
    ``tick`` is called with the session's id before each turn (a hand-over's own turn apart); ``origins`` is
    the lot's, read before any lot of the night ran."""
    s = _Session(lot, st, path, out_dir, runner, say)
    s.run.spend = spend if spend is not None else s.run.spend
    s.run.clock = clock
    s.run.branch, s.run.base, s.run.repo = origins.branch, origins.base, origins.repo
    if live is not None:
        live["run"] = s.run
    argv = s.argv("--session-id", lot_prompt(lot, s.result))
    try:
        while argv:
            tick(s.sid)
            if _turn(argv, s.cwd, s.timeout, runner, s.result, s.run) is None:
                s.cut_short()
                return s.run
            if not s.absorb():
                return s.run
            argv = s.next_turn(quota)
    except BaseException:   # interrupted, maybe while what a turn left running was waited for: what it had written holds
        s.cut_short()
        raise
    return s.run


class _Session:
    """A lot's sessions in one night: the current session id, its result file, the turns' outcome."""

    def __init__(self, lot: dict, st: dict, path: str, out_dir: Path, runner: Runner, say):
        self.lot, self.st, self.path, self.out_dir, self.runner, self.say = lot, st, path, out_dir, runner, say
        self.run = LotRun(id=lot["id"], kind=lot.get("kind", "lot"))
        self.cwd = Path(lot["cwd"])
        self.timeout = st["lot_timeout_minutes"] * 60.0
        self.result = out_dir / f"{lot['id']}.result.json"
        self.sid = str(uuid.uuid4())

    def argv(self, how: str, prompt: str) -> list[str]:
        """A turn's command: ``--session-id`` for a new session (this one's id), ``--resume`` for another turn."""
        return base_argv(self.st, self.lot, self.path) + [how, self.sid, prompt]

    def absorb(self) -> bool:
        """The turn's result file read into the run: True when the lot continues, False once it is done or failed."""
        res, run = read_result(self.result), self.run
        run.prs += [p for p in prs_of(res) if p not in run.prs]
        run.one_way_door = run.one_way_door or res.get("one_way_door") is True
        run.note = _clean(str(res.get("note") or run.note))[:300]
        status = res.get("status")
        if status == "continue":
            return True
        run.state = "done" if status == "done" else "failed"
        if status != "done":
            run.why = "the session reported failed" if status == "failed" else \
                f"the session wrote no result at {self.result}"
        return False

    def cut_short(self) -> None:
        """What a turn that ended on an error or an interrupt had already written to its result file: its PRs, listed
        as never gated. A turn that said ``done`` and only then met the usage limit, a login that ended or an interrupt
        is done: its lot does not run again; the limit and the login stop the night all the same (``wall``)."""
        res, run = read_result(self.result), self.run
        run.prs += [p for p in prs_of(res) if p not in run.prs]
        run.one_way_door = run.one_way_door or res.get("one_way_door") is True
        run.note = _clean(str(res.get("note") or run.note))[:300]
        if run.state in ("stopped", "running") and res.get("status") == "done":
            run.state, run.wall, run.why = "done", run.why, ""

    def bound(self, quota: Callable[[], dict]) -> tuple[str, str]:
        """(state, why) when the lot gets no further turn for the quota or its turns; ('', '') when it may."""
        stop = quota_stop(self.st, quota())
        if stop:
            return "stopped", stop
        if self.run.turns >= self.st["max_turns"]:
            return "checkpoint", f"{self.run.turns} turns, the bound (night.max_turns)"
        return "", ""

    def next_turn(self, quota: Callable[[], dict]) -> list[str]:
        """The next turn's command after a ``continue``: the same session under the threshold, a successor for a
        coordinator past it (an unknown context counts as past it: fail closed); [] (the run's state set) when the
        lot stops."""
        run, lot = self.run, self.lot
        state, why = self.bound(quota)
        if (run.context is None or run.context >= self.st["restart_at"] * lot["budget"]) and not state:
            pct = 100.0 * run.context / lot["budget"] if run.context is not None else None
            where = f"its context reached {pct:.0f} % of its budget" if pct is not None else "its context is unknown"
            if run.kind != "coordinator":
                state, why = "checkpoint", f"{where}: the morning expands it"
            elif run.restarts >= self.st["max_restarts"]:
                state, why = "checkpoint", f"{run.restarts} restarts, the bound (night.max_restarts)"
            else:
                return self.hand_over(pct, quota)
        if state:
            run.state, run.why = state, why
            return []
        self.say(f"  {lot['id']}: another turn (context {run.context})")
        return self.argv("--resume", continue_prompt(lot, self.result))

    def hand_over(self, pct: float | None, quota: Callable[[], dict]) -> list[str]:
        """The coordinator's hand-over turn, then its successor's first command once the quota and the turns still
        allow it; [] when the note is missing or the lot stops."""
        run, lot = self.run, self.lot
        note = self.out_dir / f"{lot['id']}.handover-{run.restarts + 1}.md"
        try:
            note.unlink()   # a note left by an earlier run of the same day never stands for this one
        except OSError:
            pass
        self.say(f"  {lot['id']}: context at {pct if pct is None else round(pct)} %, hand-over to successor "
                 f"{run.restarts + 1}")
        hand = self.argv("--resume", handover_prompt(lot, self.result, note, pct))
        if _turn(hand, self.cwd, self.timeout, self.runner, self.result, run) is None:
            self.cut_short()
            return []
        if not note.is_file():
            run.state, run.why = "failed", f"the hand-over note was not written at {note}"
            return []
        if not self.absorb():   # the hand-over turn's result read too: its PRs, its note, a done or a failed
            return []
        state, why = self.bound(quota)
        if state:
            run.state, run.why = state, why
            return []
        run.restarts += 1
        self.sid = str(uuid.uuid4())
        return self.argv("--session-id", successor_prompt(lot, self.result, note, run.restarts))


# --- the run, the digest --------------------------------------------------------------------------------------------

def run_id(start: datetime) -> str:
    """A night run's id, its start in UTC to the second (``2026-12-12T010000Z``): its digest and its runs folder are
    named by it, so that a second run the same day overwrites nothing; ids sort as their runs started."""
    return start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")


def digest_file(rid: str) -> Path:
    return night_dir() / f"digest-{rid}.json"


def run(st: dict, *, runner: Runner = default_runner, quota: Callable[[], dict] = quota_now,
        now: Callable[[], datetime] = _now, say: Callable[[str], None] = lambda _l: None) -> dict:
    """The night: each ready lot of the queue in order, its PRs through the gate, stopped at the first failure or at
    the quota (the reading plus the night's own spend, :func:`effective_quota`); a lot that ran to its end taken out
    of the queue at once; the digest written after each lot and once more at the end, whatever ends the run (an
    exception or a signal: its stop ``crash``, the lot in flight listed, then raised again). :class:`NightError` in a
    Claude Code session (:func:`refused`), whoever calls."""
    why = refused()
    if why:
        raise NightError(why)
    start = now()
    rid = run_id(start)
    out_dir = night_dir() / "runs" / rid
    out_dir.mkdir(parents=True, exist_ok=True)
    raw, spend = _safe(quota), []

    def q() -> dict:
        return effective_quota(raw(), spend, now())
    launch = launcher(st, runner)
    state = load_queue()
    lots = lots_of(state)
    d = {"v": V, "run": rid, "started": iso(start), "ended": "", "host": _host(),
         "launcher": launch.get("version") or "", "merge": st["merge"], "quota_start": q(), "quota_end": None,
         "stop": {"reason": "", "detail": ""}, "lots": []}
    origins = read_origins(lots, runner)   # before the first session: one could change those of a lot after it
    d["stop"] = _blocked(st, state, plan(st, lots, launch, d["quota_start"], start, origins), launch, d["quota_start"])
    live: dict = {}
    watched: list[tuple[LotRun, dict]] = []   # each lot that ran, with its row
    since = _since(d["started"])

    def ask(lr: LotRun, rec: dict, bound: float = 120) -> str:
        """GitHub asked about the branch of every lot that ran, this one's first: a merge can land long after its lot
        (auto-merge, a later lot's session). Why the night stops, '' when it does not."""
        watched[:] = [*(x for x in watched if x[0] is not lr), (lr, rec)]
        said = []
        # its branch first; lots that share it stay in the night's order, so that a merge is the first one's
        order = sorted(watched, key=lambda x: (x[0].repo, x[0].branch) != (lr.repo, lr.branch))
        for i, (one, row) in enumerate(order, 1):
            why, answered = _merges_of(one, st, (since, d["started"]), [r for _lr, r in watched], row, runner, bound)
            said += [f"{one.id}: {why}"] if why else []
            if not answered:   # nor would it for the next
                said += [f"not asked again after that: {', '.join(x.id for x, _row in order[i:])}"] if order[i:] else []
                break
        return "; ".join(said)

    def tick(sid: str) -> None:
        """The digest with the lot in flight, before each of its turns and before its PRs are gated: all that a run
        killed outright leaves."""
        row = dict(live.get("rec") or live["run"].to_json())
        row["sessions"] = [*row["sessions"], *([sid] if sid and sid not in row["sessions"] else [])]
        with contextlib.suppress(OSError):   # said when the lot's row is written, or at the end
            write_digest({**d, "lots": [*d["lots"], row]})
    nightmark.the_run = True
    try:
        for lot in lots:
            live.clear()
            d["lots"].append(_one_lot(lot, d, st, (launch["path"], out_dir, runner, q, say, spend, now, tick, origins, ask),
                                      live))
            live.clear()
            write_digest(d)
    except BaseException as exc:
        said = [f"{type(exc).__name__}: {exc}", spared_line(getattr(exc, "spared", []))]
        d["stop"] = {"reason": "crash", "detail": _clean("; ".join(x for x in said if x))}
        if live.get("lot"):
            d["lots"].append(_in_flight(live, d["stop"]["detail"]))
        with contextlib.suppress(OSError):   # before GitHub is asked: a scheduler that stops the night soon kills it
            write_digest(d)
        if live.get("run"):   # a second interrupt here ends the question, not the digest: written again below
            ask(live["run"], d["lots"][-1], CRASH_ASK)
        raise
    finally:
        nightmark.the_run = False
        ran = {r.get("id") for r in _states(d["lots"], "done", "checkpoint")}
        ran = [x for x in lots if x.get("id") in ran]
        if any(x in ran for x in lots_of(load_queue(aside=False))):   # another writer held the queue then: a lot left
            _dequeue(d, ran)                                         # in it would run again the next night
        d["quota_end"] = q()
        d["ended"] = iso(now())
        write_digest(d)
    return d


def _in_flight(live: dict, why: str) -> dict:
    """The digest's row of the lot a crash interrupted: as far as it went (its turns, sessions, PRs, its gate so far)."""
    lot = live["lot"]
    rec = live.get("rec") or (live["run"].to_json() if live.get("run") else {"id": lot.get("id"),
                                                                             "kind": lot.get("kind", "lot")})
    state = rec.get("state")
    return {**rec, "state": "crashed" if state in (None, "running") else state, "crashed": True,
            "why": "; ".join(x for x in (rec.get("why"), why) if x)}


def _safe(quota: Callable[[], dict]) -> Callable[[], dict]:
    """The quota read so that a failing read is an unknown quota (the night stops), never a crash."""
    def read() -> dict:
        try:
            got = quota()
        except (OSError, ValueError, KeyError, TypeError) as exc:   # a file or a record the governor cannot read
            return {"pct": None, "how": f"the quota could not be read: {type(exc).__name__}"}
        return got if isinstance(got, dict) else {"pct": None, "how": "the quota read gave no record"}
    return read


def _since(started: str) -> str:
    """When the merges asked about begin: this night's start, or that of the night before it when it was killed outright
    (its digest has no end), whose session may have merged since."""
    with contextlib.suppress(NightError, OSError):
        _f, last = latest_digest()
        if last.get("started") and not last.get("ended"):
            return min(started, str(last["started"]))
    return started


def _merges_of(lr: LotRun, st: dict, since: tuple[str, str], rows: list[dict], rec: dict, runner: Runner,
               bound: float) -> tuple[str, bool]:
    """The lot's row ``rec`` rewritten with what GitHub says of the pull requests of its branch (brain.nightgate.watch),
    whatever its result says and however it ended: those merged since ``since`` (that time, then this night's start) that no row of the night (``rows``) has
    as merged, and the open ones whose auto-merge is armed. (Why the night stops for them, '' when it does not; whether
    GitHub answered)."""
    from . import nightgate
    rec.setdefault("gate", [])

    def key(g: dict) -> tuple:
        return str(g.get("repo")).lower(), g.get("number")
    # asked again: one held, which its lot or one after it may have merged since, and one the gate called someone else's
    # by the worktree, whose commit a session can drop. One whose gate failed, or was cut, may be the night's own merge
    gates = [g for r in rows for g in r.get("gate") or []]
    held = {key(g): g for g in gates if g.get("state") == "held" and g.get("why") != GATE_CUT}
    known = {key(g) for g in gates if key(g) not in held
             and not str(g.get("why")).startswith(f"{MERGED_ELSEWHERE} this lot")}
    merged, armed, unnamed, silent = nightgate.watch(lr, st, since, known, runner, bound)
    if silent:
        rec["why"] = "; ".join(x for x in (rec.get("why"), silent) if x)
        return silent, False
    why = []
    for g in merged:
        if key(g) in held:
            why.append(f"{g['repo']}#{g['number']} was merged after the night's gate held it")
        elif g["number"] in unnamed:
            why.append(f"{g['repo']}#{g['number']} was merged from its branch, and its result does not name it")
        elif g["doors"]:
            why.append(f"{g['repo']}#{g['number']}, a one-way door, was merged by the lot itself")
    for g in armed:
        g["why"] += f"; {held[key(g)]['why']}" if key(g) in held else ""
        why.append(f"{g['repo']}#{g['number']} is open and its auto-merge is armed")
    new = {key(g) for g in [*merged, *armed]}
    for r in rows:   # a pull request has one row: this one
        r["gate"] = [g for g in r.get("gate") or [] if key(g) not in new]
    rec["gate"] += [*merged, *armed]
    return "; ".join(why), True


CRASH_ASK = 20   # seconds GitHub has to answer when the night is being stopped
MERGED_ELSEWHERE = "merged already, not by"   # how the gate's why starts when neither the night nor the lot merged it
GATE_CUT = "its gate started and has said nothing yet: if this night has ended or was stopped, look whether it merged"


def _one_lot(lot: dict, d: dict, st: dict, ctx: tuple, live: dict) -> dict:
    """One lot's row of the digest: run when it may (the night's stop updated), out of the queue once it ran to its
    end, before its PRs are gated (a lot that pushed is never run again). ``live`` holds the lot in flight for a
    crash's row; ``ctx`` is (claude's path, the runs folder, the runner, the quota, say, the night's spend, clock,
    tick, each lot's :class:`Origins`, the question to GitHub)."""
    path, out_dir, runner, quota, say, spend, clock, tick, origins, ask = ctx
    rec = _lot_row(lot, d, st, quota)
    if rec is not None:
        return rec
    why = _not_as_queued(lot, origins.get(lot["id"]), runner)
    if why:
        return {"id": lot["id"], "kind": lot.get("kind", "lot"), "state": "skipped", "why": why}
    say(f"night: {lot['id']} starts")
    live["lot"] = lot
    lr = run_lot(lot, st, path, out_dir, runner, quota, say, spend=spend, clock=clock, live=live, tick=tick,
                 origins=origins[lot["id"]])
    rec = live["rec"] = lr.to_json()
    rec["gate"] = []
    if lr.state in ("done", "checkpoint"):
        from . import nightgate
        tick("")   # its row on the disk before it leaves the queue: a run killed here loses neither
        _dequeue(d, [lot])
        for p in lr.prs:
            rec["gate"].append({**p, "state": "held", "why": GATE_CUT})   # what a run stopped in this gate leaves
            tick("")
            rec["gate"][-1] = nightgate.gate_pr(p, lot, lr, st, runner)
    unsaid = ask(lr, rec)
    d["stop"] = _stop_after(lot, lr, rec["gate"], unsaid) or d["stop"]
    return rec


def _clean(text: str) -> str:
    """A line for the digest with any line a secret pattern matches dropped (brain.secretscan)."""
    from . import secretscan
    return secretscan.clean_text(text)[0]


def _blocked(st: dict, state: stateio.State, pre: dict, launch: dict, q: dict) -> dict:
    """The night's stop before any lot: the queue not writable, or the plan's blocks (the quota's named so)."""
    if not state.writable:
        return {"reason": "blocked", "detail": f"{state.path} is not writable here ({state.status}): brain update, "
                                               "or set it aside"}
    if pre["ok"]:
        return {"reason": "", "detail": ""}
    quota_first = not launch.get("why") and quota_stop(st, q)
    return {"reason": "quota" if quota_first else "blocked", "detail": "; ".join(pre["blocks"])}


def _lot_row(lot: dict, d: dict, st: dict, quota: Callable[[], dict]) -> dict | None:
    """The digest's row of a lot that does not run (the night stopped, the lot not ready, the quota now at its
    stop: the night's stop set); None when it runs."""
    row = {"id": lot.get("id"), "kind": lot.get("kind", "lot")}
    if d["stop"]["reason"]:
        return {**row, "state": "not_run", "why": d["stop"]["reason"]}
    why = lot_problems(lot)
    if why:
        return {**row, "state": "skipped", "why": "; ".join(why)}
    stop = quota_stop(st, quota())
    if stop:
        d["stop"] = {"reason": "quota", "detail": stop}
        return {**row, "state": "not_run", "why": "quota"}
    return None


def _stop_after(lot: dict, lr: LotRun, gates: list[dict], unsaid: str = "") -> dict | None:
    """The night's stop after a lot ran: its failure, the quota or a login that ended, a merge the merger failed, what
    GitHub says of the night's branches (``unsaid``, :func:`_merges_of`)."""
    if lr.state == "failed":
        return {"reason": "failure", "detail": f"{lot['id']}: {lr.why}"}
    if lr.state == "stopped":
        return {"reason": lr.stop, "detail": lr.why}
    if unsaid:
        return {"reason": "failure", "detail": unsaid}
    if any(g["state"] == "failed" for g in gates):
        return {"reason": "failure", "detail": f"{lot['id']}: a merge failed"}
    if any(g.get("lot_merged") and g.get("doors") for g in gates):
        return {"reason": "failure", "detail": f"{lot['id']}: the lot merged a one-way door itself"}
    return {"reason": lr.stop, "detail": lr.wall} if lr.wall else None


def _dequeue(d: dict, finished: list[dict]) -> None:
    """The lots that ran to their end taken out of the queue, each only as it ran: one queued again under its id
    meanwhile, with another brief, stays. A queue that cannot be written is said in the digest."""
    if not finished:
        return
    try:
        _edit(lambda lots: [x for x in lots if x not in finished])
        d.pop("queue_note", None)
    except (NightError, stateio.StateError, OSError) as exc:
        d["queue_note"] = f"the finished lots were left in the queue: {exc}"


def _host() -> str:
    from . import machine
    return machine.name()


def _states(rows: list[dict], *states: str) -> list[dict]:
    return [r for r in rows if r.get("state") in states]


def summary(d: dict) -> dict:
    """The digest's sections: merged (by the night), merged by a lot itself (against its brief), merged by someone else
    (:data:`MERGED_ELSEWHERE`), held, the PRs no gate saw (their lot failed, stopped or still ran, or the night ended
    between two of them), failed, the lots that wait (checkpointed, stopped), not run."""
    lots = d.get("lots") or []
    gates = [g for r in lots for g in r.get("gate") or []]
    by_lot = [g for g in gates if g.get("lot_merged")]
    seen = {(str(g.get("repo")).lower(), g.get("number")) for g in gates}   # a lot's PR can be in another's row
    ungated = [{**p, "lot": r.get("id"), "lot_state": r.get("state")} for r in lots for p in r.get("prs") or []
               if (str(p.get("repo")).lower(), p.get("number")) not in seen]
    others = [g for g in _states(gates, "merged") if str(g.get("why") or "").startswith(MERGED_ELSEWHERE)]
    return {"merged": [g for g in _states(gates, "merged") if not g.get("lot_merged") and g not in others],
            "lot_merged": by_lot, "merged_elsewhere": others,
            "held": _states(gates, "held"), "ungated": ungated,
            "failed": _states(lots, "failed", "crashed") + _states(gates, "failed"),
            "checkpoint": _states(lots, "checkpoint", "stopped"), "not_run": _states(lots, "not_run", "skipped")}


LEFT_AS = {"running": "was running", "done": "was done", "checkpoint": "was checkpointed"}   # a lot whose PRs no gate saw


def _digest_head(d: dict) -> list[str]:
    qs, qe = d.get("quota_start") or {}, d.get("quota_end") or {}
    stop = d.get("stop") or {}
    end = f"stopped: {stop.get('reason')}: {stop.get('detail')}" if stop.get("reason") else \
        "ran to its end" if d.get("ended") else "the lots below are what it had written"
    span = f"{d.get('started')} to {d.get('ended')}" if d.get("ended") else \
        f"NOT ENDED (it is still running, or it was killed); started {d.get('started')}"
    return [f"# Night digest {str(d.get('started'))[:10]}", "",
            f"{span} on {d.get('host') or '-'}; merges "
            f"{'on' if d.get('merge') else 'off'}; quota {qs.get('pct', '?')} % to {qe.get('pct', '?')} %; {end}", ""]


def _pr_name(x: dict) -> str:
    return x.get("id") or f"{x.get('repo')}#{x.get('number')}"


def _lot_line(r: dict) -> str:
    bits = [r.get("state", "")]
    if r.get("turns"):
        bits.append(f"{r['turns']} turns, {r.get('restarts', 0)} restarts, ${r.get('cost_usd', 0):.2f}")
    if r.get("why"):
        bits.append(str(r["why"]))
    if r.get("left_running"):
        bits.append(f"left running and stopped: {', '.join(r['left_running'])}")
    return f"- {r.get('id')} [{r.get('kind')}]: " + "; ".join(bits)


def render_digest(d: dict) -> list[str]:
    s = summary(d)
    waiting = [f"- {g['repo']}#{g['number']}: {g['why']}" for g in s["held"]] + \
        [f"- {p['repo']}#{p['number']}: pushed by {p['lot']}, which "
         f"{LEFT_AS.get(p['lot_state'], p['lot_state'])}: never gated" for p in s["ungated"]] + \
        [f"- {r['id']} {'checkpointed' if r.get('state') == 'checkpoint' else r.get('state')}: {r.get('why')}"
         for r in s["checkpoint"]]
    by_lot = [f"- {g['repo']}#{g['number']}: {g['why']}" for g in s["lot_merged"]]
    others = [f"- {g['repo']}#{g['number']}: {g['why']}" for g in s["merged_elsewhere"]]
    note = [f"The queue: {d['queue_note']}. The next night would run them again: brain night remove ID", ""] \
        if d.get("queue_note") else []
    return [*_digest_head(d), *note,
            f"## Merged ({len(s['merged'])})",
            *([f"- {g['repo']}#{g['number']} {g.get('head', '')[:8]}".rstrip() for g in s["merged"]] or ["- none"]),
            *(["", f"## Merged by a lot itself, against its brief ({len(by_lot)})", *by_lot] if by_lot else []),
            *(["", f"## Merged by someone else ({len(others)})", *others] if others else []),
            "", f"## Waiting on the owner ({len(waiting)})", *(waiting or ["- none"]),
            "", f"## Failed ({len(s['failed'])})",
            *([f"- {_pr_name(x)}: {x.get('why')}" for x in s["failed"]] or ["- none"]),
            "", "## Lots", *[_lot_line(r) for r in d.get("lots") or []]]


def write_digest(d: dict) -> Path:
    """The digest of run ``d["run"]``, JSON and Markdown, every string of it through brain.secretscan first (a line
    a secret pattern matches is dropped: a session's error or a model's note may echo one)."""
    from . import secretscan
    clean, _n = secretscan.clean(d)
    f = digest_file(str(d.get("run") or run_id(_now())))
    f.parent.mkdir(parents=True, exist_ok=True)
    stateio.write_atomic(f, json.dumps(clean, indent=1, ensure_ascii=False) + "\n")
    stateio.write_atomic(f.with_suffix(".md"), "\n".join(render_digest(clean)) + "\n")
    return f


def latest_digest(day: str = "") -> tuple[Path | None, dict]:
    """The newest digest of ``day`` (YYYY-MM-DD: the runs that started that UTC day), else the newest of all; (None,
    {}) when there is none."""
    files = sorted(night_dir().glob(f"digest-{day}*.json" if day else "digest-*.json"))
    f = files[-1] if files and files[-1].is_file() else None
    if not f:
        return None, {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NightError(f"{f}: {exc}") from None
    return f, data if isinstance(data, dict) else {}


def running() -> set[str] | None:
    """The ids of the sessions this machine's night run started so far, the one in flight included (its digest's);
    None when no run holds the lock (brain.governor counts them)."""
    lock = filelock.Lock(RUN_LOCK, 0)
    holder = lock.holder()
    if not holder or lock.stale(holder):
        return None
    try:
        _f, d = latest_digest()
    except (NightError, OSError):
        return set()
    return {str(x) for r in d.get("lots") or [] if isinstance(r, dict) for x in r.get("sessions") or []}


def refused(env=None) -> str:
    """Why ``run --apply`` does not run here ('' when it does): any agent session marker (brain.gestures.MARKER_NAMES:
    CLAUDECODE, CLAUDE_CODE_ENTRYPOINT, BRAIN_AGENT_SESSION, the variables Claude Code sets for each session), set
    even empty, so that clearing one is not enough; the second layer behind the owner guard's refusal of the
    gesture."""
    from . import gestures
    env = os.environ if env is None else env
    var = next((v for v in gestures.MARKER_NAMES if v in env), "")
    return (f"the night run is the owner's gesture or their scheduled task's, never a Claude Code session's "
            f"({var} is set): brain night plan says what it would do") if var else ""
