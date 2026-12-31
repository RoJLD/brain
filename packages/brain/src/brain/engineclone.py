"""The owner's engine clone kept current without their gesture (wi-brain-clone-autopull; the owner's answer of
2026-11-18: a fast-forward only).

After an engine PR merges, the owner's clone of the engine (where they cut the tags, and where the audit's code
references are read) is behind its remote's default branch until someone pulls it. ``brain refresh`` (the merge
path's refresh) and ``brain release apply`` (after an install, brain.releaseapply) fast-forward it, under one rule:

- **which clone**: config.json ``engine.clone`` (absolute, ``~``, or relative to the config's folder), else the
  registry's checkout whose remote is ``engine.repo`` (brain.projects.repos_of, brain.public.remote_of); an
  ``engine.clone`` missing on this machine is said, and the registry's is used (config.json is every machine's);
  none found: nothing is said, nothing done;
- **only when** it is on its remote's default branch (``origin/HEAD``, else ``main``), no tracked file has a change
  and no merge, rebase, cherry-pick or revert is in progress: then ``git fetch origin <branch>`` and ``git merge
  --ff-only --no-overwrite-ignore`` of what was fetched, which moves nothing when the branch has commits of its own,
  nor when it would write over a file that is here alone, one git ignores included (the remote starts tracking it);
- **never** a switch, a commit, a reset, a stash or a checkout of a file: any other state is said in one line, and
  the clone is left as it was;
- **what is said follows HEAD and the tree**, read again when git fails or runs out of time: git writes the files
  first and moves HEAD last, so a file another program holds open stops it half way. The line then counts the paths
  that differ from HEAD (git's, or saved by the owner since: nothing tells them apart) and gives the command that puts
  them all aside, losing none, for the owner to run (``Result.half``, :func:`aside`).

Every git call is bounded (:data:`TIMEOUT_S`; its whole process tree stopped at the deadline, git's helpers included)
and runs with no terminal prompt. Standard library and the engine's own modules only; it never raises: a failure is a
line.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

TIMEOUT_S = 60
PULLED, SAME, SKIPPED, FAILED = "pulled", "same", "skipped", "failed"
IN_PROGRESS = {"MERGE_HEAD": "merge", "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert",
               "rebase-merge": "rebase", "rebase-apply": "rebase"}   # the files git keeps while one is in progress
DIFF = ["diff", "--name-only", "--no-renames", "--no-relative", "-z"]   # whole, whatever diff.* the owner set
REFUSED = re.compile(r"would be overwritten by merge|would lose untracked files")   # git's own words, in English
Runner = Callable[..., subprocess.CompletedProcess]


@dataclass
class Result:
    clone: Path | None
    state: str = SKIPPED      # pulled, same, skipped or failed
    line: str = ""
    half: bool = False        # git failed and the clone is not as it was, or could not be read again: look at it first

    def said(self) -> str:
        if self.clone is None:
            return f"engine clone: {self.line}" if self.line else ""
        return f"engine clone {self.clone}: {self.line}"


def bounded(argv: list[str], *, timeout: float = TIMEOUT_S, **kw) -> subprocess.CompletedProcess:
    """subprocess.run's contract, its whole process tree stopped at the deadline (git's https or ssh helper holds the
    pipes after git itself is killed, on Windows): TimeoutExpired then. An interruption (Ctrl+C, which its own process
    group does not receive) stops the tree too."""
    from . import proctree
    kw.pop("capture_output", None)
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
    with proctree.Tree(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **group, **kw) as tree:
        try:
            out, err = tree.child.communicate(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            tree.kill()
            try:
                tree.child.communicate(timeout=5)
            except (subprocess.TimeoutExpired, OSError, ValueError):
                pass
            raise
    return subprocess.CompletedProcess(argv, tree.child.returncode, out, err)


def _git(repo: Path, args: list[str], runner: Runner) -> tuple[int, str]:
    """(exit code, stdout) when git succeeds, (exit code, stdout and stderr) when it fails; 124 on the deadline, 127
    when it could not run. In English (LC_ALL), stripped but for a ``-z`` list, whose names may hold spaces."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C"}
    try:
        r = runner(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                   errors="replace", timeout=TIMEOUT_S, stdin=subprocess.DEVNULL, env=env)
    except subprocess.TimeoutExpired:
        return 124, f"git {args[0]} timed out after {TIMEOUT_S}s"
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, f"git could not run ({exc.__class__.__name__})"
    if r.returncode == 0:
        return 0, (r.stdout or "") if "-z" in args else (r.stdout or "").strip()
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


