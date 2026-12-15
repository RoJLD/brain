"""The space a finished session leaves in the temp folders, swept at zero token (wi-brain-auto-cleanup-on-merge).

Three kinds of folders, each removed whole when nothing still uses it:

- a Claude Code session's temp folder, ``<temp root>/<slug>/<session id>`` (its scratchpad, its tasks' outputs), the
  temp root being ``$CLAUDE_CODE_TMPDIR/claude-<uid>``, else ``<tempdir>/claude-<uid>``; only a folder
  named by a session id (a UUID) under a slug folder is ever looked at;
- a lot's copy under ``~/.cache/brain-tmp/<lot>`` (the TMPDIR a lot's brief gives it);
- a pytest run left in the shared temp folder, ``/tmp/pytest-of-<user>/pytest-<n>`` (wi-brain-pytest-basetemp): pytest
  keeps its last three runs, but a killed run keeps its lock and stays for days; one held ~300 000 files of a RAM
  tmpfs. A run whose ``.lock`` names a live process stays. :func:`pytest_temproot` keeps new runs out of ``/tmp``:
  ``brain test`` and the engine suite's conftest point pytest's temp root at ``~/.cache/brain-tmp/pytest``, whose
  runs are judged one by one the same way (never swept whole as a lot copy).

A folder stays while a process holds it (:func:`holds`: its command line names it or its session id, as the app
starts a session's process with ``--session-id=<id>``, whether idle or not; its environment names its session id
(``CLAUDE_CODE_SESSION_ID``: an open session's processes, its MCP servers, however long it has been idle); its working
folder, an open file or its TMPDIR lies in it), while the desktop app says its session is open, or while it is
recent: something in it was written in the last IDLE_HOURS, unless its session's folder is gone (the worktree
removed: the transcript's ``cwd``). Without a process table (no ``/proc``) nothing is swept: who holds a folder
cannot be told. Never a symbolic link followed, never a folder outside the three roots.

``brain tidy`` lists the three kinds and ``--apply`` removes them; ``brain close --write`` sweeps the PR's own: the
session folders of the worktrees it removed with no idle rule, and its lot's copy only once no worktree of the PR's
head stays and by the idle rule (the lot may still work in another repo's worktree). No scheduled pass runs it: that is the
owner's to decide. :func:`warnings` is brain doctor's line on a temp filesystem filling up or a full swap.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

IDLE_HOURS = 48
SKEW_S = 3600          # a modification time later than now by more than this is not trusted (a future-dated file)
FULL_PCT = 70          # brain doctor warns past this share of a temp filesystem's space or inodes
SWAP_FULL_PCT = 95     # ... and when this share of the swap is in use
SESSION_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
PROC = "/proc"
PYTEST_RUN = re.compile(r"^pytest-[0-9]+$")   # pytest's numbered run folder; never pytest-current, its link
SHARED_TEMPS = ("/tmp", "/var/tmp")           # the system's shared temp folders (a RAM tmpfs on some machines)
PYTEST_LOT = "pytest"                         # the lot copy pytest's temp root goes to instead of a shared one
PYTEST_TEMPS: tuple[str, ...] | None = None   # where pytest-of-<user> is looked for; None: the system's
SESSION_ENV = (b"CLAUDE_CODE_SESSION_ID", b"CLAUDE_SESSION_ID")   # brain.sessions.SESSION_ENV: the transcript's id


def slug(path) -> str:
    """Claude Code's folder name for a working folder: every character but a letter or a digit made a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(str(path)))


def temp_roots() -> list[Path]:
    """The Claude Code temp roots that exist on this machine, each once: under ``$CLAUDE_CODE_TMPDIR`` alone when it is
    set (Claude Code then writes there, not in the system's temp folder)."""
    uid = f"claude-{os.getuid()}" if hasattr(os, "getuid") else "claude"
    env = os.environ.get("CLAUDE_CODE_TMPDIR")
    # never the variable's folder itself: it is often a shared /tmp, whose other folders are not Claude Code's
    cands = [Path(env) / uid] if env else [Path(tempfile.gettempdir()) / uid, Path("/tmp") / uid]
    out, seen = [], set()
    for c in cands:
        key = os.path.normcase(os.path.realpath(c))
        if key not in seen and c.is_dir() and not c.is_symlink():
            seen.add(key)
            out.append(c)
    return out


def lot_root() -> Path:
    """``~/.cache/brain-tmp`` (``$XDG_CACHE_HOME/brain-tmp`` when it is set): the lots' TMPDIR copies."""
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "brain-tmp"


