"""``brain tidy``: the local branches, worktrees and, with --remote, remote branches a project's repos no longer need,
listed, then removed with --apply, at zero token (wi-brain-tidy, the owner's decision of 2026-11-03).

For each repo of the project (its ``repos:``, root and production checkouts, each git repository once):

- the default branch is origin/HEAD's target, else main, else master; a commit is merged when origin/<default> or the
  local <default> holds it;
- a linked worktree is stale when it is clean (``git status --porcelain``: nothing, untracked files included), not
  locked, not the current folder, detached on a commit some branch holds (or, asked of gh by brain tidy alone, on the
  head of a merged or closed PR: :func:`closed_pr`) or on a merged branch, and no session works in it. The
  desktop app's state says so when it knows the worktree (``Claude-Data/*/git-worktrees.json``'s lease, the session files of ``claude-code-sessions`` whose cwd is in it): live while one of them is not archived, stale once
  every one is archived or gone (a lease to a session without a file). A worktree it does not know is live while its
  HEAD moved or committed in the last RECENT_HOURS. A stale worktree is removed by ``git worktree remove`` (never
  --force), after the junctions and links to folders it holds that git does not track (one into a production checkout
  is named): git's recursive removal never follows them. One the night's queue names (brain.nightqueue) is never
  stale: its lot has not run, so its branch has no commit of its own and reads as merged, and the session that prepared
  it may be archived. A queue that cannot be read keeps every worktree;
- a local branch merged into the default branch, other than it, main or master, is removed by compare-and-delete
  (``git branch -d`` first; when it refuses as « not fully merged », ``git update-ref --no-deref -d refs/heads/<b>
  <sha>`` once origin/<default> or the local <default> holds ``<sha>``: in a clone whose main lags, -d refused every
  branch merged since; wi-brain-tidy-branch-delete), never -D, never a symbolic branch, unless a worktree that stays
  has it checked out;
- a worktree whose folder is surely gone (brain.keeps.surely_gone) is forgotten, one by one, outside production
  checkouts, which tidy touches
  with ``git worktree remove`` and the branch's compare-and-delete only (it is listed there);
- with --remote, origin's branches (``git ls-remote --heads``, read only) whose commit origin/<default> holds, other
  than the default, main, master and the head of an open PR (gh, when it answers). Deleting them (``git push origin
  --delete``) is the owner's: ``--remote --apply`` runs it only outside a Claude Code session's shell (CLAUDECODE
  unset: their terminal, their Apply); in a session it prints the ``brain queue add`` that puts the exact command to
  them. Each is read again before (one whose tip the default branch no longer holds is kept), then archived per
  config.json ``branches.archive`` in the same atomic push that deletes it (brain.branches: a ref
  ``refs/archive/<date>/<branch>`` on origin by default, a bundle, or none; ``brain branches restore`` puts it back).

Never an unmerged branch, a dirty or locked worktree, the main worktree, --force or -D. :func:`hygiene` is the line
brain check and brain refresh print (local only, no network), read from the counts cached with their age in
``<BRAIN_HOME>/cache/hygiene/<project>.json`` by brain tidy, refresh's tidy, the alerts pass (a line HYGIENE_REFRESH_S
old) and ``brain check --hygiene``, which measures it now: a check never runs the scan on its own
(wi-brain-check-hygiene-cache).

Where work ends, tidy is applied, not only reported (wi-brain-tidy-at-close): brain close removes the PR's head branch
and its worktrees (brain.closing; the PR's merge stands for the idle rule, every other refusal stays), and brain
refresh applies the merged-and-clean part of the plan (:func:`auto`, :func:`merged_part`) while config.json
``tidy.auto`` is on (the default; ``brain refresh --no-tidy`` skips it once). Each keeps a worktree that holds what git
ignores and ``git worktree remove`` would delete with it (a ``.env``, local data, outputs: :func:`lost_ignored`,
what a command rebuilds aside: brain.keeps), with the paths named; ``brain tidy --apply`` too, the coordinator's
scripted step after an archive, unless ``--include-ignored``, whose plan names them under the worktree it removes. brain close
also counts the PR's head branch merged when its tip is on the head commit
the PR merged (``headRefOid``): a squash or rebase merge leaves no ancestry, and a tip with commits the PR did not
merge is kept.

What the app owns does not keep a worktree (wi-brain-auto-cleanup-on-merge): its ``.claude/`` folder at the top
(:func:`_app_own`) is not counted among the ignored files; a worktree a process works in stays (brain.tempsweep.holds:
the app writes no session files tidy reads on Linux), and a merged ``claude/<folder>`` branch stays while the linked
worktree ``<folder>`` the app cut on it stays. brain tidy then lists the machine's session temp folders, lot copies
and pytest runs left in /tmp (brain.tempsweep) and --apply removes those no one uses; --json has them as its last
entry. It also lists what an earlier removal or the app left (wi-brain-tidy-residues): the worktree folders git no
longer knows, which go when no file in them can be missed (brain.tidyorphans), and a repository's loose objects past
LOOSE, which --apply packs (``git maintenance run --task=loose-objects``: the app runs git with gc.auto=0). That task
drops nothing, unlike ``git gc``: no object, reachable or not, no reflog, no worktree's record. On Windows a worktree
a process holds is kept whole and the holder said (brain.keepsheld): git would delete its record and half its files.
An apply appends what it did to ``<BRAIN_HOME>/ledger/tidy.log`` (:class:`Trail`): the owner's hourly
schedule (README.md, « The temp folders ») leaves its trace there.
"""

from __future__ import annotations

import json
import math
import os
import shlex
import stat
import subprocess
import textwrap
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from . import config, gittrust, guards, keeps, keepsheld, net, paths, projects

RECENT_HOURS = 24
CURRENT = "the current folder"   # why a worktree the shell stands in stays
KEEP = ("main", "master")
PUSH_CHUNK = 50
LOOSE = 1000   # a repository with this many loose objects is packed
JUNCTION = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
# caches and environments by their name alone, the archive guard's reading (brain.guards); a removal asks brain.keeps
REGENERABLE = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis", ".tox", ".nox",
                         ".venv", "venv", "node_modules", "htmlcov", ".ipynb_checkpoints", ".DS_Store", "Thumbs.db"})
REGENERABLE_ENDS = (".pyc", ".pyo", ".egg-info")
APP_DIR = ".claude"   # the Claude app's own folder in a worktree (its settings.local.json): lost with it, no work
APP_FILES = frozenset({"settings.local.json"})   # what the app writes there on its own
APP_BRANCH = "claude/"   # the app cuts a session's worktree <folder> on the branch claude/<folder>


def _git(repo, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)


def _out(repo, *args: str) -> str:
    try:
        r = _git(repo, *args)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


class NoAnswer(OSError):
    """git failed or timed out where its answer decides a removal: never read as « nothing »."""


SILENT = "git did not answer"


def _ask(repo, *args: str) -> str:
    try:
        r = _git(repo, *args)
    except (OSError, subprocess.SubprocessError) as exc:
        raise NoAnswer(str(exc)) from None
    if r.returncode:
        raise NoAnswer(r.stderr.strip()[-200:])
    return r.stdout


