"""The owner's engine clone kept current (wi-brain-clone-autopull; the owner's answer of 2026-11-18: a fast-forward
only): brain refresh fast-forwards it when it is on main, clean and in no operation, and otherwise says why and
leaves it exactly as it was (never a switch, a commit, a reset or a stash). On a throwaway remote and clones."""

import contextlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from brain import engineclone
from brain.commands import refresh

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git missing")


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                          timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def commit(repo: Path, name: str, text: str = "x\n") -> str:
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "--quiet", "-m", f"add {name}")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def clones(tmp_path, monkeypatch):
    """:func:`make_clones` in the test's folder."""
    return make_clones(tmp_path, monkeypatch)


def make_clones(tmp_path: Path, monkeypatch) -> SimpleNamespace:
    """A bare remote of the engine, the owner's clone at its first commit, a second clone that merged one more
    commit into the remote's main: SimpleNamespace(remote, clone, other, first, last). A plain function, so that
    another test file builds them without importing the fixture."""
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = Ada\n\temail = ada@example.com\n[commit]\n\tgpgsign = false\n"
                   "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    remote = tmp_path / "engine.git"
    git(tmp_path, "init", "--quiet", "--bare", str(remote))
    other = tmp_path / "other"
    git(tmp_path, "clone", "--quiet", str(remote), str(other))
    first = commit(other, "a.txt")
    git(other, "push", "--quiet", "origin", "main")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "--quiet", str(remote), str(clone))
    last = commit(other, "b.txt")
    git(other, "push", "--quiet", "origin", "main")
    return SimpleNamespace(remote=remote, clone=clone, other=other, first=first, last=last)


def state(repo: Path) -> tuple:
    """What the rule never changes on its own: the branch, HEAD, the working tree's status, the stash."""
    stash = subprocess.run(["git", "-C", str(repo), "stash", "list"], capture_output=True, text=True,
                           timeout=60).stdout
    return (git(repo, "branch", "--show-current"), git(repo, "rev-parse", "HEAD"),
            git(repo, "status", "--porcelain"), stash)


@needs_git
def test_a_clean_main_is_fast_forwarded(clones):
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.PULLED, res.line
    assert git(clones.clone, "rev-parse", "HEAD") == clones.last
    assert res.said() == f"engine clone {clones.clone}: main fast-forwarded {clones.first[:12]} -> {clones.last[:12]}"
    again = engineclone.pull(clones.clone)
    assert again.state == engineclone.SAME and "up to date" in again.line


def mark(clone: Path, name: str) -> None:
    """git's file (or folder) of an operation in progress."""
    f = Path(git(clone, "rev-parse", "--absolute-git-dir")) / name
    if name.startswith("rebase-"):
        f.mkdir()
    else:
        f.write_text("0" * 40 + "\n", encoding="utf-8")


@needs_git
@pytest.mark.parametrize("make, said", [
    (lambda c: git(c, "switch", "--quiet", "-c", "feat/x"), "on feat/x, not main: left as it is (never switched)"),
    (lambda c: (c / "a.txt").write_text("edited\n", encoding="utf-8"),
     "1 tracked file(s) changed: left as it is (never stashed, reset or committed)"),
    (lambda c: (c / "a.txt").write_text("edited\n", encoding="utf-8") or git(c, "add", "a.txt"),
     "1 tracked file(s) changed"),
    (lambda c: git(c, "switch", "--quiet", "--detach"), "on a detached HEAD, not main"),
    *[(lambda c, n=name: mark(c, n), f"a {what} is in progress: left as it is")
      for name, what in engineclone.IN_PROGRESS.items()],
])
def test_any_other_state_is_said_and_left(clones, make, said):
    make(clones.clone)
    before = state(clones.clone)
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.SKIPPED and said in res.line
    assert state(clones.clone) == before


@needs_git
def test_an_untracked_file_does_not_stop_it(clones):
    (clones.clone / "notes.txt").write_text("mine\n", encoding="utf-8")
    assert engineclone.pull(clones.clone).state == engineclone.PULLED
    assert (clones.clone / "notes.txt").read_text(encoding="utf-8") == "mine\n"


@needs_git
def test_a_main_with_commits_of_its_own_is_not_moved(clones):
    mine = commit(clones.clone, "local.txt")
    before = state(clones.clone)
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.FAILED and "git merge --ff-only did not move it" in res.line
    assert state(clones.clone) == before and git(clones.clone, "rev-parse", "HEAD") == mine


