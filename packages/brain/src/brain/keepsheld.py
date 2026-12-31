"""Who holds a folder on Windows, which has no ``/proc`` (wi-brain-tidy-residues).

:func:`busy` opens each entry of the folder for deletion and closes it at once: nothing is deleted nor changed, and Windows
refuses the open while a process stands in a folder there, holds a file open without sharing its deletion, or runs a
program from it, the very cases a removal fails on part-way. The Restart Manager then names the process, for a file:
it knows no folder, so a shell that stands in one is said without a name.
"""

from __future__ import annotations

import os

WINDOWS = os.name == "nt"
DELETE, WRITE = 0x10000, 0x2
PROGRAMS = (".exe", ".dll", ".pyd", ".node")   # one that runs refuses a write alone, not the open for deletion
FREE = (0, 2, 3, 5)   # open, gone meanwhile (file, path), a right that is missing: no process holds it


def busy(folder: str) -> str:
    """Why ``folder`` cannot be removed now: what in it a process holds, and which; '' when none does, and elsewhere than
    on Windows, where the process table answers (brain.tempsweep.holds). Links are not followed."""
    if not WINDOWS:
        return ""
    stack = [os.path.abspath(folder)]
    while stack:
        d = stack.pop()
        if _held(d, DELETE):
            return f"a process stands in {d}, which Windows does not name"
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:
                deep = _folder(e)
            except OSError:
                continue
            if deep:
                stack.append(e.path)
            elif _held(e.path, DELETE) or e.name.lower().endswith(PROGRAMS) and _runs(e.path):
                return f"{e.path} is open{_named(e.path)}"
    return ""


def _folder(e: os.DirEntry) -> bool:
    """A folder that is no junction or other link."""
    return e.is_dir(follow_symlinks=False) and not getattr(e.stat(follow_symlinks=False), "st_reparse_tag", 0)


def _runs(path: str) -> bool:
    """Whether a process runs the program ``path``; of a read-only one, which refuses a write as such, the Restart
    Manager is asked."""
    return _held(path, DELETE | WRITE) or not os.access(path, os.W_OK) and bool(_named(path))


def _held(path: str, access: int) -> bool:
    """Whether Windows refuses to open ``path`` for ``access`` since a process holds it; an answer that tells neither is
    yes."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE)
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    # shared with every other use; an existing entry, a folder too, a link itself
    h = k32.CreateFileW(_long(path), access, 7, None, 3, 0x02200000, None)
    if h != wintypes.HANDLE(-1).value:
        k32.CloseHandle(h)
        return False
    return ctypes.get_last_error() not in FREE


def _long(path: str) -> str:
    """``path`` in the form that has no limit of 260 characters."""
    if path.startswith("\\\\?\\"):
        return path
    return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path


def _named(path: str) -> str:
    """`` in process <pid> (<its name>)`` for each process the Restart Manager knows on the file ``path``, '' when it
    names none."""
    try:
        found = _restart_manager(path)
    except (OSError, AttributeError, ValueError):
        return ""
    return " in " + ", ".join(f"process {pid} ({name})" for pid, name in found[:3]) if found else ""


def _restart_manager(path: str) -> list[tuple[int, str]]:
    import ctypes
    from ctypes import wintypes

    class Process(ctypes.Structure):   # RM_PROCESS_INFO
        _fields_ = [("pid", wintypes.DWORD), ("started", wintypes.FILETIME), ("name", wintypes.WCHAR * 256),
                    ("service", wintypes.WCHAR * 64), ("kind", ctypes.c_int), ("status", wintypes.ULONG),
                    ("session", wintypes.DWORD), ("restartable", wintypes.BOOL)]
    rm = ctypes.WinDLL("rstrtmgr")
    session, key = wintypes.DWORD(), ctypes.create_unicode_buffer(33)
    if rm.RmStartSession(ctypes.byref(session), 0, key):
        return []
    try:
        if rm.RmRegisterResources(session, 1, (wintypes.LPCWSTR * 1)(path), 0, None, 0, None):
            return []
        need, count, why = wintypes.UINT(), wintypes.UINT(16), wintypes.DWORD()
        rows = (Process * 16)()
        if rm.RmGetList(session, ctypes.byref(need), ctypes.byref(count), rows, ctypes.byref(why)):
            return []
        return [(r.pid, r.name) for r in rows[:count.value]]
    finally:
        rm.RmEndSession(session)