def _last(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return " / ".join(lines[-2:]) or "no output"


def find(root: Path | None = None, cfg=None) -> tuple[Path | None, str]:
    """(the owner's engine clone, a note): config.json ``engine.clone``, else the registry's checkout whose remote is
    ``engine.repo``; (None, '') when neither names one here. The note says an ``engine.clone`` missing on this
    machine. ``cfg``: a config already read (the planning brain's own), else the one ``root`` loads."""
    from . import config
    cfg = cfg if cfg is not None else config.load(root)
    eng = cfg.data.get("engine") if isinstance(cfg.data, dict) else None
    if not isinstance(eng, dict):
        return None, ""
    note = ""
    named = eng.get("clone")
    if isinstance(named, str) and named.strip():
        p = Path(named).expanduser()
        p = p if p.is_absolute() else (cfg.file.parent if cfg.file else cfg.root) / p
        if p.is_dir():
            return p.resolve(), ""
        note = f"config.json engine.clone names {p}, missing on this machine"
    repo = eng.get("repo")
    found = _registered(cfg, repo, root) if isinstance(repo, str) and repo else None
    return found, (f"{note}: the registry's checkout of {repo} instead" if note and found else note)


def _checkouts(p) -> list[Path]:
    """The folders of a registered project's repos; none with a bad ``repos:`` entry. A production checkout on another
    drive than the root (Windows: no relative path leads to it, a plain ValueError) is taken as declared."""
    from . import projects
    for one, apart in ((p, []), (replace(p, production=[]), p.production)):
        try:
            return [*(Path(r.path) for r in projects.repos_of(one)), *apart]
        except projects.RepoError:
            return []
        except ValueError:
            continue
    return []


def _registered(cfg, repo: str, root: Path | None) -> Path | None:
    """The first checkout of the registry's projects whose origin is ``repo`` (owner/name, any case)."""
    from . import projects, public
    for p in projects.load(root or cfg.root).values():
        for path in _checkouts(p):
            if not path.is_dir():
                continue
            try:
                _, slug = public.remote_of(path, cfg, "origin")
            except (OSError, subprocess.SubprocessError):
                continue
            if slug and slug.lower() == repo.lower():
                return path.resolve()
    return None


def default_branch(clone: Path, runner: Runner = bounded) -> str:
    """origin/HEAD as the clone set it, else main (no network)."""
    code, out = _git(clone, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], runner)
    return out.split("/", 1)[-1] if code == 0 and out.startswith("origin/") else "main"


def _standing(clone: Path, runner: Runner) -> tuple[str, str, str]:
    """(the default branch, '', '') when the clone may move: on that branch, in no operation, no tracked change;
    else ('', state, why)."""
    code, top = _git(clone, ["rev-parse", "--absolute-git-dir"], runner)
    if code != 0 or not top:
        return "", SKIPPED, f"not a git checkout ({_last(top)}): left as it is"
    main = default_branch(clone, runner)
    code, here = _git(clone, ["branch", "--show-current"], runner)
    if code != 0:
        return "", FAILED, f"git branch failed ({_last(here)}): left as it is"
    if here != main:
        return "", SKIPPED, f"on {here or 'a detached HEAD'}, not {main}: left as it is (never switched)"
    busy = [n for n in IN_PROGRESS if (Path(top.splitlines()[-1]) / n).exists()]
    if busy:
        return "", SKIPPED, f"a {IN_PROGRESS[busy[0]]} is in progress: left as it is"
    code, dirty = _git(clone, ["status", "--porcelain", "--untracked-files=no"], runner)
    if code != 0:
        return "", FAILED, f"git status failed ({_last(dirty)}): left as it is"
    if dirty:
        return "", SKIPPED, (f"{len(dirty.splitlines())} tracked file(s) changed: left as it is (never stashed, reset "
                             "or committed)")
    return main, "", ""