@needs_git
def test_a_main_ahead_of_its_remote_is_not_said_fast_forwarded(clones):
    engineclone.pull(clones.clone)
    mine = commit(clones.clone, "local.txt")
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.SAME and res.line == (f"main up to date at {mine[:12]}, with commits of its own "
                                                          "(not pushed)")
    assert git(clones.clone, "rev-parse", "HEAD") == mine


@needs_git
def test_an_unreachable_remote_is_said(clones):
    git(clones.clone, "remote", "set-url", "origin", str(clones.remote.parent / "gone.git"))
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.FAILED and git(clones.clone, "rev-parse", "HEAD") == clones.first


# what is here and git ignores (its path, the pattern), what the remote starts tracking, what is named as written over
CLASHES = {
    "the same path": ("x.local", "*.local", "x.local", "x.local"),
    "in a folder": ("brain/x.local", "*.local", "brain/x.local", "brain/x.local"),
    "a file, a folder there": ("data", "data", "data/x.txt", "data"),
    "a folder, a file there": ("data/mine.txt", "data/", "data", "data"),
    "another case": ("Secret.cfg", "*.cfg", "secret.cfg", "secret.cfg"),
}


def clash(here: Path, other: Path, case: str) -> tuple[Path, str]:
    """``case`` of :data:`CLASHES` made in a checkout and in the clone that pushes to its remote: (the local file, the
    name the refusal gives)."""
    mine, ignored, theirs, named = CLASHES[case]
    if case == "another case" and not (here / ".GIT").exists():
        pytest.skip("this file system tells the cases apart: nothing is written over")
    (here / ".git" / "info" / "exclude").write_text(ignored + "\n", encoding="utf-8")
    for root, name, text in ((here, mine, "mine\n"), (other, theirs, "theirs\n")):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    git(other, "add", "--force", theirs)
    git(other, "commit", "--quiet", "-m", f"track {theirs}")
    git(other, "push", "--quiet", "origin", "main")
    return here / mine, named


@needs_git
@pytest.mark.parametrize("folder", ["", "brain"])
@pytest.mark.parametrize("case", CLASHES)
def test_a_file_git_ignores_is_never_written_over(clones, case, folder):
    """git itself refuses the fast-forward (--no-overwrite-ignore), from the repository's top or a folder of it (a
    brain kept in it), whatever the kind or the case of the path the remote brings."""
    (clones.clone / "brain").mkdir()
    mine, named = clash(clones.clone, clones.other, case)
    res = engineclone.pull(clones.clone / folder)
    assert res.state == engineclone.SKIPPED, res.line
    assert f"the fast-forward would write over 1 local path(s) here ({named})" in res.line and "left as it is" in res.line
    assert mine.read_text(encoding="utf-8") == "mine\n"
    assert git(clones.clone, "rev-parse", "HEAD") == clones.first


def merge_that(fails):
    """A runner whose git merge ends as ``fails(argv, kw)`` says, every other call run for real."""
    def runner(argv, **kw):
        return fails(argv, kw) if argv[0] == "git" and argv[3] == "merge" else engineclone.bounded(argv, **kw)
    return runner


def half_way(*written, how: str = "exit"):
    """A git merge stopped in its checkout: it wrote ``written`` (the remote's text) and moved neither the index nor
    HEAD, as git does when a later file is held open on Windows, or when it is killed at the deadline."""
    def fails(argv, kw):
        top = Path(git(Path(argv[2]), "rev-parse", "--show-toplevel"))
        for name in written:
            (top / name).write_text(git(top, "show", f"{argv[-1]}:{name}") + "\n", encoding="utf-8", newline="\n")
        if how == "timeout":
            raise subprocess.TimeoutExpired(argv, 60)
        return subprocess.CompletedProcess(argv, 1, "", "error: unable to unlink old 'z.txt': Invalid argument\n")
    return merge_that(fails)


def put_aside(line: str) -> Path:
    """The command the line gives, run as the owner would; the repository's top."""
    top, rest = re.search(r"git -C '([^']+)' (stash push --include-untracked)", line).groups()
    git(Path(top), *rest.split())
    return Path(top)


