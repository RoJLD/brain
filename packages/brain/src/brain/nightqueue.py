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
    for k, (lo, hi) in BOUNDS.items():
        v = raw.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi:
            out[k] = type(DEFAULTS[k])(v)
    if isinstance(raw.get("merge"), bool):
        out["merge"] = raw["merge"]
    if isinstance(raw.get("claude"), str) and raw["claude"].strip():
        p = Path(raw["claude"].strip()).expanduser()
        out["claude"] = str(p if p.is_absolute() else cfg.root / p)
    if raw.get("permission_mode") in PERMISSION_MODES:
        out["permission_mode"] = raw["permission_mode"]
    if isinstance(raw.get("hold"), list):
        out["hold"] = [g for g in raw["hold"] if isinstance(g, str) and g.strip()]
    return out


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
    try:
        res = json.loads(r.out.strip().splitlines()[-1]) if r.out.strip() else None
    except (ValueError, IndexError):
        res = None
    if isinstance(res, dict):
        cost = res.get("total_cost_usd")
        run.cost_usd += float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else 0.0
        sid = str(res.get("session_id") or "")
        if sid and sid not in run.sessions:
            run.sessions.append(sid)
    if r.rc != 0 or not isinstance(res, dict) or res.get("is_error"):
        detail = str((res or {}).get("result") or (res or {}).get("api_error") or r.err.strip()[-300:] or "")[:300]
        run.state, run.why = "failed", f"the session failed (exit {r.rc}): {detail or 'no JSON result'}"
        return None
    run.context = context_tokens(res)
    return res


def run_lot(lot: dict, st: dict, path: str, out_dir: Path, runner: Runner = default_runner,
            quota: Callable[[], dict] = quota_now, say: Callable[[str], None] = lambda _l: None) -> LotRun:
    """Run one lot to its end (:data:`LotRun` states); the coordinator's restart at its threshold included."""
    run = LotRun(id=lot["id"], kind=lot.get("kind", "lot"))
    cwd = Path(lot["cwd"])
    timeout = st["lot_timeout_minutes"] * 60.0
    result_file = out_dir / f"{lot['id']}.result.json"
    threshold = st["restart_at"] * lot["budget"]
    sid = str(uuid.uuid4())
    argv = base_argv(st, lot, path) + ["--session-id", sid, lot_prompt(lot, result_file)]
    while True:
        if _turn(argv, cwd, timeout, runner, result_file, run) is None:
            return run
        res = read_result(result_file)
        run.prs += [p for p in prs_of(res) if p not in run.prs]
        run.one_way_door = run.one_way_door or res.get("one_way_door") is True
        run.note = str(res.get("note") or run.note)[:300]
        status = res.get("status")
        if status == "done":
            run.state = "done"
            return run
        if status != "continue":
            run.state = "failed"
            run.why = "the session reported failed" if status == "failed" else \
                f"the session wrote no result at {result_file}"
            return run
        stop = quota_stop(st, quota())
        if stop:
            run.state, run.why = "stopped", stop
            return run
        if run.turns >= st["max_turns"]:
            run.state, run.why = "checkpoint", f"{run.turns} turns, the bound (night.max_turns)"
            return run
        over = run.context is not None and run.context >= threshold
        if not over:
            say(f"  {lot['id']}: another turn (context {run.context or '?'})")
            argv = base_argv(st, lot, path) + ["--resume", sid, continue_prompt(lot, result_file)]
            continue
        pct = 100.0 * run.context / lot["budget"]
        if run.kind != "coordinator":
            run.state, run.why = "checkpoint", f"its context reached {pct:.0f} % of its budget: the morning expands it"
            return run
        if run.restarts >= st["max_restarts"]:
            run.state, run.why = "checkpoint", f"{run.restarts} restarts, the bound (night.max_restarts)"
            return run
        note = out_dir / f"{lot['id']}.handover-{run.restarts + 1}.md"
        say(f"  {lot['id']}: context at {pct:.0f} %, hand-over to successor {run.restarts + 1}")
        hand = base_argv(st, lot, path) + ["--resume", sid, handover_prompt(lot, result_file, note, pct)]
        if _turn(hand, cwd, timeout, runner, result_file, run) is None:
            return run
        if not note.is_file():
            run.state, run.why = "failed", f"the hand-over note was not written at {note}"
            return run
        run.restarts += 1
        sid = str(uuid.uuid4())
        argv = base_argv(st, lot, path) + ["--session-id", sid, successor_prompt(lot, result_file, note, run.restarts)]