def pytest_temproot() -> Path | None:
    """The temp root pytest's runs should take (``PYTEST_DEBUG_TEMPROOT``: pytest keeps its numbering, its locks and
    its last three runs there), made: ``<lot root>/pytest`` when pytest would otherwise write in a shared system temp
    folder (no TMPDIR, or TMPDIR=/tmp); None when its default is already a folder of its own (TMPDIR names a lot's
    copy, or the platform's per-user temp folder: Windows, macOS). Not ``--basetemp``: pytest empties that folder at
    each start, and two runs given the same one would delete each other's files."""
    shared = {os.path.normcase(os.path.realpath(t)) for t in SHARED_TEMPS}
    if os.path.normcase(os.path.realpath(tempfile.gettempdir())) not in shared:
        return None
    d = lot_root() / PYTEST_LOT
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None   # pytest's own default then: a test run is never refused for its temp folder
    return d


def pytest_env(env, args: list[str] | None = None) -> dict:
    """A copy of ``env`` with ``PYTEST_DEBUG_TEMPROOT`` at :func:`pytest_temproot` for a pytest run (every
    one the engine starts: brain test, brain coverage, brain merge-ready --test, brain release verify, brain ship),
    unless the run chose its own: ``--basetemp`` among ``args``, ``PYTEST_DEBUG_TEMPROOT`` or the brain suite's
    ``BRAIN_TEST_ROOT`` (its conftest's) set."""
    out = dict(env)
    if env.get("PYTEST_DEBUG_TEMPROOT") or env.get("BRAIN_TEST_ROOT", "").strip() \
            or any(a == "--basetemp" or a.startswith("--basetemp=") for a in args or ()):
        return out
    root = pytest_temproot()
    if root is not None:
        out["PYTEST_DEBUG_TEMPROOT"] = str(root)
    return out


def pytest_roots() -> list[Path]:
    """The ``pytest-of-<user>`` folders of the system's temp folders (:data:`PYTEST_TEMPS`) and of
    ``<lot root>/pytest`` (:func:`pytest_temproot`'s, its runs judged one by one rather than swept as a lot copy),
    each once; one inside another lot's copy is left to that copy's sweep."""
    try:
        import getpass
        user = re.sub(r"[\\/]", "", getpass.getuser()) or "unknown"   # pytest's own name for the folder
    except (ImportError, KeyError, OSError):
        user = "unknown"
    if PYTEST_TEMPS is not None:
        temps = PYTEST_TEMPS
    elif os.environ.get("PYTEST_CURRENT_TEST"):   # a test (or its child brain tidy) never sweeps the machine's runs
        temps = ()
    else:
        temps = (tempfile.gettempdir(), "/tmp")
    lots = os.path.normcase(os.path.realpath(lot_root()))
    own = os.path.normcase(os.path.realpath(lot_root() / PYTEST_LOT / f"pytest-of-{user}"))
    out, seen = [], set()
    for t in (*temps, str(lot_root() / PYTEST_LOT)):
        c = Path(t) / f"pytest-of-{user}"
        key = os.path.normcase(os.path.realpath(c))
        if key in seen or (key.startswith(lots + os.sep) and key != own) or c.is_symlink() or not c.is_dir():
            continue
        seen.add(key)
        out.append(c)
    return out


def pytest_lock(run: str) -> int:
    """The pid pytest wrote in a run's ``.lock`` (it removes the file when the run ends), 0 when none or unreadable."""
    try:
        with open(os.path.join(run, ".lock"), encoding="utf-8", errors="replace") as f:
            text = f.read(32).strip()
    except OSError:
        return 0
    return int(text) if text.isdigit() else 0


# --- who holds a folder ------------------------------------------------------------------------------------------

