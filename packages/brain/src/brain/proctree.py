"""A child process stopped with every process it started, in one call (wi-brain-kill-tree-job-object).

``taskkill /T`` walks the tree by parent pid and ends one process after another, the leaves first: a parent whose child
just ended can start a new one before its own turn comes, and that one, out of the walk, runs on. :class:`Tree` starts
its child so that the question does not arise:

  Windows  the child is created suspended, put in a job object of its own, then resumed: every process it starts is
           born in that job, and ``TerminateJobObject`` ends them all at once. A job that cannot be made, or that
           refuses the child, leaves today's ``taskkill /T``;
  POSIX    the child leads a session, so a process group, of its own. Its processes are read first, then the group and
           each of them are killed. Linux (/proc): each one that carries the tree's mark, whatever its parent, group or
           session, and what descends from these and from the child, by parent pid. Without /proc (macOS): the group.

Only :meth:`Tree.kill` and :meth:`Tree.sweep` stop the tree. A child that ends by itself leaves what it started running, as without this
module: closing the job's handle stops nothing. ``ends_with_me`` is for a caller that can itself be killed outright,
with no time to stop anything (``brain night`` by the Task Scheduler): on Windows the system then ends the job with the
caller, a stack brought up under the child included, while :meth:`Tree.close` still stops nothing. The job lets nothing break away from it: Git Bash asks to for every
program it starts, so a job that allowed it would keep none of a session's shell commands. A server started detached
under the child ends with a kill too.

A program that leaves the child's process group for a session of its own (Claude Code's shell tool starts each command so)
is still the child's: on Linux every program of the tree carries a mark in its environment, :data:`MARK`, read back in
/proc. One that cleared its environment has no mark, and is found below its parent while that one runs. What is meant to
outlive the tree (a stack, brain.stacks) says so, :data:`STAYS` in the mark's place (:func:`outlives`), and leads a session
of its own: it is spared with all it starts, even while the command that started it runs. One below the tree whose
environment cannot be read (another user's, or written over by the program) may be either: it is spared, and
:meth:`Tree.spared` names it. Elsewhere (macOS) the process group is all there is to see.

A signal that arrives while the child starts waits until it can be stopped: raised inside Popen, before the child's
pid is known, Ctrl+C would leave a suspended child that no one can resume nor end.
"""

from __future__ import annotations

import contextlib
import functools
import os
import re
import secrets
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

KILL_WAIT = 10.0         # seconds a killed child is waited for
TASKKILL_WAIT = 30.0     # seconds taskkill has
CREATE_SUSPENDED = 0x4   # not in subprocess
PROCESS_TERMINATE, PROCESS_SET_QUOTA, PROCESS_SUSPEND_RESUME = 0x0001, 0x0100, 0x0800
PROCESS_QUERY = 0x1000   # PROCESS_QUERY_LIMITED_INFORMATION
JOB_PIDS = 3             # JobObjectBasicProcessIdList
JOB_LIMITS = 9           # JobObjectExtendedLimitInformation
JOB_ENDS_ON_CLOSE = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
MARK = "BRAIN_PROCTREE"  # Linux: the trees a program is in, the outermost first, one random word each
STAYS = "stays"          # in MARK, in the place of the trees' words: started to outlive them
PROC = Path("/proc")
ROUNDS = 5               # a kill one process after another is looked at again: one of them may have started another
SIGNALS = ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")