@needs_git
@pytest.mark.parametrize("how", ["exit", "timeout"])
def test_a_merge_stopped_half_way_is_said_with_a_way_out_that_loses_nothing(clones, how):
    """Never « left as it is » of a changed tree; what the owner saved meanwhile is neither lost nor said to be
    git's, and the next pull goes through."""
    commit(clones.other, "a.txt", "new\n")
    last = commit(clones.other, "c.txt", "c\n")
    git(clones.other, "push", "--quiet", "origin", "main")
    (clones.clone / "notes.txt").write_text("mine\n", encoding="utf-8")   # here before
    res = engineclone.pull(clones.clone, half_way("a.txt", "b.txt", how=how))
    assert res.state == engineclone.FAILED and res.half, res.line
    assert "left as it is" not in res.line and "git did not finish" in res.line and "reset" not in res.line
    assert f"HEAD is still {clones.first[:12]}" in res.line and "2 path(s) differ from it (a.txt, b.txt)" in res.line
    assert git(clones.clone, "rev-parse", "HEAD") == clones.first   # the pull itself puts nothing back
    (clones.clone / "c.txt").write_text("saved since, where the remote adds a file\n", encoding="utf-8")
    top = put_aside(res.line)
    assert git(top, "status", "--porcelain") == "" and engineclone.pull(clones.clone).state == engineclone.PULLED
    assert git(top, "rev-parse", "HEAD") == last
    kept = git(top, "show", "stash@{0}^3:c.txt"), git(top, "show", "stash@{0}^3:notes.txt")
    assert kept == ("saved since, where the remote adds a file", "mine")


@needs_git
def test_what_the_owner_saves_while_it_fetches_is_kept(clones):
    """The tree is read clean before the fetch: a file saved meanwhile may be the only one that differs."""
    def runner(argv, **kw):
        done = half_way("b.txt")(argv, **kw)
        if argv[3] == "fetch":
            (clones.clone / "a.txt").write_text("an hour of work\n", encoding="utf-8")
        return done
    res = engineclone.pull(clones.clone, runner)
    assert res.half and "2 path(s) differ from it (a.txt, b.txt), written by git or by you since" in res.line
    top = put_aside(res.line)
    assert engineclone.pull(clones.clone).state == engineclone.PULLED
    assert git(top, "show", "stash@{0}:a.txt") == "an hour of work"


def lock(clone: Path) -> None:
    (clone / ".git" / "index.lock").write_text("", encoding="utf-8")


@needs_git
@pytest.mark.parametrize("make, why", [
    (lock, "index.lock is there"),
    (lambda c: git(c, "update-index", "--assume-unchanged", "a.txt"), "a.txt, marked assume-unchanged"),
    (lambda c: (c / ".git" / "info" / "exclude").write_text("b.txt\n", encoding="utf-8"),
     "b.txt, which a rule ignores"),
])
def test_no_command_where_a_stash_would_not_hold(clones, make, why):
    """A lock stops the stash; it drops the edits of a file marked assume-unchanged without saving them; it leaves a
    file the remote adds and a rule ignores here, which the next pull refuses to write over."""
    def fails(argv, kw):
        make(clones.clone)
        return half_way("b.txt")(argv, **kw)
    res = engineclone.pull(clones.clone, merge_that(fails))
    assert res.half and "1 path(s) differ from it (b.txt)" in res.line
    assert why in res.line and "look at it with git status" in res.line
    assert not re.search(r"git -C|stash push|reset|restore", res.line), res.line


@needs_git
def test_the_way_out_given_again_later_holds_too(clones):
    """brain release apply gives it at the next run, when nobody knows any more what git wrote: a file the remote adds,
    here and ignored, is looked for."""
    git(clones.clone, "fetch", "--quiet")
    (clones.clone / "b.txt").write_text("b\n", encoding="utf-8")
    assert "stash push --include-untracked" in engineclone.aside(clones.clone)
    (clones.clone / ".git" / "info" / "exclude").write_text("b.txt\n", encoding="utf-8")
    said = engineclone.aside(clones.clone)
    assert "b.txt, which a rule ignores" in said and "stash push" not in said


@needs_git
def test_the_tree_is_read_whatever_git_prints_or_is_told(clones):
    """A line of a filter or a hook that starts with a tab is no path in the way; diff.relative, a folder replaced by
    a file and a name that starts with a space hide nothing."""
    (clones.clone / "brain").mkdir()
    (clones.clone / "data").mkdir()
    git(clones.clone, "config", "diff.relative", "true")
    for name in (" lead.txt", "data"):
        commit(clones.other, name)
    git(clones.other, "push", "--quiet", "origin", "main")

    def fails(argv, kw):
        (clones.clone / "data").rmdir()
        for name in (" lead.txt", "data"):
            (clones.clone / name).write_text("x\n", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 1, "", "main.main()\n\t/src/lfs/main.go:42\nfatal: filter failed\n")
    res = engineclone.pull(clones.clone / "brain", merge_that(fails))
    assert res.half and "2 path(s) differ from it ( lead.txt, data)" in res.line, res.line
    assert "fatal: filter failed" in res.line and "would write over" not in res.line