# --- the merge gate -------------------------------------------------------------------------------------------------

def one_way(info: dict, lot_says: bool, extra: list[str] = ()) -> list[str]:
    """Why a PR is a one-way door, held for the owner's word ([] when it is not): the lot's own word, its files (a
    contract lock, a schema, a licence, pyproject, migrations; ``night.hold``), a version, tag or pin PR (its title
    or branch), a ``Contract:`` or ``One-way door:`` line in its body."""
    why = ["the lot says it touches a one-way door"] if lot_says else []
    files = [str(f.get("path") or "") for f in info.get("files") or [] if isinstance(f, dict)]
    globs = (*ONE_WAY_GLOBS, *extra)
    hit = sorted({f for f in files if any(fnmatch.fnmatch(f, g) for g in globs)})
    if hit:
        why.append("it touches " + ", ".join(hit[:5]) + (f" and {len(hit) - 5} more" if len(hit) > 5 else ""))
    if VERSION_TITLE.search(str(info.get("title") or "")) or VERSION_BRANCH.search(str(info.get("headRefName") or "")):
        why.append("a version, tag or pin PR (its title or branch)")
    if DOOR_BODY.search(str(info.get("body") or "")):
        why.append("its body declares a contract or a one-way door")
    return why


def brain_argv(*args: str) -> list[str]:
    return [sys.executable, "-m", "brain", *args]


def gate_pr(pr: dict, lot: dict, run: LotRun, st: dict, runner: Runner = default_runner) -> dict:
    """The night's merge gate for one PR: {repo, number, state (merged, held, failed), why}."""
    out = {"repo": pr["repo"], "number": pr["number"], "state": "held", "why": ""}
    v = runner(["gh", "pr", "view", str(pr["number"]), "--repo", pr["repo"], "--json",
                "number,title,headRefName,headRefOid,body,files,state,isDraft"], Path(lot["cwd"]), 120)
    try:
        info = json.loads(v.out) if v.rc == 0 else None
    except ValueError:
        info = None
    if not isinstance(info, dict):
        out["why"] = f"gh pr view could not read it: {v.err.strip()[-200:] or 'exit ' + str(v.rc)}"
        return out
    out["head"] = str(info.get("headRefOid") or "")
    if info.get("state") == "MERGED":
        out.update(state="merged", why="already merged")
        return out
    doors = one_way(info, run.one_way_door, st.get("hold") or [])
    if doors:
        out["why"] = "a one-way door, the owner's word: " + "; ".join(doors)
        return out
    if not st["merge"]:
        out["why"] = "night.merge is off: held for the morning"
        return out
    q = runner(brain_argv("ship", str(pr["number"]), "--repo-dir", lot["cwd"], "--slug", pr["repo"], "--json"),
               Path(lot["cwd"]), 300)
    if q.rc != 0:
        out["why"] = f"brain ship could not queue it: {q.err.strip()[-200:] or q.out.strip()[-200:]}"
        return out
    r = runner(brain_argv("ship", "--run", "--json"), Path(lot["cwd"]), st["lot_timeout_minutes"] * 60.0)
    try:
        rep = json.loads(r.out) if r.out.strip() else {}
    except ValueError:
        rep = {}
    done = next((d for d in rep.get("done") or [] if isinstance(d, dict) and d.get("repo") == pr["repo"]
                 and d.get("pr") == pr["number"]), None) if isinstance(rep, dict) else None
    if done and done.get("status") == "merged":
        out.update(state="merged", why="merged by brain ship under the standing authorization")
    elif done and done.get("status") == "refused":
        out["why"] = f"the merge gate refused it: {done.get('reason') or '-'}"
    elif done:
        out.update(state="failed", why=f"the merger {done.get('status')}: {done.get('reason') or '-'}")
    elif isinstance(rep, dict) and rep.get("stopped"):
        out.update(state="failed", why=f"the merger stopped: {rep['stopped']}")
    else:
        out["why"] = "brain ship --run did not take it: " + (r.err.strip()[-200:] or "left queued")
    return out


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
    pre = plan(st, lots, launch, d["quota_start"], start)
    if not state.writable:
        d["stop"] = {"reason": "blocked", "detail": f"{state.path} is not writable here ({state.status}): brain "
                                                    "update, or set it aside"}
    elif not pre["ok"]:
        first = quota_stop(st, d["quota_start"]) if not launch.get("why") else ""
        d["stop"] = {"reason": "quota" if first else "blocked", "detail": "; ".join(pre["blocks"])}
    ran: set[str] = set()
    for lot in lots:
        row = {"id": lot.get("id"), "kind": lot.get("kind", "lot")}
        if d["stop"]["reason"]:
            d["lots"].append({**row, "state": "not_run", "why": d["stop"]["reason"]})
            continue
        why = lot_problems(lot)
        if why:
            d["lots"].append({**row, "state": "skipped", "why": "; ".join(why)})
            continue
        stop = quota_stop(st, quota())
        if stop:
            d["stop"] = {"reason": "quota", "detail": stop}
            d["lots"].append({**row, "state": "not_run", "why": "quota"})
            continue
        say(f"night: {lot['id']} starts")
        lr = run_lot(lot, st, launch["path"], out_dir, runner, quota, say)
        rec = lr.to_json()
        rec["gate"] = [gate_pr(p, lot, lr, st, runner) for p in lr.prs] if lr.state in ("done", "checkpoint") else []
        d["lots"].append(rec)
        ran.add(lot["id"])
        if lr.state == "failed":
            d["stop"] = {"reason": "failure", "detail": f"{lot['id']}: {lr.why}"}
        elif lr.state == "stopped":
            d["stop"] = {"reason": "quota", "detail": lr.why}
        elif any(g["state"] == "failed" for g in rec["gate"]):
            d["stop"] = {"reason": "failure", "detail": f"{lot['id']}: a merge failed"}
    d["quota_end"] = quota()
    d["ended"] = iso(now())
    finished = {r["id"] for r in d["lots"] if r["id"] in ran and r.get("state") in ("done", "checkpoint")}
    if finished:
        fresh = load_queue()
        try:
            _save(fresh, [x for x in lots_of(fresh) if x.get("id") not in finished])
        except (NightError, stateio.StateError, OSError) as exc:
            d["queue_note"] = f"the finished lots were left in the queue: {exc}"
    write_digest(d, day)
    return d