class Tree:
    """``subprocess.Popen(argv, **kw)`` as ``.child``, that :meth:`kill` ends with every process it started. The
    caller's ``creationflags`` are kept; on POSIX the child always leads its own session. An OSError when it cannot
    start, as Popen's. A context manager: its end, or :meth:`close`, gives the job's handle back and stops nothing.
    ``ends_with_me``: on Windows, this process killed outright takes the tree with it (nothing elsewhere)."""

    def __init__(self, argv: list, *, ends_with_me: bool = False, **kw):
        self._job, self._closed, self._mark, self._ends_with_me = None, False, "", ends_with_me
        self._doubts: dict[int, str] = {}
        self.child: subprocess.Popen | None = None
        try:
            with _signals_held():
                self._start(argv, kw)
        except BaseException:   # it cannot be resumed, or a signal came meanwhile: never a child no one holds
            if self.child is not None:
                self.kill()
            self.close()
            raise

    def _start(self, argv: list, kw: dict) -> None:
        if os.name != "nt":
            if PROC.is_dir():
                env = dict(os.environ if kw.get("env") is None else kw["env"])
                self._mark = secrets.token_hex(8)
                env[MARK] = ":".join(x for x in (env.get(MARK), self._mark) if x)
                kw = {**kw, "env": env}
            self.child = subprocess.Popen(argv, **{**kw, "start_new_session": True})
            return
        self._job = _create_job()
        if self._job is None:
            self.child = subprocess.Popen(argv, **kw)
            return
        if self._ends_with_me:
            _ends_on_close(self._job, True)
        self.child = subprocess.Popen(argv, **{**kw, "creationflags": kw.get("creationflags", 0) | CREATE_SUSPENDED})
        handle = _open(self.child.pid)
        try:
            assigned = bool(handle) and _assign(self._job, handle)
            if not (handle and _resume(handle)):
                raise OSError(f"{Path(str(argv[0])).name} was started suspended and could not be resumed")
        finally:
            if handle:
                _close(handle)
        if not assigned:
            job, self._job = self._job, None
            _close(job)

    def __enter__(self) -> Tree:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def kill(self, wait: float = KILL_WAIT, stays=None) -> bool:
        """End the child and every process it started (but, on Windows, what ``stays``: see :meth:`left`); True when the
        child ended within ``wait`` seconds. Never raises: what cannot be stopped is left behind, and the caller reads
        it in the answer."""
        if os.name != "nt":
            self._kill_posix()
        elif stays is not None and self.left(stays).keys() != self.left().keys():
            self._end_each(lambda: self.left(stays))   # the job ended at once would take it too
        elif not (self._job is not None and _terminate(self._job)) and self.child.poll() is None:
            _taskkill(self.child.pid)
        with contextlib.suppress(OSError):
            self.child.kill()
        try:
            self.child.wait(timeout=wait)
        except (OSError, subprocess.SubprocessError):
            return False
        return True

    def left(self, stays=None) -> dict[int, tuple[int, str, str]]:
        """{pid: (its parent's, its name, its file)} of the tree's processes that run now; {} once closed, and where they
        cannot be told (no job). ``stays(file)``: a program meant to run on, left out with all it started."""
        if self._closed:
            return {}
        if os.name != "nt":
            root = self.child.pid if self.child.returncode is None else 0   # once it was waited for, another's number
            found = _of_proc(self.child.pid, self._mark, root=root, doubts=self._doubts)
        else:
            found = _of_job(self._job) if self._job is not None else {}
        if stays is None:
            return found
        kept = {pid for pid, (_parent, _name, file) in found.items() if file and stays(file)}
        while more := {pid for pid, row in found.items() if row[0] in kept and pid not in kept}:
            kept |= more
        return {pid: row for pid, row in found.items() if pid not in kept}

    def sweep(self, wait: float, stays=None) -> list[str]:
        """Once the child ended by itself: what it left running (but what ``stays``, see :meth:`left`) given ``wait``
        seconds to end too, then ended. The names of the programs that were."""
        deadline, pause = time.monotonic() + wait, 0.05
        while (left := self.left(stays)) and time.monotonic() < deadline:
            time.sleep(pause)
            pause = min(1.0, pause * 2)
        if not left:
            return []
        names = {name for _parent, name, _file in left.values()}
        if left.keys() == self.left().keys():
            self.kill()   # nothing stays: all at once
        else:
            self._end_each(lambda: self.left(stays))
        return sorted(names - {"conhost.exe"} or names, key=str.lower)

    def spared(self) -> list[str]:
        """The programs below the tree that may be a stack's or not (their environment cannot be read), met since it
        started and still running: never stopped, for the caller to say. Their names, each once."""
        return sorted({name for pid, name in self._doubts.items() if (_row(PROC / str(pid)) or ("", ""))[1] == name},
                      key=str.lower)

    def _kill_posix(self) -> None:
        """The tree's processes read first, while each still has its parent, then the group while the child holds its
        number, then each of them. Without a mark (macOS), the group even once the child has ended, since one it
        started may live on, and every descendant. Closed: nothing is sent."""
        if self._closed:
            return
        runs = self.child.returncode is None
        under = list(self.left()) if self._mark else descendants(self.child.pid) if runs else []
        if runs or not self._mark:
            with contextlib.suppress(OSError):
                os.killpg(self.child.pid, signal.SIGKILL)
        for pid in under:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)
        self._end_each(self.left)

    def _end_each(self, those) -> None:
        """Each process ``those()`` gives ended, and looked for again: one may have started another meanwhile."""
        for _ in range(ROUNDS):
            found = those()
            if not found:
                return
            for pid in found:
                _end(pid, self._job)
            time.sleep(0.05)

    def close(self) -> None:
        self._closed = True
        job, self._job = self._job, None
        if job is not None:
            if self._ends_with_me:   # a close is not a kill: what was spared runs on
                _ends_on_close(job, False)
            _close(job)


