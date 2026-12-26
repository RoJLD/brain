"""The worktree folders git no longer knows (wi-brain-tidy-residues): ``git worktree remove`` deletes the record even when a
process kept it from deleting the folder, which then stays for good, empty or not.

Where they are looked for: every folder in ``<main checkout>-worktrees/`` and ``<main checkout>/.claude/worktrees/``, and
beside the main checkout, where every other project lies, those only whose ``.git`` file names a record of this
repository. One git lists, a repository of its own and another repository's worktree are none.

One goes when nothing in it can be missed, with no word of a branch, which went with the record:

- it holds no file (a removal stopped by a link into a package store leaves hundreds of empty folders); or
- every file in it is one the default branch's history holds, by its content (its line endings aside), or one a command
  rebuilds (brain.keeps.lost): work not committed, or committed on a branch not merged, is by that very fact in no
  merged commit;

and nothing was written in it in brain.tidy's RECENT_HOURS, no open session, lot of the night or process is in it.
:func:`clear` deletes file by file those :func:`walk` proved, each unchanged since, and folders by ``rmdir``, which
refuses one that holds anything: a file that comes meanwhile stays. In doubt the folder is kept, its reason said.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import gittrust, keeps, keepsheld, tidy

BIG = 64 * 2**20   # a file over this is compared as it is, its line endings with it
READ = 2**20


@dataclass
class Found:
    """What a folder holds, as :func:`walk` proved it: all of it may go when ``why`` is ''."""
    why: str = ""
    files: dict[str, tuple[int, int]] = field(default_factory=dict)   # a file to delete -> (its date, its size)
    rebuilt: list[str] = field(default_factory=list)   # folders a command makes again, deleted whole
    links: list[str] = field(default_factory=list)     # the links to folders in it, removed first, never followed
    folders: list[str] = field(default_factory=list)   # the others, each before those in it


def candidates(repo: Path, main: Path, common: str) -> list[str]:
    """The folders to judge: under this repository's own worktree folders, and beside its checkout those it stamped."""
    known = {_real(w.path) for w in tidy.worktrees(repo)}
    if not known:   # git said nothing: every worktree would read as an orphan
        return []
    out = []
    for parent, own in ((main.parent / f"{main.name}-worktrees", True), (main / ".claude" / "worktrees", True),
                        (main.parent, False)):
        if keeps.folder_link(str(parent)):
            continue
        try:
            entries = sorted(os.scandir(parent), key=lambda e: e.name)
        except OSError:
            continue
        for e in entries:
            try:
                if keeps.folder_link(e.path) or not e.is_dir(follow_symlinks=False) or _real(e.path) in known:
                    continue
            except OSError:
                continue
            stamp = os.path.join(e.path, ".git")
            if _record(e.path, common) if os.path.lexists(stamp) else own:
                out.append(e.path)
    return out


def _real(path) -> str:
    return os.path.normcase(os.path.realpath(path))


def merged_blobs(repo, refs: list[str]) -> set[str]:
    """The id of every object the history of ``refs`` holds. brain.tidy.NoAnswer when git does not say."""
    return {line.partition(" ")[0] for line in tidy._ask(repo, "rev-list", "--objects", *refs).splitlines()}


def judge(path: str, common: str, blobs, state: list, now: float, cwd: str) -> tuple[Found, bool, str]:
    """(what it holds, whether it goes, why). ``blobs()`` gives :func:`merged_blobs`, asked only for a folder that holds
    a file; ``state``: the app's state, one slot (brain.tidy.plan_repo)."""
    why = _used(path, state, cwd) or _stamp(path, common)
    if why:
        return Found(), False, why
    seen = keeps.look(path, now)
    if seen.mount or not seen.newest:
        return Found(), False, keeps.MOUNT if seen.mount else "when it was last written cannot be told"
    if now - seen.newest < tidy.RECENT_HOURS * 3600:
        return Found(), False, f"git does not know it, written {tidy._ago(seen.newest, now)} ago"
    away = [x for x in seen.data if x.endswith(("(another filesystem)", "(cannot be read)"))]
    if away:
        return Found(), False, f"it cannot be read whole: {keeps.few(away)}"
    try:
        found = walk(path, blobs() if seen.files else set())
    except tidy.NoAnswer:
        return Found(), False, tidy.SILENT
    if found.why:
        return found, False, found.why
    what = "every file in it is merged or rebuilt" if found.files or found.rebuilt else "no file in it"
    return found, True, f"git does not know it, {what}, idle {tidy._ago(seen.newest, now)}"