def _host() -> str:
    try:
        from . import machine
        return machine.name()
    except Exception:   # noqa: BLE001 - the digest names the host when it can
        return ""


def summary(d: dict) -> dict:
    gates = [g for r in d.get("lots") or [] for g in r.get("gate") or []]
    return {"merged": [g for g in gates if g.get("state") == "merged"],
            "held": [g for g in gates if g.get("state") == "held"],
            "failed": [r for r in d.get("lots") or [] if r.get("state") == "failed"]
            + [g for g in gates if g.get("state") == "failed"],
            "checkpoint": [r for r in d.get("lots") or [] if r.get("state") == "checkpoint"],
            "not_run": [r for r in d.get("lots") or [] if r.get("state") in ("not_run", "skipped")]}


def render_digest(d: dict) -> list[str]:
    s = summary(d)
    qs, qe = d.get("quota_start") or {}, d.get("quota_end") or {}
    stop = d.get("stop") or {}
    out = [f"# Night digest {str(d.get('started'))[:10]}", "",
           f"{d.get('started')} to {d.get('ended')} on {d.get('host') or '-'}; merges "
           f"{'on' if d.get('merge') else 'off'}; quota {qs.get('pct', '?')} % to {qe.get('pct', '?')} %; "
           + (f"stopped: {stop.get('reason')}: {stop.get('detail')}" if stop.get("reason") else "ran to its end"), ""]
    out.append(f"## Merged ({len(s['merged'])})")
    out += [f"- {g['repo']}#{g['number']} {g.get('head', '')[:8]}".rstrip() for g in s["merged"]] or ["- none"]
    out += ["", f"## Waiting on the owner ({len(s['held']) + len(s['checkpoint'])})"]
    out += [f"- {g['repo']}#{g['number']}: {g['why']}" for g in s["held"]]
    out += [f"- {r['id']} checkpointed: {r.get('why')}" for r in s["checkpoint"]]
    if not s["held"] and not s["checkpoint"]:
        out.append("- none")
    out += ["", f"## Failed ({len(s['failed'])})"]
    out += [f"- {x.get('id') or str(x.get('repo')) + '#' + str(x.get('number'))}: {x.get('why')}"
            for x in s["failed"]] or ["- none"]
    out += ["", "## Lots"]
    for r in d.get("lots") or []:
        bits = [r.get("state", "")]
        if r.get("turns"):
            bits.append(f"{r['turns']} turns, {r.get('restarts', 0)} restarts, ${r.get('cost_usd', 0):.2f}")
        if r.get("why"):
            bits.append(str(r["why"]))
        out.append(f"- {r.get('id')} [{r.get('kind')}]: " + "; ".join(bits))
    return out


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
