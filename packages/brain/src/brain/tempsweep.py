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
folder, an open file or its TMPDIR lies in it; the shells that wait for this very command hold nothing by their command
line, which names what it was asked), while the desktop app says its session is open, or while it is
recent: something in it was written in the last IDLE_HOURS, its session's worktree gone or not (brain tidy may have
removed it an hour ago; brain close alone drops the rule, for the PR's own). Without a process table (no ``/proc``) who
holds a folder cannot be told, and nothing is swept; but on Windows (wi-brain-tidy-residues) a session's folder goes
once the desktop app says that session is archived, or when it holds no file, if no running session's record names it
and no process has anything of it open at the time (brain.keepsheld). ``<temp root>/s/<12 digits>``, the short scratch
folder Claude Code also makes there, names no session: it goes only without a file. Never a symbolic link followed,
never a folder outside the three roots.

A live session with no child process (a plain ``claude``) is known by Claude Code's own record of its running
processes, ``<config>/sessions/<pid>.json`` (``sessionId``, ``cwd``), while that pid runs; a Claude Code process
without a record keeps every session folder of the folder it was started in (wi-brain-tidy-live-scratchpad).

A session's folder or a lot's copy also stays, named, when it holds what nothing rebuilds (brain.keeps: a
``.env``, a key, a database), a git worktree (git removes those, by brain tidy's rules) or a repository with work its
remotes do not have, and :func:`apply` looks again, at what was written too, before it removes. pytest's runs are its
tests' own files.

A review's copies and mutants go under ``~/.cache/brain-tmp/review-<pr>/<repo>`` (:func:`review_dir`), which ``brain review
stamp --pr`` sweeps at once, with no idle rule (:func:`sweep_review`; docs/review.md); one never stamped is a lot's
copy as any other.

``brain tidy`` lists the three kinds and ``--apply`` removes them (each hour once the owner installed the schedule:
README.md, « The temp folders »); ``brain close --write`` sweeps the PR's own: the session folders of the worktrees
it removed with no idle rule, and its lot's copy only once no worktree of the PR's head stays and by the idle rule (the
lot may still work in another repo's worktree). :func:`warnings` is brain doctor's line on a filesystem filling up or a
full swap; brain.tempfull says the first to a session, from its hooks.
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

from . import keeps, keepsheld, tempfull

IDLE_HOURS = 48
SWAP_FULL_PCT = 95     # brain doctor warns when this share of the swap is in use
SESSION_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SHORT_ID = re.compile(r"^[0-9]{12}$")   # a short scratch folder, <temp root>/s/<it>
PROC = "/proc"
PYTEST_RUN = re.compile(r"^pytest-[0-9]+$")   # pytest's numbered run folder; never pytest-current, its link
SHARED_TEMPS = ("/tmp", "/var/tmp")           # the system's shared temp folders (a RAM tmpfs on some machines)
PYTEST_LOT = "pytest"                         # the lot copy pytest's temp root goes to instead of a shared one
PYTEST_TEMPS: tuple[str, ...] | None = None   # where pytest-of-<user> is looked for; None: the system's
SESSION_ENV = (b"CLAUDE_CODE_SESSION_ID", b"CLAUDE_SESSION_ID")   # brain.sessions.SESSION_ENV: the transcript's id
# Claude Code's own process, by one of its command line's first two words: claude, .../claude/versions/2.1.3, the
# desktop app's .../ccd-cli/<version>, node .../claude-code/cli.js
CLAUDE = re.compile(r"(?:^|[\\/])(?:claude|claude-code|ccd-cli)(?:\.exe)?(?:$|[\\/])", re.IGNORECASE)
# what runs a command and waits for it: the shells, and what they put before one
LAUNCHERS = frozenset({"sh", "bash", "dash", "zsh", "ksh", "fish", "busybox", "env", "timeout", "nice", "ionice", "nohup",
                       "setsid", "stdbuf", "time"})
NAME_GOES_ON = re.compile(r"[\w-]|\.\w")   # after a path in a command line: x-2, x2 and x.bak are other folders than x
OWN = " of this very session, started in it: cd does not free it, another session's pass will, once this one is closed"
RACES = 20             # how many times a removal starts again when a file goes under its feet (another pass's)
SLUG_MAX = 200         # past it Claude Code cuts a slug and adds a hash: the start alone is compared


def slug(path) -> str:
    """Claude Code's folder name for a working folder: every character but a letter or a digit made a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(str(path)))


def temp_roots() -> list[Path]:
    """The Claude Code temp roots that exist on this machine, each once: under ``$CLAUDE_CODE_TMPDIR`` alone when it is
    set (Claude Code then writes there, not in the system's temp folder)."""
    uid = f"claude-{os.getuid()}" if hasattr(os, "getuid") else "claude"
    env = os.environ.get("CLAUDE_CODE_TMPDIR")
    # never the variable's folder itself: it is often a shared /tmp, whose other folders are not Claude Code's
    cands = [Path(env) / uid] if env else [tempfull.temp_dir() / uid, Path("/tmp") / uid]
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
        temps = (str(tempfull.temp_dir()), "/tmp")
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
    ancestors: set[int] = field(default_factory=set)   # the processes above this one
    callers: set[int] = field(default_factory=set)     # those of them that only wait for it (LAUNCHERS), up to a program

    def holder(self, folder) -> int:
        """The pid of a process holding ``folder``, 0 when none."""
        forms = {os.path.normcase(os.path.abspath(str(folder))).rstrip("\\/"),
                 os.path.normcase(os.path.realpath(str(folder))).rstrip("\\/")}   # /proc's links are resolved
        name = os.path.basename(os.path.abspath(str(folder)))
        for p, pid in self.paths:
            q = os.path.normcase(p)
            if any(q == f or q.startswith(f + os.sep) for f in forms):
                return pid
        pid = self._session(name, os.path.basename(os.path.dirname(os.path.abspath(str(folder)))))
        if pid:
            return pid
        for text, pid in self.args:
            if pid == os.getpid():   # brain's own command line (a path given to it) holds nothing; its cwd, TMPDIR do
                continue
            if SESSION_ID.match(name) and name in text:
                return pid
            # a caller's names the folder as brain's own does: « cd out of it, then brain close »
            if pid not in self.callers and any(_named(os.path.normcase(text), f) for f in forms):
                return pid
        return 0

    def says(self, pid: int) -> str:
        """Why a folder ``pid`` holds stays; for a process of the session that asks, that leaving the folder is not
        enough: its own process stands there until it ends."""
        ids = {os.environ.get(os.fsdecode(k), "").strip().lower() for k in SESSION_ENV} - {""}
        own = pid in self.ancestors or any(p == pid and sid in ids for sid, p in self.sessions)
        return f"held by process {pid}{OWN if own else ''}"

    def _session(self, name: str, within: str) -> int:
        """The pid of an open session's process, idle or not, for its temp folder ``name`` in the slug ``within``: one
        that names its id, else a Claude Code process whose session is not known, started in that slug's folder: it may
        be this one, and in doubt its folder stays."""
        if not SESSION_ID.match(name):
            return 0
        known = next((pid for sid, pid in self.sessions if sid == name), 0)
        return known or next((pid for s, pid in self.slugs
                              if s == within or len(s) > SLUG_MAX and within.startswith(s[:SLUG_MAX])), 0)

    def alive(self, pid: int) -> bool:
        """Whether a process of that pid is in the table read (0: none)."""
        return bool(pid) and any(p == pid for _, p in self.args)


def _named(text: str, folder: str) -> bool:
    """Whether the command line ``text`` names ``folder`` or a path in it, not one whose name only begins the same."""
    at = text.find(folder)
    while at >= 0:
        if not NAME_GOES_ON.match(text, at + len(folder)):
            return True
        at = text.find(folder, at + 1)
    return False


def _above(proc: str) -> list[int]:
    """The pids above this process, its parent first, by ``<proc>/<pid>/stat``."""
    out: list[int] = []
    pid = os.getpid()
    while True:
        try:
            with open(os.path.join(proc, str(pid), "stat"), "rb") as f:   # pid (name) state parent: a name may hold a )
                pid = int(f.read().rpartition(b")")[2].split()[1])
        except (OSError, ValueError, IndexError):
            return out
        if pid <= 0 or pid == os.getpid() or pid in out:
            return out
        out.append(pid)


def holds(proc: str = PROC) -> Holds:
    """What this user's processes hold, read from ``/proc``: each one's command line, working folder, open files,
    TMPDIR and the session id its environment names (SESSION_ENV: Claude Code gives it to the processes it starts, its
    MCP servers among them, which live as long as the session, idle or not), and the session each Claude Code process
    runs, by its own record (:func:`_recorded`), else by the folder it was started in. Empty, ``readable`` False,
    where there is no such table (Windows, macOS): the records alone then name the sessions whose process runs, for a
    worktree one was started in."""
    h, recorded = Holds(), _recorded()
    try:
        pids = [e for e in os.listdir(proc) if e.isdigit()]
    except OSError:
        from .filelock import pid_alive
        for pid, rec in recorded.items():
            if pid_alive(pid):
                _add_record(h, pid, rec)
        return h
    h.readable = True
    for p in pids:
        pid, base = int(p), os.path.join(proc, p)
        try:
            with open(os.path.join(base, "cmdline"), "rb") as f:
                words = f.read().decode("utf-8", "replace").rstrip("\0").split("\0")
        except OSError:
            continue
        h.args.append((" ".join(words), pid))
        started = _open(h, base, pid) + _environ(h, base, pid)   # a Claude Code's slug: where it runs, was started
        if pid in recorded:
            _add_record(h, pid, recorded[pid])
        elif any(CLAUDE.search(w) for w in words[:2]):
            h.slugs += [(slug(d), pid) for d in started if d]
    above, words = _above(proc), {pid: text for text, pid in h.args}
    h.ancestors = set(above)
    for pid in above:   # the first that is a program may work in the folder it names
        if os.path.basename(words.get(pid, "").partition(" ")[0]).removeprefix("-") not in LAUNCHERS:
            break
        h.callers.add(pid)
    return h


def _add_record(h: Holds, pid: int, rec: tuple[str, str]) -> None:
    """The session a record names, and the worktree it was started in, wherever its process stands now."""
    h.sessions.append((rec[0], pid))
    if rec[1]:
        h.paths.append((rec[1], pid))


def _open(h: Holds, base: str, pid: int) -> list[str]:
    """The process's working folder and open files added to ``h``; the former, a removed folder's mark taken off."""
    cwd = []
    for link in ("cwd", *(os.path.join("fd", x) for x in _list(os.path.join(base, "fd")))):
        try:
            target = os.readlink(os.path.join(base, link))
        except OSError:
            continue
        h.paths.append((target, pid))
        if link == "cwd":
            cwd.append(target.removesuffix(" (deleted)"))
    return cwd


def _environ(h: Holds, base: str, pid: int) -> list[str]:
    """The process's TMPDIR and the session id its environment names added to ``h``; the folder it was started in."""
    pwd = []
    try:
        with open(os.path.join(base, "environ"), "rb") as f:
            pairs = [kv.partition(b"=") for kv in f.read().split(b"\0")]
    except OSError:
        return pwd
    for key, _, raw in pairs:
        value = raw.decode("utf-8", "replace")
        if key == b"TMPDIR":
            h.paths.append((value, pid))
        elif key == b"PWD":
            pwd.append(value)
        elif key in SESSION_ENV and value:
            h.sessions.append((value.strip().lower(), pid))
    return pwd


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
    empty: bool = False   # it held no file: folders alone are removed, whatever came in it since stays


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


def _in_use(path: str, h: Holds, live: str, unsure: bool = False) -> str:
    """Why no one may look further: a link, a folder a process or an open session holds, or none can tell (``unsure``:
    :func:`_judge` answers that one)."""
    if keeps.folder_link(path) or os.path.islink(path):
        return "a symbolic link, never followed"
    if not h.readable and not unsure:
        return "no process table here: who holds it cannot be told"
    pid = h.holder(path)
    if pid:
        return f"held by process {pid}"
    return f"session {live} is open" if live else ""


def _judge(kind: str, path: str, h: Holds, now: float, idle: bool, live: str = "", unless: str = "") -> Sweep:
    """``unless``: why the folder stays if it holds a file, whatever the other rules say (whose it is, or whether its
    session ended, is not known)."""
    used = _in_use(path, h, live, kind == "session" and keepsheld.WINDOWS)
    if used:
        return Sweep(kind, path, False, used)
    seen = keeps.look(path, now)
    newest = seen.newest
    later = f" ({seen.future} time(s) dated in the future ignored)" if seen.future else ""
    if not newest:   # when it was last written cannot be told
        return Sweep(kind, path, False, keeps.MOUNT if seen.mount else f"no date in it can be trusted{later}", named=True)
    if idle and now - newest < IDLE_HOURS * 3600:
        return Sweep(kind, path, False, f"written {_ago(now - newest)} ago{later}")
    held = keeps.why_kept(seen, path) if kind != "pytest" else ""
    if held:
        return Sweep(kind, path, False, held, named=True)
    if unless and seen.files:
        return Sweep(kind, path, False, unless)
    why = (f"idle {_ago(now - newest)}" if idle
           else "its review is stamped" if kind == "review" else "its PR merged")
    return Sweep(kind, path, True, f"{why}, no process holds it{later}", seen.bytes, newest,
                 empty=kind == "session" and not seen.files)


def _session_sweep(slug_name: str, sid: str, path: str, h: Holds, now: float, idle: bool, state) -> Sweep:
    # two folders may share a slug (wt-1, wt.1): at a close, a session whose own folder is there keeps the idle rule
    ended = h.readable or _app_archived(sid, state)   # without a process table, a session is over by the app's word alone
    return _judge("session", path, h, now, idle or os.path.isdir(session_cwd(slug_name, sid)), _app_live(sid, state),
                  "" if ended else "its session is not known to be closed")


def _app_archived(sid: str, state) -> bool:
    """Whether the desktop app knows the Claude Code session ``sid``, and as archived."""
    host = state.cli.get(sid) if state else None
    return bool(host and host in state.sessions and state.sessions[host]["archived"])


def short_folders() -> list[str]:
    """The short scratch folders, ``<temp root>/s/<12 digits>``."""
    tops = [os.path.join(str(r), "s") for r in temp_roots()]
    return [os.path.join(top, n) for top in tops if not keeps.folder_link(top) for n in sorted(_list(top))
            if SHORT_ID.match(n) and os.path.isdir(os.path.join(top, n))]


def plan(*, now: float | None = None, h: Holds | None = None, state=None, slugs: set[str] | None = None,
         lots: set[str] | None = None, idle: bool = True) -> list[Sweep]:
    """The session temp folders, lot copies and pytest runs, each judged. ``slugs`` and ``lots`` narrow the plan to
    those names, pytest runs left out (brain close: the PR's own); ``idle`` False drops the IDLE_HOURS rule (the PR's
    merge says its work ended)."""
    now = time.time() if now is None else now
    h = holds() if h is None else h
    out: list[Sweep] = []
    out += [_session_sweep(s, sid, path, h, now, idle, state) for s, sid, path in session_folders(slugs)]
    base = str(lot_root())
    for name in sorted(_list(base)) if lots is None or lots else []:
        path = os.path.join(base, name)
        if (lots is None or name in lots) and name != PYTEST_LOT and os.path.isdir(path):
            out.append(_judge("lot", path, h, now, idle))
    if slugs is None and lots is None:   # brain tidy's whole plan; a PR's own (brain close) has no pytest run
        out += [_judge("session", path, h, now, True, unless="a scratch folder that names no session")
                for path in short_folders()]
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

def _since(s: Sweep, again: bool = False) -> str:
    """Why a folder the plan marked stays now (the plan may be minutes old): what was put or written in it since.
    ``again``: its removal has begun, whose own dates say nothing."""
    seen = keeps.look(s.target, time.time())
    held = keeps.why_kept(seen, s.target) if s.kind != "pytest" or seen.mount else ""
    return held or ("written since the plan" if not again and seen.newest > s.newest else "")


def _kept(s: Sweep, h: Holds, again: bool) -> str:
    """Why the folder stays at this last look, '' when it may go."""
    pid = h.holder(s.target)
    if not pid and s.kind == "pytest" and h.alive(pytest_lock(s.target)):
        pid = pytest_lock(s.target)   # its lock's process alive by now: kept, as the plan would have
    if pid or os.path.islink(s.target):
        return f"held by process {pid}" if pid else "a symbolic link"
    return _since(s, again) or keepsheld.busy(s.target)


def _remove(s: Sweep, given: Holds | None) -> str:
    """The folder removed, or why it stays: the line that says it. Who holds it and what it holds is read just before (a
    pass over big folders lasts minutes), and again each time a file goes under the removal's feet, another pass's or
    its owner's. ``gone``: it was not there any more."""
    error: OSError | None = None
    for n in range(RACES):
        why = _kept(s, given or holds(), n > 0)
        if why:
            return f"kept {s.target}: {why}"
        if not os.path.lexists(s.target):
            return f"gone {s.target}: another pass removed it"
        try:
            keeps.remove_folders(s.target) if s.empty else shutil.rmtree(s.target)
            return f"removed {s.kind} temp folder {s.target} ({s.bytes / 1e6:.0f} MB)"
        except OSError as exc:
            error = exc
            if not isinstance(exc, FileNotFoundError) and os.path.lexists(s.target):
                break
    return f"failed: remove {s.target}: {error}"


def apply(sweeps: list[Sweep], h: Holds | None = None, lines: list[str] | None = None) -> list[str]:
    """Remove each folder the plan marks, after checking again that no process holds it, that it holds nothing to keep
    and that nothing was written in it since. One line each; an emptied slug folder goes too."""
    lines = [] if lines is None else lines   # brain tidy's writes each one in its log as it comes
    bare = 0
    for s in sweeps:
        if not s.remove:
            continue
        line = _remove(s, h)
        if s.empty and line.startswith("removed"):   # there may be thousands
            bare += 1
        else:
            lines.append(line)
        parent = os.path.dirname(s.target)
        if s.kind == "session" and not os.path.lexists(s.target) and not _list(parent):
            try:
                os.rmdir(parent)
            except OSError:
                pass
    if bare:
        lines.append(f"removed {bare} session temp folder(s) without a file")
    return lines


# --- the review's scratch folder -----------------------------------------------------------------------------------

def review_dir(pr, repo: str) -> Path | None:
    """``<lot root>/review-<pr>/<repo>``, where the review of PR ``pr`` of ``repo`` (owner/name, or a folder's name)
    puts its copies and mutants: two repos' PRs of one number each have theirs. None when ``pr`` is no PR number or the
    repo has no name (it would name another folder)."""
    text, name = str(pr), re.sub(r"[^A-Za-z0-9._-]", "-", repo).strip(".")
    return lot_root() / f"review-{int(text)}" / name if text.isascii() and text.isdigit() and name else None


def sweep_review(pr, repo: str, *, head: str = "", note=None, checkout=None) -> list[str]:
    """``brain review stamp``'s sweep of the PR's scratch folder, its review recorded: removed whole, with no idle
    rule, unless something is in use or held there (:func:`_judge`), or the stamp's ``note`` lies in it. A git worktree
    of ``checkout``, the one stamped, goes first, by git and brain tidy's rules (clean, detached on a commit a branch
    holds or on ``head``, the stamped head, which its PR holds); one that stays keeps the folder. What lies beside it in
    ``review-<pr>`` is left to the idle rule. One line each, [] when there is no such folder."""
    folder = review_dir(pr, repo)
    if folder is None or not os.path.lexists(folder.parent):
        return []
    if folder.parent.is_symlink():
        return [f"kept {folder.parent}: a symbolic link, never followed"]
    lines = _sweep_review(folder, head, note, checkout) if os.path.lexists(folder) else []
    if _list(str(folder.parent)):
        beside = [x for x in _list(str(folder.parent)) if x != folder.name]
        return lines + ([f"left {folder.parent}: {keeps.few(sorted(beside))} not under {folder.name}/, brain tidy's once "
                         "idle"] if beside else [])
    try:
        folder.parent.rmdir()
    except OSError:
        pass
    return lines


def _sweep_review(folder: Path, head: str, note, checkout) -> list[str]:
    path, now, lines = str(folder), time.time(), []
    if note is not None and Path(note).resolve().is_relative_to(folder.resolve()):
        return [f"kept {path}: the stamp's note is in it"]
    s = _judge("review", path, holds(), now, False)
    trees = keeps.look(path, now) if s.named else keeps.Seen()
    if trees.trees and not trees.data:
        from . import tidy
        lines, why = tidy.remove_review_trees([os.path.normpath(os.path.join(path, t)) for t in trees.trees], head,
                                              checkout)
        if why:
            return [*lines, f"kept {path}: {why}"]
        if not os.path.lexists(path):   # the folder was itself the worktree
            return lines
        s = _judge("review", path, holds(), time.time(), False)
    return lines + (apply([s]) if s.remove else [f"kept {path}: {s.why}"])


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
    out += [f"  remove {Path(s.target).as_posix()}: {s.why}" for s in gone if not s.empty]
    bare = sum(s.empty for s in gone)
    out += [f"  remove {bare} folder(s) without a file"] if bare else []
    out += [f"  keep   {Path(s.target).as_posix()}: {s.why}" for s in sweeps if s.named]
    kept: dict[str, int] = {}
    for s in sweeps:
        if not s.remove and not s.named:
            kept[_reason(s.why)] = kept.get(_reason(s.why), 0) + 1
    out += [f"  keep   {n}: {why}" for why, n in sorted(kept.items())]
    return out


# --- brain doctor ------------------------------------------------------------------------------------------------

def warnings(roots: list[Path] | None = None, meminfo: str = "/proc/meminfo") -> list[str]:
    """brain doctor's warnings: a temp root's filesystem, or the home disk's, past 70 % of its space or inodes (the
    temp folders of a day of lots filled a 23 GB tmpfs and froze them), a swap past SWAP_FULL_PCT. Never raises."""
    if roots is None:
        roots = [*(temp_roots() or [tempfull.temp_dir()]), *tempfull.hook_roots()]
    out = [f"temp: {tempfull.says(root, space, inodes)}: brain tidy lists the idle session folders, lot copies and "
           "pytest runs, --apply removes them" for root, space, inodes in tempfull.filesystems(roots)
           if max(space, inodes) > tempfull.FULL_PCT]
    return out + _swap(meminfo)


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
