"""What the reviews of the clean-up left (wi-brain-tidy-holds-too-much, wi-brain-tidy-hourly-review-lows,
wi-brain-tidy-git-config-lows): a finished folder kept for no reason, and work lost in layouts out of the ordinary. A
test each, seen failing before its rule."""

import json
import os
import shutil
from pathlib import Path

import pytest
from conftest import run_git
from test_keeps import clone, done, judged, why  # noqa: F401 (fixtures)
from test_tempsweep import OLD, SID, SID2, folder, none_held, root
from test_tempsweep_keeps import LINKS, age, lots, record
from test_tidy import add_worktree, app, one, repo  # noqa: F401 (the fixture)

from brain import keeps, tempsweep, tidy

SESSION = "CLAUDE_CODE_SESSION_ID"


# --- who holds a folder: a command line -------------------------------------------------------------------------------

@pytest.mark.parametrize("after, holds", [
    ("", True), ("/a.py", True), (" --x", True), ("'", True), (";ls", True), (":/y", True), (".", True), (". Then", True),
    ("*", True), ("\\n", True),                                                            # in doubt it holds
    ("-2", False), ("2", False), ("_old", False), (".bak", False), ("-2/a.py", False), ("é", False)])
def test_a_command_line_holds_a_folder_by_its_whole_name(tmp_path, after, holds):
    """x-2, the worktree beside it, held x: the names of a lot's worktrees often begin the same."""
    wt = tmp_path / "x"
    said = str(wt) + after.replace("/", os.sep)
    h = tempsweep.Holds(readable=True, args=[(f"python {said}", 7)])
    assert h.holder(wt) == (7 if holds else 0)
    both = tempsweep.Holds(readable=True, args=[(f"cp {wt}-2 {said}", 7)])   # the second time it is named counts
    assert both.holder(wt) == (7 if holds else 0)


def table(tmp_path, rows: list[tuple[int, int, list[str]]]) -> str:
    """A synthetic ``/proc``: (pid, its parent, its command line)."""
    proc = tmp_path / "proc"
    for pid, parent, words in rows:
        (proc / str(pid) / "fd").mkdir(parents=True)
        (proc / str(pid) / "cmdline").write_bytes("\0".join(words).encode() + b"\0")
        (proc / str(pid) / "environ").write_bytes(b"HOME=/h\0")
        (proc / str(pid) / "stat").write_text(f"{pid} (a) b) S {parent} 1 1 0\n", encoding="utf-8")   # a name with a )
    return str(proc)


@pytest.mark.parametrize("above, holds", [
    ([["bash", "-c", "cd / && brain close --pr 7 {wt}"]], 0),                          # the shell that waits for brain
    ([["/usr/bin/timeout", "60", "brain", "{wt}"], ["-zsh", "-c", "brain tidy {wt}"]], 0),
    ([["python3", "work.py", "{wt}"]], 5001),                                          # a program: it may work there
    ([["bash", "-c", "brain"], ["claude", "--add-dir", "{wt}"]], 5002),                 # a session
    ([["node", "x"], ["bash", "-c", "job {wt}"]], 5002)])                               # a shell above a program
def test_the_shell_that_called_brain_holds_nothing_by_its_command_line(tmp_path, monkeypatch, above, holds):
    wt = tmp_path / "wt"
    monkeypatch.setattr(tempsweep.os, "getpid", lambda: 5000)
    rows = [(5000, 5001, ["python", "-m", "brain", "tidy", str(wt)])]
    rows += [(5001 + i, 5002 + i, [w.format(wt=wt) for w in words]) for i, words in enumerate(above)]
    assert tempsweep.holds(table(tmp_path, rows)).holder(wt) == holds


def test_another_shell_and_a_caller_that_names_a_session_still_hold(tmp_path, monkeypatch):
    wt = tmp_path / "wt"
    monkeypatch.setattr(tempsweep.os, "getpid", lambda: 5000)
    h = tempsweep.holds(table(tmp_path, [(5000, 5001, ["brain"]), (5001, 1, ["bash", "-c", f"brain {wt} --r={SID}"]),
                                         (6000, 1, ["bash", "-c", f"sleep 9; cd {wt}"])]))
    assert h.holder(wt) == 6000 and h.holder(f"/tmp/claude-1/-s/{SID}") == 5001


def test_a_caller_that_stands_in_the_folder_holds_it(tmp_path):
    h = tempsweep.Holds(readable=True, paths=[(str(tmp_path / "wt" / "src"), 5001)], callers={5001},
                        args=[(f"bash -c brain {tmp_path / 'wt'}", 5001)])
    assert h.holder(tmp_path / "wt") == 5001


