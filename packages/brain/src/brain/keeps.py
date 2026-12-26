"""What an unattended removal must not take: the rules brain.tempsweep (temp folders) and brain.tidy (worktrees) share.

- :func:`is_data`: a name no command rebuilds (a ``.env``, a key, a database), file or folder;
- :func:`look`: one walk of a folder: its dates, its size, the data, the git worktrees and the git repositories in it,
  links not followed, another filesystem mounted in it not entered; :func:`why_kept` says what of it keeps the folder;
- :func:`surely_gone`, :func:`renamed`: whether a missing folder was removed, or stands beside under another name;
- :func:`registered`: whether a ``.git`` file is a worktree's, in doubt yes;
- :func:`repo_holds`: what a repository holds that its remotes do not, its config read first (brain.gittrust);
- :func:`lost`: what a removed worktree would lose among the paths git ignores: a name no list holds is lost, and a
  folder a tool made is searched for what the tool did not put there.

In doubt (a folder that cannot be read, a record that is gone) a rule keeps, and its reason names the path.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import gittrust

JUNCTION = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
SKEW_S = 3600   # a modification time later than now by more than this is not trusted (a future-dated file)

DATA = re.compile(
    r"^(?:\.env(?:rc|[.-].+)?|.+\.env"                                               # the environment files
    r"|.+\.(?:db|db3|sqlite|sqlite3|duckdb|mdb|realm|kdbx)(?:-wal|-shm|-journal|\.bak)?|.+\.dump|pg_version"
    r"|.+\.(?:pem|key|p12|pfx|jks|keystore)|id_(?:rsa|dsa|ecdsa|ed25519)"            # the keys
    r"|credentials.*\.json|service[-_]account.*\.json)$", re.IGNORECASE)
# a published example, Windows' thumbnails, the public certificates every virtual environment holds
NOT_DATA = re.compile(r"^(?:\.env[.-](?:example|sample|template|dist)|(?:example|sample|template)\.env|thumbs\.db"
                      r"|cacert\.pem)$", re.IGNORECASE)
# folders a tool fills and fills again, its own databases included (mypy's cache.db): never searched
TOOL_CACHES = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis", "htmlcov",
                         ".ipynb_checkpoints", ".eslintcache", ".parcel-cache", ".turbo", ".gradle", ".nyc_output",
                         ".pytype"})
CACHE_FILES = frozenset({".DS_Store", "Thumbs.db", ".eslintcache", ".coverage"})
CACHE_ENDS = (".pyc", ".pyo")
# folders a tool makes whole, by their name: searched for data. No build folder is one (build, dist, target): hand-made
# files and results lie in those, and no rule tells them from the tool's
TOOL_FOLDERS = frozenset({"node_modules", ".tox", ".nox"})
# what a virtual environment holds at its top: anything else there was put by hand
ENV_TOP = frozenset({"bin", "scripts", "lib", "lib64", "include", "share", "etc", "man", "pyvenv.cfg", ".gitignore",
                     "cachedir.tag", ".lock", "pip-selfcheck.json"})


def is_data(name: str) -> bool:
    """Whether a file or a folder of that name is what no command rebuilds."""
    return bool(DATA.match(name)) and not NOT_DATA.match(name)


def _is_env(folder: str) -> bool:
    return os.path.isfile(os.path.join(folder, "pyvenv.cfg"))


def few(names: list[str], n: int = 3) -> str:
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def surely_gone(path: str) -> bool:
    """Whether the folder ``path`` was removed: it is missing, the one above it holds another folder, and none there is
    it under a new name (:func:`renamed`). One above that is missing too, or that holds no folder, as a mount point once
    its disk is away (a note may lie in it), leaves a doubt: False."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        try:
            return any(_dir(e) for e in os.scandir(_above(path))) and not renamed(path)
        except OSError:
            return False
    except OSError:
        pass
    return False


def _above(path: str) -> str:
    return os.path.dirname(path.rstrip("\\/"))