@needs_git
@pytest.mark.skipif(os.name != "nt", reason="another system replaces a file that is open")
def test_a_file_held_open_stops_the_merge_half_way(clones):
    for name in ("a.txt", "m.txt", "z.txt"):
        commit(clones.other, name, "one\n")
    git(clones.other, "push", "--quiet", "origin", "main")
    assert engineclone.pull(clones.clone).state == engineclone.PULLED
    for name in ("a.txt", "m.txt", "z.txt"):
        commit(clones.other, name, "two\n")
    git(clones.other, "push", "--quiet", "origin", "main")
    with open(clones.clone / "m.txt", encoding="utf-8"):
        res = engineclone.pull(clones.clone)
    assert res.half and "2 path(s) differ from it (a.txt, z.txt)" in res.line, res.line
    (clones.clone / "m.txt").write_text("saved by the program that held it\n", encoding="utf-8")
    top = put_aside(res.line)
    assert git(top, "show", "stash@{0}:m.txt") == "saved by the program that held it"
    assert engineclone.pull(clones.clone).state == engineclone.PULLED
    assert (clones.clone / "m.txt").read_text(encoding="utf-8") == "two\n"


@needs_git
@pytest.mark.parametrize("how", ["exit", "timeout"])
def test_a_merge_that_fails_once_head_has_moved_is_a_fast_forward(clones, how):
    """A post-merge hook that fails or outlasts the deadline: the line follows HEAD, not git's exit code."""
    def fails(argv, kw):
        engineclone.bounded(argv, **kw)
        if how == "timeout":
            raise subprocess.TimeoutExpired(argv, 60)
        return subprocess.CompletedProcess(argv, 1, "", "hook: no")
    res = engineclone.pull(clones.clone, merge_that(fails))
    assert res.state == engineclone.PULLED and not res.half
    assert f"main fast-forwarded {clones.first[:12]} -> {clones.last[:12]}" in res.line
    assert ("timed out" if how == "timeout" else "hook: no") in res.line
    assert git(clones.clone, "rev-parse", "HEAD") == clones.last


@needs_git
def test_a_merge_that_succeeds_without_moving_head_is_no_fast_forward(clones):
    git(clones.clone, "config", "branch.main.mergeOptions", "--squash")
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.FAILED and res.half and "1 path(s) differ from it (b.txt)" in res.line
    assert git(clones.clone, "rev-parse", "HEAD") == clones.first


@needs_git
@pytest.mark.parametrize("unread", ["--name-only", "HEAD"])   # every diff, the one after the merge
def test_a_tree_that_cannot_be_read_after_a_failed_merge_is_not_said_untouched(clones, unread):
    stopped = half_way("b.txt")

    def runner(argv, **kw):
        if argv[3] == "diff" and unread in argv:
            raise subprocess.TimeoutExpired(argv, 60)
        return stopped(argv, **kw)
    res = engineclone.pull(clones.clone, runner)
    assert res.state == engineclone.FAILED and res.half and "left as it is" not in res.line
    assert "could not be read again" in res.line


@needs_git
@pytest.mark.parametrize("failed", ["rev-parse", "symbolic-ref", "branch", "status", "fetch", "merge-base",
                                    "diff", "merge"])
@pytest.mark.parametrize("how", ["exit", "timeout"])
def test_a_git_call_that_fails_never_loses_a_file(clones, failed, how):
    """Any of the pull's git calls failing or out of time leaves the local file, and the clone where it was; « left as
    it is » is said unless the tree could not be read again."""
    mine, _ = clash(clones.clone, clones.other, "the same path")

    def runner(argv, **kw):
        if argv[3] == failed:
            if how == "timeout":
                raise subprocess.TimeoutExpired(argv, 60)
            return subprocess.CompletedProcess(argv, 128, "", "fatal: no")
        return engineclone.bounded(argv, **kw)
    res = engineclone.pull(clones.clone, runner)
    assert res.state in (engineclone.SKIPPED, engineclone.FAILED) and ("left as it is" in res.line) != res.half
    assert res.half == (failed == "diff"), res.line
    assert mine.read_text(encoding="utf-8") == "mine\n" and git(clones.clone, "rev-parse", "HEAD") == clones.first