def pull(clone: Path, runner: Runner = bounded) -> Result:
    """Fast-forward ``clone`` to origin's default branch when it is on it, clean and in no operation; else say why
    and touch nothing."""
    res = Result(clone)
    main, res.state, res.line = _standing(clone, runner)
    if not main:
        return res
    res.state = SKIPPED
    code, before = _git(clone, ["rev-parse", "--verify", "HEAD"], runner)
    if code != 0:
        res.state, res.line = FAILED, f"git rev-parse HEAD failed ({_last(before)}): left as it is"
        return res
    code, out = _git(clone, ["fetch", "--quiet", "--no-tags", "origin", main], runner)
    if code != 0:
        res.state, res.line = FAILED, f"git fetch origin {main} failed ({_last(out)}): left as it is"
        return res
    code, theirs = _git(clone, ["rev-parse", "--verify", "FETCH_HEAD"], runner)
    if code != 0:
        res.state, res.line = FAILED, f"git could not read what it fetched ({_last(theirs)}): left as it is"
        return res
    if theirs == before:
        res.state, res.line = SAME, f"{main} up to date at {before[:12]}"
        return res
    code, _ = _git(clone, ["merge-base", "--is-ancestor", theirs, before], runner)
    if code == 0:
        res.state, res.line = SAME, f"{main} up to date at {before[:12]}, with commits of its own (not pushed)"
        return res
    brought = _brought(clone, before, theirs, runner)
    code, out = _git(clone, ["merge", "--ff-only", "--no-overwrite-ignore", "--quiet", theirs], runner)
    _, now = _git(clone, ["rev-parse", "--verify", "HEAD"], runner)
    if now == theirs:   # a hook that failed or outlasted the deadline included
        after = f" (then git failed: {_last(out)})" if code != 0 else ""
        res.state, res.line = PULLED, f"{main} fast-forwarded {before[:12]} -> {theirs[:12]}{after}"
        return res
    res.state = FAILED
    # the paths git lists when it refuses to write over them (tab-indented, under its own words)
    over = [ln.strip() for ln in out.splitlines() if ln.startswith("\t")] if REFUSED.search(out) else []
    differ = _differ(clone, brought, runner) if now == before else None
    if differ == [] and over:
        res.state = SKIPPED
        res.line = (f"the fast-forward would write over {len(over)} local path(s) here ({_named(over)}): left as it "
                    "is; move them aside yourself")
    elif differ == []:
        res.line = f"git merge --ff-only did not move it ({_last(out)}): left as it is"
    elif differ is None:
        res.half = True
        res.line = (f"git merge --ff-only did not move it to {theirs[:12]} ({_last(out)}), and it could not be read "
                    f"again, or HEAD is neither there nor at {before[:12]}: look at it (git status) before anything "
                    "else")
    else:
        res.half = True
        res.line = (f"git did not finish ({_last(out)}): HEAD is still {before[:12]}, and {len(differ)} path(s) differ "
                    f"from it ({_named(differ)}), written by git or by you since: {aside(clone, runner, differ)}")
    return res


def _named(names: list[str]) -> str:
    """The first three, and how many more."""
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def aside(clone: Path, runner: Runner = bounded, differ: list[str] | None = None) -> str:
    """The owner's way out of a checkout left half way, for them to run: a stash, which keeps git's files and their
    edits alike (never a reset, which drops what they saved since), quoted for PowerShell and bash alike. No command
    where it would not hold (:func:`_no_stash`). ``differ``: the paths git may have written, else those the default
    branch adds, as last fetched."""
    code, top = _git(clone, ["rev-parse", "--show-toplevel"], runner)
    if differ is None and code == 0:
        code, added = _git(clone, [*DIFF, "--diff-filter=A", "HEAD", f"origin/{default_branch(clone, runner)}"], runner)
        differ = added.split("\0")
    why = _no_stash(Path(top), runner, differ or []) if code == 0 else "git cannot read it"
    if why:
        return f"look at it with git status before anything else ({why})"
    quote = '"' if "'" in top else "'"
    return (f"once what stopped it is gone (a program that holds a file), git -C {quote}{top}{quote} stash push "
            "--include-untracked keeps them all aside (git stash show -p --include-untracked shows them); then run "
            "this again")