def renamed(path: str) -> str:
    """The folder that is the worktree ``path`` renamed by hand, '' when none beside it is: its ``.git`` file names a
    record that still names ``path``. git calls that record prunable, and what it holds goes with it."""
    try:
        beside = sorted(e.path for e in os.scandir(_above(path)) if _dir(e))
    except OSError:
        return ""
    was = _real(os.path.join(path, ".git"))
    for folder in beside:
        try:
            if _real(_record(gittrust.gitdir_of(folder))) == was:
                return folder
        except (OSError, ValueError):   # no worktree, or its record is away: another's
            continue
    return ""


def _real(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _record(admin: str) -> str:
    """The ``.git`` file that the worktree's record ``admin`` names, not opened. OSError when it does not read, names
    nothing, what is no path (a zero byte in it), or a place on another machine."""
    named = os.fsdecode(gittrust.small(os.path.join(admin, "gitdir")).partition(b"\n")[0].rstrip(b"\r"))
    if not named or "\0" in named or gittrust.elsewhere(named):
        raise OSError(f"{admin} names no worktree here")
    return os.path.join(admin, named)


# --- git in a folder ------------------------------------------------------------------------------------------------

BARE = {"HEAD", "objects", "refs"}   # what every repository holds at its top
# git's own folders there: what else lies in a bare repository is searched (a worktree is often made in it)
GIT_OWN = frozenset({"objects", "refs", "hooks", "logs", "info", "worktrees", "modules", "branches", "lfs"})


def registered(dotgit: str) -> bool:
    """Whether ``dotgit``, a ``.git`` file, is a git worktree's own: False only for one that says so, a copy (its
    repo's record names another ``.git`` file, which is there) or a submodule's, whose repository is there. A record that
    is gone or does not read, or one that names a folder no longer there (the worktree or its repo moved, a submodule's
    folder moved out of its clone, a disk not mounted), is in doubt: True, since the changes in it may be nowhere else."""
    here = os.path.dirname(dotgit)
    try:
        line = gittrust.small(dotgit).partition(b"\n")[0]
        if not line.startswith(b"gitdir:"):
            return False
        named = os.fsdecode(line[len(b"gitdir:"):].lstrip(b" ").rstrip(b"\r\n"))
        if gittrust.elsewhere(named):   # never opened: in doubt
            return True
        admin = os.path.join(here, named)
        parts = admin.replace("\\", "/").split("/")
        if "modules" in parts and "worktrees" not in parts:
            return not os.path.isdir(admin)
        line = gittrust.small(os.path.join(admin, "gitdir")).partition(b"\n")[0]
        back = os.path.join(admin, os.fsdecode(line.rstrip(b"\r")))
        same = os.path.normcase(os.path.realpath(back)) == os.path.normcase(os.path.realpath(dotgit))
        return same or not os.path.exists(back)
    except (OSError, ValueError):   # ValueError: what it names is no path
        return True


def repo_holds(gitdir: str, top: str = "", submodule: bool = False, within: str = "") -> str:
    """What the repository ``gitdir`` (its working tree ``top``, '' for a bare one) holds that its remotes do not:
    changes, commits or a stash; '' when nothing, and for one with no remote: made there, it is scratch as the files
    beside it (the tests' own repositories, by the dozen). With a remote or none, first the record of a worktree out of
    ``within``, the folder that would go (:func:`_leaned_on`). In doubt, that it cannot be read, or what in its config,
    with a remote or none, keeps git from being asked (:func:`brain.gittrust.distrust`): nobody vouched for it."""
    if not os.path.isdir(os.path.join(gitdir, "objects")):
        return ""   # a folder named .git, no repository
    gitdir, top = os.path.realpath(gitdir), top and os.path.realpath(top)   # the one judged is the one git is given
    leaned = _leaned_on(gitdir, within)
    if leaned:
        return leaned
    for sub in _submodules(gitdir):   # a forgotten push of one shows nowhere in its parent
        why = repo_holds(sub, submodule=True, within=within)
        if why:
            return f"{why} (its submodule {_rel(sub, os.path.join(gitdir, 'modules'))})"
    try:
        strange = gittrust.distrust(gitdir, submodule)
        if strange:
            return strange
        if not gittrust.ask(gitdir, top, "remote").strip():
            return ""
        if gittrust.ask(gitdir, top, "rev-list", "-n", "1", "--all", "--not", "--remotes").strip():
            return "commits or a stash its remotes do not have"   # --all: HEAD and the stash too
        return _changes(gitdir, top) if top else ""
    except (OSError, ValueError, subprocess.SubprocessError):
        return "what git cannot read"


def _leaned_on(gitdir: str, within: str) -> str:
    """What of the repository ``gitdir`` a worktree elsewhere needs, '' when nothing: its commits and its index lie in
    here. A worktree surely removed needs nothing, nor one whose ``.git`` names another repository (this one is a copy);
    one missing from ``within``, which was walked, is removed too."""
    try:
        names = sorted(os.listdir(os.path.join(gitdir, "worktrees")))
    except (FileNotFoundError, NotADirectoryError):
        return ""
    except OSError:
        names = [""]
    for name in names:
        admin = os.path.join(gitdir, "worktrees", name)
        try:
            tree = os.path.dirname(os.path.normpath(_record(admin)))
        except (OSError, ValueError):
            return "the record of a worktree that cannot be read"
        if not os.path.lexists(tree):
            if within and _real(tree).startswith(_real(within) + os.sep) or surely_gone(tree):
                continue
        else:
            try:
                if _real(gittrust.gitdir_of(tree)) != _real(admin):
                    continue
            except (OSError, ValueError):   # in doubt
                pass
        return f"the record of a worktree elsewhere ({gittrust.printable(tree)})"
    return ""


def hidden(listed: str, top: str) -> list[str]:
    """The files of the checkout ``top`` that git was told not to look at (skip-worktree, assume-unchanged), by its
    ``ls-files -v -z``, and that are there: they may hold changes no ``git status`` says."""
    return [x[2:] for x in listed.split("\0")
            if x and (x[0] == "S" or x[0].islower()) and os.path.lexists(os.path.join(top, x[2:]))]


def _in_it(top: str, name: str) -> bool:
    """Whether the submodule ``name`` of an index is a folder below ``top``, as git writes one: an index made by hand
    may name its own folder, one above it, or one behind a link."""
    at = Path(name)
    return at.as_posix() == name != "." and not at.anchor and ".." not in at.parts and not gittrust.linked(top, name)


def _changes(gitdir: str, top: str) -> str:
    """What the checkout ``top`` of ``gitdir`` holds that is not committed, its submodules' included, '' when nothing.
    git status opens each of these, and would run git in it with that one's config: every config is read first, then
    they are asked one by one. OSError for one out of its place (:func:`_in_it`)."""
    gitdir, top = os.path.realpath(gitdir), os.path.realpath(top)
    subs: dict[str, str] = {}   # a submodule's path -> its repository
    for line in gittrust.ask(gitdir, top, "ls-files", "--stage", "-z").split("\0"):
        name = line.partition("\t")[2] if line.startswith("160000 ") else ""
        if name and not _in_it(top, name):
            raise OSError("a submodule out of its repository")
        if not name or name in subs or not os.path.lexists(os.path.join(top, name, ".git")):
            continue   # no submodule, or one not checked out
        subs[name] = gittrust.gitdir_of(os.path.join(top, name))
        why = gittrust.distrust(subs[name], submodule=True)
        if why:
            return f"{why} (its submodule {gittrust.printable(name)})"
    if gittrust.ask(gitdir, top, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=dirty"):
        return "changes not committed"
    if hidden(gittrust.ask(gitdir, top, "ls-files", "-v", "-z"), top):
        return "files git is told not to look at"
    for name, its in subs.items():
        why = _changes(its, os.path.join(top, name))
        if why:
            return why if "(its submodule" in why else f"{why} (its submodule {gittrust.printable(name)})"
    return ""


def _submodules(gitdir: str) -> list[str]:
    """The repositories of ``gitdir``'s submodules, at ``modules/<name>`` whose name may hold a slash; each one's own
    submodules are its to ask."""
    out, stack = [], [os.path.join(gitdir, "modules")]
    while stack:
        d = stack.pop()
        try:
            entries = {e.name: e for e in os.scandir(d)}
        except OSError:
            continue
        if BARE <= set(entries):
            out.append(d)
        else:
            stack += [e.path for e in entries.values() if _dir(e)]
    return sorted(out)


# --- one walk of a folder ---------------------------------------------------------------------------------------------

# how a folder is walked: searched; in a repository's own files, for a checkout alone (``git worktree add branches/x`` in
# a bare clone, a clone under .git/); or for its dates and its size alone
SEARCH, GIT, SKIP = range(3)
MOUNT = "another filesystem is mounted there: never entered"


@dataclass
class Seen:
    """What a walk of a folder saw; the paths are relative to it."""
    newest: float = 0.0   # the newest modification time, the folder's own included, one in the future left out
    bytes: int = 0
    files: int = 0        # what is no folder, links included
    future: int = 0       # how many times later than now + SKEW_S were left out
    data: list[str] = field(default_factory=list)
    trees: list[str] = field(default_factory=list)   # the git worktrees ('.': the folder itself)
    repos: list[tuple[str, str]] = field(default_factory=list)   # (a repository's .git, its working tree or '')
    mount: bool = False   # the folder itself is another filesystem's: nothing of it was looked at

    def date(self, t: float, now: float) -> None:
        if t > now + SKEW_S:
            self.future += 1
        else:
            self.newest = max(self.newest, t)


def remove_folders(path: str) -> None:
    """Delete the folder ``path`` and those in it, by ``rmdir`` alone: OSError when one holds a file or a link, before the
    first goes."""
    folders = [path]
    for d in folders:   # it grows as it is read
        for e in os.scandir(d):
            if not _plain_dir(e, e.stat(follow_symlinks=False)):
                raise OSError(f"{e.path} is no folder")
            folders.append(e.path)
    for d in reversed(folders):
        os.rmdir(d)


def _plain_dir(e: os.DirEntry, st: os.stat_result) -> bool:
    """A folder, and no junction: Python takes one for a folder."""
    return e.is_dir(follow_symlinks=False) and getattr(st, "st_reparse_tag", 0) != JUNCTION


def _rel(p: str, top: str) -> str:
    return os.path.relpath(p, top).replace(os.sep, "/")


def look(path: str, now: float) -> Seen:
    """What ``path`` holds, links not followed. A file dated in the future (an archive unpacked with its dates, a clock
    that jumped) would otherwise keep its folder « written 0 h ago » for ever. A tool's cache, pytest's runs (their
    tests' own files) and a repository's insides are not searched, but for a checkout in the latter. A folder that cannot
    be read, or on another filesystem (a mount, never entered), counts as data."""
    out, stack = Seen(), [(path, SEARCH)]
    try:   # the folder itself may be a mount: the one above it, which may be a link to another disk, says so
        dev = os.stat(os.path.dirname(os.path.abspath(path))).st_dev
    except OSError:
        dev = None
    while stack:
        d, quiet = stack.pop()
        try:
            st = os.lstat(d)
            dev = st.st_dev if dev is None else dev
            if st.st_dev != dev:
                if d == path:
                    out.mount = True
                    break
                out.data.append(f"{_rel(d, path)} (another filesystem)")
                continue
            out.date(st.st_mtime, now)
            entries = list(os.scandir(d))
        except FileNotFoundError:   # gone meanwhile
            continue
        except OSError:
            if not quiet:
                out.data.append(f"{_rel(d, path)} (cannot be read)")
            continue
        if quiet == GIT and any(e.name == ".git" for e in entries):
            quiet = SEARCH
        bare = not quiet and os.path.basename(d) != ".git" and BARE <= {e.name for e in entries}
        if bare:
            out.repos.append((d, ""))
        for e in entries:
            q = _entry(e, d, path, GIT if bare and e.name in GIT_OWN else quiet, now, out)
            if q is not None:
                stack.append((e.path, q))
    out.data.sort()
    out.trees.sort()
    return out


def _entry(e: os.DirEntry, d: str, path: str, quiet: int, now: float, out: Seen) -> int | None:
    """One entry of the walk noted in ``out``; for a folder to walk, how (SEARCH, GIT, SKIP)."""
    try:
        st = e.stat(follow_symlinks=False)
    except OSError:
        return None
    out.date(st.st_mtime, now)
    folder = _plain_dir(e, st)
    if not folder:
        out.bytes += st.st_size
        out.files += 1
    if not quiet:
        if e.name == ".git":
            if folder:
                out.repos.append((e.path, d))
            elif registered(e.path):
                out.trees.append(_rel(d, path))
        elif is_data(e.name) and not (folder and _is_env(e.path)):
            out.data.append(_rel(e.path, path))
    if not folder:
        return None
    if quiet == SKIP or e.name in TOOL_CACHES or e.name.startswith("pytest-of-"):
        return SKIP
    return GIT if e.name == ".git" else quiet


def why_kept(seen: Seen, path: str) -> str:
    """Why the folder ``path`` stays for what it holds, '' when nothing in it does; its repositories asked last."""
    if seen.mount:
        return MOUNT
    if seen.data:
        return f"it holds data nothing rebuilds: {few(seen.data)}"
    if seen.trees:
        return f"a git worktree is in it: {few(seen.trees)}"
    for gitdir, top in seen.repos:
        try:
            why = repo_holds(gitdir, top, within=path)
        except (RecursionError, MemoryError):   # made to be: the other folders are still judged
            why = "what git cannot read"
        if why:
            return f"a git repository in it holds {why}: {_rel(top or gitdir, path)}"
    return ""


# --- what git ignores in a worktree -----------------------------------------------------------------------------------

def folder_link(path: str) -> bool:
    """A junction, or a symbolic link to a folder: brain.tidy unlinks it first and never follows it."""
    from .tidy import _folder_link
    return _folder_link(path)


def lost(path: str, rel: str) -> list[str]:
    """What is lost with ``rel``, a path git ignores in the worktree ``path`` (a folder ends with /): [] when a command
    rebuilds all of it, else ``rel``, or the paths in a folder a tool made that the tool did not put there."""
    parts = [x for x in rel.replace("\\", "/").split("/") if x]
    if not parts:
        return []
    name, cached = parts[-1], any(x in TOOL_CACHES or x.endswith(".egg-info") for x in parts)
    if rel.endswith("/"):
        return [] if cached else _lost_in(path, rel, os.path.join(path, *parts), name)
    if name in CACHE_FILES or name.endswith(CACHE_ENDS) or name.startswith(".coverage."):
        return []
    rebuilt = cached and not name.startswith(".env") or "node_modules" in parts and not is_data(name)
    return [] if rebuilt else [rel]


def _lost_in(path: str, rel: str, full: str, name: str) -> list[str]:
    """:func:`lost` of a folder: what the tool that made it did not put there; a folder no tool is known for is lost
    whole, unless all it holds is rebuilt (git names ``pkg/`` for a moved package's folder where a ``__pycache__`` alone
    is left)."""
    try:
        entries = sorted(os.scandir(full), key=lambda e: e.name)
    except OSError:
        return [rel]
    if _is_env(full):
        foreign = [_named(rel, e) for e in entries if e.name.lower() not in ENV_TOP]
        return foreign or data_in(full, rel)
    if name in TOOL_FOLDERS:
        return data_in(full, rel)
    held = any(not folder_link(e.path) and lost(path, _named(rel, e)) for e in entries)
    return [rel] if held else []


def _dir(e: os.DirEntry) -> bool:
    return e.is_dir(follow_symlinks=False)


def _named(rel: str, e: os.DirEntry) -> str:
    return rel + e.name + ("/" if _dir(e) else "")


def data_in(full: str, rel: str) -> list[str]:
    """The paths under the folder ``full`` (``rel`` in its worktree) that nothing rebuilds (:func:`is_data`), a
    repository's ``.git``, a folder that cannot be read or lies on another filesystem among them; a tool's cache is not entered, a link not followed."""
    out, stack, dev = [], [full], None
    while stack:
        d = stack.pop()
        try:
            at = os.lstat(d).st_dev
            entries = list(os.scandir(d)) if dev in (None, at) else None
        except OSError:
            entries = None
        if entries is None:
            out.append(d)
            continue
        dev = at
        for e in entries:
            if e.name == ".git" or is_data(e.name):
                out.append(e.path)
            elif _dir(e) and e.name not in TOOL_CACHES:
                stack.append(e.path)
    return sorted(rel + _rel(x, full) for x in out)