def _norm(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _inside(path, folder) -> bool:
    p, f = _norm(path), _norm(folder)
    return p == f or p.startswith(f.rstrip("\\/") + os.sep)


# --- what git says -----------------------------------------------------------------------------------------------

@dataclass
class Worktree:
    path: str
    head: str = ""
    branch: str = ""          # the branch it has checked out, '' when detached
    locked: bool = False
    prunable: bool = False
    main: bool = False


def worktrees(repo) -> list[Worktree]:
    """``git worktree list --porcelain``: the main worktree first."""
    out: list[Worktree] = []
    for line in _out(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            out.append(Worktree(str(Path(line[9:])), main=not out))
        elif not out:
            continue
        elif line.startswith("HEAD "):
            out[-1].head = line[5:]
        elif line.startswith("branch "):
            out[-1].branch = line[7:].removeprefix("refs/heads/")
        elif line.startswith("locked"):
            out[-1].locked = True
        elif line.startswith("prunable"):
            out[-1].prunable = True
    return out


def _exists(repo, ref: str) -> bool:
    return bool(_out(repo, "rev-parse", "--verify", "--quiet", ref).strip())


def default_branch(repo) -> tuple[str, list[str]]:
    """(name, the refs that hold the merged commits): origin/HEAD's target, else main, else master; its refs are
    origin/<name> and the local <name>, those that exist. ('', []) when there is none."""
    head = _out(repo, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD").strip()
    name = head.removeprefix("refs/remotes/origin/") if head.startswith("refs/remotes/origin/") else ""
    if not name:
        name = next((n for n in KEEP if _exists(repo, f"refs/remotes/origin/{n}") or _exists(repo, f"refs/heads/{n}")),
                    "")
    refs = [r for r in (f"refs/remotes/origin/{name}", f"refs/heads/{name}") if name and _exists(repo, r)]
    return (name, refs) if refs else ("", [])


def merged_branches(repo, refs: list[str]) -> set[str]:
    """The local branches whose tip one of ``refs`` holds."""
    out: set[str] = set()
    for ref in refs:
        out |= {r.removeprefix("refs/heads/") for r in
                _out(repo, "for-each-ref", f"--merged={ref}", "--format=%(refname)", "refs/heads").split()}
    return out


def held(repo, sha: str) -> bool:
    """Whether a branch, local or remote, holds the commit ``sha`` (a detached worktree's HEAD)."""
    return bool(_out(repo, "for-each-ref", "--count=1", f"--contains={sha}", "--format=%(refname)", "refs/heads",
                     "refs/remotes").strip())


def clean(path: str) -> tuple[bool, str]:
    """(clean, why not): nothing to commit, untracked files included, whatever the user's status.showUntrackedFiles.
    No git is run in its submodules, each with a config of its own: :func:`_stuck` keeps a worktree that has one."""
    try:
        r = _git(path, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=dirty")
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"git status failed ({exc})"
    if r.returncode:
        return False, f"git status failed ({r.stderr.strip().splitlines()[-1] if r.stderr.strip() else r.returncode})"
    n = len(r.stdout.splitlines())
    why = f"{n} change(s) not committed" if n else _unsaid(path)
    return not why, why


# git's own files of an operation begun and not ended, whose changes or stash go with the worktree
BUSY = {"rebase-merge": "a rebase", "rebase-apply": "a rebase", "MERGE_HEAD": "a merge", "BISECT_LOG": "a bisect",
        "CHERRY_PICK_HEAD": "a cherry-pick", "REVERT_HEAD": "a revert", "sequencer": "a cherry-pick or a revert"}


def _unsaid(path: str) -> str:
    """What a clean ``git status`` leaves out, '' when nothing: an operation in progress, a file git was told not to
    look at (skip-worktree, assume-unchanged) that is there, so may hold changes; or that git did not answer."""
    try:
        gitdir, listed = _ask(path, "rev-parse", "--absolute-git-dir").strip(), _ask(path, "ls-files", "-v", "-z")
    except NoAnswer:
        return SILENT
    busy = next((what for name, what in BUSY.items() if os.path.exists(os.path.join(gitdir, name))), "")
    if busy:
        return f"{busy} is in progress"
    hidden = keeps.hidden(listed, path)
    return f"git is told not to look at {len(hidden)} file(s) in it: {_few(hidden)}" if hidden else ""


STRANGER = "its .git is not the one its repository made"


def _stranger(repo, path: str) -> str:
    """Why nothing is asked of the listed worktree ``path``: what lies there now is not ``repo``'s, so its config is
    nobody's (brain.gittrust); '' when it is."""
    try:
        common = _ask(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    except NoAnswer:
        return SILENT
    return "" if gittrust.own_worktree(path, common) else STRANGER


def _stamped(trees: list[str], checkout) -> tuple[Path | None, str]:
    """(the main checkout of ``checkout``, '' or why nothing is asked of ``trees``: one is not a worktree of it)."""
    repo = paths.main_checkout(checkout) if checkout else None
    for path in trees:
        why = _stranger(repo, path) if repo else STRANGER
        if why:
            return repo, f"{path}: " + (why if why != STRANGER else "a worktree of another repository than the one stamped")
    return repo, ""


def _stuck(path: str) -> str:
    """Why ``git worktree remove`` would refuse the worktree ``path`` whatever its state, '' when it would not: asked
    before its links go."""
    try:
        gitdir, listed = _ask(path, "rev-parse", "--absolute-git-dir").strip(), _ask(path, "ls-files", "-s")
    except NoAnswer:
        return SILENT
    if os.path.exists(os.path.join(gitdir, "locked")):
        return "locked"
    if any(x.startswith("160000 ") for x in listed.splitlines()):
        return "it has submodules, which git removes only by --force"
    return ""


def _left_behind(repo, wt: Worktree) -> str:
    """Why a detached worktree stays for commits its own HEAD was on that no branch, tag nor its HEAD holds: made there,
    then left by a checkout, they go with its reflog; '' when none."""
    try:
        was = set(_ask(wt.path, "log", "-g", "--format=%H", "HEAD").split())
        n = len(was - set(_ask(repo, "rev-list", "--branches", "--remotes", "--tags", wt.head).split())) if was else 0
    except NoAnswer:
        return SILENT
    return f"{n} commit(s) made in it that no branch holds" if n else ""


def _regenerable(rel: str) -> bool:
    """By its name alone (the archive guard's reading: brain.guards); a removal asks :func:`brain.keeps.lost`."""
    parts = [x for x in rel.replace("\\", "/").split("/") if x]
    return any(x in REGENERABLE or x.endswith(REGENERABLE_ENDS) or x.startswith(".coverage") for x in parts)


def _app_own(path: str, rel: str) -> bool:
    """The Claude app's own file at the worktree's top (``.claude/settings.local.json``), or a ``.claude/`` folder
    holding nothing else: the app writes it, no work is lost with it (wi-brain-auto-cleanup-on-merge). A hand-placed
    file there (plans, commands, ``.claude/worktrees``) still keeps the worktree."""
    parts = [x for x in rel.replace("\\", "/").split("/") if x]
    if not parts or parts[0] != APP_DIR:
        return False
    if len(parts) > 1:
        return len(parts) == 2 and parts[1] in APP_FILES
    try:
        return all(e.name in APP_FILES and e.is_file(follow_symlinks=False)
                   for e in os.scandir(os.path.join(path, APP_DIR)))
    except OSError:
        return False


def lost_ignored(path: str) -> tuple[list[str], str]:
    """(the paths git ignores in the worktree ``path`` that ``git worktree remove`` would delete with it, what a command
    rebuilds aside (:func:`brain.keeps.lost`); why they could not be listed). ``git status --porcelain`` and git's own check
    before a removal both skip ignored files: a hand-placed ``.env``, local data or outputs go without a word."""
    try:
        r = _git(path, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory",
                 "--no-empty-directory")
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"git ls-files failed ({exc})"
    if r.returncode:
        return [], f"git ls-files failed ({r.stderr.strip().splitlines()[-1] if r.stderr.strip() else r.returncode})"
    return sorted(lost for x in r.stdout.split("\0")
                  if x and not _app_own(path, x) and not _folder_link(os.path.join(path, x.rstrip("/")))
                  for lost in keeps.lost(path, x)), ""


def _folder_link(path: str) -> bool:
    """A junction, or a symbolic link to a folder: tidy unlinks it before the removal, never following it, so what it
    points to is not lost (a node_modules junction into a production checkout)."""
    try:
        if os.path.islink(path):
            return os.path.isdir(path)
        return getattr(os.lstat(path), "st_reparse_tag", 0) == JUNCTION
    except OSError:
        return False


def _few(names: list[str], n: int = 3) -> str:
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def _ignored_why(lost: list[str], err: str) -> str:
    if err:
        return err
    return f"it holds {len(lost)} ignored path(s) git would delete with it: {_few(lost)}" if lost else ""


def ignored_refusal(path: str) -> str:
    """Why a removal no one asked for keeps the worktree ``path`` for what git ignores in it; '' when nothing."""
    return _ignored_why(*lost_ignored(path))


def last_activity(path: str) -> float:
    """When the worktree's HEAD last moved (its reflog, its HEAD file) or committed, as a timestamp; 0 when unknown."""
    times = []
    gitdir = _out(path, "rev-parse", "--absolute-git-dir").strip()
    for name in ("logs/HEAD", "HEAD"):
        try:
            times.append(os.path.getmtime(os.path.join(gitdir, name)) if gitdir else 0)
        except OSError:
            pass
    ct = _out(path, "log", "-1", "--format=%ct").strip()
    if ct.isdigit():
        times.append(float(ct))
    return max(times, default=0.0)


# --- the desktop app's sessions ----------------------------------------------------------------------------------

@dataclass
class AppState:
    seen: bool = False
    leases: dict[str, str] = field(default_factory=dict)      # worktree folder -> the session leasing it
    sessions: dict[str, dict] = field(default_factory=dict)   # session id -> {cwd, archived}
    cli: dict[str, str] = field(default_factory=dict)        # Claude Code session id (a transcript's) -> session id
    holds: object = None   # what this user's processes hold (brain.tempsweep.holds), read once when a worktree asks
    night: tuple | None = None   # night_queue(), read once when a worktree asks


def app_state() -> AppState:
    """What the Claude desktop app knows of its worktrees and sessions (``%LOCALAPPDATA%/Claude-Data/*``), read only;
    an empty state when it is not on this machine."""
    st = AppState()
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return st
    for f in sorted(Path(base).glob("Claude-Data/*/git-worktrees.json")):
        st.seen = True
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for w in ((data.get("worktrees") or {}) if isinstance(data, dict) else {}).values():
            if isinstance(w, dict) and w.get("path") and w.get("leasedBy"):
                st.leases[_norm(w["path"])] = str(w["leasedBy"])
    for f in Path(base).glob("Claude-Data/*/claude-code-sessions/**/local_*.json"):
        st.seen = True
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("sessionId"):
            st.sessions[str(data["sessionId"])] = {"cwd": _norm(data.get("cwd") or ""),
                                                   "archived": bool(data.get("isArchived"))}
            cli = str(data.get("cliSessionId") or "")   # two accounts may know one: open in either, it is open
            if cli and (cli not in st.cli or st.sessions[st.cli[cli]]["archived"]):
                st.cli[cli] = str(data["sessionId"])
    return st


def session_state(path: str, st: AppState) -> tuple[str, str]:
    """(state, the session it names) of a worktree in the app's eyes: live, archived, gone, or unknown when the app
    knows no session of it."""
    ids = {st.leases[_norm(path)]} if _norm(path) in st.leases else set()
    ids |= {sid for sid, s in st.sessions.items() if s["cwd"] and _inside(s["cwd"], path)}
    if not ids:
        return "unknown", ""
    live = sorted(sid for sid in ids if sid in st.sessions and not st.sessions[sid]["archived"])
    if live:
        return "live", live[0]
    archived = sorted(sid for sid in ids if sid in st.sessions)
    return ("archived", archived[0]) if archived else ("gone", sorted(ids)[0])


# --- the night's lots ---------------------------------------------------------------------------------------------

def night_queue() -> tuple[list[tuple[str, str]], str]:
    """([(folder, lot's id)] of the lots queued for the night, why the queue cannot be read)."""
    from . import nightqueue
    state = nightqueue.load_queue(aside=False)
    return ([(str(x["cwd"]), str(x.get("id") or "?")) for x in nightqueue.lots_of(state) if x.get("cwd")],
            "" if state.writable else f"the night queue cannot be read here ({state.status})")


def night_refusal(path: str, queue: tuple[list[tuple[str, str]], str] | None = None) -> str:
    """Why the night's queue keeps the worktree ``path``: a lot of it runs there, or it cannot be read; '' when it does
    not."""
    lots, err = night_queue() if queue is None else queue
    real = os.path.realpath(path)   # a lot's folder may be named through a junction
    lot = next((name for folder, name in lots if _inside(folder, path) or _inside(os.path.realpath(folder), real)), "")
    return f"the night queue's lot {lot} runs in it" if lot else err


# --- links a worktree holds --------------------------------------------------------------------------------------

def _is_dir_link(entry: os.DirEntry) -> bool:
    """A junction, or a symbolic link to a folder."""
    try:
        if entry.is_symlink():
            return os.path.isdir(entry.path)
        return getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) == JUNCTION
    except OSError:
        return False


def dir_links(root: str) -> list[str]:
    """The junctions and links to folders under ``root``, not followed, its .git skipped."""
    out, stack = [], [root]
    while stack:
        d = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            if d == root and e.name == ".git":
                continue
            if _is_dir_link(e):
                out.append(e.path)
            else:
                try:
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                except OSError:
                    pass
    return sorted(out)


def untracked_links(path: str) -> list[str]:
    """The folder links of the worktree ``path`` that git does not track (git places none: a junction is local)."""
    return [p for p in dir_links(path)
            if _git(path, "ls-files", "--error-unmatch", "--", os.path.relpath(p, path)).returncode]


def _unlink(path: str) -> None:
    """Remove the link itself, never what it points to: rmdir for a junction or a folder link on Windows."""
    try:
        os.unlink(path)
    except OSError:
        os.rmdir(path)


# --- the plan ----------------------------------------------------------------------------------------------------

@dataclass
class Step:
    kind: str      # worktree, branch, prune, remote, orphan, maintenance
    target: str
    remove: bool
    why: str
    links: list[str] = field(default_factory=list)   # a worktree's folder links to remove first
    into_production: list[str] = field(default_factory=list)
    after: str = ""   # a branch's worktree, removed first
    merged: bool = False   # a stale worktree on a merged branch, or detached on a commit the default branch holds
    ignored: list[str] = field(default_factory=list)   # what git ignores in a worktree and deletes with it
    for_ignored: bool = False   # a stale worktree kept only for what git ignores in it (--include-ignored removes it)
    head: str = ""   # a worktree's HEAD when judged: one that moved since is kept


@dataclass
class RepoPlan:
    project: str
    name: str
    path: str
    production: bool
    default: str = ""
    error: str = ""
    steps: list[Step] = field(default_factory=list)
    remote: list[str] | None = None    # merged remote branches (--remote), None when not asked
    remote_note: str = ""
    keep_ignored: bool = False   # a removal no one asked for (close, refresh): a worktree with ignored files stays
    pr_heads: dict[str, str] = field(default_factory=dict)   # branch -> the head commit its merged PR had

    def of(self, kind: str, remove: bool | None = None) -> list[Step]:
        return [s for s in self.steps if s.kind == kind and (remove is None or s.remove == remove)]


def _repos(p: projects.Project, silent: list | None = None) -> list[tuple[str, Path, bool]]:
    """(name, folder, production) of each git repository of ``p``, once each (by their common git folder); one that
    git does not answer for (a timeout, a broken config) goes to ``silent``, a folder in no repository nowhere."""
    try:
        repos = [(r.name, r.path, r.production) for r in projects.repos_of(p)]
    except projects.RepoError:
        prod = {_norm(x) for x in p.production}
        repos = [(Path(x).name.lower(), Path(x), _norm(x) in prod) for x in [p.root, *p.production]]
    out, seen = [], set()
    for name, path, prod in repos:
        common = _out(path, "rev-parse", "--path-format=absolute", "--git-common-dir").strip() if path.is_dir() else ""
        if not common and silent is not None and any(os.path.lexists(d / ".git") for d in (path, *path.parents)):
            silent.append((name, path, prod))
        if not common or _norm(common) in seen:
            continue
        seen.add(_norm(common))
        out.append((name, path, prod))
    return out


def _ago(ts: float, now: float) -> str:
    h = (now - ts) / 3600
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.0f} days"


def plan_repo(project: str, name: str, repo: Path, production: bool, *, remote: bool = False,
              state: list | None = None, now: float | None = None, cwd: str | None = None,
              prod_roots: list[str] | None = None, recent: bool = True, keep_ignored: bool = False,
              pr_heads: dict[str, str] | None = None, prs: bool = False) -> RepoPlan:
    """What tidy would do in one repo. ``state`` is a one-slot cache of the app's state, read when a linked worktree
    needs it. ``recent`` False drops the idle rule for a worktree no session is known to hold (brain close: the PR's
    merge says its work ended); every other refusal stays. ``keep_ignored`` keeps a worktree holding ignored files
    git would delete with it (a removal no one asked for). ``pr_heads`` maps a branch to the head commit its merged PR
    had: the branch counts as merged when that commit holds its tip (a squash or rebase merge leaves no ancestry).
    ``prs`` (brain tidy, never a check) asks gh whose PR a detached commit no branch holds is (:func:`closed_pr`)."""
    now = time.time() if now is None else now
    on_pr = closed_pr(repo) if prs else None
    cwd = cwd or os.getcwd()
    state = [] if state is None else state   # the app's state and the process table, read once per plan
    rp = RepoPlan(project, name, str(paths.main_checkout(repo) or repo), production, keep_ignored=keep_ignored)
    rp.default, refs = default_branch(repo)
    if not refs:
        names = {x.rsplit("/", 1)[-1] for x in _ask(repo, "for-each-ref", "--format=%(refname)").split()}
        if names & {*KEEP, "HEAD"}:   # there is one, which a call that failed did not give
            raise NoAnswer("its default branch cannot be read")
        rp.error = "no default branch (origin/HEAD, main or master)"
        return rp
    merged = merged_branches(repo, refs)
    beyond: dict[str, str] = {}   # a PR's head branch with commits its PR did not merge -> why it stays
    for b, sha in (pr_heads or {}).items():
        tip = _out(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{b}").strip()
        if not tip or not sha or b in merged:
            continue
        if _git_ok(repo, "merge-base", "--is-ancestor", tip, sha):
            merged.add(b)
            rp.pr_heads[b] = sha
        else:
            here = "" if _exists(repo, sha + "^{commit}") else ", not fetched here"
            beyond[b] = f"{b} holds commits its PR did not merge (its tip {tip[:8]} is not on its head {sha[:8]}{here})"
    staying: dict[str, str] = {}   # branch -> the worktree that keeps it checked out
    leaving: dict[str, str] = {}   # branch -> its stale worktree
    app_branch: dict[str, str] = {}   # claude/<folder> -> the linked worktree <folder> that stays, cut on it
    for wt in worktrees(repo):
        if wt.main:
            if wt.branch:
                staying[wt.branch] = wt.path
            continue
        if wt.prunable or not os.path.isdir(wt.path):
            why = _gone_stays(wt, repo, production)
            rp.steps.append(Step("prune", wt.path, not why, "its folder is gone" + why))
            if why and wt.branch:   # git refuses to delete the branch of a record that stays
                staying[wt.branch] = wt.path
            continue
        why, remove = _stale(wt, repo, merged, state, now, cwd, recent, on_pr)
        if not remove and wt.branch in beyond and why.endswith("is not merged"):
            why = beyond[wt.branch]
        lost: list[str] = []
        for_ignored = False
        if remove:
            lost, err = lost_ignored(wt.path)
            if keep_ignored and (err or lost):
                why, remove, for_ignored = _ignored_why(lost, err), False, True
        step = Step("worktree", wt.path, remove, why, ignored=lost if remove else [], for_ignored=for_ignored,
                    head=wt.head)
        if remove:
            step.merged = bool(wt.branch) or any(_git_ok(repo, "merge-base", "--is-ancestor", wt.head, r) for r in refs)
            step.links = untracked_links(wt.path)
            roots = guards.production_roots() if prod_roots is None else prod_roots
            step.into_production = [lk for lk in step.links
                                    if guards.in_production(os.path.realpath(lk), roots)]
            if wt.branch:
                leaving[wt.branch] = wt.path
        else:
            if wt.branch:
                staying[wt.branch] = wt.path
            app_branch[APP_BRANCH + Path(wt.path).name] = wt.path
        rp.steps.append(step)
    for b in sorted(merged):
        if b == rp.default or b in KEEP:
            continue
        if b in staying:
            rp.steps.append(Step("branch", b, False, f"checked out in {staying[b]}"))
        elif b in app_branch:   # the app's own: its session may still switch back to it or archive it
            rp.steps.append(Step("branch", b, False, f"the app's branch of {app_branch[b]}, which stays"))
        else:
            rp.steps.append(Step("branch", b, True, "after its worktree" if b in leaving else "merged",
                                 after=leaving.get(b, "")))
    if remote:
        rp.remote, rp.remote_note = remote_merged(repo, rp.default, {**app_branch, **staying})
    if prs and not production:   # brain tidy's own plan: a check, a refresh and a close look for no residue
        from . import tidyorphans
        rp.steps += tidyorphans.plan(repo, Path(rp.path), refs, state, now, cwd) + _maintenance(repo, rp.path)
    return rp


def _maintenance(repo: Path, main: str) -> list[Step]:
    """The step that packs a repository's loose objects, once there are LOOSE of them."""
    said = dict(x.split(": ", 1) for x in _out(repo, "count-objects", "-v").splitlines() if ": " in x)
    n = int(said["count"]) if said.get("count", "").isdigit() else 0
    return [Step("maintenance", main, True, f"{n} loose objects")] if n >= LOOSE else []


def _gone_stays(wt: Worktree, repo: Path, production: bool) -> str:
    """Why git keeps its record of a worktree whose folder is gone, '' when it may forget it."""
    if production:
        return "; a production checkout's: git worktree prune is the owner's"
    if wt.locked:
        return ", locked"
    doubt = maybe_there(wt.path)
    if doubt:
        return doubt
    if not wt.branch and not held(repo, wt.head):
        return ", and no branch holds its commit"
    return ""


def maybe_there(path: str) -> str:
    """Why the missing worktree ``path`` may still be somewhere, '' when it was surely removed (brain.keeps)."""
    new = keeps.renamed(path)
    if new:
        return f", renamed {new} by hand: git worktree repair {new}"
    return "" if keeps.surely_gone(path) else ", the one above it missing or with no other folder: a disk not mounted, maybe"


def _stale(wt: Worktree, repo: Path, merged: set[str], state: list | None, now: float,
           cwd: str, recent: bool = True, on_pr=None) -> tuple[str, bool]:
    """(why, stale) for a linked worktree. ``on_pr(sha)`` gives (the PR that holds a detached commit no branch holds,
    why it may not go), asked last; None: such a worktree stays."""
    if wt.locked:
        return "locked", False
    if _inside(cwd, wt.path):
        return CURRENT, False
    if wt.branch and wt.branch not in merged:
        return f"{wt.branch} is not merged", False
    unheld = not wt.branch and not held(repo, wt.head)
    if unheld and on_pr is None:
        return UNHELD, False
    if state is not None and not state:
        state.append(app_state())
    st = state[0] if state else app_state()
    if st.night is None:
        st.night = night_queue()
    queued = night_refusal(wt.path, st.night)
    if queued:
        return queued, False
    known, sid = session_state(wt.path, st)
    if known == "live":
        return f"session {sid} is open", False
    if st.holds is None:
        from . import tempsweep
        st.holds = tempsweep.holds()
    pid = st.holds.holder(wt.path)   # without a process table, by Claude Code's own records alone
    if pid:   # a live session's process works there, whatever the app's files say (none on Linux)
        return st.holds.says(pid), False
    strange = _stranger(repo, wt.path)   # before the first git run in it
    if strange:
        return strange, False
    if known in ("archived", "gone"):
        idle = f"session {sid} {known}"
    elif not recent:
        idle = "no session known, its PR merged"
    else:
        last = last_activity(wt.path)
        if not last:
            return f"no session known, and {SILENT}: its last activity cannot be told", False
        if now - last < RECENT_HOURS * 3600:
            return f"no session known, active {_ago(last, now)} ago", False
        idle = f"no session known, idle {_ago(last, now)}"
    why = _stuck(wt.path) or clean(wt.path)[1]   # its submodules first: git status opens each one's repository
    if not why and not wt.branch:
        why = _left_behind(repo, wt)
    if why:
        return why, False
    where = f"on {wt.branch} (merged)" if wt.branch else "detached"
    if unheld:
        pr, why = on_pr(wt.head)
        if why:
            return why, False
        where = f"detached on {pr}"
    return f"{where}, clean, {idle}", True


UNHELD = "detached on a commit no branch holds"


def pr_list(repo) -> list[dict] | None:
    """The repo's last 1,000 PRs ({number, state, headRefOid}), as gh lists them; None when it cannot."""
    try:
        r = subprocess.run(["gh", "pr", "list", "--state", "all", "--json", "number,state,headRefOid", "--limit",
                            "1000"], cwd=str(repo), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        rows = json.loads(r.stdout or "null") if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(rows, list):
        return None
    return [x for x in rows if isinstance(x, dict) and x.get("headRefOid") and x.get("number")]


def closed_pr(repo):
    """The ``on_pr`` of brain tidy (:func:`_stale`), for a review's worktree left on a PR's head: a commit no branch
    holds goes only when it is on the head of a merged or closed PR, which GitHub keeps (``refs/pull/<n>/head``), and of
    no open one. gh is asked once per repo, and only when such a worktree is there and nothing else keeps it."""
    asked: list = []

    def on_pr(sha: str) -> tuple[str, str]:
        if not asked:
            on_branches = set(_out(repo, "rev-list", "--branches", "--remotes").split())
            rows = pr_list(repo)
            # a head a branch holds cannot hold a commit no branch holds: left out, not asked of git one by one
            asked.append(None if rows is None else [x for x in rows if x["headRefOid"] not in on_branches])
        if asked[0] is None:
            return "", f"{UNHELD} (gh did not list the PRs)"
        on = [x for x in asked[0] if x["headRefOid"] == sha
              or _git_ok(repo, "merge-base", "--is-ancestor", sha, x["headRefOid"])]
        still = next((x for x in on if x.get("state") not in ("MERGED", "CLOSED")), None)
        if still:
            return "", f"detached on PR {still['number']}, still open"
        if not on:
            return "", UNHELD
        return f"PR {on[0]['number']} ({on[0]['state'].lower()})", ""
    return on_pr


def remove_review_trees(trees: list[str], head: str = "", checkout=None) -> tuple[list[str], str]:
    """(what was removed, why one stays): the git worktrees ``trees`` of a review's scratch folder, each removed by git
    under brain tidy's own rules (:func:`_stale`, what git ignores: :func:`lost_ignored`), its review's stamp
    standing for the idle rule and for a branch on ``head``, the commit it stamped (its PR holds it). All or none: one
    that stays keeps the others. ``checkout`` is the one stamped, where a person works: a worktree of another repository,
    unpacked beside it perhaps, stays, and git is not asked about it (brain.gittrust)."""
    def on_pr(sha: str) -> tuple[str, str]:
        return ("the stamped head", "") if head and sha == head else ("", UNHELD)
    plans, state, now = [], [], time.time()
    repo, foreign = _stamped(trees, checkout)
    if foreign:
        return [], foreign
    for path in trees:
        wt = next((w for w in worktrees(repo) if _norm(os.path.realpath(w.path)) == _norm(os.path.realpath(path))),
                  None)
        if wt is None or wt.main:
            return [], f"{path}: git does not list this worktree"
        why, stale = _stale(wt, repo, merged_branches(repo, default_branch(repo)[1]), state, now, os.getcwd(), False,
                            on_pr)
        why = why if not stale else ignored_refusal(wt.path)
        if why:
            return [], f"{path}: {why}"
        step = Step("worktree", wt.path, True, "its review is stamped", links=untracked_links(wt.path), head=wt.head)
        plans.append(RepoPlan("", Path(repo).name, str(repo), False, steps=[step], keep_ignored=True))
    lines = [x for rp in plans for x in apply_repo(rp)]
    left = next((x for x in lines if x.startswith(("kept", "failed"))), "")
    return [x for x in lines if x != left], left.removeprefix("kept ")


def remote_merged(repo: Path, default: str, staying: dict[str, str] | None = None) -> tuple[list[str], str]:
    """(origin's branches merged into origin/<default>, a note): read with git ls-remote (no fetch); a branch whose
    commit is not here yet is not listed; kept: one a worktree that stays has checked out (``staying``: its session
    may push again), and the heads of open PRs when gh answers."""
    ref = f"refs/remotes/origin/{default}"
    if not _exists(repo, ref):
        return [], f"no {ref}"
    try:
        r = net.call(f"git-remote:{Path(repo).name}", lambda: _git(repo, "ls-remote", "--heads", "origin", timeout=60),
                     retries=0)   # its breaker (brain.net): a remote that timed out is skipped for a window
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"git ls-remote failed ({exc})"
    if r.returncode:
        return [], f"git ls-remote failed ({r.stderr.strip().splitlines()[-1] if r.stderr.strip() else r.returncode})"
    held_by = set(_out(repo, "rev-list", ref).split())
    heads = [(sha, name.removeprefix("refs/heads/")) for sha, _, name in
             (line.partition("\t") for line in r.stdout.splitlines()) if name.startswith("refs/heads/")]
    out = sorted(n for sha, n in heads if sha in held_by and n != default and n not in KEEP)
    open_heads, note = _open_pr_heads(repo)
    notes = [note] if note else []
    for what, keep in (("checked out in a worktree that stays", set(staying or {})),
                       ("the head of an open PR", open_heads)):
        kept = [n for n in out if n in keep]
        out = [n for n in out if n not in keep]
        if kept:
            notes.append(f"{len(kept)} kept, {what}: {', '.join(kept)}")
    return out, "; ".join([f"against origin/{default} as last fetched", *notes])


def _open_pr_heads(repo: Path) -> tuple[set[str], str]:
    try:
        # no breaker here (brain.net): the open PRs' heads protect branches from --apply, so gh is always asked
        r = subprocess.run(["gh", "pr", "list", "--state", "open", "--json", "headRefName", "--limit", "500"],
                           cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            return {p["headRefName"] for p in json.loads(r.stdout or "[]")}, ""
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        pass
    return set(), "gh did not list the open PRs: their heads are not told apart"


def plan(scope: list[projects.Project], *, remote: bool = False, keep_ignored: bool = True,
         prs: bool = False) -> list[RepoPlan]:
    """tidy's plan of each repo of ``scope``. ``keep_ignored`` (the default) keeps a worktree holding files git
    ignores and would delete with it (a .env, local data, outputs); brain tidy --include-ignored plans without it.
    ``prs``: brain tidy's, which may ask gh (:func:`plan_repo`)."""
    state: list = []
    roots = guards.production_roots()
    out = []
    for p in scope:
        if not p.root.is_dir():
            out.append(RepoPlan(p.name, p.name, str(p.root), False, error="its root is not on this machine"))
            continue
        silent: list = []
        repos = _repos(p, silent)
        out += [RepoPlan(p.name, name, str(path), prod, error=f"{NOT_PLANNED}: {SILENT}") for name, path, prod in silent]
        for name, path, prod in repos:
            try:
                out.append(plan_repo(p.name, name, path, prod, remote=remote, state=state, prod_roots=roots,
                                     keep_ignored=keep_ignored, prs=prs))
            except (OSError, ValueError, subprocess.SubprocessError) as exc:   # the other repos are still tidied
                out.append(RepoPlan(p.name, name, str(path), prod, error=f"{NOT_PLANNED}: {_one_line(exc)}"))
    return out


# --- doing it ----------------------------------------------------------------------------------------------------

def _run(repo, *args: str, timeout: float = 120) -> tuple[bool, str]:
    try:
        r = _git(repo, *args, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    text = (r.stderr or r.stdout).strip().splitlines()
    return r.returncode == 0, text[-1] if text else ""


def delete_merged(repo, branch: str, holders: list[str]) -> tuple[bool, str]:
    """Delete the local ``branch`` once one of ``holders`` (origin/<default>, the local <default>) holds its tip.

    ``git branch -d`` goes first: it refuses a branch checked out in any worktree, being rebased or bisected, and
    removes the branch's config. Only when it refuses for « not fully merged » (it judged against the clone's own HEAD
    or the branch's upstream, so a clone whose main lags refused every branch merged since) is the tip read, checked
    against the holders and removed by ``git update-ref --no-deref -d`` with that value: a branch moved in between is
    kept, a symbolic branch is never followed to its target. Never -D."""
    ref = f"refs/heads/{branch}"
    if _git_ok(repo, "symbolic-ref", "-q", ref):
        return False, "a symbolic branch, left alone"
    try:
        r = _git(repo, "-c", "advice.forceDeleteBranch=false", "branch", "-d", branch, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    err = (r.stderr or r.stdout).strip()
    if r.returncode == 0 or "not fully merged" not in err:
        return r.returncode == 0, (err.splitlines() or [""])[0]
    sha = _out(repo, "rev-parse", "--verify", "--quiet", ref).strip()
    if not sha:
        return False, "no such branch"
    if not any(_git_ok(repo, "merge-base", "--is-ancestor", sha, h) for h in holders):
        names = [h.removeprefix("refs/remotes/").removeprefix("refs/heads/") for h in holders]
        return False, f"not merged into {' or '.join(names) or 'a default branch'}"
    ok, msg = _run(repo, "update-ref", "--no-deref", "-d", ref, sha)
    if ok:
        _git_ok(repo, "config", "--remove-section", f"branch.{branch}")   # none is fine
    return ok, msg


def _git_ok(repo, *args: str) -> bool:
    try:
        return _git(repo, *args).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _changed(s: Step, rp: RepoPlan) -> str:
    """Why a worktree the plan removes stays now (the plan may be minutes old), '' when it still may go: each rule
    asked again, and its HEAD, which a commit made there meanwhile moved."""
    from . import tempsweep
    why = (_stranger(rp.path, s.target) or _stuck(s.target) or clean(s.target)[1] or night_refusal(s.target))
    if not why and s.head and _out(s.target, "rev-parse", "HEAD").strip() != s.head:
        why = "its HEAD moved since the plan"
    if not why:
        h = tempsweep.holds()
        pid = h.holder(s.target)
        why = h.says(pid) if pid else ""
    return why or (ignored_refusal(s.target) if rp.keep_ignored else "")


def apply_repo(rp: RepoPlan, *, remote: bool = False, env: dict | None = None,
               lines: list[str] | None = None) -> list[str]:
    """Remove what the plan marks, in order: the records of folders gone, stale worktrees (their folder links first), the merged
    branches, then (--remote, outside a Claude Code session's shell) origin's merged branches. One line each."""
    lines = [] if lines is None else lines   # brain tidy's writes each one in its log as it comes
    gone: set[str] = set()
    # first: the last worktree removed beside one leaves an empty folder, which reads as a disk that is away
    for s in rp.of("prune", True):   # one by one: git worktree prune would forget those that stay too
        why = "its folder is back" if os.path.lexists(s.target) else maybe_there(s.target)
        if why:
            lines.append(f"kept {s.target}: {why.removeprefix(', ')}")
            continue
        ok, msg = _run(rp.path, "worktree", "remove", s.target)
        lines.append(f"pruned {s.target}, whose folder is gone" if ok else f"failed: git worktree remove {s.target}: {msg}")
    for s in rp.of("worktree", True):
        why = _changed(s, rp) or keepsheld.busy(s.target)
        if why:
            lines.append(f"kept {s.target}: {why}")
            continue
        for lk in s.links:
            try:
                _unlink(lk)
                lines.append(f"unlinked {lk}" + (" (into production)" if lk in s.into_production else ""))
            except OSError as exc:
                lines.append(f"failed to unlink {lk}: {exc}")
        ok, msg = _run(rp.path, "worktree", "remove", s.target)
        lines.append(f"removed worktree {s.target}" if ok else f"failed: git worktree remove {s.target}: {msg}")
        if ok:
            gone.add(s.target)
    holders = default_branch(rp.path)[1] if rp.of("branch", True) or rp.of("orphan", True) else []
    for s in rp.of("orphan", True):
        from . import tidyorphans
        lines.append(tidyorphans.remove(rp.path, s.target, holders))
    for s in rp.of("branch", True):
        if s.after and s.after not in gone:
            lines.append(f"kept {s.target}: its worktree stays")
            continue
        ok, msg = delete_merged(rp.path, s.target, holders + ([rp.pr_heads[s.target]] if s.target in rp.pr_heads
                                                              else []))
        lines.append(f"deleted branch {s.target}" if ok else f"failed: delete {s.target}: {msg}")
    for s in rp.of("maintenance", True):
        ok, msg = _run(rp.path, "maintenance", "run", "--quiet", "--task=loose-objects", timeout=600)
        lines.append(f"packed the loose objects of {s.target} ({s.why}; the next run deletes the loose copies)" if ok
                     else f"failed: git maintenance run in {s.target}: {msg}")
    if remote and rp.remote:
        for x in apply_remote(rp, env):
            lines.append(x)
    return lines


def queue_command(rp: RepoPlan) -> list[str]:
    """The brain queue add that puts the deletion of ``rp``'s merged remote branches to the owner, as words."""
    run = ["brain", "tidy", "--project", rp.project, "--remote", "--apply"]
    return ["brain", "queue", "add", "--kind", "action", "--title",
            f"Delete the {len(rp.remote or [])} merged remote branches of {rp.name}",
            "--what", f"{' '.join(run)}: git push origin --delete, the branches origin/{rp.default} holds "
                      f"(brain tidy --project {rp.project} --remote lists them)",
            "--command", " ".join(run), "--item", "wi-brain-tidy"]


def apply_remote(rp: RepoPlan, env: dict | None = None) -> list[str]:
    from . import detail   # here: detail imports the cockpit, which brain next and queue never need (tidy's importers)
    why = detail.refused(env)
    if why:
        return [f"remote: {len(rp.remote or [])} merged branch(es) left: {why}; put it to "
                f"{config.owner_of()}: {shlex.join(queue_command(rp))}"]
    from . import branches   # the archive step first (config.json branches.archive), then the deletion
    return branches.delete_remote(rp.path, list(rp.remote or []), default_branch(rp.path)[1], repo_name=rp.name)


# --- views -------------------------------------------------------------------------------------------------------

def _wrap(prefix: str, names: list[str]) -> list[str]:
    return textwrap.wrap(", ".join(names), width=118, initial_indent=prefix, subsequent_indent=" " * len(prefix),
                         break_on_hyphens=False, break_long_words=False)


def render(rp: RepoPlan, *, remote: bool = False) -> list[str]:
    head = f"== {rp.project}: {rp.name} ({Path(rp.path).as_posix()})" + (", production" if rp.production else "")
    if rp.error:
        return [f"{head}: {rp.error}"]
    out = [f"{head}, default {rp.default}"]
    wts = rp.of("worktree")
    gone = rp.of("prune")
    out.append(f"worktrees: {len(wts) + len(gone)} linked, {len(rp.of('worktree', True))} stale"
               + (f", {len(gone)} whose folder is gone" if gone else ""))
    for s in wts + gone:
        verb = "remove" if s.remove else "keep  "
        out.append(f"  {verb} {Path(s.target).as_posix()}: {s.why}")
        if s.ignored:
            out += _wrap("         and with it what git ignores there: ", s.ignored)
        for lk in s.links:
            out.append(f"         then unlink {Path(lk).as_posix()}" +
                       (" (a junction into production)" if lk in s.into_production else ""))
    orphans = rp.of("orphan")
    if orphans:
        out.append(f"folders git no longer knows: {len(orphans)}, {len(rp.of('orphan', True))} to remove")
    for s in orphans:
        out.append(f"  {'remove' if s.remove else 'keep  '} {Path(s.target).as_posix()}: {s.why}"
                   + (f"; {len(s.links)} link(s) in it, unlinked, never followed" if s.links else ""))
    out += [f"maintenance: {s.why} to pack (git maintenance run --task=loose-objects)" for s in rp.of("maintenance")]
    gone_b = [s.target for s in rp.of("branch", True)]
    kept_b = rp.of("branch", False)
    out.append(f"branches: {len(gone_b) + len(kept_b)} merged into {rp.default}, {len(gone_b)} to delete")
    if gone_b:
        out += _wrap("  delete ", gone_b)
    out += [f"  keep   {s.target}: {s.why}" for s in kept_b]
    if remote:
        names = rp.remote or []
        out.append(f"remote: {len(names)} merged branch(es) of origin" + (f" ({rp.remote_note})" if rp.remote_note
                                                                          else ""))
        if names:
            from . import branches
            out += _wrap("  delete ", names)
            out.append(f"  {branches.plan_note(branches.slug_of(rp.path))}")
    return out


def counts(plans: list[RepoPlan]) -> dict:
    return {"worktrees": sum(len(rp.of("worktree", True)) for rp in plans),
            "pruned": sum(len(rp.of("prune", True)) for rp in plans),
            "branches": sum(len(rp.of("branch", True)) for rp in plans),
            "orphans": sum(len(rp.of("orphan", True)) for rp in plans),
            "remote": sum(len(rp.remote or []) for rp in plans),
            "for_ignored": sum(1 for rp in plans for s in rp.of("worktree", False) if s.for_ignored)}


def main(scope: list[projects.Project], *, remote: bool = False, apply: bool = False, as_json: bool = False,
         env: dict | None = None, include_ignored: bool = False) -> int:
    """brain tidy: the plan, then --apply. A worktree holding files git ignores (and ``git worktree remove`` would
    delete without asking) stays unless ``include_ignored`` (--include-ignored), which removes it with them, named in
    the plan."""
    plans = plan(scope, remote=remote, keep_ignored=not include_ignored, prs=True)
    # judged before any worktree goes, and that plan alone applied: what --json and the dry run name
    sweeps, unplanned = _temp_sweeps()
    if as_json and not apply:
        if not include_ignored:
            hygiene_after(scope, plans, set())
        print(json.dumps([asdict(rp) for rp in [*plans, *_temp_plan(sweeps, unplanned)]], ensure_ascii=False, indent=1))
        return 0
    failed, failed_in, left = False, set(), []
    done = 0   # the lines logged
    for rp in plans:
        print("\n".join(render(rp, remote=remote)))
        if apply and (not rp.error or rp.error.startswith(NOT_PLANNED)):
            lines = _applied(rp, remote, env)
            if any(ln.startswith("failed") for ln in lines):
                failed = True
            if not _all_done(lines):
                failed_in.add(rp.project)
            print("\n".join(f"  {ln}" for ln in lines) or "  nothing to remove")
            done += len(lines)
            left.append(replace(rp, steps=[s for s in rp.steps if not s.remove]))
        else:
            left.append(rp)
    if not include_ignored:   # the plan brain check's line counts (with --include-ignored, another plan)
        hygiene_after(scope, left, failed_in)
    swept = _sweep(sweeps, unplanned, apply)
    failed = any(ln.startswith("failed") for ln in swept) or failed
    if apply and not done + len(swept):
        _log("nothing to remove")   # it ran
    n = counts(plans)
    total = (f"{n['worktrees']} stale worktree(s), {n['branches']} merged branch(es)"
             + (f", {n['pruned']} worktree(s) to prune" if n["pruned"] else "")
             + (f", {n['orphans']} folder(s) git no longer knows" if n["orphans"] else "")
             + (f", {n['remote']} merged remote branch(es)" if remote else ""))
    if apply:
        print(f"tidy: applied ({total})" + ("; some steps failed" if failed else ""))
    else:
        more = " --remote" if remote else ""
        print(f"tidy: dry run, nothing removed: {total}; brain tidy{more} --apply removes them"
              + (f" (the remote ones: {config.owner_of()}'s, from their terminal or the queue)" if remote else ""))
    if n["for_ignored"]:
        print(f"tidy: {n['for_ignored']} stale worktree(s) kept for the files git ignores in them (named above): "
              "brain tidy --apply --include-ignored removes them with those files")
    return 1 if failed else 0


NOT_PLANNED = "not planned"   # a repo, or the temp folders, an error kept from the plan


class Trail(list):
    """An apply's lines, each written in ``<BRAIN_HOME>/ledger/tidy.log`` as it comes: a pass that is stopped leaves what
    it did. ``where`` says the repo."""

    def __init__(self, where: str = ""):
        super().__init__()
        self.where = f"{where}: " if where else ""

    def append(self, line: str) -> None:
        super().append(line)
        _log(self.where + line)


def _one_line(exc: BaseException) -> str:
    return " ".join(f"{type(exc).__name__}: {exc}".split())[:300]


def _applied(rp: RepoPlan, remote: bool, env: dict | None) -> list[str]:
    """The repo's plan applied and logged; an error, there or in its plan, is a line: the other repos still come."""
    lines = Trail(rp.name)
    if rp.error.startswith(NOT_PLANNED):
        lines.append(f"failed: {rp.error}")
    if not rp.error:
        try:
            apply_repo(rp, remote=remote, env=env, lines=lines)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            lines.append(f"failed: left part-way: {_one_line(exc)}")
    return lines


def _sweep(sweeps: list, error: str, apply: bool) -> list[str]:
    """The machine's session temp folders, lot copies and pytest runs no one uses (brain.tempsweep), as planned before
    any worktree went, listed, removed with --apply; the apply's lines."""
    from . import tempsweep
    lines = Trail() if apply else []
    if sweeps:
        print("\n".join(tempsweep.render(sweeps)))
    if error:
        lines.append(f"failed: the {TEMP_FOLDERS} {error}")
    elif apply:
        try:
            tempsweep.apply(sweeps, lines=lines)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            lines.append(f"failed: the {TEMP_FOLDERS} left part-way: {_one_line(exc)}")
    if lines:
        print("\n".join(f"  {x}" for x in lines))
    return lines


def _temp_sweeps() -> tuple[list, str]:
    """(brain.tempsweep's plan, why there is none)."""
    from . import tempsweep
    try:
        return tempsweep.plan(state=app_state()), ""
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return [], f"{NOT_PLANNED}: {_one_line(exc)}"


TEMP_FOLDERS = "temp folders"   # the name of --json's last entry


def _temp_plan(sweeps: list, error: str) -> list[RepoPlan]:
    """What --apply would do to the machine's temp folders, for --json: one more entry of the plan's list, in the repos'
    own shape (no project, a step per folder, its kind session, lot or pytest); none when there is no such folder."""
    from . import tempsweep
    steps = [Step(s.kind, s.target, s.remove, s.why) for s in sweeps]
    return [RepoPlan("", TEMP_FOLDERS, str(tempsweep.lot_root()), False, error=error, steps=steps)] \
        if steps or error else []


def _log(line: str) -> None:
    """One line of an apply (removed, kept at its last look, failed), dated, in ``<BRAIN_HOME>/ledger/tidy.log``: the
    hourly pass has no other trace on Windows, where its task has no console. A log that cannot be written never fails
    the apply."""
    from . import stateio
    f = paths.ledger_dir() / "tidy.log"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        stateio.rotate_log(f, keep=stateio.LOG_RETENTION["tidy"])
        with open(f, "a", encoding="utf-8", errors="backslashreplace") as fh:   # a folder's name may be no text
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {line}\n")
    except OSError as exc:
        print(f"tidy: warning: {f} not written: {exc}")


def auto_on(root: Path | None = None) -> bool:
    """config.json ``tidy.auto``: brain refresh applies the merged-and-clean part of the plan (:func:`auto`); default
    on, false turns it off."""
    opts = config.load(root).data.get("tidy")
    return not (isinstance(opts, dict) and opts.get("auto") is False)


def merged_part(rp: RepoPlan) -> RepoPlan:
    """The part of ``rp`` brain refresh applies on its own: the stale worktrees on a merged branch or detached on a
    commit the default branch holds, the worktrees whose folder is gone, the merged branches (one whose worktree is
    not in that part left out); never origin's."""
    part = [s for s in rp.steps if s.remove and (s.kind != "worktree" or s.merged)]
    going = {s.target for s in part if s.kind == "worktree"}
    part = [s for s in part if s.kind != "branch" or not s.after or s.after in going]
    return replace(rp, steps=part, remote=None)


def auto(p: projects.Project) -> list[str]:
    """brain refresh's tidy (config.json tidy.auto, wi-brain-tidy-at-close): the merged-and-clean part of the plan of
    ``p``'s repos applied, one line per step; never an unmerged branch, a dirty, locked or leased worktree, one
    holding ignored files git would delete with it (:func:`lost_ignored`), the current folder, nor origin's branches.
    A failure is a line: it never fails the refresh."""
    lines: list[str] = []
    try:
        left, failed = [], False
        for rp in plan([p], keep_ignored=True) if p.root.is_dir() else []:
            part = merged_part(rp)
            if not rp.error and part.steps:
                done = apply_repo(part)
                failed = failed or not _all_done(done)
                lines += [f"{rp.name}: {ln}" for ln in done]
                rp = replace(rp, steps=[s for s in rp.steps if s not in part.steps])
            left.append(rp)
        hygiene_after([p], left, {p.name} if failed else set())   # the line brain refresh's check reads next
    except Exception as exc:  # an optional step never stops the refresh
        lines.append(f"warning: tidy (tidy.auto) stopped: {exc}")
    return lines


# --- the hygiene line, cached (wi-brain-check-hygiene-cache) ------------------------------------------------------

def _all_done(lines: list[str]) -> bool:
    """Whether an apply removed every step it was given: a ``failed`` line, or a ``kept`` one (its re-check just
    before the removal refused it), leaves something whose count the cache cannot tell."""
    return not any(ln.startswith(("failed", "kept")) for ln in lines)


HYGIENE_KEYS = ("worktrees", "branches", "pruned")
HYGIENE_V = 1
HYGIENE_FRESH_S = 24 * 3600     # brain check prints a cached line this young as it is, with its age
HYGIENE_REFRESH_S = 6 * 3600    # the alerts pass measures a project's again once its line is this old
HYGIENE_SKEW_S = 300            # a line dated later than now by more than this is not trusted (a clock moved back)


def hygiene_file(project: str) -> Path:
    """``<BRAIN_HOME>/cache/hygiene/<project>.json``: the last measured counts of one project's hygiene line."""
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in project).strip(".") or "_"
    return paths.brain_home() / "cache" / "hygiene" / f"{safe}.json"


def hygiene_root(p: projects.Project) -> str:
    """What a cached line was measured for besides the project's name: the main checkout of its root (a worktree
    of the brain and its main checkout are one), else its root; two brains sharing a BRAIN_HOME with a project of the
    same name each keep their own line."""
    main = paths.main_checkout(p.root) if p.root.is_dir() else None
    return os.path.normcase(os.path.abspath(str(main or p.root)))


def hygiene_write(project: str, n: dict, now: float | None = None, root: str = "") -> None:
    """Cache ``project``'s hygiene counts with when they were measured and for which ``root``
    (:func:`hygiene_root`; derived, local: losing the file costs one measure). A file that cannot be written is left:
    brain check then says the line is not measured, or stale."""
    rec = {"v": HYGIENE_V, "project": project, "root": root, "at": time.time() if now is None else now,
           **{k: int(n.get(k) or 0) for k in HYGIENE_KEYS}}
    try:
        from .stateio import write_atomic
        write_atomic(hygiene_file(project), json.dumps(rec, sort_keys=True) + "\n")
    except OSError:
        pass


def hygiene_drop(project: str) -> None:
    """Forget ``project``'s cached line (an apply that failed part way: what is left is not known)."""
    try:
        hygiene_file(project).unlink(missing_ok=True)
    except OSError:
        pass


def hygiene_after(scope: list[projects.Project], plans: list[RepoPlan], failed: set[str]) -> None:
    """Cache each project's line from the plans just made (brain tidy, refresh's tidy), steps already applied left
    out: the counts left to remove; a project in ``failed`` (an apply step failed) is forgotten instead."""
    for p in scope:
        if not p.root.is_dir():
            continue
        if p.name in failed:
            hygiene_drop(p.name)
        else:
            hygiene_write(p.name, _hygiene_counts([rp for rp in plans if rp.project == p.name]),
                          root=hygiene_root(p))


def hygiene_read(project: str, now: float | None = None, root: str | None = None) -> tuple[dict, float] | None:
    """(counts, age in seconds) of ``project``'s cached hygiene line, or None: no file, unreadable, another
    version, another project's (or, given ``root``, measured for another checkout), the wrong shape, or dated in the
    future beyond HYGIENE_SKEW_S."""
    try:
        rec = json.loads(hygiene_file(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(rec, dict) or type(rec.get("v")) is not int or rec["v"] != HYGIENE_V \
            or rec.get("project") != project or (root is not None and rec.get("root") != root):
        return None
    at = rec.get("at")
    n = {k: rec.get(k) for k in HYGIENE_KEYS}
    if (type(at) not in (int, float) or not math.isfinite(at)
            or any(type(v) is not int or v < 0 for v in n.values())):
        return None
    age = (time.time() if now is None else now) - at
    return (n, max(age, 0.0)) if age >= -HYGIENE_SKEW_S else None


def _hygiene_text(n: dict) -> str | None:
    if not any(n.get(k) for k in HYGIENE_KEYS):
        return None
    parts = [f"{n['worktrees']} stale worktree(s)" if n["worktrees"] else "",
             f"{n['branches']} merged branch(es)" if n["branches"] else "",
             f"{n['pruned']} worktree(s) to prune" if n["pruned"] else ""]
    return f"warning: tidy: {', '.join(x for x in parts if x)} to remove: brain tidy (the list), then --apply"


def _hygiene_counts(plans: list[RepoPlan]) -> dict:
    n = counts(plans)
    return {k: n[k] for k in HYGIENE_KEYS}


def hygiene_measure(p: projects.Project) -> dict:
    """``p``'s hygiene counts measured now (git, ~4 calls per worktree) and cached. Raises what plan raises."""
    n = _hygiene_counts(plan([p]))
    hygiene_write(p.name, n, root=hygiene_root(p))
    return n


def hygiene(p: projects.Project, *, fresh: bool = False, now: float | None = None) -> str | None:
    """The hygiene line of brain check (and of sync and refresh, which run its passes): what brain tidy would remove
    locally in ``p``'s repos, None when nothing (or no folder). Read from the cache brain tidy, brain refresh's
    tidy, brain check --hygiene and the alerts pass write, with its age; ``fresh`` (--hygiene) measures it now. A
    line older than HYGIENE_FRESH_S says it is stale, and none measured says so: a check never runs tidy's git scan
    on its own (370 git calls over ~99 worktrees, 40 % of a check)."""
    if not p.root.is_dir():
        return None
    if fresh:
        try:
            return _hygiene_text(hygiene_measure(p))
        except Exception as exc:  # a hygiene line never fails a check
            return f"warning: brain tidy could not plan: {exc}"
    got = hygiene_read(p.name, now, hygiene_root(p))
    if got is None:
        return "tidy: the worktree hygiene is not measured on this machine yet: brain check --hygiene (or brain tidy)"
    n, age = got
    when = f"measured {f'{age / 60:.0f} min' if age < 3600 else _ago(0, age)} ago"
    text = _hygiene_text(n)
    if age <= HYGIENE_FRESH_S:
        return f"{text} ({when})" if text else None
    return f"{text or 'tidy: nothing to remove'} ({when}, stale: brain check --hygiene measures it again)"


def hygiene_refresh(scope: list[projects.Project], now: float | None = None) -> list[str]:
    """The alerts pass's part: ONE project of ``scope`` on this machine whose cached line is missing or older than
    HYGIENE_REFRESH_S measured again, the missing first, then the oldest (a scan of ~99 worktrees takes ~45 s, and the
    scheduled pass has its time limit: every project at once might never finish); a line when it failed. Never
    raises."""
    due = []
    for i, p in enumerate(scope):
        try:
            if not p.root.is_dir():
                continue
            got = hygiene_read(p.name, now, hygiene_root(p))
        except Exception:  # noqa: BLE001 - a project that cannot be read is not due
            continue
        if got is None or got[1] >= HYGIENE_REFRESH_S:
            due.append((float("inf") if got is None else got[1], -i, p))
    if not due:
        return []
    p = max(due, key=lambda d: (d[0], d[1]))[2]
    try:
        hygiene_measure(p)
    except Exception as exc:  # noqa: BLE001 - the scan never stops the pass
        return [f"{p.name}: the hygiene line could not be measured: {exc}"]
    return []