@dataclass
class Holds:
    readable: bool = False                            # a process table was read
    paths: list[tuple[str, int]] = field(default_factory=list)   # (a folder or file a process uses, its pid)
    args: list[tuple[str, int]] = field(default_factory=list)    # (a process's command line, its pid)
    sessions: list[tuple[str, int]] = field(default_factory=list)   # (the session id its environment names, its pid)

    def holder(self, folder) -> int:
        """The pid of a process holding ``folder``, 0 when none."""
        forms = {os.path.normcase(os.path.abspath(str(folder))).rstrip("\\/"),
                 os.path.normcase(os.path.realpath(str(folder))).rstrip("\\/")}   # /proc's links are resolved
        name = os.path.basename(os.path.abspath(str(folder)))
        for p, pid in self.paths:
            q = os.path.normcase(p)
            if any(q == f or q.startswith(f + os.sep) for f in forms):
                return pid
        if SESSION_ID.match(name):   # an open session, idle or not: a process of it names its id in its environment
            pid = next((pid for sid, pid in self.sessions if sid == name), 0)
            if pid:
                return pid
        for text, pid in self.args:
            if pid == os.getpid():   # brain's own command line (a path given to it) holds nothing; its cwd, TMPDIR do
                continue
            if any(f in os.path.normcase(text) for f in forms) or (SESSION_ID.match(name) and name in text):
                return pid
        return 0

    def alive(self, pid: int) -> bool:
        """Whether a process of that pid is in the table read (0: none)."""
        return bool(pid) and any(p == pid for _, p in self.args)


def holds(proc: str = PROC) -> Holds:
    """What this user's processes hold, read from ``/proc``: each one's command line, working folder, open files,
    TMPDIR and the session id its environment names (SESSION_ENV: Claude Code gives it to the processes it starts, its
    MCP servers among them, which live as long as the session, idle or not). Empty, ``readable`` False, where there
    is no such table (Windows, macOS)."""
    h = Holds()
    try:
        pids = [e for e in os.listdir(proc) if e.isdigit()]
    except OSError:
        return h
    h.readable = True
    for p in pids:
        pid, base = int(p), os.path.join(proc, p)
        try:
            with open(os.path.join(base, "cmdline"), "rb") as f:
                h.args.append((f.read().replace(b"\0", b" ").decode("utf-8", "replace"), pid))
        except OSError:
            continue
        for link in ("cwd", *(os.path.join("fd", x) for x in _list(os.path.join(base, "fd")))):
            try:
                h.paths.append((os.readlink(os.path.join(base, link)), pid))
            except OSError:
                pass
        try:
            with open(os.path.join(base, "environ"), "rb") as f:
                for kv in f.read().split(b"\0"):
                    key, _, value = kv.partition(b"=")
                    if key == b"TMPDIR":
                        h.paths.append((value.decode("utf-8", "replace"), pid))
                    elif key in SESSION_ENV and value:
                        h.sessions.append((value.decode("utf-8", "replace").strip().lower(), pid))
        except OSError:
            pass
    return h


def _list(d: str) -> list[str]:
    try:
        return os.listdir(d)
    except OSError:
        return []


# --- the plan ----------------------------------------------------------------------------------------------------

@dataclass
class Sweep:
    kind: str        # session, lot, pytest
    target: str
    remove: bool
    why: str
    bytes: int = 0


def _walk(path: str, now: float) -> tuple[float, int, int]:
    """(the newest modification time under ``path``, its own included, a time later than ``now`` + SKEW_S left out;
    the bytes of its files; how many times were left out), links not followed. A file dated in the future (an archive
    unpacked with its dates, a clock that jumped) would otherwise keep its folder « written 0 h ago » for ever."""
    newest, size, future, stack = 0.0, 0, 0, [path]

    def seen(t: float) -> float:
        nonlocal future
        if t > now + SKEW_S:
            future += 1
            return newest
        return max(newest, t)
    while stack:
        d = stack.pop()
        try:
            newest = seen(os.lstat(d).st_mtime)
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            newest = seen(st.st_mtime)
            if e.is_dir(follow_symlinks=False):
                stack.append(e.path)
            else:
                size += st.st_size
    return newest, size, future


def session_cwd(slug_name: str, sid: str) -> str:
    """The working folder a session's transcript names (its first lines' ``cwd``), '' when unknown."""
    from .paths import projects_dir
    try:
        with open(projects_dir() / slug_name / f"{sid}.jsonl", encoding="utf-8", errors="replace") as f:
            for _, line in zip(range(50), f):
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and isinstance(rec.get("cwd"), str) and rec["cwd"]:
                    return rec["cwd"]
    except OSError:
        pass
    return ""


def _app_live(sid: str, state) -> str:
    """The desktop app's session open on the Claude Code session ``sid``, '' when none (or no app here)."""
    host = state.cli.get(sid) if state else None
    return host if host and host in state.sessions and not state.sessions[host]["archived"] else ""


def _ago(seconds: float) -> str:
    h = seconds / 3600
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} days"


