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
night add`` and ``remove``, one entry per lot in its order: ``id`` (its item), ``cwd`` (the lot's worktree, made by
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
   failure: the run stops;
3. the merge gate, per PR of the result: held for the morning when its lot stopped checkpointed, when it is a draft
   or not open, when gh lists :data:`FILES_CUT` files or more, when it touches a one-way door (:func:`one_way`: a
   contract lock, a schema, a licence, a version, tag or pin PR, a ``Contract:`` line, the lot's own word,
   ``night.hold`` globs), when ``night.merge`` is off (the default), or when the ship queue holds another open PR
   (the merger takes them all); else queued with ``brain ship`` and merged by ``brain ship --run``, whose gate is the
   standing ADR's: the review stamp with no finding open, every CI check green at the head merged, the public
   check's stamp. A PR the gate refuses is held; one the merger did not merge for any other reason stops the run.

Only a PR the lot made is gated (its worktree's branch and head commit), only in ``night.repos``; one the lot merged
itself is flagged (a one-way door there stops the run). A lot that ran to its end leaves the queue before its PRs are
gated (it never runs twice). The digest (:func:`write_digest`), ``<BRAIN_HOME>/night/digest-<run id>.json`` (``v``
1, every string through brain.secretscan) and its Markdown beside it, is written
after each lot and at the end, a crash included (its stop ``crash``); ``brain night digest`` prints the latest. v1 is bounded: one machine, one lot at a time; the scheduled task that
starts it is planned and applied apart (wi-brain-night-test-phase), never by this module.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import config, paths, stateio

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
# A one-way door (the standing ADR's list, as files and words a PR shows): held for the owner's word in the morning
ONE_WAY_GLOBS = ("*contracts.lock/*", "*schemas/*", "*.schema.json", "LICENSE*", "*/LICENSE*", "NOTICE*", "*/NOTICE*",
                 "*pyproject.toml", "*migrations.py")
VERSION_TITLE = re.compile(r"^\s*(release|version|bump|pin|tag)\b|\bv?\d+\.\d+\.\d+\b", re.I)
VERSION_BRANCH = re.compile(r"(^|/)(release|version|bump|pin|tag)[-/]", re.I)
DOOR_BODY = re.compile(r"^\s*(Contract:|One-way door:)", re.I | re.M)
FILES_CUT = 100   # gh pr view --json files gives 100 files at most: a list that long may hide a one-way door
OPEN_SHIP = ("queued", "running")   # a ship queue entry's status the merger would take (brain.ship.OPEN_STATES)


class NightError(RuntimeError):
    pass


@dataclass
class Result:
    rc: int
    out: str = ""
    err: str = ""
    timed_out: bool = False


Runner = Callable[[list, "Path | None", float], Result]


def default_runner(argv: list, cwd: Path | None, timeout: float) -> Result:
    """Run ``argv`` with no shell and no stdin, bounded by ``timeout`` seconds; past it the whole process tree is
    stopped (its own process group on POSIX, ``taskkill /T`` on Windows), so a session's tools do not run on."""
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    try:
        p = subprocess.Popen([str(a) for a in argv], cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                             errors="replace", **group)
    except OSError as exc:
        return Result(127, "", str(exc))
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(p)
        out, err = _drain(p)
        return Result(124, out, err, timed_out=True)
    except BaseException:   # Ctrl+C, or a signal the command turned into Interrupted: no session runs on unbounded
        _kill_tree(p)
        _drain(p)
        raise
    return Result(p.returncode, out or "", err or "")


class Interrupted(BaseException):
    """SIGTERM or SIGHUP during a night run (``brain night run --apply`` turns them into this, as Ctrl+C is a
    KeyboardInterrupt): the running session's tree is stopped and the digest written with the stop ``crash``."""


KILL_WAIT = 10   # seconds the pipes are read after a kill: a descendant holding them open never blocks the night


def _drain(p: subprocess.Popen) -> tuple[str, str]:
    try:
        out, err = p.communicate(timeout=KILL_WAIT)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return "", ""
    return out or "", err or ""


def _kill_tree(p: subprocess.Popen) -> None:
    """Stop ``p`` and every process under it: ``taskkill /T`` on Windows; elsewhere its descendants read first (Linux:
    /proc, by parent pid, so one that moved to another process group or session is found while it is still a
    child), then its process group and each descendant killed; ``p.kill()`` when that cannot run."""
    if os.name == "nt":
        try:
            done = subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            done = None
        if done is None or done.returncode != 0:
            _kill(p.kill)
        return
    under = descendants(p.pid)
    _kill(lambda: os.killpg(p.pid, signal.SIGKILL))
    for pid in under:
        _kill(lambda pid=pid: os.kill(pid, signal.SIGKILL))
    _kill(p.kill)


def _kill(fn) -> None:
    try:
        fn()
    except (OSError, ProcessLookupError):
        pass


def descendants(pid: int, proc: Path = Path("/proc")) -> list[int]:
    """Every process under ``pid``, read from /proc's parent pids ([] where there is no /proc)."""
    children: dict[int, list[int]] = {}
    try:
        entries = [e for e in proc.iterdir() if e.name.isdigit()]
    except OSError:
        return []
    for e in entries:
        try:
            ppid = int((e / "stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        children.setdefault(ppid, []).append(int(e.name))
    out, todo = [], [pid]
    while todo:
        for c in children.get(todo.pop(), []):
            if c not in out:
                out.append(c)
                todo.append(c)
    return out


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


def add(lot: dict) -> int:
    """Queue ``lot`` at the end (one entry per id: an id queued again is replaced in place); its place, from 1."""
    state = load_queue()
    lots = lots_of(state)
    for i, x in enumerate(lots):
        if x.get("id") == lot["id"]:
            lots[i] = lot
            _save(state, lots)
            return i + 1
    lots.append(lot)
    _save(state, lots)
    return len(lots)


def remove(lot_id: str) -> bool:
    state = load_queue()
    lots = lots_of(state)
    kept = [x for x in lots if x.get("id") != lot_id]
    if len(kept) == len(lots):
        return False
    _save(state, kept)
    return True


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
    answer a permission prompt (denied), the lot's model and effort."""
    argv = [path or "claude", "-p", "--output-format", "json", "--permission-prompts", "none",
            "--name", f"night-{lot.get('id')}"]
    if st.get("permission_mode"):
        argv += ["--permission-mode", st["permission_mode"]]
    if lot.get("model"):
        argv += ["--model", str(lot["model"])]
    if lot.get("effort"):
        argv += ["--effort", str(lot["effort"])]
    return argv


def plan(st: dict, lots: list[dict], launch: dict, q: dict, now: datetime | None = None) -> dict:
    """What a run would do now, nothing started: the blocks that keep it from starting, each lot ready or not."""
    now = now or _now()
    blocks = [w for w in (launch.get("why"), quota_stop(st, q)) if w]
    rows = []
    for lot in lots:
        why = lot_problems(lot)
        rows.append({"id": lot.get("id"), "kind": lot.get("kind", "lot"), "budget": lot.get("budget"),
                     "cwd": lot.get("cwd"), "ready": not why, "why": why,
                     "argv": base_argv(st, lot, launch.get("path", "")) + ["--session-id", "<uuid>", "<prompt>"]})
    if not lots:
        blocks.append(f"the queue is empty ({queue_file()}): brain night add")
    elif not any(r["ready"] for r in rows):
        blocks.append("no lot of the queue is ready")
    return {"v": V, "at": iso(now), "launcher": launch, "quota": q, "quota_stop": st["quota_stop"],
            "merge": st["merge"], "restart_at": st["restart_at"], "lots": rows, "blocks": blocks, "ok": not blocks}


def render_plan(p: dict) -> list[str]:
    la = p["launcher"]
    q = p["quota"]
    out = [f"night plan at {p['at']}",
           f"  launcher  {la.get('path') or '-'} {la.get('version') or ''}".rstrip()
           + ("  logged in" if la.get("logged_in") else "  NOT logged in"),
           f"  quota     {'unknown' if q.get('pct') is None else str(q['pct']) + ' %'} (stop at {p['quota_stop']:g} %)",
           f"  merges    {'on: under the standing authorization (brain ship)' if p['merge'] else 'off: every PR held for the morning (night.merge)'}",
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


@dataclass
class LotRun:
    id: str
    kind: str
    state: str = "running"      # done, checkpoint, failed, stopped (the quota, between turns)
    why: str = ""
    sessions: list[str] = field(default_factory=list)
    turns: int = 0
    restarts: int = 0
    cost_usd: float = 0.0
    context: int | None = None
    # the night's spend, shared by its lots: (when, $) per turn, which effective_quota adds to the reading
    spend: list = field(default_factory=list, repr=False)
    clock: Callable[[], datetime] = field(default=_now, repr=False)
    prs: list[dict] = field(default_factory=list)
    one_way_door: bool = False
    note: str = ""

    def to_json(self) -> dict:
        return {"id": self.id, "kind": self.kind, "state": self.state, "why": self.why, "sessions": self.sessions,
                "turns": self.turns, "restarts": self.restarts, "cost_usd": round(self.cost_usd, 4),
                "context": self.context, "prs": self.prs, "one_way_door": self.one_way_door, "note": self.note}


def _turn(argv: list, cwd: Path, timeout: float, runner: Runner, result_file: Path, run: LotRun) -> dict | None:
    """One headless turn: its JSON result read, its cost added; None (and ``run`` failed) on an error."""
    try:
        result_file.unlink()
    except OSError:
        pass
    r = runner(argv, cwd, timeout)
    run.turns += 1
    if r.timed_out:
        run.state, run.why = "failed", f"the turn passed its bound of {timeout / 60:g} min"
        return None
    res = _json_result(r.out)
    _count(res, run)
    if r.rc != 0 or not res or res.get("is_error"):
        detail = _clean(str(res.get("result") or res.get("api_error") or r.err.strip()[-300:] or "")[:300])
        run.state, run.why = "failed", f"the session failed (exit {r.rc}): {detail or 'no JSON result'}"
        return None
    run.context = context_tokens(res)
    return res


def _json_result(out: str) -> dict:
    """The JSON object a command printed: the whole output (``brain ship --json`` prints it indented, over several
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


def run_lot(lot: dict, st: dict, path: str, out_dir: Path, runner: Runner = default_runner,
            quota: Callable[[], dict] = quota_now, say: Callable[[str], None] = lambda _l: None,
            spend: list | None = None, clock: Callable[[], datetime] = _now, live: dict | None = None) -> LotRun:
    """Run one lot to its end (:data:`LotRun` states); the coordinator's restart at its threshold included. Each
    turn's cost goes to ``spend`` (the night's), stamped by ``clock``; ``live["run"]`` is the run while it goes."""
    s = _Session(lot, st, path, out_dir, runner, say)
    s.run.spend = spend if spend is not None else s.run.spend
    s.run.clock = clock
    if live is not None:
        live["run"] = s.run
    argv = s.argv("--session-id", lot_prompt(lot, s.result))
    while argv:
        if _turn(argv, s.cwd, s.timeout, runner, s.result, s.run) is None:
            return s.run
        if not s.absorb():
            return s.run
        argv = s.next_turn(quota)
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
        run.note = str(res.get("note") or run.note)[:300]
        status = res.get("status")
        if status == "continue":
            return True
        run.state = "done" if status == "done" else "failed"
        if status != "done":
            run.why = "the session reported failed" if status == "failed" else \
                f"the session wrote no result at {self.result}"
        return False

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


# --- the merge gate -------------------------------------------------------------------------------------------------

def one_way(info: dict, lot_says: bool, extra: list[str] = ()) -> list[str]:
    """Why a PR is a one-way door, held for the owner's word ([] when it is not): the lot's own word, its files (a
    contract lock, a schema, a licence, pyproject, migrations; ``night.hold``), a version, tag or pin PR (its title
    or branch), a ``Contract:`` or ``One-way door:`` line in its body."""
    hit = _door_files(info, (*ONE_WAY_GLOBS, *extra))
    version = VERSION_TITLE.search(str(info.get("title") or "")) or \
        VERSION_BRANCH.search(str(info.get("headRefName") or ""))
    why = [("the lot says it touches a one-way door", lot_says),
           ("it touches " + ", ".join(hit[:5]) + (f" and {len(hit) - 5} more" if len(hit) > 5 else ""), bool(hit)),
           ("a version, tag or pin PR (its title or branch)", bool(version)),
           ("its body declares a contract or a one-way door", bool(DOOR_BODY.search(str(info.get("body") or ""))))]
    return [text for text, holds in why if holds]


def _door_files(info: dict, globs: tuple) -> list[str]:
    files = [str(f.get("path") or "") for f in info.get("files") or [] if isinstance(f, dict)]
    return sorted({f for f in files if any(fnmatch.fnmatch(f, g) for g in globs)})


def brain_argv(*args: str) -> list[str]:
    return [sys.executable, "-m", "brain", *args]


def gate_pr(pr: dict, lot: dict, run: LotRun, st: dict, runner: Runner = default_runner) -> dict:
    """The night's merge gate for one PR: {repo, number, head, state (merged, held, failed), why; lot_merged and
    doors for a PR the lot merged itself}. Only a PR the lot made (its worktree's branch and head commit) is gated;
    a PR the lot merged itself, against its brief, is flagged with its one-way-door check (a door stops the night)."""
    out = {"repo": pr["repo"], "number": pr["number"], "state": "held", "why": ""}
    info, why = _pr_info(pr, lot, runner)
    out["head"] = str(info.get("headRefOid") or "")
    why = why or _not_the_lots(info, lot, runner)
    if not why and info.get("state") == "MERGED":
        doors = one_way(info, run.one_way_door, st.get("hold") or [])
        out.update(state="merged", lot_merged=True, doors=doors,
                   why="merged by the lot itself, against its brief" + (
                       ": a one-way door merged without the owner's word: " + "; ".join(doors) if doors else
                       " (no one-way door found)"))
        return out
    why = why or _not_mergeable(info, run, st)
    if why:
        out["why"] = why
    elif not st["merge"]:
        out["why"] = "night.merge is off: held for the morning"
    else:
        out["state"], out["why"] = _ship(pr, lot, st, runner)
    return out


def _not_the_lots(info: dict, lot: dict, runner: Runner) -> str:
    """Why a PR the lot's result names is not the lot's ('' when it is): its branch must be the branch the lot's
    worktree is on, and its head commit one the worktree holds."""
    cwd = Path(lot["cwd"])
    b = runner(["git", "-C", str(cwd), "rev-parse", "--abbrev-ref", "HEAD"], cwd, 60)
    branch = b.out.strip() if b.rc == 0 else ""
    head = str(info.get("headRefOid") or "")
    if not branch or branch == "HEAD" or branch != info.get("headRefName"):
        return (f"not the lot's: its branch {info.get('headRefName')!r} is not the branch of the lot's worktree "
                f"({branch or 'unreadable'})")
    c = runner(["git", "-C", str(cwd), "cat-file", "-e", f"{head}^{{commit}}"], cwd, 60) if head else None
    if c is None or c.rc != 0:
        return f"not the lot's: its head {head[:8] or '?'} is not in the lot's worktree"
    return ""


def _not_mergeable(info: dict, run: LotRun, st: dict) -> str:
    """Why the night holds a PR whatever night.merge says ('' when it does not): a repo the night may not merge in
    (night.repos: the standing authorization's), unfinished (a checkpointed lot, a draft, not open), a file list gh
    may have cut, a one-way door."""
    doors = one_way(info, run.one_way_door, st.get("hold") or [])
    files = info.get("files") or []
    repo = str(info.get("repo") or "")
    for why, holds in ((f"{repo or 'its repo'} is not one the night may merge in (night.repos)",
                        repo not in (st.get("repos") or [])),
                       ("its lot stopped checkpointed: unfinished work", run.state == "checkpoint"),
                       ("a draft", info.get("isDraft") is True),
                       (f"not open ({info.get('state')})", info.get("state") != "OPEN"),
                       (f"{len(files)} files: gh may have cut the list, the one-way door check cannot be trusted",
                        len(files) >= FILES_CUT),
                       ("a one-way door, the owner's word: " + "; ".join(doors), bool(doors))):
        if holds:
            return why
    return ""


def _pr_info(pr: dict, lot: dict, runner: Runner) -> tuple[dict, str]:
    """(gh pr view's JSON, '') or ({}, why it could not be read)."""
    v = runner(["gh", "pr", "view", str(pr["number"]), "--repo", pr["repo"], "--json",
                "number,title,headRefName,headRefOid,body,files,state,isDraft"], Path(lot["cwd"]), 120)
    info = _json_result(v.out) if v.rc == 0 else {}
    if info:
        info["repo"] = pr["repo"]
    return (info, "") if info else ({}, f"gh pr view could not read it: {v.err.strip()[-200:] or 'exit ' + str(v.rc)}")


def _ship(pr: dict, lot: dict, st: dict, runner: Runner) -> tuple[str, str]:
    """The PR queued with brain ship and the merger run: (merged, held or failed, why). The merger takes every open
    entry of the machine's ship queue, so the night runs it only when that queue holds no other PR: one the night
    never gated is never merged by it."""
    cwd = Path(lot["cwd"])
    others = _ship_others(pr, runner, cwd)
    if others:
        return "held", f"the ship queue holds other PRs ({others}): the night merges only its own"
    q = runner(brain_argv("ship", str(pr["number"]), "--repo-dir", lot["cwd"], "--slug", pr["repo"], "--json"), cwd, 300)
    if q.rc != 0:
        return "held", f"brain ship could not queue it: {q.err.strip()[-200:] or q.out.strip()[-200:]}"
    r = runner(brain_argv("ship", "--run", "--json"), cwd, st["lot_timeout_minutes"] * 60.0)
    if r.timed_out:
        return "failed", f"brain ship --run passed its bound of {st['lot_timeout_minutes']} min"
    return _ship_outcome(_json_result(r.out), pr, r)


def _ship_others(pr: dict, runner: Runner, cwd: Path) -> str:
    """The ship queue's open entries other than ``pr``, as text ('' when there are none); its own text when the
    queue cannot be read (the night then holds the PR)."""
    r = runner(brain_argv("ship", "--list", "--json"), cwd, 120)
    rows = _json_result(r.out).get("entries") if r.rc == 0 else None
    if not isinstance(rows, list):
        return "brain ship --list could not be read"
    mine = (pr["repo"], pr["number"])
    return ", ".join(f"{e.get('repo')}#{e.get('pr')}" for e in rows if isinstance(e, dict)
                     and e.get("status") in OPEN_SHIP and (e.get("repo"), e.get("pr")) != mine)


def _ship_outcome(rep: dict, pr: dict, r: Result) -> tuple[str, str]:
    """The night's verdict from brain ship --run's report: merged; held only when its gate refused the PR (or a red
    base keeps it waiting); every other end (failed, culprit, stopped, an error, no report) a failure."""
    status, reason = _entry(rep.get("done"), pr, "status"), "-"
    reason = _entry(rep.get("done"), pr, "reason") or reason
    if _entry(rep.get("waiting"), pr, "pr") and not status:
        status = "waiting"
    verdicts = {"merged": ("merged", "merged by brain ship under the standing authorization"),
                "refused": ("held", f"the merge gate refused it: {reason}"),
                "waiting": ("held", "its base's last full suite was red: it waits in the ship queue")}
    if status in verdicts:
        return verdicts[status]
    if status:
        return "failed", f"the merger {status}: {reason}"
    why = rep.get("stopped") or rep.get("error") or r.err.strip()[-200:] or f"exit {r.rc}, no report"
    return "failed", f"brain ship --run did not merge it: {why}"


def _entry(rows, pr: dict, key: str):
    """``key`` of the row of ``rows`` (a ship report's done or waiting) that is ``pr``; None when none is."""
    row = next((x for x in rows or [] if isinstance(x, dict) and x.get("repo") == pr["repo"]
                and x.get("pr") == pr["number"]), None)
    return row.get(key) if row else None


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
    exception or a signal: its stop ``crash``, the lot in flight listed, then raised again)."""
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
    d["stop"] = _blocked(st, state, plan(st, lots, launch, d["quota_start"], start), launch, d["quota_start"])
    live: dict = {}
    try:
        for lot in lots:
            live.clear()
            d["lots"].append(_one_lot(lot, d, st, (launch["path"], out_dir, runner, q, say, spend, now), live))
            live.clear()
            write_digest(d)
    except BaseException as exc:
        d["stop"] = {"reason": "crash", "detail": _clean(f"{type(exc).__name__}: {exc}")}
        if live.get("lot"):
            d["lots"].append(_in_flight(live, d["stop"]["detail"]))
        raise
    finally:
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
            "why": rec.get("why") or why}


def _safe(quota: Callable[[], dict]) -> Callable[[], dict]:
    """The quota read so that a failing read is an unknown quota (the night stops), never a crash."""
    def read() -> dict:
        try:
            got = quota()
        except (OSError, ValueError, KeyError, TypeError) as exc:   # a file or a record the governor cannot read
            return {"pct": None, "how": f"the quota could not be read: {type(exc).__name__}"}
        return got if isinstance(got, dict) else {"pct": None, "how": "the quota read gave no record"}
    return read


def _one_lot(lot: dict, d: dict, st: dict, ctx: tuple, live: dict) -> dict:
    """One lot's row of the digest: run when it may (the night's stop updated), out of the queue once it ran to its
    end, before its PRs are gated (a lot that pushed is never run again). ``live`` holds the lot in flight for a
    crash's row; ``ctx`` is (claude's path, the runs folder, the runner, the quota, say, the night's spend, clock)."""
    path, out_dir, runner, quota, say, spend, clock = ctx
    rec = _lot_row(lot, d, st, quota)
    if rec is not None:
        return rec
    say(f"night: {lot['id']} starts")
    live["lot"] = lot
    lr = run_lot(lot, st, path, out_dir, runner, quota, say, spend=spend, clock=clock, live=live)
    rec = live["rec"] = lr.to_json()
    rec["gate"] = []
    if lr.state in ("done", "checkpoint"):
        _dequeue(d, {lot["id"]})
        for p in lr.prs:
            rec["gate"].append(gate_pr(p, lot, lr, st, runner))
    d["stop"] = _stop_after(lot, lr, rec["gate"]) or d["stop"]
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


def _stop_after(lot: dict, lr: LotRun, gates: list[dict]) -> dict | None:
    """The night's stop after a lot ran: its failure, the quota between its turns, a merge the merger failed."""
    if lr.state == "failed":
        return {"reason": "failure", "detail": f"{lot['id']}: {lr.why}"}
    if lr.state == "stopped":
        return {"reason": "quota", "detail": lr.why}
    if any(g["state"] == "failed" for g in gates):
        return {"reason": "failure", "detail": f"{lot['id']}: a merge failed"}
    if any(g.get("lot_merged") and g.get("doors") for g in gates):
        return {"reason": "failure", "detail": f"{lot['id']}: the lot merged a one-way door itself"}
    return None


def _dequeue(d: dict, finished: set[str]) -> None:
    """The lots that ran to their end taken out of the queue; a queue that cannot be written is said in the digest."""
    if not finished:
        return
    fresh = load_queue()
    try:
        _save(fresh, [x for x in lots_of(fresh) if x.get("id") not in finished])
    except (NightError, stateio.StateError, OSError) as exc:
        d["queue_note"] = f"the finished lots were left in the queue: {exc}"


def _host() -> str:
    from . import machine
    return machine.name()


def _states(rows: list[dict], *states: str) -> list[dict]:
    return [r for r in rows if r.get("state") in states]


def summary(d: dict) -> dict:
    """The digest's sections: merged (by the night), merged by a lot itself (against its brief), held, the PRs of a
    lot that failed, stopped or crashed (never gated), failed, the lots that wait (checkpointed, stopped), not run."""
    lots = d.get("lots") or []
    gates = [g for r in lots for g in r.get("gate") or []]
    by_lot = [g for g in gates if g.get("lot_merged")]
    ungated = [{**p, "lot": r.get("id"), "lot_state": r.get("state")} for r in lots
               if r.get("state") in ("failed", "stopped", "crashed") and not r.get("gate") for p in r.get("prs") or []]
    return {"merged": [g for g in _states(gates, "merged") if not g.get("lot_merged")], "lot_merged": by_lot,
            "held": _states(gates, "held"), "ungated": ungated,
            "failed": _states(lots, "failed", "crashed") + _states(gates, "failed"),
            "checkpoint": _states(lots, "checkpoint", "stopped"), "not_run": _states(lots, "not_run", "skipped")}


def _digest_head(d: dict) -> list[str]:
    qs, qe = d.get("quota_start") or {}, d.get("quota_end") or {}
    stop = d.get("stop") or {}
    end = f"stopped: {stop.get('reason')}: {stop.get('detail')}" if stop.get("reason") else "ran to its end"
    return [f"# Night digest {str(d.get('started'))[:10]}", "",
            f"{d.get('started')} to {d.get('ended')} on {d.get('host') or '-'}; merges "
            f"{'on' if d.get('merge') else 'off'}; quota {qs.get('pct', '?')} % to {qe.get('pct', '?')} %; {end}", ""]


def _pr_name(x: dict) -> str:
    return x.get("id") or f"{x.get('repo')}#{x.get('number')}"


def _lot_line(r: dict) -> str:
    bits = [r.get("state", "")]
    if r.get("turns"):
        bits.append(f"{r['turns']} turns, {r.get('restarts', 0)} restarts, ${r.get('cost_usd', 0):.2f}")
    if r.get("why"):
        bits.append(str(r["why"]))
    return f"- {r.get('id')} [{r.get('kind')}]: " + "; ".join(bits)


def render_digest(d: dict) -> list[str]:
    s = summary(d)
    waiting = [f"- {g['repo']}#{g['number']}: {g['why']}" for g in s["held"]] + \
        [f"- {p['repo']}#{p['number']}: pushed by {p['lot']}, which {p['lot_state']}: never gated" for p in s["ungated"]] + \
        [f"- {r['id']} {'checkpointed' if r.get('state') == 'checkpoint' else r.get('state')}: {r.get('why')}"
         for r in s["checkpoint"]]
    by_lot = [f"- {g['repo']}#{g['number']}: {g['why']}" for g in s["lot_merged"]]
    return [*_digest_head(d),
            f"## Merged ({len(s['merged'])})",
            *([f"- {g['repo']}#{g['number']} {g.get('head', '')[:8]}".rstrip() for g in s["merged"]] or ["- none"]),
            *(["", f"## Merged by a lot itself, against its brief ({len(by_lot)})", *by_lot] if by_lot else []),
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