@needs_git
def test_the_remote_s_default_branch_is_the_one_followed(clones):
    git(clones.other, "switch", "--quiet", "-c", "master")
    git(clones.other, "push", "--quiet", "origin", "master")
    git(clones.clone, "fetch", "--quiet", "origin")
    git(clones.clone, "switch", "--quiet", "-c", "master", "--track", "origin/master")
    git(clones.clone, "remote", "set-head", "origin", "master")
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.SAME and "master up to date" in res.line
    git(clones.clone, "switch", "--quiet", "main")
    res = engineclone.pull(clones.clone)
    assert res.state == engineclone.SKIPPED and "on main, not master" in res.line


@needs_git
@pytest.mark.parametrize("fails, said", [
    ("timeout", "git fetch timed out after 60s"),
    ("oserror", "git could not run (OSError)"),
    ("garbage", "git could not read what it fetched"),
])
def test_a_git_that_hangs_fails_or_says_garbage_leaves_it(clones, fails, said):
    def runner(argv, *a, **kw):
        if fails == "timeout" and "fetch" in argv:
            raise subprocess.TimeoutExpired(argv, 60)
        if fails == "oserror" and "fetch" in argv:
            raise OSError("no git")
        if fails == "garbage" and "FETCH_HEAD" in argv:
            return subprocess.CompletedProcess(argv, 128, "", "fatal: not a valid object name")
        return subprocess.run(argv, *a, **kw)
    res = engineclone.pull(clones.clone, runner)
    assert res.state == engineclone.FAILED and said in res.line and "left as it is" in res.line
    assert git(clones.clone, "rev-parse", "HEAD") == clones.first


def test_the_bounded_runner_stops_a_process_tree_at_its_deadline():
    import sys
    import time
    t0 = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        engineclone.bounded([sys.executable, "-c", "import time; time.sleep(30)"], timeout=1)
    assert time.monotonic() - t0 < 20
    done = engineclone.bounded([sys.executable, "-c", "print('ok')"], text=True)
    assert done.returncode == 0 and done.stdout.strip() == "ok"


def test_a_folder_that_is_no_checkout_is_said(tmp_path):
    res = engineclone.pull(tmp_path)
    assert res.state == engineclone.SKIPPED and "not a git checkout" in res.line


