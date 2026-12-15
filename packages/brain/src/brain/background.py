"""The commands a session moved to the background, and the session-end reaper that stops its own survivors
(wi-brain-orphan-process-watch; the owner's decision: a session's own, without asking, never another's).

A Bash or PowerShell call the harness runs in the background (``run_in_background``, or one it moved there past its
timeout) answers at once; its process lives on, and nothing stopped it when the session ended: on one machine two
``tail -f`` of scratchpad logs lived two days and a scratchpad server three, while /tmp filled up.

Two writers, both zero-token hooks (``capture.sh``):

- **record** (PostToolUse on Bash and PowerShell, ``capture.sh post-tool-use background``; bash builtins skip every
  call whose response names no ``backgroundTaskId``): the call's task id and output file
  (``tool_response.backgroundTaskId`` and ``.backgroundOutputPath``, Claude Code's payload), and the process found
  writing that file: on Linux the processes whose descriptor 1 or 2 is the file (``/proc/<pid>/fd``), elsewhere
  ``lsof -t`` when it is on the PATH; the topmost one is the call's shell. One ``started`` line in
  ``<BRAIN_HOME>/sessions/<session_id>.background.jsonl``: its pid, its process group, its start time (``/proc``'s
  clock ticks since boot, else ``ps -o lstart``) and the boot it ran in, so a pid reused since is never taken for it;
  the command's first ``COMMAND_MAX`` characters, secrets dropped. Without a pid (another system, a call already
  done), the line holds ``pid: null``: nothing to stop.
- **reap** (SessionEnd, ``capture.sh session-end``, inside its 2 s): each recorded process still alive and still the
  one recorded (same start, same boot) is stopped with its process group when it leads one (the harness starts each
  shell as its own session leader), else with its descendants; on Linux, a process that still writes a recorded output
  file is stopped too (a child that left the group with setsid). SIGTERM, then SIGKILL after ``GRACE_S`` for what is
  still there. Never the reaper's own process, its parent, its group, or pid 1. What it stopped goes on the session's
  ``session_end`` event (``ledger/events-<month>.jsonl``, ``stopped``) and as one ``stopped`` line in the file.

Only the session's own recorded processes are stopped, never another session's or the owner's (the ADR). The file is
the record the performance observatory's sampler reads (wi-brain-perf-observatory) and that the session's master may
use to stop the same ids. Format: docs/formats.md « Truth-local files » (``sessions/<id>.background.jsonl``).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import paths, secretscan

SUFFIX = ".background.jsonl"
V = 1                 # each line's v
COMMAND_MAX = 200     # the command's characters kept on its line
SCAN_MAX = 4096       # the command's characters scanned for secrets before the cut (a secret across it is whole there)
GRACE_S = 0.3         # SIGTERM, then SIGKILL after this long: the SessionEnd hook has 2 s, Python's start included
LSOF_S = 2.0          # lsof's own deadline, where /proc is not there (the record hook is async: 10 s)
PS_S = 0.5            # each ps call's, where /proc is not there (the reaper runs inside SessionEnd's 2 s)
PLAN_S = 1.0          # the reaper plans this long at most, then stops what it found: the hook has 2 s
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")   # a session id as a file name, never a path


def file_for(session_id: str) -> Path | None:
    """``sessions/<session_id>.background.jsonl``; None for an id that is no plain file name."""
    return paths.sessions_dir() / f"{session_id}{SUFFIX}" if SAFE_ID.match(session_id or "") else None


# --- the processes -------------------------------------------------------------------------------------------------

def _proc() -> Path | None:
    p = Path("/proc")
    return p if (p / "self" / "stat").exists() else None


def _stat(pid: int) -> tuple[int, int, int] | None:
    """(ppid, pgid, start ticks) of ``pid`` from /proc; None when it is gone or /proc is not there."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    rest = raw[raw.rfind(")") + 2:].split()   # the name may hold spaces and parentheses
    try:
        return int(rest[1]), int(rest[2]), int(rest[19])
    except (IndexError, ValueError):
        return None


def boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError:
        return ""