def _no_stash(top: Path, runner: Runner, differ: list[str]) -> str:
    """Why a stash would not put the checkout right, or would lose something; '' when it holds."""
    code, lock = _git(top, ["rev-parse", "--path-format=absolute", "--git-path", "index.lock"], runner)
    if code != 0 or Path(lock).exists():
        return f"{lock} is there: a git runs, or was stopped" if code == 0 else "git cannot read it"
    code, tags = _git(top, ["ls-files", "-v"], runner)
    at, ignored = _git(top, ["ls-files", "--others", "--ignored", "--exclude-standard", "-z"], runner)
    if code != 0 or at != 0:
        return "git cannot read it"
    blind = [ln[2:] for ln in tags.splitlines() if ln[:1].islower()]
    if blind:
        return f"a stash would drop your edits to {_named(blind)}, marked assume-unchanged"
    left = sorted(set(differ) & set(ignored.split("\0")) - {""})
    return f"a stash would leave {_named(left)}, which a rule ignores" if left else ""


def _brought(clone: Path, before: str, theirs: str, runner: Runner) -> tuple[Path, list[str]] | None:
    """(the repository's top, the files ``theirs`` adds where no file is here), read before the merge: one that is
    here after it was written since. None when git cannot say."""
    code, top = _git(clone, ["rev-parse", "--show-toplevel"], runner)
    if code != 0:
        return None
    code, added = _git(clone, [*DIFF, "--diff-filter=A", before, theirs], runner)
    return (Path(top), [p for p in added.split("\0") if p and not _is_file(Path(top) / p)]) if code == 0 else None


def _differ(clone: Path, brought: tuple[Path, list[str]] | None, runner: Runner) -> list[str] | None:
    """The paths that differ from HEAD after a merge that did not move it: the tracked ones, and those of
    :func:`_brought` that are here now. None when git cannot say."""
    code, changed = _git(clone, [*DIFF, "HEAD"], runner)
    if code != 0 or brought is None:
        return None
    top, names = brought
    return sorted({p for p in changed.split("\0") if p} | {p for p in names if _is_file(top / p)})


def _is_file(path: Path) -> bool:
    """Whether something other than a folder is there, a link to one or a broken one included."""
    return os.path.lexists(path) and (os.path.islink(path) or not os.path.isdir(path))


GESTURE = "engine-clone-pull"   # its gesture in the automation catalogue (brain.gestures.CATALOGUE)


def held_by_level(env=None) -> str:
    """Why the clone is not pulled here, '' when it is: in an agent's session (brain.gestures.agent_session), its
    gesture's level (brain.automation, config.json's automation section) must be auto; at ask or manual the pull is
    left to the owner, with its command (wi-brain-automation-guard). The owner's own terminal pulls at every level:
    the level says what a session does. Read once per refresh; a level that cannot be read is manual."""
    from . import automation, gestures
    if not gestures.agent_session(env):
        return ""
    r = automation.one(GESTURE)
    if r.level == "auto":
        return ""
    return (f"not pulled: {GESTURE} is at level {r.level} ({r.source}: brain automation explain {GESTURE}), so a "
            "session leaves it to the owner" + (", once they say yes" if r.level == "ask" else "") +
            ": git fetch origin, then git merge --ff-only in the clone")


def refresh(root: Path | None = None, runner: Runner = bounded, cfg=None) -> Result:
    """:func:`pull` on the clone :func:`find` names, its note first; Result(None) when there is none. In an agent's
    session, only at its gesture's level auto (:func:`held_by_level`): else skipped, with the command."""
    clone, note = find(root, cfg)
    if clone is None:
        return Result(None, SKIPPED, note)
    held = held_by_level()
    if held:
        return Result(clone, SKIPPED, f"{note}; {held}" if note else held)
    res = pull(clone, runner)
    if note:
        res.line = f"{note}; {res.line}"
    return res