def _used(path: str, state: list, cwd: str) -> str:
    """Who is in it, by the rules of a worktree git lists (brain.tidy._stale)."""
    from . import tempsweep
    if tidy._inside(cwd, path):
        return tidy.CURRENT
    if not state:
        state.append(tidy.app_state())
    st = state[0]
    if st.night is None:
        st.night = tidy.night_queue()
    if st.holds is None:
        st.holds = tempsweep.holds()
    known, sid = tidy.session_state(path, st)
    pid = st.holds.holder(path)
    return (tidy.night_refusal(path, st.night) or (f"session {sid} is open" if known == "live" else "")
            or (st.holds.says(pid) if pid else ""))


def _record(path: str, common: str) -> str:
    """The record of the repository ``common`` that the ``.git`` file of ``path`` names, there or not; '' for another's,
    or what git does not write (brain.gittrust.gitdir_of reads one that is there)."""
    try:
        text = os.fsdecode(gittrust.small(os.path.join(path, ".git")))   # a plain file: no folder, no link
    except (OSError, ValueError):
        return ""
    named = text.removeprefix("gitdir: ").rstrip("\r\n")
    if not text.startswith("gitdir: ") or "\n" in named or "\0" in named or gittrust.elsewhere(named):
        return ""
    admin = os.path.normpath(os.path.join(path, named))
    return admin if _real(os.path.dirname(admin)) == _real(os.path.join(common, "worktrees")) else ""


def _stamp(path: str, common: str) -> str:
    """Why its ``.git`` keeps it: only a file that names a record of this repository, gone, is an orphan's."""
    if not os.path.lexists(os.path.join(path, ".git")):
        return ""
    admin = _record(path, common)
    if not admin:
        return "its .git is not a worktree's of this repository"
    return "its record is there, though git does not list it: git worktree repair, maybe" if os.path.lexists(admin) else ""


def walk(path: str, blobs: set[str]) -> Found:
    """Everything in ``path``, each file proven to be in ``blobs`` or rebuilt by a command, else named in ``why``."""
    out, mine, stack = Found(links=tidy.dir_links(path)), [], [path]
    links = set(out.links)
    while stack:
        d = stack.pop()
        if d != path:
            out.folders.append(d)
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError as exc:
            return Found(f"it cannot be read whole: {exc}")
        for e in entries:
            rel = os.path.relpath(e.path, path).replace(os.sep, "/")
            if e.path in links:
                continue
            if e.name == ".git" and d != path:
                return Found(f"a git repository or worktree is in it: {rel}")
            try:
                if e.is_dir(follow_symlinks=False):
                    # one that holds a link is taken apart entry by entry, never deleted whole
                    whole = _made(e) and not any(x.startswith(e.path + os.sep) for x in out.links)
                    (out.rebuilt if whole and not keeps.lost(path, rel + "/") else stack).append(e.path)
                    continue
                st = os.lstat(e.path)   # before it is read: a change after shows (scandir's may be an older one)
                known = (e.name == ".git" or not keeps.lost(path, rel) or tidy._app_own(path, rel)
                         or not blobs.isdisjoint(_ids(e.path, st, blobs)))
            except OSError:
                known = False
            if known:
                out.files[e.path] = (st.st_mtime_ns, st.st_size)
            else:
                mine.append(rel)
    if mine:
        out.why = f"it holds {len(mine)} file(s) no merged commit has: {keeps.few(sorted(mine))}"
    return out


