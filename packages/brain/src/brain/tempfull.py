"""A filling filesystem, said to the session by its hooks at zero token (wi-brain-temp-full-alert).

/tmp or the home disk past 70 % of its space or inodes stopped every session of a machine one day, its warning known to
``brain doctor`` alone. :func:`notice` says it at the session's start (brain.stacks.hook_main) and after a tool call
(brain.budget.hook_main, whenever it runs: LOOK_S at most between two while tools are called), once per session, then
again when the next of LEVELS is passed. A stat per filesystem, no process; standard library only.

What a session was told is ``<BRAIN_HOME>/announce/<session>.temp``, a level per filesystem: the hooks' own file, no
contract, pruned by brain.midsession. Tool calls made at the same moment may each say it: said twice, never lost.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

LEVELS = (70, 85, 95)   # %: a session is told at the first, and again as each next one is passed
FULL_PCT = LEVELS[0]    # brain doctor warns past it too (brain.tempsweep.warnings)
LEVEL_SLACK = 5         # a level is left only this far below it: a use that wavers is said once
LOOK_S = 600            # the tool hook looks again this often at the latest
HOOK_ROOTS: tuple[str, ...] | None = None   # the filesystems looked at; None: /tmp's, the temp folder's, home's


def used(path) -> tuple[float, float]:
    """(the share of its filesystem's space in use, of its inodes) in %, as ``df`` counts them: what a user may still
    write, the blocks kept for root left out, else a full disk would read 95 %; inodes 0 where statvfs is not
    offered."""
    if not hasattr(os, "statvfs"):
        u = shutil.disk_usage(path)
        return (100 * u.used / u.total if u.total else 0.0), 0.0
    st = os.statvfs(path)
    taken = st.f_blocks - st.f_bfree
    return (100 * taken / (taken + st.f_bavail) if taken + st.f_bavail else 0.0,
            100 * (st.f_files - st.f_ffree) / st.f_files if st.f_files else 0.0)


def filesystems(roots) -> list[tuple[str, float, float]]:
    """(the root, the share of its space in use, of its inodes) of each filesystem ``roots`` lie on, once each; one that
    cannot be read is left out."""
    out, seen = [], set()
    for r in roots:
        try:
            dev = os.stat(r).st_dev
            if dev in seen:
                continue
            space, inodes = used(r)
        except OSError:
            continue
        seen.add(dev)
        out.append((Path(r).as_posix(), space, inodes))
    return out


def says(root: str, space: float, inodes: float) -> str:
    full = [f"{space:.0f} % of its space" if space > FULL_PCT else "",
            f"{inodes:.0f} % of its inodes" if inodes > FULL_PCT else ""]
    return f"{root}'s filesystem uses {' and '.join(x for x in full if x)}"


def hook_roots() -> list[Path]:
    """/tmp, the system's temp folder, the home folder. None under pytest, whose tests set HOOK_ROOTS: the machine's own
    disks never reach a test."""
    if HOOK_ROOTS is not None:
        return [Path(r) for r in HOOK_ROOTS]
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return []
    out = [Path("/tmp")] if os.name != "nt" else []
    out.append(Path(tempfile.gettempdir()))
    try:
        out.append(Path.home())
    except RuntimeError:   # no home folder known
        pass
    return out


def _judge(sid: str) -> tuple[list[str], dict[str, int], dict[str, int]]:
    """(the lines due, what the session was told, what it will have been told)."""
    known = _said(sid)
    told, lines = dict(known), []
    for root, space, inodes in filesystems(hook_roots()):
        top, was = max(space, inodes), known.get(root, 0)
        level = max((x for x in LEVELS if top > x), default=0)
        if level > was:
            lines.append(f"{says(root, space, inodes)}: once it is full, every session's commands stop. brain tidy "
                         "lists the finished worktrees and the temp folders no one uses, --apply removes them; remove "
                         "your own copies once done with them.")
        if level > was or was and top <= was - LEVEL_SLACK:
            told[root] = level
    return lines, known, told


def due(sid: str) -> bool:
    """Whether :func:`notice` has something to say to the session: a subagent's call, which is not told, leaves it to
    the main thread's next one (brain.budget.hook_main)."""
    return bool(_judge(sid)[0])


def notice(sid: str, *, start: bool = False) -> str:
    """The lines for the session, '' when none. What cannot be remembered is said at a start (one moment) and at the
    last of LEVELS (the disk that holds the memory may be the full one); else not, or each call would say it."""
    lines, known, told = _judge(sid)
    if told != known and not _remember(sid, told) and not start and max(told.values()) < LEVELS[-1]:
        return ""
    return "\n".join(lines)


def _file(sid: str) -> Path | None:
    from . import midsession
    return midsession.state_dir() / f"{sid}{midsession.TEMP_SAID}" if midsession._SID_RE.match(sid or "") else None


def _said(sid: str) -> dict[str, int]:
    """{a filesystem's root: the level the session was last told}, {} when none (or a file that does not read)."""
    f = _file(sid)
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f else {}
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if type(v) is int} if isinstance(data, dict) else {}


def _remember(sid: str, told: dict[str, int]) -> bool:
    """Written whole or not at all: a disk that fills keeps what was said before."""
    from .stateio import write_atomic
    f = _file(sid)
    if f is None:
        return False
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(f, json.dumps(told, sort_keys=True) + "\n")
    except OSError:
        return False
    return True