def test_a_parent_loop_or_a_process_that_ended_stops_the_search(tmp_path, monkeypatch):
    monkeypatch.setattr(tempsweep.os, "getpid", lambda: 5000)
    h = tempsweep.holds(table(tmp_path, [(5000, 5001, ["brain"]), (5001, 5000, ["bash"])]))
    assert h.callers == {5001}
    assert tempsweep.holds(table(tmp_path / "b", [(5000, 4999, ["brain"])])).callers == set()


# --- the session told to leave the worktree it was started in ----------------------------------------------------------

def test_a_worktree_its_own_session_holds_says_cd_does_not_free_it(repo, tmp_path, monkeypatch):   # noqa: F811
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    mine = tempsweep.Holds(readable=True, paths=[(str(wt), 9)], sessions=[(SID, 9)])
    monkeypatch.setattr(tempsweep, "holds", lambda: mine)
    monkeypatch.setenv(SESSION, SID2)
    assert why() == "held by process 9"   # another session's
    monkeypatch.setenv(SESSION, SID)
    assert why() == f"held by process 9{tempsweep.OWN}" and "cd" in tempsweep.OWN
    monkeypatch.delenv(SESSION)
    mine.sessions, mine.ancestors = [], {9}   # by the process table alone
    assert why() == f"held by process 9{tempsweep.OWN}"


def test_the_apply_says_it_too(done, monkeypatch):   # noqa: F811
    rp = one()
    monkeypatch.setattr(tempsweep, "holds", lambda: tempsweep.Holds(readable=True, paths=[(str(done), 9)], ancestors={9}))
    assert tidy.apply_repo(rp) == [f"kept {done}: held by process 9{tempsweep.OWN}"] and done.is_dir()


# --- a temp root on another disk, a folder that is a mount ---------------------------------------------------------------

@LINKS
def test_a_lot_root_that_is_a_link_to_another_disk_is_swept(tmp_path, monkeypatch):
    """~/.cache/brain-tmp moved to a bigger disk and linked: the link's own filesystem was compared, none was swept."""
    disk = tmp_path / "disk"
    lot = folder(disk / "lot-a", OLD)
    lots(tmp_path).parent.mkdir(parents=True)
    lots(tmp_path).symlink_to(disk)
    real = {"lstat": os.lstat, "stat": os.stat}

    def on(name):   # all under disk/ is another filesystem, disk/ too
        def call(p, *a, **kw):
            st = real[name](p, *a, **kw)
            there = str(p) == str(disk) or "lot-a" in str(p) or name == "stat" and str(p) == str(lots(tmp_path))
            return os.stat_result([*st[:2], st.st_dev + 1, *st[3:]]) if there else st
        return call
    with monkeypatch.context() as m:
        m.setattr(keeps.os, "lstat", on("lstat"))
        m.setattr(keeps.os, "stat", on("stat"))
        sw = judged()
    assert sw.remove, sw.why
    assert tempsweep.apply([sw], none_held()) and not lot.exists() and disk.is_dir()


def test_a_folder_that_is_a_mount_says_so(tmp_path, monkeypatch):
    lot = folder(lots(tmp_path) / "lot-m", OLD)
    real = os.lstat

    def lstat(p, **kw):
        st = real(p, **kw)
        return os.stat_result([*st[:2], st.st_dev + 1, *st[3:]]) if str(p).startswith(str(lot)) else st
    monkeypatch.setattr(keeps.os, "lstat", lstat)
    sw = judged()
    assert not sw.remove and sw.named and sw.why == "another filesystem is mounted there: never entered"


# --- git's own folders of a repository ------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["branches/x", "modules/x", "hooks/x", "info/deep/x"])
def test_a_worktree_in_a_folder_of_gits_own_is_seen(tmp_path, make_repo, name):
    src = make_repo("eng", {"a.txt": "a\n"})
    lot = folder(lots(tmp_path) / "lot-a")
    bare = lot / "proj"
    run_git(src, "clone", "-q", "--bare", str(src), str(bare))
    run_git(bare, "remote", "remove", "origin")
    age(lot)
    assert judged().remove
    run_git(bare, "worktree", "add", "-q", "--detach", str(bare / name), "main")
    (bare / name / "a.txt").write_text("edited\n", encoding="utf-8")
    age(lot)
    assert judged().why == f"a git worktree is in it: proj/{name}"
    (bare / name / ".env").write_text("K=1\n", encoding="utf-8")   # searched as any worktree
    age(lot)
    assert judged().why == f"it holds data nothing rebuilds: proj/{name}/.env"


