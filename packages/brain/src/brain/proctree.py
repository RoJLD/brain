"""A child process stopped with every process it started, in one call (wi-brain-kill-tree-job-object).

``taskkill /T`` walks the tree by parent pid and ends one process after another, the leaves first: a parent whose child
just ended can start a new one before its own turn comes, and that one, out of the walk, runs on. :class:`Tree` starts
its child so that the question does not arise:

  Windows  the child is created suspended, put in a job object of its own, then resumed: every process it starts is
           born in that job, and ``TerminateJobObject`` ends them all at once. A job that cannot be made, or that
           refuses the child, leaves today's ``taskkill /T``;
  POSIX    the child leads a session, so a process group, of its own: its descendants are read first (Linux: /proc, by
           parent pid, so one that moved to another group or session is found while it is still a child), then the
           group and each of them are killed.

Only :meth:`Tree.kill` and :meth:`Tree.sweep` stop the tree. A child that ends by itself leaves what it started running, as without this
module: closing the job's handle stops nothing. The job lets nothing break away from it: Git Bash asks to for every
program it starts, so a job that allowed it would keep none of a session's shell commands. A server started detached
under the child ends with a kill too. On POSIX, a sweep sees the child's process group: a program that left it for a
session of its own runs on, its parent gone and nothing to tie it to the child.

A signal that arrives while the child starts waits until it can be stopped: raised inside Popen, before the child's
pid is known, Ctrl+C would leave a suspended child that no one can resume nor end.
"""

from __future__ import annotations

import contextlib
import functools
import os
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
JOB_ACCOUNTING = 1       # JobObjectBasicAccountingInformation
SIGNALS = ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK")


class Tree:
    """``subprocess.Popen(argv, **kw)`` as ``.child``, that :meth:`kill` ends with every process it started. The
    caller's ``creationflags`` are kept; on POSIX the child always leads its own session. An OSError when it cannot
    start, as Popen's. A context manager: its end, or :meth:`close`, gives the job's handle back and stops nothing."""

    def __init__(self, argv: list, **kw):
        self._job, self._closed = None, False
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
            self.child = subprocess.Popen(argv, **{**kw, "start_new_session": True})
            return
        self._job = _create_job()
        if self._job is None:
            self.child = subprocess.Popen(argv, **kw)
            return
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

    def kill(self, wait: float = KILL_WAIT) -> bool:
        """End the child and every process it started; True when the child ended within ``wait`` seconds. Never raises:
        what cannot be stopped is left behind, and the caller reads it in the answer."""
        if os.name != "nt":
            self._kill_posix()
        elif not (self._job is not None and _terminate(self._job)) and self.child.poll() is None:
            _taskkill(self.child.pid)
        with contextlib.suppress(OSError):
            self.child.kill()
        try:
            self.child.wait(timeout=wait)
        except (OSError, subprocess.SubprocessError):
            return False
        return True

    def left(self) -> int:
        """How many processes of the tree run now; 0 where that cannot be told (no job, or closed)."""
        if self._closed:
            return 0
        return _in_group(self.child.pid) if os.name != "nt" else _in_job(self._job) if self._job is not None else 0

    def sweep(self, wait: float) -> int:
        """Once the child ended by itself: what it left running given ``wait`` seconds to end too, then killed. How many
        were killed."""
        deadline = time.monotonic() + wait
        while (left := self.left()) and time.monotonic() < deadline:
            time.sleep(0.1)
        if left:
            self.kill()
        return left

    def _kill_posix(self) -> None:
        """The group even when the child itself just ended: a grandchild may still hold its pipes. Its number stays its
        own while one of the group lives; once closed, nothing is sent to it."""
        if self._closed:
            return
        under = descendants(self.child.pid) if self.child.returncode is None else []
        with contextlib.suppress(OSError):
            os.killpg(self.child.pid, signal.SIGKILL)
        for pid in under:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)

    def close(self) -> None:
        self._closed = True
        job, self._job = self._job, None
        if job is not None:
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


def _in_group(group: int, proc: Path = Path("/proc")) -> int:
    """How many live processes the process group holds (Linux: /proc, one that ended and waits for its parent left
    out); elsewhere 1 while it holds any."""
    n = 0
    for f in proc.glob("[0-9]*/stat"):
        with contextlib.suppress(OSError, ValueError, IndexError):
            state, _ppid, pgrp = f.read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()[:3]
            n += int(pgrp) == group and state not in ("Z", "X")
    if n or proc.is_dir():
        return n
    try:
        os.killpg(group, 0)
    except OSError:
        return 0
    return 1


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
    k32.TerminateJobObject.restype, k32.TerminateJobObject.argtypes = w.BOOL, [w.HANDLE, w.UINT]
    k32.CloseHandle.restype, k32.CloseHandle.argtypes = w.BOOL, [w.HANDLE]
    ntdll.NtResumeProcess.restype, ntdll.NtResumeProcess.argtypes = ctypes.c_long, [w.HANDLE]
    return k32, ntdll


def _create_job():
    return _dlls()[0].CreateJobObjectW(None, None) or None


def _in_job(job) -> int:
    """How many processes the job holds now."""
    import ctypes
    from ctypes import wintypes as w

    class Accounting(ctypes.Structure):
        _fields_ = [("Times", ctypes.c_int64 * 4), ("TotalPageFaultCount", w.DWORD), ("TotalProcesses", w.DWORD),
                    ("ActiveProcesses", w.DWORD), ("TotalTerminatedProcesses", w.DWORD)]
    info = Accounting()
    ok = _dlls()[0].QueryInformationJobObject(job, JOB_ACCOUNTING, ctypes.byref(info), ctypes.sizeof(info), None)
    return info.ActiveProcesses if ok else 0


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