def _ps_start(pid: int) -> str:
    """The start of ``pid`` as ``ps -o lstart`` prints it (where /proc is not there); '' when unknown."""
    ps = shutil.which("ps")
    if not ps:
        return ""
    try:
        out = subprocess.run([ps, "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=PS_S)
    except (OSError, subprocess.SubprocessError):
        return ""
    return " ".join(out.stdout.split())


def start_of(pid: int) -> str:
    """What tells this process from a later one with its pid: /proc's start ticks, else ps's start; '' unknown."""
    st = _stat(pid) if _proc() else None
    if st:
        return str(st[2])
    return "" if _proc() else _ps_start(pid)


def _pgid(pid: int) -> int | None:
    try:
        return os.getpgid(pid)
    except (OSError, AttributeError):
        return None


def ppid_of(pid: int) -> int | None:
    """The parent of ``pid``: /proc, else ``ps -o ppid``; None when unknown."""
    if _proc():
        st = _stat(pid)
        return st[0] if st else None
    ps = shutil.which("ps")
    try:
        out = subprocess.run([ps, "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True,
                             timeout=PS_S) if ps else None
    except (OSError, subprocess.SubprocessError):
        return None
    word = out.stdout.strip() if out else ""
    return int(word) if word.isdigit() else None


def _lsof_writers(want: set[str]) -> list[int]:
    """``lsof -t -a -d 1,2`` on each file: the processes whose descriptor 1 or 2 is it, never a reader of it."""
    lsof = shutil.which("lsof")
    pids: set[int] = set()
    for o in want if lsof else ():
        try:
            out = subprocess.run([lsof, "-t", "-a", "-d", "1,2", "--", o], capture_output=True, text=True,
                                 timeout=LSOF_S)
        except (OSError, subprocess.SubprocessError):
            continue
        pids.update(int(x) for x in out.stdout.split() if x.isdigit())
    return sorted(pids)


def proc_writers(outputs: list[str]) -> dict[str, list[int]]:
    """{output: the processes whose descriptor 1 or 2 is it}, in one walk of /proc for every file ({} without
    /proc), each output as given."""
    proc = _proc()
    real = {os.path.realpath(o): o for o in outputs if o}
    found: dict[str, list[int]] = {}
    if proc is None or not real:
        return found
    me = os.getpid()
    for d in proc.iterdir():
        if not d.name.isdigit() or int(d.name) == me:
            continue
        for fd in ("1", "2"):
            try:
                target = os.readlink(d / "fd" / fd)
            except OSError:
                continue
            if target in real:
                found.setdefault(real[target], []).append(int(d.name))
                break
    return found


def writers(outputs: list[str]) -> list[int]:
    """The processes whose descriptor 1 or 2 is one of ``outputs`` (Linux /proc), else ``lsof`` on each."""
    want = {os.path.realpath(o) for o in outputs if o}
    if not want:
        return []
    if _proc() is None:
        return _lsof_writers(want)
    return sorted({p for pids in proc_writers(list(want)).values() for p in pids})


def _children() -> dict[int, list[int]]:
    kids: dict[int, list[int]] = {}
    proc = _proc()
    if proc is None:
        return kids
    for d in proc.iterdir():
        if d.name.isdigit() and (st := _stat(int(d.name))):
            kids.setdefault(st[0], []).append(int(d.name))
    return kids


def descendants(pid: int, kids: dict[int, list[int]] | None = None) -> list[int]:
    kids = _children() if kids is None else kids
    out, todo = [], list(kids.get(pid, []))
    while todo:
        p = todo.pop()
        if p not in out:
            out.append(p)
            todo.extend(kids.get(p, []))
    return out


def alive(pid: int) -> bool:
    """Whether ``pid`` runs (a zombie, stopped and waiting for its reaping, does not)."""
    try:
        if Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace").rpartition(")")[2].split()[0] == "Z":
            return False
    except (OSError, IndexError):
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:   # someone else's: alive, never ours
        return True
    except OSError:
        return False
    return True


# --- record --------------------------------------------------------------------------------------------------------

def _top(pids: list[int]) -> int | None:
    """The topmost of ``pids``: the one whose parent is not among them (the call's shell)."""
    have = set(pids)
    for p in pids:
        if ppid_of(p) not in have:
            return p
    return pids[0] if pids else None


def started_line(payload: dict, now: str) -> dict | None:
    """The ``started`` line of a PostToolUse payload whose call went to the background; None for any other call."""
    if payload.get("tool_name") not in ("Bash", "PowerShell"):
        return None
    resp = payload.get("tool_response")
    if not isinstance(resp, dict) or not resp.get("backgroundTaskId"):
        return None
    output = resp.get("backgroundOutputPath") or ""
    output = output if isinstance(output, str) else ""
    pid = _top(writers([output])) if output else None
    command = (payload.get("tool_input") or {}).get("command") or ""
    # scanned, then cut: a secret cut at COMMAND_MAX would no longer match its pattern and survive in the record; the
    # scan reads SCAN_MAX characters, far past the cut, not the whole command (its cost grows faster than its length)
    command = secretscan.clean_text(" ".join(str(command).split())[:SCAN_MAX])[0][:COMMAND_MAX]
    line = {"v": V, "at": now, "event": "started", "session_id": payload.get("session_id"),
            "task": str(resp["backgroundTaskId"]), "tool": payload.get("tool_name"), "output": output or None,
            "pid": pid, "pgid": _pgid(pid) if pid else None, "start": start_of(pid) if pid else None,
            "boot": boot_id() or None, "command": command}
    return line


def record(payload: dict, now: str) -> dict | None:
    """Append the ``started`` line of a backgrounded call to its session's file; the line, or None."""
    line = started_line(payload, now)
    f = file_for(str(payload.get("session_id") or "")) if line else None
    if line is None or f is None:
        return None
    from . import timing

    timing.append(f, line)
    return line


def read(session_id: str) -> list[dict]:
    """The lines of a session's file (an unreadable line skipped); [] without one."""
    f = file_for(session_id)
    if f is None or not f.exists():
        return []
    out = []
    for raw in f.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


# --- reap ----------------------------------------------------------------------------------------------------------

def _protected() -> set[int]:
    """The reaper's own process and every ancestor up to pid 1 (its shell, Claude Code, the app), with their process
    groups: never stopped, whatever a record says."""
    out, seen, p = {0, 1}, set(), os.getpid()
    for _ in range(64):
        if p is None or p <= 1 or p in seen:
            break
        seen.add(p)
        out.add(p)
        if (g := _pgid(p)) is not None:
            out.add(g)
        p = ppid_of(p)
    return out


def _stoppable(rec: dict, boot: str, keep: set[int], kids: dict[int, list[int]],
               escaped: list[int]) -> tuple[int | None, list[int]]:
    """(the group to stop, the pids to stop) of one recorded task: the recorded process when it is still the same
    and none of the reaper's ancestry, with its group and descendants, and ``escaped``, the processes still writing
    the task's output file (a child that left the group with setsid); (None, []) when nothing of it is left."""
    pid = _still(rec, boot)
    pid = None if pid in keep else pid   # a record naming the reaper's ancestry: none of its children either
    group = pid if pid is not None and _pgid(pid) == pid else None
    these = [p for p in [pid, *descendants(pid, kids)] if p not in keep] if pid is not None else []
    these += [p for p in escaped if p not in keep and p not in these]
    return group, these


def _still(rec: dict, boot: str) -> int | None:
    """The recorded pid when that very process is still alive (same boot, same start), else None."""
    pid = rec.get("pid")
    if not isinstance(pid, int) or pid <= 1 or not alive(pid):
        return None
    if rec.get("boot") and boot and rec["boot"] != boot:
        return None
    start = rec.get("start")
    return pid if start and start_of(pid) == start else None


def _signal(pids: list[int], groups: list[int], sig: int) -> None:
    for g in groups:
        try:
            os.killpg(g, sig)
        except (OSError, AttributeError):
            pass
    for p in pids:
        try:
            os.kill(p, sig)
        except OSError:
            pass


def plan(records: list[dict], budget: float = PLAN_S) -> tuple[list[dict], list[int], list[int]]:
    """What a reap would stop: (the recorded tasks still alive, the process groups, the other pids). Two walks of
    /proc whatever the number of records (the tree, the output files' writers); past ``budget`` seconds it stops
    planning and returns what it found, so the hook signals within its timeout."""
    end = time.monotonic() + budget
    boot, keep = boot_id(), _protected()
    stopped = {r.get("task") for r in records if r.get("event") == "stopped"}
    started = [r for r in records if r.get("event") == "started" and r.get("task") not in stopped]
    kids = _children()
    owners = proc_writers([r["output"] for r in started if isinstance(r.get("output"), str)])
    tasks, groups, pids = [], [], []
    for rec in started:
        if time.monotonic() > end:
            break
        group, these = _stoppable(rec, boot, keep, kids, owners.get(rec.get("output"), []))
        if not these:
            continue
        tasks.append(rec)
        groups += [group] if group is not None else []
        pids += these
    return tasks, sorted(set(groups)), sorted(set(pids))


def reap(session_id: str, now: str, grace: float = GRACE_S) -> list[dict]:
    """Stop the session's recorded background processes still alive; what was stopped (task, pid, command), also
    appended to the file as one ``stopped`` line per task. Nothing on Windows, where no pid is recorded."""
    if sys.platform == "win32":
        return []
    records = read(session_id)
    if not records:
        return []
    tasks, groups, pids = plan(records)
    if not groups and not pids:
        return []
    _signal(pids, groups, signal.SIGTERM)
    end = time.monotonic() + grace
    while time.monotonic() < end and any(alive(p) for p in pids):
        time.sleep(0.05)
    left = [p for p in pids if alive(p)]
    if left:
        _signal(left, groups, signal.SIGKILL)
    out = [{"task": r.get("task"), "pid": r.get("pid"), "command": r.get("command")} for r in tasks]
    lines = [{"v": V, "at": now, "event": "stopped", "session_id": session_id, "task": r.get("task"),
              "pid": r.get("pid"), "by": "session-end", "killed": bool(left)} for r in tasks]
    f = file_for(session_id)
    if f is not None and lines:
        from . import timing

        timing.append_lines(f, lines)
    return out