def test_a_clone_in_a_repositorys_own_folder_is_asked_and_a_tests_run_is_not(clone, tmp_path):  # noqa: F811
    lot, c = clone
    inner = c / ".git" / "wip" / "in"
    inner.parent.mkdir()
    run_git(c, "clone", "-q", str(tmp_path / "eng"), str(inner))
    age(lot)
    assert judged().remove
    (inner / "a.txt").write_text("edited\n", encoding="utf-8")
    age(lot)
    assert judged().why == "a git repository in it holds changes not committed: c/.git/wip/in"
    shutil.move(inner, lot / "pytest-of-ada")   # pytest's: never searched
    age(lot)
    assert judged().remove


# --- what a clone holds for others, or hides -------------------------------------------------------------------------------

@pytest.mark.parametrize("remote", [True, False])
def test_a_clone_a_worktree_elsewhere_depends_on_stays(clone, tmp_path, remote):  # noqa: F811
    lot, c = clone
    if not remote:
        run_git(c, "remote", "remove", "origin")
    away = tmp_path / "away" / "wt"
    run_git(c, "worktree", "add", "-q", "--detach", str(away), "HEAD")
    age(lot)
    said = judged().why
    assert said.startswith("a git repository in it holds the record of a worktree elsewhere (") and said.endswith(": c")
    shutil.rmtree(away.parent)   # its disk may be away
    age(lot)
    assert "the record of a worktree elsewhere" in judged().why
    away.parent.mkdir()
    (away.parent / "other").mkdir()   # surely removed
    age(lot)
    assert judged().remove


def test_a_record_that_does_not_read_keeps_the_clone_and_one_of_a_worktree_removed_in_it_does_not(clone):  # noqa: F811
    lot, c = clone
    run_git(c, "worktree", "add", "-q", "--detach", str(lot / "in" / "wt"), "HEAD")
    shutil.rmtree(lot / "in")
    age(lot)
    assert judged().remove
    (c / ".git" / "worktrees" / "wt" / "gitdir").unlink()
    age(lot)
    assert "the record of a worktree that cannot be read" in judged().why


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_a_clone_whose_git_is_told_not_to_look_at_a_file_stays(clone, flag):  # noqa: F811
    lot, c = clone
    run_git(c, "update-index", flag, "a.txt")
    (c / "a.txt").write_text("a local edit\n", encoding="utf-8")
    assert run_git(c, "status", "--porcelain") == ""
    age(lot)
    assert judged().why == "a git repository in it holds files git is told not to look at: c"
    (c / "a.txt").unlink()   # a sparse checkout's: not there, nothing to lose
    age(lot)
    assert judged().remove


def test_a_submodules_folder_moved_out_of_its_clone_stays(tmp_path):
    lot = folder(lots(tmp_path) / "lot-a")
    (lot / "dep").mkdir()
    (lot / "dep" / ".git").write_text("gitdir: ../.git/modules/dep\n", encoding="utf-8")
    (lot / "dep" / "d.txt").write_text("edited\n", encoding="utf-8")
    age(lot)
    assert judged().why == "a git worktree is in it: dep"


# --- two passes at once ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("when", ["before", "during"])
def test_what_another_pass_removed_is_no_failure(tmp_path, monkeypatch, when):
    a = folder(root(tmp_path) / "-a" / SID, OLD)
    (sw,) = tempsweep.plan(h=none_held())
    real, calls = shutil.rmtree, []

    def rmtree(path, *args, **kw):   # the other pass takes a file under this one's feet, then the rest
        calls.append(path)
        if len(calls) == 1:
            real(a / "scratchpad")
            raise FileNotFoundError(2, "gone", str(a / "scratchpad" / "out.txt"))
        return real(path, *args, **kw)
    if when == "before":
        real(a)
        said = f"gone {a}: another pass removed it"
    else:   # this one ended it: its own
        monkeypatch.setattr(tempsweep.shutil, "rmtree", rmtree)
        said = f"removed session temp folder {a} (0 MB)"
    assert tempsweep.apply([sw], none_held()) == [said] and not a.exists()


@pytest.mark.parametrize("since", ["a holder", "a key"])
def test_a_removal_that_starts_again_looks_again_first(tmp_path, monkeypatch, since):
    a = folder(root(tmp_path) / "-a" / SID, OLD)
    (sw,) = tempsweep.plan(h=none_held())
    tables = [none_held()]
    monkeypatch.setattr(tempsweep, "holds", lambda: tables[-1])

    def rmtree(path, **kw):   # a file goes under its feet, and the folder is taken up meanwhile
        assert len(tables) == 1, "removed without a look"
        tables.append(tempsweep.Holds(readable=True, paths=[(str(a), 9)]) if since == "a holder" else none_held())
        if since == "a key":
            (a / "server.pem").write_text("x", encoding="utf-8")
        raise FileNotFoundError(2, "gone", str(a / "x"))
    monkeypatch.setattr(tempsweep.shutil, "rmtree", rmtree)
    why = "held by process 9" if since == "a holder" else "it holds data nothing rebuilds: server.pem"
    assert tempsweep.apply([sw]) == [f"kept {a}: {why}"] and a.is_dir()