def _judge(kind: str, path: str, h: Holds, now: float, idle: bool, gone: str = "", live: str = "") -> Sweep:
    if os.path.islink(path):
        return Sweep(kind, path, False, "a symbolic link, never followed")
    if not h.readable:
        return Sweep(kind, path, False, "no process table here: who holds it cannot be told")
    pid = h.holder(path)
    if pid:
        return Sweep(kind, path, False, f"held by process {pid}")
    if live:
        return Sweep(kind, path, False, f"session {live} is open")
    newest, size, future = _walk(path, now)
    later = f" ({future} time(s) dated in the future ignored)" if future else ""
    if gone:
        return Sweep(kind, path, True, f"its session's folder is gone ({gone}), no process holds it{later}", size)
    if idle and newest and now - newest < IDLE_HOURS * 3600:
        return Sweep(kind, path, False, f"written {_ago(now - newest)} ago{later}")
    why = f"idle {_ago(now - newest) if newest else 'for long'}" if idle else "its PR merged"
    return Sweep(kind, path, True, f"{why}, no process holds it{later}", size)


def plan(*, now: float | None = None, h: Holds | None = None, state=None, slugs: set[str] | None = None,
         lots: set[str] | None = None, idle: bool = True) -> list[Sweep]:
    """The session temp folders, lot copies and pytest runs, each judged. ``slugs`` and ``lots`` narrow the plan to
    those names, pytest runs left out (brain close: the PR's own); ``idle`` False drops the IDLE_HOURS rule (the PR's
    merge says its work ended)."""
    now = time.time() if now is None else now
    h = holds() if h is None else h
    out: list[Sweep] = []
    for s, sid, path in session_folders(slugs):
        cwd = session_cwd(s, sid)
        gone = cwd if cwd and not os.path.isdir(cwd) else ""
        out.append(_judge("session", path, h, now, idle, gone, _app_live(sid, state)))
    base = str(lot_root())
    for name in sorted(_list(base)) if lots is None or lots else []:
        path = os.path.join(base, name)
        if (lots is None or name in lots) and name != PYTEST_LOT and os.path.isdir(path):
            out.append(_judge("lot", path, h, now, idle))
    if slugs is None and lots is None:   # brain tidy's whole plan; a PR's own (brain close) has no pytest run
        out += pytest_runs(h, now)
    return out


def pytest_runs(h: Holds, now: float) -> list[Sweep]:
    """The pytest runs left in the shared temp folders, each judged: one whose lock names a live process stays
    (pytest's own cleanup spares it too), the others as the other kinds are, the idle rule included."""
    out = []
    for r in pytest_roots():
        for name in sorted(_list(str(r))):
            path = os.path.join(str(r), name)
            if not PYTEST_RUN.match(name) or os.path.islink(path) or not os.path.isdir(path):
                continue
            pid = pytest_lock(path)
            if h.readable and h.alive(pid):
                out.append(Sweep("pytest", path, False, f"a live pytest run (process {pid})"))
            else:
                out.append(_judge("pytest", path, h, now, True))
    return out


def session_folders(slugs: set[str] | None = None) -> list[tuple[str, str, str]]:
    """(slug, session id, folder) of each session temp folder under the temp roots (``slugs``: those slugs only); a
    slug folder that is a symbolic link is not entered, an entry not named by a session id not listed."""
    out = []
    for root in temp_roots():
        for s in sorted(_list(str(root))):
            sdir = os.path.join(str(root), s)
            if (slugs is None or s in slugs) and not os.path.islink(sdir) and os.path.isdir(sdir):
                out += [(s, sid, os.path.join(sdir, sid)) for sid in sorted(_list(sdir))
                        if SESSION_ID.match(sid) and os.path.isdir(os.path.join(sdir, sid))]
    return out


def lot_names(branch: str) -> set[str]:
    """The lot copies a PR's head branch may have used: its last part, without the app's -<hex> suffix and without a
    leading ``brain-`` (claude/brain-auto-cleanup -> brain-auto-cleanup, auto-cleanup)."""
    tail = branch.rsplit("/", 1)[-1]
    names = {tail, re.sub(r"-(?=[0-9a-f]*[0-9])[0-9a-f]{6}$", "", tail)}   # a digit in it: never -decade, -facade
    return {n for x in names for n in (x, x.removeprefix("brain-")) if n}


# --- doing it ----------------------------------------------------------------------------------------------------