@contextlib.contextmanager
def _signals_held():
    """A signal that arrives in this block is raised again at its end, its handler back in place (the main thread
    only: a signal is the main thread's)."""
    came, old = [], {}
    if threading.current_thread() is threading.main_thread():
        for sig in (getattr(signal, name) for name in SIGNALS if hasattr(signal, name)):
            if signal.getsignal(sig) in (signal.SIG_IGN, None):
                continue   # ignored (nohup), as the child must inherit it; or not Python's to put back
            with contextlib.suppress(OSError, ValueError):
                old[sig] = signal.signal(sig, lambda signum, _frame: came.append(signum))
    try:
        yield
    finally:
        for sig, handler in old.items():
            with contextlib.suppress(OSError, ValueError, TypeError):
                signal.signal(sig, handler)
        for signum in came:
            signal.raise_signal(signum)


def _of_proc(group: int, mark: str, proc: Path = PROC, root: int = 0,
             doubts: dict[int, str] | None = None) -> dict[int, tuple[int, str, str]]:
    """The live processes that carry ``mark`` and those below them and below ``root`` (Linux: /proc; one that ended and
    waits for its parent left out), but what is meant to outlive the tree, with all below it; one whose environment
    cannot be read goes to ``doubts``, {pid: its name}, in its place. With no mark, those of the process group ``group``:
    its number may be another's once it emptied. Elsewhere, one row while the group holds any. A program is named by its
    file: a process may call itself anything (Node's: MainThread)."""
    out, below = {}, {}
    for d in proc.glob("[0-9]*"):
        row = _row(d)
        if row is None:
            continue
        pid, (parent, name, file, pgrp) = int(d.name), row
        below.setdefault(parent, []).append((pid, (parent, name, file)))
        if _marked(d, mark) if mark else pgrp == group:
            out[pid] = (parent, name, file)
    todo, seen = [root, *out] if mark else [], set(out)
    while todo:
        for pid, found in below.get(todo.pop() or -1, ()):   # 0: no root
            if pid in seen:
                continue
            seen.add(pid)
            trees = _trees(proc / str(pid))
            if trees is None:
                if doubts is not None:
                    doubts[pid] = found[1]
            elif trees[-1:] != [STAYS]:
                out[pid] = found
                todo.append(pid)
    if out or proc.is_dir():
        return out
    try:
        os.killpg(group, 0)
    except OSError:
        return {}
    return {group: (0, "its process group", "")}


def _row(d: Path) -> tuple[int, str, str, int] | None:
    """(its parent's pid, its name, its file, its process group) of the live process ``d`` of /proc; None: it is over."""
    try:
        name, rest = (d / "stat").read_text(encoding="utf-8", errors="replace").split("(", 1)[1].rsplit(")", 1)
        state, parent, pgrp = rest.split()[:3]
        file = _link(d / "exe")
        return None if state in ("Z", "X") else (int(parent), Path(file).name or name, file, int(pgrp))
    except (OSError, ValueError, IndexError):
        return None