def test_a_folder_that_cannot_be_removed_is_still_a_failure(tmp_path, monkeypatch):
    a = folder(root(tmp_path) / "-a" / SID, OLD)
    (sw,) = tempsweep.plan(h=none_held())
    for error in (PermissionError(13, "no"), FileNotFoundError(2, "always")):
        def rmtree(path, error=error, **kw):
            raise error
        monkeypatch.setattr(tempsweep.shutil, "rmtree", rmtree)
        (line,) = tempsweep.apply([sw], none_held())
        assert line.startswith(f"failed: remove {a}: ") and a.is_dir()


# --- a worktree whose folder is not where it was ------------------------------------------------------------------------------

def test_a_worktree_renamed_by_hand_is_not_forgotten(repo, tmp_path):   # noqa: F811
    wt = add_worktree(repo, tmp_path, "rev")
    (wt.parent / "other").mkdir()
    (wt.parent / "other" / ".git").write_text("gitdir: /nowhere/at/all\n", encoding="utf-8")
    new = wt.rename(wt.with_name("rev-old"))
    (new / "a.txt").write_text("edited\n", encoding="utf-8")
    (s,) = one().of("prune")
    assert not s.remove and s.why == f"its folder is gone, renamed {new} by hand: git worktree repair {new}"
    run_git(repo, "worktree", "repair", str(new))   # what the plan says works
    assert one().of("prune") == [] and "rev-old" in run_git(repo, "worktree", "list")


def test_a_worktree_renamed_since_the_plan_is_not_forgotten(repo, tmp_path):   # noqa: F811
    wt = add_worktree(repo, tmp_path, "rev")
    (wt.parent / "other").mkdir()
    away = wt.rename(tmp_path / "away")
    rp = one()
    assert [s.remove for s in rp.of("prune")] == [True]
    new = away.rename(wt.with_name("rev-old"))
    (line,) = tidy.apply_repo(rp)
    assert line.startswith(f"kept {wt}: ") and str(new) in line and "rev" in run_git(repo, "worktree", "list")


def test_a_mount_point_that_holds_a_file_alone_leaves_a_doubt(tmp_path):
    """A disk that is away, a note left at its mount point: every worktree of it read as removed."""
    wt = tmp_path / "disk" / "wt"
    wt.parent.mkdir()
    (wt.parent / "DISK-IS-AWAY.txt").write_text("x", encoding="utf-8")
    assert not keeps.surely_gone(str(wt))
    (wt.parent / "other").mkdir()
    assert keeps.surely_gone(str(wt))


def test_the_record_a_live_session_wrote_names_its_own_worktree(repo, tmp_path, monkeypatch):   # noqa: F811
    """Where there is no process table (Windows, macOS), its record says whose session it is."""
    from brain import filelock
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    record(tmp_path, 4242, json.dumps({"pid": 4242, "sessionId": SID, "cwd": str(wt)}))
    monkeypatch.setattr(filelock, "pid_alive", lambda pid, start="": pid == 4242)
    monkeypatch.setenv(SESSION, SID)
    h = tempsweep.holds(str(Path(tmp_path) / "no-proc"))
    assert h.holder(wt) == 4242 and h.says(4242) == f"held by process 4242{tempsweep.OWN}"


def test_one_damaged_record_never_stops_the_plan_of_the_others(tmp_path, make_repo):
    """A zero byte inside the path it names, as a crash or a made-up archive leaves."""
    src = make_repo("eng", {"a.txt": "a\n"})
    for name in ("a", "b", "c"):
        lot = folder(lots(tmp_path) / name)
        run_git(src, "clone", "-q", str(src), str(lot / "c"))
        if name == "b":
            (lot / "c" / ".git" / "worktrees" / "w").mkdir(parents=True)
            (lot / "c" / ".git" / "worktrees" / "w" / "gitdir").write_bytes(b"/tmp/x\0y/z/.git\n")
        age(lot)
    got = {Path(s.target).name: (s.remove, s.why) for s in tempsweep.plan(h=none_held())}
    assert got["a"][0] and got["c"][0]
    assert got["b"] == (False, "a git repository in it holds the record of a worktree that cannot be read: c")