def _made(e: os.DirEntry) -> bool:
    """Whether a tool makes that folder whole (brain.keeps.lost then says what in it the tool did not make)."""
    return (e.name in keeps.TOOL_CACHES or e.name in keeps.TOOL_FOLDERS or e.name.endswith(".egg-info")
            or os.path.isfile(os.path.join(e.path, "pyvenv.cfg")))


def _ids(path: str, st: os.stat_result, blobs: set[str]) -> set[str]:
    """The ids git would give the file: as it is, and with its line endings made LF; a symbolic link's, of its target's
    name. No git is asked: a filter the folder's own .gitattributes names is never run."""
    new = hashlib.sha256 if len(next(iter(blobs), "")) == 64 else hashlib.sha1
    if stat.S_ISLNK(st.st_mode):
        texts = [os.fsencode(os.readlink(path))]
    elif not stat.S_ISREG(st.st_mode):
        return set()
    elif st.st_size > BIG:
        h = new(b"blob %d\0" % st.st_size)
        with open(path, "rb") as f:
            while chunk := f.read(READ):
                h.update(chunk)
        return {h.hexdigest()}
    else:
        with open(path, "rb") as f:
            data = f.read()
        texts = [data, data.replace(b"\r\n", b"\n")]
    return {new(b"blob %d\0" % len(x) + x).hexdigest() for x in texts}


def clear(path: str, found: Found) -> str:
    """Delete what ``found`` proved, '' when the folder is gone, else what stopped it: what is left goes at a later pass,
    judged again."""
    try:
        for lk in found.links:
            tidy._unlink(lk)
        for f, was in found.files.items():
            st = os.lstat(f)
            if (st.st_mtime_ns, st.st_size) != was:
                return f"{f} changed since it was looked at"
            _delete(os.unlink, f)
        for d in found.rebuilt:
            shutil.rmtree(d)
        for d in [*reversed(found.folders), path]:
            _delete(os.rmdir, d)
    except OSError as exc:
        return keepsheld.busy(path) or str(exc)
    return ""


def _delete(how, path: str) -> None:
    """``how(path)``, a read-only entry made writable first: Windows refuses it otherwise."""
    try:
        how(path)
    except PermissionError:
        os.chmod(path, stat.S_IRWXU)
        how(path)


def _common(repo) -> str:
    return tidy._ask(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()


def plan(repo: Path, main: Path, refs: list[str], state: list, now: float, cwd: str) -> list[tidy.Step]:
    """A step per folder of ``repo``'s that git no longer knows."""
    common = _common(repo)
    got: list[set[str]] = []

    def blobs() -> set[str]:   # read once, and only when a folder holds a file
        if not got:
            got.append(merged_blobs(repo, refs))
        return got[0]
    out = []
    for path in candidates(repo, main, common):
        found, goes, why = judge(path, common, blobs, state, now, cwd)
        out.append(tidy.Step("orphan", path, goes, why, links=found.links if goes else []))
    return out


def remove(repo, path: str, refs: list[str]) -> str:
    """The folder the plan marked, judged again from nothing (the plan may be minutes old), then cleared: the line that
    says it."""
    if not os.path.lexists(path):
        return f"gone {path}: another pass removed it"
    try:
        known = {_real(w.path) for w in tidy.worktrees(repo)}
        if not known or _real(path) in known or keeps.folder_link(path):
            return f"kept {path}: git knows it now, or cannot tell"
        found, goes, why = judge(path, _common(repo), lambda: merged_blobs(repo, refs), [], time.time(), os.getcwd())
    except tidy.NoAnswer:
        return f"kept {path}: {tidy.SILENT}"
    why = keepsheld.busy(path) if goes else why
    if why:
        return f"kept {path}: {why}"
    left = clear(path, found)
    return (f"failed: orphan folder {path}: {left}" if left else
            f"removed orphan folder {path} ({len(found.files)} file(s), {len(found.links)} link(s) unlinked)")
