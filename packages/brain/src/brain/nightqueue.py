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

**The run** (:func:`run`, ``brain night run --apply``: the owner's gesture or their scheduled task, refused in a Claude
Code session's shell; one run at a time, the lock ``night``). For each ready lot, in order:

1. the quota: the weekly window at ``night.quota_stop`` % or more (default 85, the standing ADR's stop), or no
   reading of it in force, stops the run before the lot (fail closed);
2. the lot's session: ``claude -p`` in its worktree, told to read its brief and, when it stops, to write its result
   file (``<BRAIN_HOME>/night/runs/<date>/<id>.result.json``: ``status`` done, continue or failed, its ``prs``,
   ``one_way_door``). ``continue`` gives it another turn (``--resume``) while its context, read from the turn's last
   API call, stays under ``night.restart_at`` of its budget (default 0.6) and its turns under ``night.max_turns``. At
   the threshold a **coordinator** writes its hand-over note in one more turn and a fresh session, its successor,
   carries on from the note (at most ``night.max_restarts`` times); a **lot** stops there, checkpointed, for the
   morning to expand. An error, a timeout, an exit code other than 0, a turn with no result file or ``failed`` is a
   failure: the run stops;
3. the merge gate, per PR of the result: held for the morning when ``night.merge`` is off (the default), when the
   PR touches a one-way door (:func:`one_way`: a contract lock, a schema, a licence, a version, tag or pin PR, a
   ``Contract:`` line, the lot's own word, ``night.hold`` globs), else queued with ``brain ship`` and merged by ``brain
   ship --run``, whose gate is the standing ADR's: the review stamp with no finding open, every CI check green at the
   head merged, the public check's stamp. A PR the gate refuses is held; one the merger fails stops the run.

Then the digest (:func:`write_digest`): ``<BRAIN_HOME>/night/digest-<date>.json`` (``v`` 1) and its Markdown beside
it; ``brain night digest`` prints the latest. v1 is bounded: one machine, one lot at a time; the scheduled task that
starts it is planned and applied apart (wi-brain-night-test-phase), never by this module.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import config, paths, stateio

V = 1
KINDS = ("lot", "coordinator")
DEFAULTS = {"claude": "", "merge": False, "quota_stop": 85.0, "restart_at": 0.6, "max_restarts": 3,
            "max_turns": 20, "lot_timeout_minutes": 240, "permission_mode": "", "hold": []}
BOUNDS = {"quota_stop": (1.0, 100.0), "restart_at": (0.1, 0.95), "max_restarts": (0, 10), "max_turns": (1, 100),
          "lot_timeout_minutes": (5, 1440)}
PERMISSION_MODES = ("acceptEdits", "auto", "bypassPermissions", "manual", "dontAsk", "plan")
BUDGET_MIN, BUDGET_MAX = 50_000, 1_000_000
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
PROBE_TIMEOUT = 30
# A one-way door (the standing ADR's list, as files and words a PR shows): held for the owner's word in the morning
ONE_WAY_GLOBS = ("*contracts.lock/*", "*schemas/*", "*.schema.json", "LICENSE*", "*/LICENSE*", "NOTICE*", "*/NOTICE*",
                 "*pyproject.toml", "*migrations.py")
VERSION_TITLE = re.compile(r"^\s*(release|version|bump|pin|tag)\b|\bv?\d+\.\d+\.\d+\b", re.I)
VERSION_BRANCH = re.compile(r"(^|/)(release|version|bump|pin|tag)[-/]", re.I)
DOOR_BODY = re.compile(r"^\s*(Contract:|One-way door:)", re.I | re.M)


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
    """Run ``argv`` with no shell and no stdin, bounded by ``timeout`` seconds."""
    try:
        p = subprocess.run([str(a) for a in argv], cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        return Result(124, str(exc.stdout or ""), str(exc.stderr or ""), timed_out=True)
    except OSError as exc:
        return Result(127, "", str(exc))
    return Result(p.returncode, p.stdout or "", p.stderr or "")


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
    last forecast's percent and pace): {pct, how}; pct None when no reading of the week is in force."""
    from . import governor
    now = now or _now()
    q = governor.quota_now(now, dict(governor.DEFAULTS))
    week = q["windows"].get("week")
    return {"pct": week["pct"], "how": week["how"], "resets": week.get("resets")} if week else \
        {"pct": None, "how": "no reading of the weekly window in force (brain usage quota --observe)"}


def quota_stop(st: dict, q: dict) -> str:
    """Why the quota stops the night ('' when it does not): at or over the stop, or unknown (fail closed)."""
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


def handover_prompt(lot: dict, result: Path, note: Path, pct: float) -> str:
    return (f"Your context reached {pct:.0f} % of your budget. Write your hand-over note to {note} (what is done, "
            f"what is left, how to resume), then " + RESULT_SPEC.format(result=result) + " with status continue, "
            "and stop.")


def successor_prompt(lot: dict, result: Path, note: Path, n: int) -> str:
    return (f"Night coordinator {lot['id']}, successor {n} (brain night, unattended). Read your predecessor's "
            f"hand-over note in full: {note}, then your mandate's brief: {lot['brief']}. Carry on from the note, "
            f"within a context budget of {lot['budget']} tokens. Never merge, force-push or amend. When you stop, "
            + RESULT_SPEC.format(result=result) + ".")


def context_tokens(result: dict) -> int | None:
    """The session's context at the end of the turn: the last API call's input (fresh, cache read and cache
    written) plus its output; None when the result gives no per-call usage."""
    its = (result.get("usage") or {}).get("iterations") if isinstance(result.get("usage"), dict) else None
    if not isinstance(its, list) or not its or not isinstance(its[-1], dict):
        return None
    last = its[-1]
    keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
    vals = [last.get(k) for k in keys]
    return sum(int(v) for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool))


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
        detail = str(res.get("result") or res.get("api_error") or r.err.strip()[-300:] or "")[:300]
        run.state, run.why = "failed", f"the session failed (exit {r.rc}): {detail or 'no JSON result'}"
        return None
    run.context = context_tokens(res)
    return res


def _json_result(out: str) -> dict:
    """The JSON result ``claude -p --output-format json`` printed last; {} when there is none."""
    lines = out.strip().splitlines()
    try:
        res = json.loads(lines[-1]) if lines else {}
    except ValueError:
        return {}
    return res if isinstance(res, dict) else {}


def _count(res: dict, run: LotRun) -> None:
    """A turn's cost and session id added to the lot's run."""
    cost = res.get("total_cost_usd")
    run.cost_usd += float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else 0.0
    sid = str(res.get("session_id") or "")
    if sid and sid not in run.sessions:
        run.sessions.append(sid)


def run_lot(lot: dict, st: dict, path: str, out_dir: Path, runner: Runner = default_runner,
            quota: Callable[[], dict] = quota_now, say: Callable[[str], None] = lambda _l: None) -> LotRun:
    """Run one lot to its end (:data:`LotRun` states); the coordinator's restart at its threshold included."""
    s = _Session(lot, st, path, out_dir, runner, say)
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
        coordinator past it; [] (the run's state set) when the lot stops."""
        run, lot = self.run, self.lot
        state, why = self.bound(quota)
        if run.context is not None and run.context >= self.st["restart_at"] * lot["budget"] and not state:
            pct = 100.0 * run.context / lot["budget"]
            if run.kind != "coordinator":
                state, why = "checkpoint", f"its context reached {pct:.0f} % of its budget: the morning expands it"
            elif run.restarts >= self.st["max_restarts"]:
                state, why = "checkpoint", f"{run.restarts} restarts, the bound (night.max_restarts)"
            else:
                return self.hand_over(pct)
        if state:
            run.state, run.why = state, why
            return []
        self.say(f"  {lot['id']}: another turn (context {run.context or '?'})")
        return self.argv("--resume", continue_prompt(lot, self.result))

    def hand_over(self, pct: float) -> list[str]:
        """The coordinator's hand-over turn, then its successor's first command; [] when the note is missing."""
        run, lot = self.run, self.lot
        note = self.out_dir / f"{lot['id']}.handover-{run.restarts + 1}.md"
        self.say(f"  {lot['id']}: context at {pct:.0f} %, hand-over to successor {run.restarts + 1}")
        hand = self.argv("--resume", handover_prompt(lot, self.result, note, pct))
        if _turn(hand, self.cwd, self.timeout, self.runner, self.result, run) is None:
            return []
        if not note.is_file():
            run.state, run.why = "failed", f"the hand-over note was not written at {note}"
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
    """The night's merge gate for one PR: {repo, number, state (merged, held, failed), why}."""
    out = {"repo": pr["repo"], "number": pr["number"], "state": "held", "why": ""}
    info, why = _pr_info(pr, lot, runner)
    out["head"] = str(info.get("headRefOid") or "")
    doors = one_way(info, run.one_way_door, st.get("hold") or []) if info else []
    if why:
        out["why"] = why
    elif info.get("state") == "MERGED":
        out.update(state="merged", why="already merged")
    elif doors:
        out["why"] = "a one-way door, the owner's word: " + "; ".join(doors)
    elif not st["merge"]:
        out["why"] = "night.merge is off: held for the morning"
    else:
        out["state"], out["why"] = _ship(pr, lot, st, runner)
    return out


def _pr_info(pr: dict, lot: dict, runner: Runner) -> tuple[dict, str]:
    """(gh pr view's JSON, '') or ({}, why it could not be read)."""
    v = runner(["gh", "pr", "view", str(pr["number"]), "--repo", pr["repo"], "--json",
                "number,title,headRefName,headRefOid,body,files,state,isDraft"], Path(lot["cwd"]), 120)
    info = _json_result(v.out) if v.rc == 0 else {}
    return (info, "") if info else ({}, f"gh pr view could not read it: {v.err.strip()[-200:] or 'exit ' + str(v.rc)}")


def _ship(pr: dict, lot: dict, st: dict, runner: Runner) -> tuple[str, str]:
    """The PR queued with brain ship and the merger run: (merged, held or failed, why)."""
    q = runner(brain_argv("ship", str(pr["number"]), "--repo-dir", lot["cwd"], "--slug", pr["repo"], "--json"),
               Path(lot["cwd"]), 300)
    if q.rc != 0:
        return "held", f"brain ship could not queue it: {q.err.strip()[-200:] or q.out.strip()[-200:]}"
    r = runner(brain_argv("ship", "--run", "--json"), Path(lot["cwd"]), st["lot_timeout_minutes"] * 60.0)
    try:
        rep = json.loads(r.out) if r.out.strip() else {}
    except ValueError:
        rep = {}
    return _ship_outcome(rep if isinstance(rep, dict) else {}, pr, r.err)


def _ship_outcome(rep: dict, pr: dict, err: str) -> tuple[str, str]:
    done = next((d for d in rep.get("done") or [] if isinstance(d, dict) and d.get("repo") == pr["repo"]
                 and d.get("pr") == pr["number"]), {})
    status, reason = done.get("status"), done.get("reason") or "-"
    if status == "merged":
        return "merged", "merged by brain ship under the standing authorization"
    if status == "refused":
        return "held", f"the merge gate refused it: {reason}"
    if status:
        return "failed", f"the merger {status}: {reason}"
    if rep.get("stopped"):
        return "failed", f"the merger stopped: {rep['stopped']}"
    return "held", "brain ship --run did not take it: " + (err.strip()[-200:] or "left queued")


# --- the run, the digest --------------------------------------------------------------------------------------------

def digest_file(day: str) -> Path:
    return night_dir() / f"digest-{day}.json"


def run(st: dict, *, runner: Runner = default_runner, quota: Callable[[], dict] = quota_now,
        now: Callable[[], datetime] = _now, say: Callable[[str], None] = lambda _l: None) -> dict:
    """The night: each ready lot of the queue in order, its PRs through the gate, stopped at the first failure or at
    the quota; the queue left with what did not run; the digest written and returned."""
    start = now()
    day = start.strftime("%Y-%m-%d")
    out_dir = night_dir() / "runs" / day
    out_dir.mkdir(parents=True, exist_ok=True)
    launch = launcher(st, runner)
    state = load_queue()
    lots = lots_of(state)
    d = {"v": V, "started": iso(start), "ended": "", "host": _host(), "launcher": launch.get("version") or "",
         "merge": st["merge"], "quota_start": quota(), "quota_end": None, "stop": {"reason": "", "detail": ""},
         "lots": []}
    d["stop"] = _blocked(st, state, plan(st, lots, launch, d["quota_start"], start), launch, d["quota_start"])
    ran: set[str] = set()
    for lot in lots:
        rec = _lot_row(lot, d, st, quota)
        if rec is None:
            say(f"night: {lot['id']} starts")
            lr = run_lot(lot, st, launch["path"], out_dir, runner, quota, say)
            rec = lr.to_json()
            rec["gate"] = [gate_pr(p, lot, lr, st, runner) for p in lr.prs] if lr.state in ("done", "checkpoint") \
                else []
            ran.add(lot["id"])
            d["stop"] = _stop_after(lot, lr, rec["gate"]) or d["stop"]
        d["lots"].append(rec)
    d["quota_end"] = quota()
    d["ended"] = iso(now())
    _dequeue(d, {r["id"] for r in d["lots"] if r["id"] in ran and r.get("state") in ("done", "checkpoint")})
    write_digest(d, day)
    return d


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
    lots = d.get("lots") or []
    gates = [g for r in lots for g in r.get("gate") or []]
    return {"merged": _states(gates, "merged"), "held": _states(gates, "held"),
            "failed": _states(lots, "failed") + _states(gates, "failed"), "checkpoint": _states(lots, "checkpoint"),
            "not_run": _states(lots, "not_run", "skipped")}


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
        [f"- {r['id']} checkpointed: {r.get('why')}" for r in s["checkpoint"]]
    return [*_digest_head(d),
            f"## Merged ({len(s['merged'])})",
            *([f"- {g['repo']}#{g['number']} {g.get('head', '')[:8]}".rstrip() for g in s["merged"]] or ["- none"]),
            "", f"## Waiting on the owner ({len(waiting)})", *(waiting or ["- none"]),
            "", f"## Failed ({len(s['failed'])})",
            *([f"- {_pr_name(x)}: {x.get('why')}" for x in s["failed"]] or ["- none"]),
            "", "## Lots", *[_lot_line(r) for r in d.get("lots") or []]]


def write_digest(d: dict, day: str) -> Path:
    f = digest_file(day)
    f.parent.mkdir(parents=True, exist_ok=True)
    stateio.write_atomic(f, json.dumps(d, indent=1, ensure_ascii=False) + "\n")
    stateio.write_atomic(f.with_suffix(".md"), "\n".join(render_digest(d)) + "\n")
    return f


def latest_digest(day: str = "") -> tuple[Path | None, dict]:
    """The digest of ``day`` (YYYY-MM-DD), else the newest; (None, {}) when there is none."""
    files = [digest_file(day)] if day else sorted(night_dir().glob("digest-*.json"))
    f = files[-1] if files and files[-1].is_file() else None
    if not f:
        return None, {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NightError(f"{f}: {exc}") from None
    return f, data if isinstance(data, dict) else {}


def refused(env=None) -> str:
    """Why ``run --apply`` does not run here ('' when it does): a Claude Code session's shell (brain.gestures)."""
    from . import gestures
    var = gestures.lock_marker(os.environ if env is None else env)
    return (f"the night run is the owner's gesture or their scheduled task's, never a Claude Code session's "
            f"({var} is set): brain night plan says what it would do") if var else ""