def brain_with(tmp_path, monkeypatch, engine: dict, projects: str = "") -> Path:
    root = tmp_path / "brain"
    root.mkdir(exist_ok=True)
    (root / "config.json").write_text(json.dumps({"v": 1, "engine": engine}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    reg = root / "projects.yaml"
    reg.write_text(projects or "{}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return root


@needs_git
def test_the_clone_is_config_s_engine_clone_else_the_registry_s(clones, tmp_path, monkeypatch):
    root = brain_with(tmp_path, monkeypatch, {"repo": "ada/engine", "pin": "v1.0.0", "clone": "../clone"})
    assert engineclone.find(root) == (clones.clone.resolve(), "")
    # no engine.clone: the registry's checkout whose origin is engine.repo
    git(clones.clone, "remote", "set-url", "origin", "https://github.com/ada/engine.git")
    lab = f"lab:\n  root: .\n  repos: ['.', {{path: '{clones.clone.as_posix()}'}}]\n"
    root = brain_with(tmp_path, monkeypatch, {"repo": "Ada/Engine", "pin": "v1.0.0"}, lab)
    assert engineclone.find(root) == (clones.clone.resolve(), "")
    root = brain_with(tmp_path, monkeypatch, {"repo": "ada/other", "pin": "v1.0.0"}, lab)
    assert engineclone.find(root) == (None, "") and engineclone.refresh(root).said() == ""
    # an engine.clone missing on this machine is said, and the registry's is used
    root = brain_with(tmp_path, monkeypatch, {"repo": "ada/engine", "pin": "v1.0.0", "clone": "../missing"}, lab)
    clone, note = engineclone.find(root)
    assert clone == clones.clone.resolve() and "engine.clone names" in note and "missing on this machine" in note
    root = brain_with(tmp_path, monkeypatch, {"repo": "ada/other", "pin": "v1.0.0", "clone": "../missing"}, lab)
    said = engineclone.refresh(root).said()
    assert said.startswith("engine clone: config.json engine.clone names") and "missing on this machine" in said


@needs_git
@pytest.mark.parametrize("engine_at", ["another project", "the root", "the production checkout", "a declared repo"])
def test_a_production_checkout_on_another_drive_hides_no_checkout_of_the_engine(clones, tmp_path, monkeypatch,
                                                                                engine_at):
    """On Windows no relative path leads from a root on C: to a checkout on D:, and os.path.relpath raises: the
    folders of that project are looked at all the same, and the projects after it are read."""
    git(clones.clone, "remote", "set-url", "origin", "https://github.com/ada/engine.git")
    (tmp_path / "far").mkdir()
    (tmp_path / "lab").mkdir()
    here = clones.clone.as_posix()
    root, prod, repos = {"the root": (here, "../far", ""), "the production checkout": ("../lab", here, ""),
                         "a declared repo": ("../lab", "../far", f", repos: ['{here}']")}.get(
                             engine_at, ("../lab", "../far", ""))
    reg = f"lab: {{root: '{root}', production: '{prod}'{repos}}}\n"
    if engine_at == "another project":
        reg += f"tools: {{root: '{here}'}}\n"
    root = brain_with(tmp_path, monkeypatch, {"repo": "ada/engine", "pin": "v1.0.0"}, reg)
    relpath = os.path.relpath
    production = {(tmp_path / "far").resolve(), Path(prod).resolve()} if engine_at == "the production checkout" else {
        (tmp_path / "far").resolve()}

    def drives(path, *start):
        if Path(path).resolve() in production:
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return relpath(path, *start)
    monkeypatch.setattr(os.path, "relpath", drives)
    assert engineclone.find(root) == (clones.clone.resolve(), "")


@needs_git
def test_a_bad_repos_entry_beside_another_drive_stops_no_search(clones, tmp_path, monkeypatch):
    git(clones.clone, "remote", "set-url", "origin", "https://github.com/ada/engine.git")
    root = brain_with(tmp_path, monkeypatch, {"repo": "ada/engine", "pin": "v1.0.0"},
                      "lab: {root: ., production: ../far, repos: [4]}\n"
                      f"tools: {{root: '{clones.clone.as_posix()}'}}\n")

    def drives(path, *start):
        raise ValueError("path is on mount 'D:', start on mount 'C:'")
    monkeypatch.setattr(os.path, "relpath", drives)
    assert engineclone.find(root) == (clones.clone.resolve(), "")


@needs_git
def test_refresh_pulls_it_unless_offline_or_no_clone(clones, tmp_path, monkeypatch, capsys):
    root = brain_with(tmp_path, monkeypatch, {"repo": "ada/engine", "pin": "v1.0.0", "clone": str(clones.clone)})
    for flags in ({"offline": True, "no_clone": False}, {"offline": False, "no_clone": True}):
        refresh._clone(SimpleNamespace(**flags), root)
        assert capsys.readouterr().out == "" and git(clones.clone, "rev-parse", "HEAD") == clones.first
    refresh._clone(SimpleNamespace(offline=False, no_clone=False), root)
    assert "main fast-forwarded" in capsys.readouterr().out
    assert git(clones.clone, "rev-parse", "HEAD") == clones.last


def test_refresh_s_flags_pass_the_real_parser_and_reach_the_clone_step(tmp_path, monkeypatch):
    from brain import cli, skew
    seen = []
    monkeypatch.setattr(refresh, "_clone", lambda args, root: seen.append((args.offline, args.no_clone)))
    monkeypatch.setattr(skew, "refuse", lambda *a, **k: False)
    monkeypatch.setattr(refresh, "_scope", lambda *a, **k: [])
    monkeypatch.setattr(refresh, "_each_store", lambda *a, **k: 1)
    for argv, want in ((["refresh"], (False, False)), (["refresh", "--no-clone"], (False, True)),
                       (["refresh", "--offline"], (True, False))):
        refresh.cmd_refresh(cli.build_parser().parse_args(argv), tmp_path)
        assert seen.pop() == want, argv


def test_ctrl_c_stops_gits_whole_tree(monkeypatch):
    """git runs in a process group of its own, which Ctrl+C does not reach: its tree is stopped, never left."""
    from brain import proctree
    did = []

    class Tree(contextlib.nullcontext):
        def __init__(self, *a, **k):
            super().__init__(self)
            self.child = self

        def communicate(self, timeout=None):
            did.append("read")
            if did == ["read"]:
                raise KeyboardInterrupt
            return "", ""

        def kill(self):
            did.append("killed")
    monkeypatch.setattr(proctree, "Tree", Tree)
    with pytest.raises(KeyboardInterrupt):
        engineclone.bounded(["git", "fetch"], timeout=5)
    assert did == ["read", "killed", "read"]
