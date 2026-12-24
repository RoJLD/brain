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

A live session with no child process (a plain ``claude``) is known by Claude Code's own record of its running
processes, ``<config>/sessions/<pid>.json`` (``sessionId``, ``cwd``), while that pid runs; a Claude Code process
without a record keeps every session folder of the folder it was started in (wi-brain-tidy-live-scratchpad).

A session's folder or a lot's copy also stays, named, when it holds what nothing rebuilds (:func:`is_data`: a
``.env``, a database) or a registered git worktree (:func:`registered`: git removes those, by brain tidy's rules), and
:func:`apply` looks at both, and at what was written, again before it removes. pytest's runs are its tests' own files.

A review's copies and mutants go under ``~/.cache/brain-tmp/review-<pr>`` (:func:`review_dir`), which ``brain review
stamp --pr`` sweeps at once, with no idle rule (:func:`sweep_review`; docs/review.md); one never stamped is a lot's
copy as any other.

``brain tidy`` lists the three kinds and ``--apply`` removes them (each hour once the owner installed the schedule:
README.md, « The temp folders »); ``brain close --write`` sweeps the PR's own: the session folders of the worktrees
it removed with no idle rule, and its lot's copy only once no worktree of the PR's head stays and by the idle rule (the
lot may still work in another repo's worktree). :func:`warnings` is brain doctor's line on a filesystem filling up or a
full swap; :func:`notice` says the first to a session, from its hooks, once and again when its level rises.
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
# Claude Code's own process, by one of its command line's first two words: claude, .../claude/versions/2.1.3, the
# desktop app's .../ccd-cli/<version>, node .../claude-code/cli.js
CLAUDE = re.compile(r"(?:^|[\\/])(?:claude|claude-code|ccd-cli)(?:\.exe)?(?:$|[\\/])", re.IGNORECASE)
SLUG_MAX = 200         # past it Claude Code cuts a slug and adds a hash: the start alone is compared
# what nothing rebuilds, by name: an environment file (its published example aside), a database
DATA = re.compile(r"^(?:\.env(?:rc|\..+)?|.+\.(?:db|db3|sqlite|sqlite3|duckdb|mdb|kdbx))$", re.IGNORECASE)
NOT_DATA = re.compile(r"^(?:\.env\.(?:example|sample|template|dist)|thumbs\.db)$", re.IGNORECASE)
# folders a tool fills and fills again, its databases included (mypy's cache.db)
TOOL_CACHES = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis", "htmlcov"})
LEVELS = (FULL_PCT, 85, 95)   # a session is told again when a filesystem passes the next one
LEVEL_SLACK = 5        # ... and a level is left only this far below it: a use that wavers is said once
LOOK_S = 600           # the tool hook looks again this often at the latest
HOOK_ROOTS: tuple[str, ...] | None = None     # the filesystems notice looks at; None: /tmp's, the temp root's, home's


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
    slugs: list[tuple[str, int]] = field(default_factory=list)   # (the slug a Claude Code of no known id runs in, pid)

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
            # a Claude Code process whose session is not known may be this one: in doubt, its folder stays
            within = os.path.basename(os.path.dirname(os.path.abspath(str(folder))))
            pid = next((pid for s, pid in self.slugs
                        if s == within or len(s) > SLUG_MAX and within.startswith(s[:SLUG_MAX])), 0)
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
    MCP servers among them, which live as long as the session, idle or not), and the session each Claude Code process
    runs, by its own record (:func:`_recorded`), else by the folder it was started in. Empty, ``readable`` False,
    where there is no such table (Windows, macOS)."""
    h = Holds()
    try:
        pids = [e for e in os.listdir(proc) if e.isdigit()]
    except OSError:
        return h
    h.readable = True
    recorded = _recorded()
    for p in pids:
        pid, base = int(p), os.path.join(proc, p)
        try:
            with open(os.path.join(base, "cmdline"), "rb") as f:
                words = f.read().decode("utf-8", "replace").rstrip("\0").split("\0")
        except OSError:
            continue
        h.args.append((" ".join(words), pid))
        started = []   # where the process runs and was started: a Claude Code's slug
        for link in ("cwd", *(os.path.join("fd", x) for x in _list(os.path.join(base, "fd")))):
            try:
                target = os.readlink(os.path.join(base, link))
            except OSError:
                continue
            h.paths.append((target, pid))
            if link == "cwd":
                started.append(target.removesuffix(" (deleted)"))
        try:
            with open(os.path.join(base, "environ"), "rb") as f:
                for kv in f.read().split(b"\0"):
                    key, _, value = kv.partition(b"=")
                    if key == b"TMPDIR":
                        h.paths.append((value.decode("utf-8", "replace"), pid))
                    elif key == b"PWD" and value:
                        started.append(value.decode("utf-8", "replace"))
                    elif key in SESSION_ENV and value:
                        h.sessions.append((value.decode("utf-8", "replace").strip().lower(), pid))
        except OSError:
            pass
        if pid in recorded:
            sid, cwd = recorded[pid]
            h.sessions.append((sid, pid))
            if cwd:   # the worktree it was started in, wherever its process stands now
                h.paths.append((cwd, pid))
        elif any(CLAUDE.search(w) for w in words[:2]):
            h.slugs += [(slug(d), pid) for d in started if d]
    return h


def _recorded() -> dict[int, tuple[str, str]]:
    """{pid: (session id, its working folder)} of Claude Code's own records of its running processes,
    ``<config>/sessions/<pid>.json``, read only: a foreign file, so one that does not read, or names no session id, is
    no record (its process, if it runs, is then judged by its folder: :func:`holds`)."""
    from .paths import projects_dir
    out: dict[int, tuple[str, str]] = {}
    base = projects_dir().parent / "sessions"
    for name in _list(str(base)):
        stem, ext = os.path.splitext(name)
        if ext != ".json" or not stem.isdigit():
            continue
        try:
            rec = json.loads((base / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sid = rec.get("sessionId") if isinstance(rec, dict) else None
        if isinstance(sid, str) and SESSION_ID.match(sid.strip().lower()):
            cwd = rec.get("cwd")
            out[int(stem)] = (sid.strip().lower(), cwd if isinstance(cwd, str) else "")
    return out


def _list(d: str) -> list[str]:
    try:
        return os.listdir(d)
    except OSError:
        return []


# --- the plan ----------------------------------------------------------------------------------------------------

@dataclass
class Sweep:
    kind: str        # session, lot, review, pytest
    target: str
    remove: bool
    why: str
    bytes: int = 0
    newest: float = 0.0   # what was last written in it when judged: apply keeps it when something was since
    named: bool = False   # kept for what it holds: render names it, never only counts it


@dataclass
class Seen:
    """What a walk of a folder saw, links not followed."""
    newest: float = 0.0   # the newest modification time, the folder's own included, one in the future left out
    bytes: int = 0
    future: int = 0       # how many times later than now + SKEW_S were left out
    data: list[str] = field(default_factory=list)    # what nothing rebuilds (is_data), relative
    trees: list[str] = field(default_factory=list)   # the registered git worktrees in it, relative ('.': itself)


def is_data(name: str) -> bool:
    """Whether a file of that name is what no command rebuilds: an environment file (its example aside), a database."""
    return bool(DATA.match(name)) and not NOT_DATA.match(name)


def registered(dotgit: str) -> bool:
    """Whether ``dotgit``, a ``.git`` file, is the one of a git worktree its repo knows: the repo's record names this
    very file. A copy of a worktree holds a ``.git`` file too, whose record names the original: no worktree. In doubt
    (a record that does not read) it is one."""
    try:
        with open(dotgit, encoding="utf-8", errors="replace") as f:
            line = f.readline().strip()
        if not line.startswith("gitdir:"):
            return False
        here = os.path.dirname(dotgit)
        admin = os.path.join(here, line.removeprefix("gitdir:").strip())
        with open(os.path.join(admin, "gitdir"), encoding="utf-8", errors="replace") as f:
            back = os.path.join(admin, f.readline().strip())
    except FileNotFoundError:   # pruned, or a submodule's, whose record has no such file
        return False
    except OSError:
        return True
    return os.path.normcase(os.path.realpath(back)) == os.path.normcase(os.path.realpath(dotgit))


def _walk(path: str, now: float) -> Seen:
    """What ``path`` holds. A file dated in the future (an archive unpacked with its dates, a clock that jumped) would
    otherwise keep its folder « written 0 h ago » for ever. A tool's cache and pytest's runs (their tests' own files)
    are never data nor worktrees."""
    out, stack = Seen(), [(path, False)]

    def time_of(t: float) -> None:
        if t > now + SKEW_S:
            out.future += 1
        else:
            out.newest = max(out.newest, t)
    while stack:
        d, quiet = stack.pop()
        try:
            time_of(os.lstat(d).st_mtime)
            entries = list(os.scandir(d))
        except FileNotFoundError:   # gone meanwhile
            continue
        except OSError:   # what it holds cannot be told: in doubt, data
            if not quiet:
                out.data.append(f"{os.path.relpath(d, path)} (cannot be read)".replace(os.sep, "/"))
            continue
        for e in entries:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            time_of(st.st_mtime)
            if e.is_dir(follow_symlinks=False):
                stack.append((e.path, quiet or e.name in TOOL_CACHES or e.name.startswith("pytest-of-")))
                continue
            out.bytes += st.st_size
            if quiet:
                continue
            if e.name == ".git" and registered(e.path):
                out.trees.append(os.path.relpath(d, path).replace(os.sep, "/"))
            elif is_data(e.name):
                out.data.append(os.path.relpath(e.path, path).replace(os.sep, "/"))
    out.data.sort()
    out.trees.sort()
    return out


def _few(names: list[str], n: int = 3) -> str:
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def _held_for(seen: Seen) -> str:
    """Why a folder stays for what it holds, '' when nothing in it does."""
    if seen.data:
        return f"it holds data nothing rebuilds: {_few(seen.data)}"
    if seen.trees:
        return f"a git worktree is registered in it: {_few(seen.trees)}"
    return ""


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
    seen = _walk(path, now)
    newest = seen.newest
    later = f" ({seen.future} time(s) dated in the future ignored)" if seen.future else ""
    if not gone and idle and newest and now - newest < IDLE_HOURS * 3600:
        return Sweep(kind, path, False, f"written {_ago(now - newest)} ago{later}")
    held = _held_for(seen) if kind != "pytest" else ""
    if held:
        return Sweep(kind, path, False, held, named=True)
    if gone:
        why = f"its session's folder is gone ({gone})"
    elif idle:
        why = f"idle {_ago(now - newest) if newest else 'for long'}"
    else:
        why = "its review is stamped" if kind == "review" else "its PR merged"
    return Sweep(kind, path, True, f"{why}, no process holds it{later}", seen.bytes, newest)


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

def _since(s: Sweep) -> str:
    """Why a folder the plan marked stays now (the plan may be minutes old): what was put or written in it since."""
    seen = _walk(s.target, time.time())
    held = _held_for(seen) if s.kind != "pytest" else ""
    return held or ("written since the plan" if seen.newest > s.newest else "")


def apply(sweeps: list[Sweep], h: Holds | None = None) -> list[str]:
    """Remove each folder the plan marks, after checking again that no process holds it, that it holds nothing to keep
    and that nothing was written in it since. One line each; an emptied slug folder goes too."""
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
        since = _since(s)
        if since:
            lines.append(f"kept {s.target}: {since}")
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


# --- the review's scratch folder -----------------------------------------------------------------------------------

def review_dir(pr) -> Path | None:
    """``<lot root>/review-<pr>``, where the review of PR ``pr`` puts its copies and mutants; None when ``pr`` is no PR
    number (it would name another folder)."""
    text = str(pr)
    return lot_root() / f"review-{int(text)}" if text.isascii() and text.isdigit() else None


def sweep_review(pr, *, head: str = "", note=None) -> list[str]:
    """``brain review stamp``'s sweep of the PR's scratch folder, its review recorded: removed whole, with no idle
    rule, unless a process holds it (or none can be asked), it is a link, it holds data (:func:`is_data`) or the
    stamp's ``note``. A git worktree registered in it goes first, by git and brain tidy's rules (clean, detached on a
    commit a branch holds or on ``head``, the stamped head, which its PR holds); one that stays keeps the folder. One
    line each, [] when there is no such folder."""
    folder = review_dir(pr)
    if folder is None or not os.path.lexists(folder):
        return []
    path, h, now = str(folder), holds(), time.time()
    if note is not None and Path(note).resolve().is_relative_to(folder.resolve()):
        return [f"kept {path}: the stamp's note is in it"]
    s = _judge("review", path, h, now, False)
    lines: list[str] = []
    if s.named and not os.path.islink(path):
        seen = _walk(path, now)
        if seen.trees and not seen.data:
            from . import tidy
            lines, why = tidy.remove_review_trees([os.path.normpath(os.path.join(path, t)) for t in seen.trees], head)
            if why:
                return [*lines, f"kept {path}: {why}"]
            if not os.path.lexists(path):   # the folder was itself the worktree
                return lines
            s = _judge("review", path, h, now, False)
    if not s.remove:
        return [*lines, f"kept {path}: {s.why}"]
    return lines + apply([s], h)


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
    out += [f"  keep   {Path(s.target).as_posix()}: {s.why}" for s in sweeps if s.named]
    kept: dict[str, int] = {}
    for s in sweeps:
        if not s.remove and not s.named:
            kept[_reason(s.why)] = kept.get(_reason(s.why), 0) + 1
    out += [f"  keep   {n}: {why}" for why, n in sorted(kept.items())]
    return out


# --- brain doctor ------------------------------------------------------------------------------------------------

def warnings(roots: list[Path] | None = None, meminfo: str = "/proc/meminfo") -> list[str]:
    """brain doctor's warnings: a temp root's filesystem, or the home disk's, past FULL_PCT of its space or inodes (the
    temp folders of a day of lots filled a 23 GB tmpfs and froze them), a swap past SWAP_FULL_PCT. Never raises."""
    if roots is None:
        roots = [*(temp_roots() or [Path(tempfile.gettempdir())]), *hook_roots()]
    out = [f"temp: {_uses(root, space, inodes)}: {SWEEP_HINT}" for root, space, inodes in _filesystems(roots)
           if max(space, inodes) > FULL_PCT]
    return out + _swap(meminfo)


SWEEP_HINT = "brain tidy lists the idle session folders, lot copies and pytest runs, --apply removes them"


def _filesystems(roots) -> list[tuple[str, float, float]]:
    """(the root, the share of its space in use, of its inodes) of each filesystem ``roots`` lie on, once each; one that
    cannot be read is left out."""
    out, seen = [], set()
    for r in roots:
        try:
            dev = os.stat(r).st_dev
            if dev in seen:
                continue
            space, inodes = _used(r)
        except OSError:
            continue
        seen.add(dev)
        out.append((Path(r).as_posix(), space, inodes))
    return out


def _uses(root: str, space: float, inodes: float) -> str:
    full = [f"{space:.0f} % of its space" if space > FULL_PCT else "",
            f"{inodes:.0f} % of its inodes" if inodes > FULL_PCT else ""]
    return f"{root}'s filesystem uses {' and '.join(x for x in full if x)}"


# --- said to a session, by its hooks (wi-brain-temp-full-alert) ----------------------------------------------------

def hook_roots() -> list[Path]:
    """The folders whose filesystems :func:`notice` looks at: /tmp, the system's temp folder, the home disk. None under
    pytest, whose tests set HOOK_ROOTS: the machine's own disks never reach a test."""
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


def notice(sid: str, *, start: bool = False) -> str:
    """The line for a session whose /tmp or home disk is filling: a filesystem past FULL_PCT of its space or inodes,
    once per session, then again when it passes the next of LEVELS; '' otherwise. A level is left only LEVEL_SLACK
    below it. ``start``: the session's start, one moment, says it even when it cannot be remembered; a tool call then
    says nothing, or it would at each look. What was said is ``<BRAIN_HOME>/announce/<session>.temp``, the hooks' own
    file (a level per filesystem; brain.midsession prunes it). A stat per filesystem, no process, never raises."""
    now = {root: (space, inodes) for root, space, inodes in _filesystems(hook_roots())}
    known = _levels_said(sid)
    said, lines = dict(known), []
    for root, (space, inodes) in now.items():
        used, was = max(space, inodes), known.get(root, 0)
        level = max((x for x in LEVELS if used > x), default=0)
        if level > was:
            lines.append(f"{_uses(root, space, inodes)}: once it is full, every session's commands stop. {SWEEP_HINT}. "
                         "Keep your own copies under ~/.cache/brain-tmp, never in /tmp, and remove them once done.")
            said[root] = level
        elif was and used <= was - LEVEL_SLACK:
            said[root] = level
    if said != known and not _remember_levels(sid, said) and not start:
        return ""
    return "\n".join(lines)


def _levels_file(sid: str) -> Path | None:
    from . import midsession
    return midsession.state_dir() / f"{sid}{midsession.TEMP_SAID}" if midsession._SID_RE.match(sid or "") else None


def _levels_said(sid: str) -> dict[str, int]:
    """{a filesystem's root: the level the session was last told}, {} when none (or a file that does not read)."""
    f = _levels_file(sid)
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f else {}
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if type(v) is int} if isinstance(data, dict) else {}


def _remember_levels(sid: str, said: dict[str, int]) -> bool:
    f = _levels_file(sid)
    if f is None:
        return False
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(said, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    except OSError:
        return False
    return True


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
