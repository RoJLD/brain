"""The worktree folders git no longer knows (wi-brain-tidy-residues): ``git worktree remove`` deletes the record even when a
process kept it from deleting the folder, which then stays for good, empty or not.

Where they are looked for: every folder in ``<main checkout>-worktrees/`` and ``<main checkout>/.claude/worktrees/``, and
beside the main checkout, where every other project lies, those only whose ``.git`` file names a record of this
repository. One git lists, a repository of its own and another repository's worktree are none.

One goes when nothing in it can be missed, with no word of a branch, which went with the record:

- it holds no file (a removal stopped by a link into a package store leaves hundreds of empty folders); or
- one commit of the default branch's history accounts for every file in it (:func:`walk`): it tracks the file, at that
  path and with that content (its line endings aside), or it ignores the file, a command rebuilds it and no commit of
  that history ever tracked its path. Each file found in some commit would not do: one put back to an older version
  among newer ones, or renamed, is a change. What the commit tracks and the folder lacks is no reason
  to keep it: that is what a removal stopped part-way leaves, and a file deleted by hand looks the same;

and nothing was written in it in brain.tidy's RECENT_HOURS, no open session, lot of the night or process is in it.
:func:`clear` deletes file by file those proved, each unchanged since, and folders by ``rmdir``, which refuses one that
holds anything: a file that comes meanwhile stays. In doubt the folder is kept, its reason said.
"""

from __future__ import annotations

import csv
import hashlib
import os
import re
import stat
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import gittrust, keeps, keepsheld, tidy

BIG = 64 * 2**20   # a file over this is compared as it is, its line endings with it
READ = 2**20
NAMED = 50    # of how many files that keep a folder it is asked whether a commit has them alone
ROUNDS = 40   # how many commits' trees are read whole for one folder: past it, it is kept
# what venv and its kin write in an environment's folder of programs, beside what its packages list: whole names
ENV_PROGRAMS = re.compile(r"(de)?activate(\.(bat|csh|fish|nu|ps1))?|activate_this\.py|pydoc\.bat"
                          r"|(pythonw?|pip)(-?\d+(\.\d+)*t?)?(_d)?(\.exe)?")


@dataclass
class Found:
    """What a folder holds, as :func:`walk` proved it: all of it may go when ``why`` is ''."""
    why: str = ""
    files: dict[str, tuple[int, int]] = field(default_factory=dict)   # a file to delete -> (its date, its size)
    links: list[str] = field(default_factory=list)     # the links to folders in it, removed first, never followed
    folders: list[str] = field(default_factory=list)   # the others, each before those in it