def _trees(d: Path) -> list[str] | None:
    """The words of MARK in the environment of the process ``d`` ([] when it has none); None when its environment is
    another user's, or no longer reads as one: the program wrote its title over it."""
    try:
        env = (d / "environ").read_bytes()
        if not env:   # cleared, or its program is being loaded just now: read again
            time.sleep(0.02)
            env = (d / "environ").read_bytes()
    except OSError:
        return None
    if env and not re.match(rb"[^\s=\0]+=", env):
        return None
    found = re.search(rb"(?:^|\0)" + MARK.encode() + rb"=([^\0]*)", env)
    return found.group(1).decode("ascii", "replace").split(":") if found else []


def _marked(d: Path, mark: str) -> bool:
    try:
        return bool(mark) and mark.encode() in (d / "environ").read_bytes()
    except OSError:   # another user's
        return False


def outlives(env) -> dict:
    """What a program meant to outlive the tree this process is in, and a night's session, is started with besides
    ``env``: {variable: its value, None: taken out}; {} in neither. A tree is known by the processes above too: the
    mark may have been cleared on the way."""
    from . import nightmark
    inside = MARK in env or any(_trees(PROC / str(pid)) for pid in (ancestors(os.getpid()) if os.name != "nt" else ()))
    return {**({MARK: STAYS} if inside else {}),
            **({nightmark.VAR: None} if env.get(nightmark.VAR) == nightmark.VALUE else {})}


def outliving(env) -> dict:
    """``env`` as :func:`outlives` changes it."""
    return {k: v for k, v in {**env, **outlives(env)}.items() if v is not None}


def ancestors(pid: int) -> list[int]:
    """The processes above ``pid``, its parent first (Linux: /proc; Windows: a snapshot; [] elsewhere). The walk stops at
    a parent that started after its child: that one is gone, and its number is another program's."""
    from . import filelock
    rows = {p: row[0] for p, row in _snapshot().items()} if os.name == "nt" else None
    out, at = [], pid
    while True:
        row = rows.get(at, 0) if rows is not None else (_row(PROC / str(at)) or (0,))[0]
        began, mine = filelock.proc_start(row), filelock.proc_start(at)
        if row <= 0 or row in (pid, *out) or (began.isdigit() and mine.isdigit() and int(began) > int(mine)):
            return out
        out.append(row)
        at = row


def _link(f: Path) -> str:
    try:
        return os.readlink(f)
    except OSError:
        return ""


def _end(pid: int, job) -> None:
    if os.name != "nt":
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
        return
    import ctypes
    k32 = _dlls()[0]
    handle = k32.OpenProcess(PROCESS_TERMINATE | PROCESS_QUERY, False, pid)
    if handle:
        inside = ctypes.c_int(0)   # still the job's: a pid is given again within seconds
        if k32.IsProcessInJob(handle, job, ctypes.byref(inside)) and inside.value:
            k32.TerminateProcess(handle, 1)
        _close(handle)


def descendants(pid: int, proc: Path = Path("/proc")) -> list[int]:
    """Every process under ``pid``, read from /proc's parent pids ([] where there is no /proc)."""
    children: dict[int, list[int]] = {}
    try:
        entries = [e for e in proc.iterdir() if e.name.isdigit()]
    except OSError:
        return []
    for e in entries:
        try:
            ppid = int((e / "stat").read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()[1])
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


# --- Windows ---