def apply(sweeps: list[Sweep], h: Holds | None = None) -> list[str]:
    """Remove each folder the plan marks, after checking again that no process holds it. One line each; an emptied
    slug folder goes too."""
    lines: list[str] = []
    h = holds() if h is None else h
    for s in sweeps:
        if not s.remove:
            continue
        pid = h.holder(s.target)
        if not pid and s.kind == "pytest" and h.alive(pytest_lock(s.target)):
            pid = pytest_lock(s.target)   # its lock's process alive by now: kept, as the plan would have
        if pid or os.path.islink(s.target):
            lines.append(f"kept {s.target}: " + (f"held by process {pid}" if pid else "a symbolic link"))
            continue
        try:
            shutil.rmtree(s.target)
        except OSError as exc:
            lines.append(f"failed: remove {s.target}: {exc}")
            continue
        lines.append(f"removed {s.kind} temp folder {s.target} ({s.bytes / 1e6:.0f} MB)")
        parent = os.path.dirname(s.target)
        if s.kind == "session" and not _list(parent):
            try:
                os.rmdir(parent)
            except OSError:
                pass
    return lines


def _reason(why: str) -> str:
    """A kept folder's reason, grouped: the many live ones are counted, not listed."""
    if why.startswith("written"):
        return f"written in the last {IDLE_HOURS} h"
    if why.startswith("held by process"):
        return "held by a process"
    if why.startswith("a live pytest run"):
        return "a live pytest run"
    if why.startswith("session "):
        return "its session is open in the app"
    return why


def render(sweeps: list[Sweep]) -> list[str]:
    gone = [s for s in sweeps if s.remove]
    mb = sum(s.bytes for s in gone) / 1e6
    out = [f"== temp folders: {len(sweeps)} session folder(s), lot copies and pytest runs, {len(gone)} to remove "
           f"({mb:.0f} MB)"]
    out += [f"  remove {Path(s.target).as_posix()}: {s.why}" for s in gone]
    kept: dict[str, int] = {}
    for s in sweeps:
        if not s.remove:
            kept[_reason(s.why)] = kept.get(_reason(s.why), 0) + 1
    out += [f"  keep   {n}: {why}" for why, n in sorted(kept.items())]
    return out


# --- brain doctor ------------------------------------------------------------------------------------------------

def warnings(roots: list[Path] | None = None, meminfo: str = "/proc/meminfo") -> list[str]:
    """brain doctor's warnings: a temp root's filesystem past FULL_PCT of its space or inodes (the temp folders of a
    day of lots filled a 23 GB tmpfs and froze them), a swap past SWAP_FULL_PCT. Never raises."""
    out, seen = [], set()
    for r in (temp_roots() or [Path(tempfile.gettempdir())]) if roots is None else roots:
        try:
            dev = os.stat(r).st_dev
            space, inodes = _used(r)
        except OSError:
            continue
        if dev in seen:
            continue
        seen.add(dev)
        full = [f"{space:.0f} % of its space" if space > FULL_PCT else "",
                f"{inodes:.0f} % of its inodes" if inodes > FULL_PCT else ""]
        if any(full):
            out.append(f"temp: {Path(r).as_posix()}'s filesystem uses {' and '.join(x for x in full if x)}: "
                       f"brain tidy lists the idle session folders, lot copies and pytest runs, --apply removes them")
    return out + _swap(meminfo)


def _used(path) -> tuple[float, float]:
    """(the share of its filesystem's space in use, of its inodes) in %; inodes 0 where statvfs is not offered."""
    if not hasattr(os, "statvfs"):
        u = shutil.disk_usage(path)
        return (100 * u.used / u.total if u.total else 0.0), 0.0
    st = os.statvfs(path)
    return (100 * (st.f_blocks - st.f_bfree) / st.f_blocks if st.f_blocks else 0.0,
            100 * (st.f_files - st.f_ffree) / st.f_files if st.f_files else 0.0)


def _swap(meminfo: str) -> list[str]:
    """The swap's warning past SWAP_FULL_PCT in use, read from ``/proc/meminfo``; none without it or without swap."""
    try:
        with open(meminfo, encoding="utf-8") as f:
            mem = {k.strip(): v.split()[0] for k, _, v in (line.partition(":") for line in f) if v.strip()}
        total, free = int(mem.get("SwapTotal", 0)), int(mem.get("SwapFree", 0))
    except (OSError, ValueError):
        return []
    used = 100 * (total - free) / total if total else 0
    return [f"swap: {used:.0f} % of {total / 2**20:.1f} GiB in use: memory is short (a temp filesystem in RAM counts "
            "against it)"] if used >= SWAP_FULL_PCT else []