class History:
    """The commits the default branch holds (``refs``), asked of git once each. brain.tidy.NoAnswer when it does not
    say."""

    def __init__(self, repo, refs: list[str]):
        self.repo, self.refs = str(repo), refs
        self._commits: list[str] = []
        self._trees: dict[str, dict[str, str]] = {}
        self._ever: set[str] | None = None

    def _git(self, *args: str, given: bytes = b"", codes: tuple[int, ...] = (0,)) -> bytes:
        try:
            r = subprocess.run(["git", "-C", self.repo, *args], input=given, capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as exc:
            raise tidy.NoAnswer(str(exc)) from None
        if r.returncode not in codes:
            raise tidy.NoAnswer(r.stderr.decode("utf-8", "replace").strip()[-200:])
        return r.stdout

    def commits(self) -> list[str]:
        """The newest first."""
        if not self._commits:
            self._commits = self._git("rev-list", *self.refs, "--").decode().split()
            if not self._commits:
                raise tidy.NoAnswer("no commit")
        return self._commits

    def tree(self, commit: str) -> dict[str, str]:
        """{path: the id of its content} of all that ``commit`` tracks."""
        if commit not in self._trees:
            rows = (x.partition(b"\t") for x in self._git("ls-tree", "-r", "-z", commit).split(b"\0") if x)
            self._trees[commit] = {os.fsdecode(name): meta.split()[2].decode() for meta, _, name in rows}
        return self._trees[commit]

    def ever(self) -> set[str]:
        """Every path one of the commits tracks, in lower case (a disk may tell no case). Each commit is compared with
        its first parent, a root with nothing: a path it tracks was added there or in a commit before it."""
        if self._ever is None:
            given = "\n".join([*self.commits(), ""]).encode()
            out = self._git("diff-tree", "--stdin", "--root", "-r", "-z", "--no-commit-id", "--name-only", "--no-renames",
                            "--diff-filter=A", "--diff-merges=first-parent", given=given)
            self._ever = {os.fsdecode(x).lower() for x in out.split(b"\0") if x}
        return self._ever

    def at(self, commits: list[str], path: str) -> list[str]:
        """The id ``path`` has in each of ``commits``, '' where it is not."""
        given = b"".join(c.encode() + b":" + os.fsencode(path) + b"\n" for c in commits)
        rows = self._git("cat-file", "--batch-check=%(objectname)", given=given).split(b"\n")[:-1]
        if len(rows) != len(commits):
            raise tidy.NoAnswer("git cat-file answered short")
        return ["" if x.endswith(b" missing") else x.decode("ascii", "replace") for x in rows]

    def ignored(self, commit: str, paths: list[str]) -> set[str]:
        """Those of ``paths`` that the ``.gitignore`` files of ``commit``, or the owner's own rules, ignore. Asked in a
        folder that holds these alone: the orphan's own may be gone, or not merged."""
        if not paths:
            return set()
        with tempfile.TemporaryDirectory(prefix="brain-tidy-") as top:
            for name, sha in self.tree(commit).items():
                if name.rpartition("/")[2] == ".gitignore":
                    f = Path(top, name)
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(self._git("cat-file", "blob", sha))
            out = self._git(f"--work-tree={top}", "-C", top, f"--git-dir={_common(self.repo)}", "check-ignore",
                            "--no-index", "-z", "--stdin", given=b"".join(os.fsencode(x) + b"\0" for x in paths),
                            codes=(0, 1))   # 1: none is
        return {os.fsdecode(x) for x in out.split(b"\0") if x}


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


def judge(path: str, common: str, history: History, state: list, now: float, cwd: str) -> tuple[Found, bool, str]:
    """(what it holds, whether it goes, why). ``state``: the app's state, one slot (brain.tidy.plan_repo)."""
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
        found = walk(path, history)
    except tidy.NoAnswer:
        return Found(), False, tidy.SILENT
    if found.why:
        return found, False, found.why
    what = "every file in it is merged or rebuilt" if found.files else "no file in it"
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


def walk(path: str, history: History) -> Found:
    """Everything in ``path``, its files accounted for by one commit of ``history`` (:func:`_proof`), else ``why`` names
    those that no commit accounts for with the others. Its own ``.git`` file, of a record that is gone, says nothing."""
    out = Found(links=tidy.dir_links(path))
    links, stack, files = set(out.links), [(path, "")], {}
    rebuilt: set[str] = set()   # what a command makes again, should git ignore it
    app: set[str] = set()       # the Claude app's own, whether git ignores it or not
    while stack:
        d, tool = stack.pop()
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
                    stack.append((e.path, tool or _made(path, rel, e)))
                    continue
                st = os.lstat(e.path)   # before it is read: a change after shows (scandir's may be an older one)
            except OSError as exc:
                return Found(f"it cannot be read whole: {exc}")
            out.files[e.path] = (st.st_mtime_ns, st.st_size)
            if e.name == ".git":
                continue
            files[rel] = (e.path, st)
            if tidy._app_own(path, rel):
                app.add(rel)
            elif tool in (WHOLE, "") and (tool or not keeps.lost(path, rel)):
                rebuilt.add(rel)
            elif tool not in (WHOLE, "", MIXED) and _packaged(tool, e, st):
                rebuilt.add(rel)
    # the .git file last: a removal that stops leaves the folder known as this repository's
    stamp = os.path.join(path, ".git")
    if stamp in out.files:
        out.files[stamp] = out.files.pop(stamp)
    if files:
        out.why = _proof(files, rebuilt, app, history)
    return out


WHOLE, MIXED = "whole", "mixed"   # a tool's folder: all its own; with something in it the tool did not make


def _made(path: str, rel: str, e: os.DirEntry) -> str:
    """What a tool made of the folder ``e``: WHOLE, MIXED, a virtual environment's path (its files are then told one by
    one, :func:`_packaged`), or '' for a folder no tool made."""
    if os.path.isfile(os.path.join(e.path, "pyvenv.cfg")):
        return e.path
    if e.name not in keeps.TOOL_CACHES and e.name not in keeps.TOOL_FOLDERS and not e.name.endswith(".egg-info"):
        return ""
    return MIXED if keeps.lost(path, rel + "/") else WHOLE


def _packaged(env: str, e: os.DirEntry, st: os.stat_result) -> bool:
    """Whether a file of the virtual environment ``env`` is recognisably its own: what venv writes, a file that a
    package installed there lists, of the size it lists, or Python's compiled copy of one."""
    rel = os.path.relpath(e.path, env).replace(os.sep, "/")
    top, _, rest = rel.partition("/")
    if not rest:
        return rel.lower() in keeps.ENV_TOP
    if keeps.is_data(e.name) and e.name.lower() != "cacert.pem":
        return False
    if top.lower() in ("bin", "scripts") and "/" not in rest and ENV_PROGRAMS.fullmatch(rest.lower()):
        return True
    if rel.endswith(keeps.CACHE_ENDS):
        folder, _, name = rel.rpartition("/")
        source = f"{folder.removesuffix('__pycache__')}{name.partition('.')[0]}.py"
        return folder.endswith("__pycache__") and source in _listed(env)
    size = _listed(env).get(rel)
    return size is not None and size in ("", str(st.st_size))


_LISTED: dict[str, tuple[float, dict[str, str]]] = {}


def _listed(env: str) -> dict[str, str]:
    """{file: its size, '' when it is not given} that the packages installed in ``env`` list in their ``RECORD``."""
    if env in _LISTED and time.monotonic() - _LISTED[env][0] < 60:
        return _LISTED[env][1]
    out: dict[str, str] = {}
    sites = [Path(env, "Lib", "site-packages"), *Path(env).glob("lib*/python*/site-packages")]
    for record in (r for site in sites for r in site.glob("*.dist-info/RECORD")):
        try:
            rows = list(csv.reader(record.read_text(encoding="utf-8").splitlines()))
        except (OSError, ValueError, csv.Error):
            continue
        base = os.path.relpath(record.parent.parent, env)
        for row in rows:
            if row:
                size = row[2] if len(row) > 2 else ""
                out[os.path.normpath(os.path.join(base, row[0])).replace(os.sep, "/")] = size
    _LISTED[env] = (time.monotonic(), out)
    return out


def _proof(files: dict, rebuilt: set[str], app: set[str], history: History) -> str:
    """'' when one commit accounts for all ``files`` ({path: (where, its stat)}), else what keeps them: each tracked by it
    with that content, or not tracked and rebuilt while it ignores them, or the app's own. A path that any commit tracks
    is neither rebuilt nor the app's: an older commit, which ignores it and does not track it yet, would pass a change.

    The newest commit is tried first; the files it does not account for then leave only the commits that do, and so on:
    few trees are read whole. A file no commit is left for is named."""
    if any("\n" in rel for rel in files):
        return "a file's name holds a line break"
    if rebuilt or app:
        ever = history.ever()
        rebuilt, app = {r for r in rebuilt if r.lower() not in ever}, {r for r in app if r.lower() not in ever}
    new = hashlib.sha256 if len(history.commits()[0]) == 64 else hashlib.sha1
    ids: dict[str, set[str]] = {}

    def same(rel: str, sha: str) -> bool:
        if rel not in ids:
            try:
                ids[rel] = _ids(*files[rel], new)
            except OSError:
                ids[rel] = set()
        return sha in ids[rel]

    def fits(rel: str, sha: str) -> bool:   # sha '': the commit does not track it
        return same(rel, sha) if sha else rel in app or rel in rebuilt and rel not in tracked
    left, tracked = history.commits(), set()   # tracked: rebuilt, but the commit it was asked of does not ignore it
    near: list[str] = []   # what the closest commit read does not account for
    for _ in range(ROUNDS):
        commit = left[0]
        tree = history.tree(commit)
        wrong = [r for r in files if not fits(r, tree.get(r, ""))]
        if not wrong:
            loose = [r for r in files if r not in tree and r not in app]
            seen = history.ignored(commit, loose)
            wrong = [r for r in loose if r not in seen]
            if not wrong:
                return ""
            tracked.update(wrong)
        near = sorted(wrong) if not near or len(wrong) < len(near) else near
        for rel in sorted(wrong):
            left = [c for c, sha in zip(left, history.at(left, rel)) if fits(rel, sha)]
            if not left:
                every = history.commits()
                alone = [r for r in near[:NAMED] if not any(fits(r, sha) for sha in history.at(every, r))]
                return (f"it holds {len(alone or near)} file(s) no {'' if alone else 'one '}merged commit has"
                        f"{'' if alone else ' with the rest of it'}: {keeps.few(alone or near)}")
    return "no merged commit was found that has all its files"


def _ids(path: str, st: os.stat_result, new) -> set[str]:
    """The ids git would give the file: as it is, and with its line endings made LF; a symbolic link's, of its target's
    name. No git is asked: a filter the folder's own .gitattributes names is never run."""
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
    common, history = _common(repo), History(repo, refs)
    out = []
    for path in candidates(repo, main, common):
        found, goes, why = judge(path, common, history, state, now, cwd)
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
        found, goes, why = judge(path, _common(repo), History(repo, refs), [], time.time(), os.getcwd())
    except tidy.NoAnswer:
        return f"kept {path}: {tidy.SILENT}"
    why = keepsheld.busy(path) if goes else why
    if why:
        return f"kept {path}: {why}"
    left = clear(path, found)
    return (f"failed: orphan folder {path}: {left}" if left else
            f"removed orphan folder {path} ({len(found.files)} file(s), {len(found.links)} link(s) unlinked)")