def _taskkill(pid: int) -> None:
    exe = shutil.which("taskkill") or os.path.join(os.environ.get("SystemRoot") or "C:/Windows", "System32",
                                                   "taskkill.exe")
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run([exe, "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=TASKKILL_WAIT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


@functools.lru_cache(maxsize=1)
def _dlls():
    import ctypes
    from ctypes import wintypes as w
    k32, ntdll = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k32.CreateJobObjectW.restype, k32.CreateJobObjectW.argtypes = w.HANDLE, [ctypes.c_void_p, w.LPCWSTR]
    k32.QueryInformationJobObject.restype = w.BOOL
    k32.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    k32.OpenProcess.restype, k32.OpenProcess.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]
    k32.AssignProcessToJobObject.restype, k32.AssignProcessToJobObject.argtypes = w.BOOL, [w.HANDLE, w.HANDLE]
    k32.SetInformationJobObject.restype = w.BOOL
    k32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k32.TerminateJobObject.restype, k32.TerminateJobObject.argtypes = w.BOOL, [w.HANDLE, w.UINT]
    k32.CloseHandle.restype, k32.CloseHandle.argtypes = w.BOOL, [w.HANDLE]
    k32.IsProcessInJob.restype, k32.IsProcessInJob.argtypes = w.BOOL, [w.HANDLE, w.HANDLE, ctypes.c_void_p]
    k32.TerminateProcess.restype, k32.TerminateProcess.argtypes = w.BOOL, [w.HANDLE, w.UINT]
    k32.CreateToolhelp32Snapshot.restype, k32.CreateToolhelp32Snapshot.argtypes = w.HANDLE, [w.DWORD, w.DWORD]
    for walk in (k32.Process32FirstW, k32.Process32NextW):
        walk.restype, walk.argtypes = w.BOOL, [w.HANDLE, ctypes.c_void_p]
    k32.QueryFullProcessImageNameW.restype = w.BOOL
    k32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.c_void_p]
    ntdll.NtResumeProcess.restype, ntdll.NtResumeProcess.argtypes = ctypes.c_long, [w.HANDLE]
    return k32, ntdll


def _create_job():
    return _dlls()[0].CreateJobObjectW(None, None) or None


def _ends_on_close(job, yes: bool) -> bool:
    """Whether the system ends the job's processes once its last handle closes, as it does when the process that holds it
    dies, however it dies. False when it refused: the job stays as it was."""
    import ctypes
    from ctypes import wintypes as w

    class Limits(ctypes.Structure):   # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", w.DWORD),
                    ("least", ctypes.c_size_t), ("most", ctypes.c_size_t), ("active", w.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD),
                    ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                    ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]
    limits = Limits(flags=JOB_ENDS_ON_CLOSE if yes else 0)
    return bool(_dlls()[0].SetInformationJobObject(job, JOB_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)))


def _of_job(job) -> dict[int, tuple[int, str, str]]:
    """The processes the job holds now."""
    import ctypes
    from ctypes import wintypes as w
    size = 4096

    class Pids(ctypes.Structure):
        _fields_ = [("Assigned", w.DWORD), ("Listed", w.DWORD), ("Pid", ctypes.c_size_t * size)]
    held = Pids()
    _dlls()[0].QueryInformationJobObject(job, JOB_PIDS, ctypes.byref(held), ctypes.sizeof(held), None)
    pids = {int(x) for x in held.Pid[:min(held.Listed, size)]}
    return {pid: (parent, name, _image(pid)) for pid, (parent, name) in _snapshot().items() if pid in pids} if pids else {}


def _snapshot() -> dict[int, tuple[int, str]]:
    """{pid: (its parent's, its name)} of every process."""
    import ctypes
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t),
                    ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("priority", w.LONG),
                    ("flags", w.DWORD), ("name", w.WCHAR * 260)]
    k32 = _dlls()[0]
    snap = k32.CreateToolhelp32Snapshot(2, 0)   # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    out, e = {}, Entry()
    e.dwSize = ctypes.sizeof(e)
    try:
        more = k32.Process32FirstW(snap, ctypes.byref(e))
        while more:
            out[e.pid] = (e.parent, e.name)
            more = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        _close(snap)
    return out


def _image(pid: int) -> str:
    import ctypes
    from ctypes import wintypes as w
    k32 = _dlls()[0]
    handle = k32.OpenProcess(PROCESS_QUERY, False, pid)
    if not handle:
        return ""
    buf, n = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
    ok = k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(n))
    _close(handle)
    return buf.value if ok else ""


def _open(pid: int):
    return _dlls()[0].OpenProcess(PROCESS_TERMINATE | PROCESS_SET_QUOTA | PROCESS_SUSPEND_RESUME, False, pid)


def _assign(job, handle) -> bool:
    return bool(_dlls()[0].AssignProcessToJobObject(job, handle))


def _resume(handle) -> bool:
    return _dlls()[1].NtResumeProcess(handle) >= 0   # an NTSTATUS: negative is a failure


def _terminate(job) -> bool:
    return bool(_dlls()[0].TerminateJobObject(job, 1))


def _close(handle) -> None:
    _dlls()[0].CloseHandle(handle)
