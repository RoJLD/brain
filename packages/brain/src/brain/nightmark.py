"""The night's marker (wi-brain-night-session-marker): each session a night runs (brain.nightqueue) carries
``BRAIN_AGENT_SESSION=night`` in its environment, and what the engine itself merges or records as the owner's answer
refuses under it. The rules that deny a night's session its ways to merge (brain.nightqueue.NO_MERGE) read a command's
text, and a variable, an alias or a script gets past them; :func:`refusal` is asked where the thing is done, so the text
of the call does not count.

Who asks: ``brain ship PR`` (the queue, the ship request), ``brain ship --run`` and its trains, ``brain views --pr``
unless ``--no-merge``, ``brain decision answer`` (ID, ``--batch``, ``--captured``), ``brain queue done``, an answer
written by ``brain record ddr`` or brought in by its ``--import``, and the owner's actions (brain.detail.refused:
``brain queue apply``, ``brain release tag``). ``brain night run --apply`` refuses any session's marker by itself. A
command of the engine that merges, or that records an owner's answer, asks here too.

A session that cleared its marker is still known while the night runs, where the parents of a process can be read (Linux,
Windows): it descends from the process that holds the night's lock, told by its number and its start, or, where it sees
no lock that it can read (a BRAIN_HOME of its own), from one whose command is ``brain night run --apply``. The run's own
gate is that process: it is never marked, nor below itself. What the engine does not run (``git push``, ``gh``,
``curl``) never comes here.

What is meant to outlive a lot, a stack it brought up (brain.stacks, brain.xerj), is started without the marker
(brain.proctree.outlives), so that no service is taken for a night's session. Standard library only.
"""

from __future__ import annotations

import os
from pathlib import Path

VAR, VALUE = "BRAIN_AGENT_SESSION", "night"
the_run = False   # this very process runs the night (brain.nightqueue.run): never told from a command line, which
# a session writes


def environment(env=None) -> dict:
    """``env`` (this process's by default) for a night's session."""
    return {**(os.environ if env is None else env), VAR: VALUE}


def refusal(what: str, env=None) -> str:
    """Why ``what`` does not run here ('' when it may): this process is a night's session's."""
    why = f"{VAR}={VALUE} is set" if (os.environ if env is None else env).get(VAR) == VALUE else \
        "it runs under the night's run" if _below_the_run() else ""
    return (f"{what}: refused in a night's session ({why}): the night's own gate merges, and the owner answers in the "
            "morning. In a terminal that is no night's session, open a new one") if why else ""


def _below_the_run() -> bool:
    if the_run:   # its launcher (a venv's brain.exe) has its command line
        return False
    from . import filelock, nightqueue, proctree
    above = proctree.ancestors(os.getpid())
    holder = filelock.Lock(nightqueue.RUN_LOCK, 0).holder()
    pid = holder.get("pid")
    if pid in above:
        then, now = str(holder.get("pstart") or ""), filelock.proc_start(pid)
        same = then == now if then and now else holder.get("host") == filelock.host()   # no start read: its host's word
        if same:
            return True
    return any(_is_run(_command(p)) for p in above)


def _is_run(argv: list[str]) -> bool:
    """``argv`` is the engine's own process, ``brain night run --apply``: ``brain`` itself, or a Python whose script or
    module it is. Not a shell, a terminal or a session that names it: that one may outlive the night."""
    def stem(word: str) -> str:
        return Path(word.replace("\\", "/")).stem.lower()
    rest = list(argv)
    if rest and stem(rest[0]).startswith("python"):
        rest = rest[1:]
        while rest and rest[0].startswith("-") and rest[0] != "-m":
            rest = rest[2 if rest[0] in ("-X", "-W") else 1:]
        rest = rest[1:] if rest[:1] == ["-m"] else rest
    return bool(rest) and stem(rest[0]) == "brain" and "--apply" in rest and \
        any(rest[i:i + 2] == ["night", "run"] for i in range(1, len(rest)))


def _command(pid: int) -> list[str]:
    """The words of a process's command line; [] when it cannot be read."""
    if os.name == "nt":
        return _windows_command(pid)
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "replace").split("\0")[:-1]
    except OSError:
        return []


def _windows_command(pid: int) -> list[str]:
    import ctypes
    from ctypes import wintypes as w
    k32, ntdll, shell = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll"), ctypes.WinDLL("shell32")
    k32.OpenProcess.restype, k32.OpenProcess.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]
    k32.CloseHandle.argtypes, k32.LocalFree.argtypes = [w.HANDLE], [ctypes.c_void_p]
    ntdll.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.c_void_p]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(w.LPWSTR)
    shell.CommandLineToArgvW.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_int)]

    class Text(ctypes.Structure):   # UNICODE_STRING: its characters follow it in the buffer
        _fields_ = [("length", w.USHORT), ("room", w.USHORT), ("chars", ctypes.c_void_p)]
    handle = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return []
    buf = ctypes.create_string_buffer(0x10000 + ctypes.sizeof(Text))
    try:   # 60: ProcessCommandLineInformation (Windows 8.1 and later)
        if ntdll.NtQueryInformationProcess(handle, 60, buf, len(buf), None) != 0:
            return []
    finally:
        k32.CloseHandle(handle)
    text = Text.from_buffer(buf)
    if not text.length:   # CommandLineToArgvW would give this process's own program
        return []
    n = ctypes.c_int(0)
    words = shell.CommandLineToArgvW(ctypes.wstring_at(text.chars, text.length // 2), ctypes.byref(n))
    if not words:
        return []
    try:
        return [words[i] for i in range(n.value)]
    finally:
        k32.LocalFree(words)
