"""brain.keeps and its callers: the wrong deletions two independent reviews reproduced before brain tidy ran by itself
each hour, a test each. Every one failed before its rule."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from conftest import run_git
from test_tempsweep import OLD, SID, SID2, folder, none_held, root, transcript
from test_tempsweep_keeps import LINKS, age, lots, record
from test_tidy import add_worktree, app, branches, commit, demo, merged, one
from test_tidy import repo  # noqa: F401 (the fixture)

from brain import filelock, keeps, paths, tempsweep, tidy

PR_LIST = tidy.pr_list   # the real one: conftest's stands in for it in every test


def judged(h=None) -> tempsweep.Sweep:
    (sw,) = tempsweep.plan(h=h or none_held())
    return sw


# --- repositories and worktrees in a temp folder -------------------------------------------------------------------

@pytest.fixture
def clone(tmp_path, make_repo):
    """A clone in a lot's copy, all it holds on its remote."""
    src = make_repo("eng", {"a.txt": "a\n"})
    lot = folder(lots(tmp_path) / "lot-a")
    run_git(src, "clone", "-q", str(src), str(lot / "c"))
    return lot, lot / "c"


def test_a_clone_goes_only_with_nothing_its_remote_lacks(clone, make_repo):
    lot, c = clone
    age(lot)
    assert judged().remove
    (c / "a.txt").write_text("edited\n", encoding="utf-8")
    age(lot)
    assert judged().why == "a git repository in it holds changes not committed: c"
    age(lot)
    run_git(c, "stash", "-q")
    age(lot)
    assert judged().why == "a git repository in it holds commits or a stash its remotes do not have: c"
    run_git(c, "stash", "drop", "-q")
    make_repo.commit(c, {"b.txt": "b\n"})
    age(lot)
    assert not judged().remove and "commits or a stash" in judged().why
    shutil.move(c / ".git", lot / "bare.git")   # the same, bare
    run_git(lot / "bare.git", "config", "core.bare", "true")
    shutil.rmtree(c)
    age(lot)
    assert "commits or a stash its remotes do not have: bare.git" in judged().why


def test_a_look_at_a_clone_writes_nothing_in_it_and_a_repository_with_no_remote_is_scratch(clone):
    lot, c = clone
    age(lot)
    sw = judged()
    assert sw.remove and keeps.look(str(lot), time.time()).newest == sw.newest   # git status refreshed no index
    run_git(c, "remote", "remove", "origin")   # a test's own repository
    age(lot)
    assert judged().remove
    (c / ".git" / "HEAD").write_text("garbage\n", encoding="utf-8")   # one git cannot read: in doubt
    age(lot)
    assert judged().why == "a git repository in it holds what git cannot read: c"


def _tree(tmp_path, make_repo) -> tuple[Path, Path, Path]:
    src = make_repo("eng", {"a.txt": "a\n"})
    lot = folder(lots(tmp_path) / "lot-a")
    run_git(src, "worktree", "add", "-q", "--detach", str(lot / "wt"), "HEAD")
    (lot / "wt" / "a.txt").write_text("edited\n", encoding="utf-8")
    return src, lot, lot / "wt"


@pytest.mark.parametrize("moved", ["folder", "repo", "record gone"])
def test_a_worktree_whose_folder_or_repo_moved_is_in_doubt_and_stays(tmp_path, make_repo, moved):
    src, lot, wt = _tree(tmp_path, make_repo)
    if moved == "folder":
        lot = lot.rename(lot.with_name("lot-b"))
    elif moved == "repo":
        src.rename(tmp_path / "elsewhere")   # as a disk not mounted reads
    else:
        shutil.rmtree(src / ".git" / "worktrees")
    age(lot)
    assert judged().why == "a git worktree is in it: wt" and lot.is_dir()


def test_a_relative_record_is_read_and_a_submodules_is_no_worktree(tmp_path, make_repo):
    src, lot, wt = _tree(tmp_path, make_repo)
    admin = src / ".git" / "worktrees" / "wt"
    (wt / ".git").unlink()   # hidden on Windows, where a hidden file is not opened to be written over
    (wt / ".git").write_text(f"gitdir: {os.path.relpath(admin, wt)}\n", encoding="utf-8")
    (admin / "gitdir").write_text(os.path.relpath(wt / ".git", admin) + "\n", encoding="utf-8")
    assert keeps.registered(str(wt / ".git"))
    (wt / ".git").write_text("gitdir: ../.git/modules/dep\n", encoding="utf-8")
    assert keeps.registered(str(wt / ".git"))   # its repository is not there: moved out of its clone, in doubt
    (lot / ".git" / "modules" / "dep").mkdir(parents=True)
    assert not keeps.registered(str(wt / ".git"))


# --- data, dates, mounts --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["prod.env", ".env-prod", "credentials.json", "service-account-1.json", "server.pem",
                                  "id_ed25519", "app.db-wal", "app.sqlite.bak", "store.realm", "PG_VERSION", "a.kdbx"])
def test_what_holds_a_secret_or_a_database_is_data(name):
    assert keeps.is_data(name)


@pytest.mark.parametrize("name", [".env.example", "example.env", "Thumbs.db", "cacert.pem", "a.py", "env", "db.py"])
def test_an_example_and_what_an_install_ships_is_not(name):
    assert not keeps.is_data(name)


def test_a_database_that_is_a_folder_counts_a_virtual_environment_named_env_does_not(tmp_path):
    lot = folder(lots(tmp_path) / "lot-a")
    (lot / ".env").mkdir()
    (lot / ".env" / "pyvenv.cfg").write_text("home = /x\n", encoding="utf-8")
    age(lot)
    assert judged().remove
    (lot / "state.db").mkdir()
    age(lot)
    assert judged().why == "it holds data nothing rebuilds: state.db"


def test_another_filesystem_in_the_folder_is_never_entered(tmp_path, monkeypatch):
    lot = folder(lots(tmp_path) / "lot-a", OLD)
    real = os.lstat

    def lstat(p, **kw):   # scratchpad is a mount
        st = real(p, **kw)
        return os.stat_result([*st[:2], st.st_dev + 1, *st[3:]]) if str(p).endswith("scratchpad") else st
    monkeypatch.setattr(keeps.os, "lstat", lstat)
    assert judged().why == "it holds data nothing rebuilds: scratchpad (another filesystem)"
    assert keeps.data_in(str(lot), "x/") == ["x/scratchpad"]


def test_a_folder_dated_only_in_the_future_is_not_idle_for_long(tmp_path):
    s = folder(root(tmp_path) / "-a" / SID, time.time() + 3 * 3600)
    sw = judged()
    assert not sw.remove and sw.why.startswith("no date in it can be trusted") and s.is_dir()


def test_a_folder_is_surely_gone_only_beside_something(tmp_path):
    """A mount point stays, empty, when its disk is away."""
    wt = tmp_path / "disk" / "wt"
    assert not keeps.surely_gone(str(wt))   # the one above it missing too
    wt.parent.mkdir()
    assert not keeps.surely_gone(str(wt))
    (wt.parent / "other").mkdir()
    assert keeps.surely_gone(str(wt))
    wt.mkdir()
    assert not keeps.surely_gone(str(wt))


def test_the_close_keeps_the_fresh_folder_of_a_session_whose_slug_is_the_same(tmp_path):
    here = tmp_path / "wt.1"   # wt-1, the PR's, has its slug
    here.mkdir()
    folder(root(tmp_path) / tempsweep.slug(here) / SID)
    transcript(tmp_path, tempsweep.slug(here), SID, str(here))
    (sw,) = tempsweep.plan(h=none_held(), slugs={tempsweep.slug(tmp_path / "wt-1")}, lots=set(), idle=False)
    assert not sw.remove and sw.why.startswith("written ")


def test_who_holds_a_folder_is_read_again_before_each_removal(tmp_path, monkeypatch):
    a, b = (folder(root(tmp_path) / "-a" / s, OLD) for s in (SID, SID2))
    sweeps = tempsweep.plan(h=none_held())
    tables = [none_held(), tempsweep.Holds(readable=True, sessions=[(SID2, 9)])]
    monkeypatch.setattr(tempsweep, "holds", lambda: tables.pop(0))
    assert tempsweep.apply(sweeps)[1] == f"kept {b}: held by process 9" and not a.exists() and b.is_dir()


def test_a_long_slug_is_compared_by_its_start():
    s = "-" + "a" * 250
    h = tempsweep.Holds(readable=True, slugs=[(s, 9)])
    assert h.holder(f"/t/{s[:200]}-x1y2/{SID}") == 9 and h.holder(f"/t/-b/{SID}") == 0


def test_two_repos_prs_of_one_number_each_have_their_scratch(tmp_path, monkeypatch):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    mine, theirs = (folder(lots(tmp_path) / "review-12" / r) for r in ("acme-eng", "acme-hub"))
    assert tempsweep.sweep_review("12", "acme/eng") == [
        f"removed review temp folder {mine} (0 MB)",
        f"left {mine.parent}: acme-hub not under acme-eng/, brain tidy's once idle"]
    assert not mine.exists() and theirs.is_dir()
    assert tempsweep.review_dir("12", "..") is None and tempsweep.review_dir("12", "") is None
    assert tempsweep.review_dir("12", "../x").parent == mine.parent


@LINKS
def test_a_linked_review_number_is_never_followed(tmp_path, monkeypatch):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    there = folder(tmp_path / "elsewhere" / "acme-eng")
    lots(tmp_path).mkdir(parents=True)
    link = lots(tmp_path) / "review-7"
    link.symlink_to(there.parent)
    assert tempsweep.sweep_review("7", "acme/eng") == [f"kept {link}: a symbolic link, never followed"]
    assert there.is_dir()


def test_a_scratch_with_data_beside_a_worktree_loses_neither(tmp_path, make_repo, monkeypatch):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    src = make_repo("eng", {"a.txt": "a\n"})
    mine = folder(lots(tmp_path) / "review-7" / "acme-eng")
    run_git(src, "worktree", "add", "-q", "--detach", str(mine / "wt"), "HEAD")
    (mine / ".env").write_text("K=1\n", encoding="utf-8")
    assert tempsweep.sweep_review("7", "acme/eng") == [f"kept {mine}: it holds data nothing rebuilds: .env"]
    assert (mine / "wt" / "a.txt").is_file()


# --- a worktree --------------------------------------------------------------------------------------------------------

@pytest.fixture
def done(repo, tmp_path, monkeypatch):   # noqa: F811
    """A detached worktree on main whose session is archived: it goes, but for what a test does to it."""
    monkeypatch.setattr(tempsweep, "holds", none_held)
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    assert one().of("worktree")[0].remove
    return wt


def why(repo_=None) -> str:
    (s,) = one().of("worktree")
    assert not s.remove
    return s.why


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_a_file_git_is_told_not_to_look_at_keeps_the_worktree(done, flag):
    run_git(done, "update-index", flag, "a.txt")
    (done / "a.txt").write_text("a local edit\n", encoding="utf-8")
    assert run_git(done, "status", "--porcelain") == ""
    assert why() == "git is told not to look at 1 file(s) in it: a.txt"


@pytest.mark.parametrize("name", ["rebase-merge", "rebase-apply", "MERGE_HEAD", "BISECT_LOG", "CHERRY_PICK_HEAD",
                                  "REVERT_HEAD", "sequencer"])
def test_an_operation_in_progress_keeps_the_worktree(done, name):
    """A rebase paused at a break, its autostash in there: git status reads clean."""
    gitdir = Path(run_git(done, "rev-parse", "--absolute-git-dir").strip())
    (gitdir / name).mkdir()
    assert why() == f"{tidy.BUSY[name]} is in progress"
    assert set(tidy.BUSY) == {"rebase-merge", "rebase-apply", "MERGE_HEAD", "BISECT_LOG", "CHERRY_PICK_HEAD",
                              "REVERT_HEAD", "sequencer"}


@pytest.mark.parametrize("call", [("ls-files", "-v"), ("ls-files", "-s"), ("rev-parse", "--absolute-git-dir"),
                                  ("log", "-g"), ("rev-list", "--branches")])
@pytest.mark.parametrize("how", ["timeout", "failure"])
def test_git_that_does_not_answer_keeps_the_worktree(done, monkeypatch, call, how):
    real = tidy._git

    def git(repo_, *args, **kw):
        if args[:2] == call:
            if how == "timeout":
                raise subprocess.TimeoutExpired("git", 60)
            return subprocess.CompletedProcess(args, 128, "", "fatal: no")
        return real(repo_, *args, **kw)
    monkeypatch.setattr(tidy, "_git", git)
    assert why() == "git did not answer"


def test_a_worktree_whose_last_activity_cannot_be_told_stays(repo, tmp_path, monkeypatch):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    add_worktree(repo, tmp_path, "rev")
    monkeypatch.setattr(tidy, "last_activity", lambda path: 0.0)
    assert "its last activity cannot be told" in why()


def test_a_commit_left_behind_by_a_checkout_keeps_the_worktree(done):
    commit(done, "late.txt")
    run_git(done, "checkout", "-q", "--detach", "main")
    assert why() == "1 commit(s) made in it that no branch holds"


def test_a_worktree_with_submodules_or_locked_since_keeps_its_links(done, repo):   # noqa: F811
    rp = one()
    run_git(repo, "worktree", "lock", str(done))
    assert tidy.apply_repo(rp) == [f"kept {done}: locked"]
    run_git(repo, "worktree", "unlock", str(done))
    sha = run_git(repo, "rev-parse", "HEAD").strip()
    run_git(repo, "update-index", "--add", "--cacheinfo", f"160000,{sha},dep")
    run_git(repo, "commit", "-q", "-m", "a submodule")
    run_git(done, "checkout", "-q", "--detach", "main")
    assert why() == "it has submodules, which git removes only by --force"


def test_without_a_process_table_a_live_sessions_record_keeps_its_worktree(repo, tmp_path, monkeypatch):   # noqa: F811
    """Windows, macOS: a plain claude in a terminal, which the desktop app does not list."""
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    record(tmp_path, 4242, json.dumps({"pid": 4242, "sessionId": SID, "cwd": str(wt)}))
    live = {4242}
    monkeypatch.setattr(filelock, "pid_alive", lambda pid, start="": pid in live)
    h = tempsweep.holds(str(tmp_path / "no-proc"))
    assert not h.readable and h.holder(wt) == 4242
    real = tempsweep.holds
    monkeypatch.setattr(tempsweep, "holds", lambda: real(str(tmp_path / "no-proc")))
    assert why() == "held by process 4242"
    live.clear()
    assert one().of("worktree")[0].remove


# --- a worktree whose folder is gone ----------------------------------------------------------------------------------

def test_git_forgets_only_a_worktree_that_lost_nothing(repo, tmp_path, capsys):   # noqa: F811
    paths_ = {n: add_worktree(repo, tmp_path / n, "wt-" + n) for n in ("plain", "disk", "commit", "locked")}
    for n in ("plain", "commit"):
        (paths_[n].parent / "other").mkdir()
    commit(paths_["commit"], "late.txt")
    run_git(repo, "worktree", "lock", str(paths_["locked"]))
    for n, p in paths_.items():
        shutil.rmtree(p.parent.parent if n == "disk" else p)
    got = {Path(s.target).name: (s.remove, s.why) for s in one().of("prune")}
    assert got == {"wt-plain": (True, "its folder is gone"), "wt-locked": (False, "its folder is gone, locked"),
                   "wt-disk": (False, "its folder is gone, the one above it missing or with no other folder: a "
                               "disk not mounted, maybe"),
                   "wt-commit": (False, "its folder is gone, and no branch holds its commit")}
    assert tidy.main([demo()], apply=True) == 0
    assert f"pruned {paths_['plain']}, whose folder is gone" in capsys.readouterr().out
    left = run_git(repo, "worktree", "list")
    assert "wt-plain" not in left and all(f"wt-{n}" in left for n in ("disk", "commit", "locked"))


# --- a pass goes on, and leaves its trace -----------------------------------------------------------------------------

@pytest.mark.parametrize("where", ["plan_repo", "apply_repo"])
def test_one_repos_error_never_stops_the_pass_nor_its_log(repo, tmp_path, monkeypatch, capsys, where):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    merged(repo, "feat/a")
    old = folder(root(tmp_path) / "-a" / SID, OLD)

    def slow(*a, **kw):
        raise subprocess.TimeoutExpired("git", 60)
    monkeypatch.setattr(tidy, where, slow)
    assert tidy.main([demo()], apply=True) == 1
    assert not old.exists() and "TimeoutExpired" in capsys.readouterr().out and "feat/a" in branches(repo)
    log = (paths.ledger_dir() / "tidy.log").read_text(encoding="utf-8")
    assert "removed session temp folder" in log and "main: failed: " in log and "nothing to remove" not in log


def test_the_log_takes_a_name_that_is_no_text_and_rotates(brain_home, monkeypatch):
    tidy._log("removed worktree /w/caf\udce9")
    f = paths.ledger_dir() / "tidy.log"
    assert "caf\\udce9" in f.read_text(encoding="utf-8")
    os.utime(f, (OLD - 40 * 86400,) * 2)
    tidy._log("nothing to remove")
    assert len(list(f.parent.glob("tidy-*.log"))) == 1 and "nothing to remove" in f.read_text(encoding="utf-8")


# --- what gh is asked ---------------------------------------------------------------------------------------------------

def test_the_prs_are_asked_whatever_their_state_and_no_answer_is_no_list(tmp_path, monkeypatch):
    got = {}

    def run(argv, **kw):
        got.update(argv=argv, cwd=kw["cwd"])
        return subprocess.CompletedProcess(argv, got["code"], got["out"], "")
    monkeypatch.setattr(tidy.subprocess, "run", run)
    row = {"number": 7, "state": "CLOSED", "headRefOid": "a" * 40}
    got.update(code=0, out=json.dumps([row, {"number": 8}, "x"]))
    assert PR_LIST(tmp_path) == [row] and got["cwd"] == str(tmp_path)
    assert got["argv"][got["argv"].index("--state") + 1] == "all"
    for code, out in ((1, "[]"), (0, ""), (0, "{}"), (0, "no json")):
        got.update(code=code, out=out)
        assert PR_LIST(tmp_path) is None


@LINKS
def test_an_ignored_folder_that_cannot_be_read_is_lost(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    for rel in ("pkg", "node_modules/a"):
        (tmp_path / rel).mkdir(parents=True)
        (tmp_path / rel).chmod(0)
    try:
        assert keeps.lost(str(tmp_path), "pkg/") == ["pkg/"]
        assert keeps.lost(str(tmp_path), "node_modules/") == ["node_modules/a"]
    finally:
        for rel in ("pkg", "node_modules/a"):
            (tmp_path / rel).chmod(0o700)


def test_a_folder_tagged_as_a_cache_stays_for_what_lies_in_it(tmp_path):
    """cargo's target/: benchmarks and notes are left there, and no rule tells them from cargo's files."""
    t = tmp_path / "target"
    t.mkdir()
    (t / "bench-results.csv").write_text("x", encoding="utf-8")
    (t / "CACHEDIR.TAG").write_bytes(b"Signature: 8a477f597d28d172789f06886806bc55\n")
    assert keeps.lost(str(tmp_path), "target/") == ["target/"]


# --- the coordinator's review -----------------------------------------------------------------------------------------

def test_a_submodules_commit_never_pushed_keeps_the_clone(clone, make_repo):
    lot, c = clone
    dep = make_repo("dep", {"d.txt": "d\n"})
    sub = c / ".git" / "modules" / "libs" / "dep"
    sub.parent.mkdir(parents=True)
    run_git(dep, "clone", "-q", "--bare", str(dep), str(sub))
    run_git(sub, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    run_git(sub, "fetch", "-q", "origin")
    age(lot)
    assert judged().remove   # pushed
    tree = run_git(sub, "rev-parse", "main^{tree}").strip()
    late = run_git(sub, "commit-tree", tree, "-p", "main", "-m", "never pushed").strip()
    run_git(sub, "update-ref", "refs/heads/main", late)
    age(lot)
    assert judged().why == ("a git repository in it holds commits or a stash its remotes do not have (its submodule "
                            "libs/dep): c")


def test_a_worktree_inside_a_bare_clone_is_seen(tmp_path, make_repo):
    src = make_repo("eng", {"a.txt": "a\n"})
    lot = folder(lots(tmp_path) / "lot-a")
    run_git(src, "clone", "-q", "--bare", str(src), str(lot / "proj"))
    run_git(lot / "proj", "remote", "remove", "origin")
    run_git(lot / "proj", "worktree", "add", "-q", "--detach", str(lot / "proj" / "wt"), "main")
    age(lot)
    assert judged().why == "a git worktree is in it: proj/wt"
    (lot / "proj" / "wt" / ".env").write_text("K=1\n", encoding="utf-8")
    (lot / "proj" / "hooks" / "x.key").write_text("git's own folder\n", encoding="utf-8")
    age(lot)
    assert judged().why == "it holds data nothing rebuilds: proj/wt/.env"


def test_a_lots_folder_that_is_itself_a_mount_is_never_entered(tmp_path, monkeypatch):
    lot = folder(lots(tmp_path) / "lot-m", OLD)
    real = os.lstat

    def lstat(p, **kw):
        st = real(p, **kw)
        return os.stat_result([*st[:2], st.st_dev + 1, *st[3:]]) if str(p).startswith(str(lot)) else st
    monkeypatch.setattr(keeps.os, "lstat", lstat)
    sw = judged()
    assert not sw.remove and "another filesystem" not in str(sw.bytes) and lot.is_dir()


def test_a_folder_that_came_back_since_the_plan_is_not_pruned(repo, tmp_path):   # noqa: F811
    wt = add_worktree(repo, tmp_path, "back")
    (wt.parent / "other").mkdir()
    away = wt.rename(tmp_path / "away")
    rp = one()
    assert [s.remove for s in rp.of("prune")] == [True]
    away.rename(wt)
    (wt / ".env").write_text("K=1\n", encoding="utf-8")
    assert tidy.apply_repo(rp) == [f"kept {wt}: its folder is back"]
    assert (wt / ".env").is_file() and wt.as_posix() in run_git(repo, "worktree", "list")   # git's own slashes


def test_the_branch_of_a_record_that_stays_is_not_planned(repo, tmp_path, capsys):   # noqa: F811
    """git refuses to delete it: the hourly pass failed for ever."""
    merged(repo, "claude/lk")
    wt = add_worktree(repo, tmp_path, "lk", base="claude/lk")
    run_git(wt, "checkout", "-q", "claude/lk")
    run_git(repo, "worktree", "lock", str(wt))
    shutil.rmtree(wt)
    (s,) = one().of("branch")
    assert not s.remove and s.why == f"checked out in {wt}"
    assert tidy.main([demo()], apply=True) == 0 and "claude/lk" in branches(repo)


def test_a_pass_never_takes_the_fresh_notes_of_the_worktree_it_removes(repo, tmp_path, monkeypatch, capsys):   # noqa: F811
    """The worktree idle for days, its session's scratchpad written this evening: kept by this pass and by the next,
    and --json says what the apply does."""
    monkeypatch.setattr(tempsweep, "holds", none_held)
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    notes = folder(root(tmp_path) / tempsweep.slug(wt) / SID)
    transcript(tmp_path, tempsweep.slug(wt), SID, str(wt))
    assert tidy.main([demo()], as_json=True) == 0
    plan = json.loads(capsys.readouterr().out)
    assert [s["remove"] for s in plan[-1]["steps"]] == [False]
    for _ in range(2):
        assert tidy.main([demo()], apply=True) == 0
    assert not wt.exists() and (notes / "scratchpad" / "out.txt").is_file()


def test_the_temp_folders_are_judged_before_a_worktree_goes(repo, tmp_path, monkeypatch):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    seen = []
    real = tempsweep.plan
    monkeypatch.setattr(tempsweep, "plan", lambda **kw: seen.append(wt.exists()) or real(**kw))
    assert tidy.main([demo()], apply=True) == 0 and seen == [True] and not wt.exists()


def test_a_pass_that_is_stopped_leaves_what_it_did_in_its_log(repo, tmp_path, monkeypatch):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    merged(repo, "feat/a")
    a, b = (folder(root(tmp_path) / "-a" / s, OLD) for s in (SID, SID2))
    real = shutil.rmtree

    def stopped(path, *args, **kw):
        if str(path) == str(b):
            raise KeyboardInterrupt
        return real(path, *args, **kw)
    monkeypatch.setattr(tempsweep.shutil, "rmtree", stopped)
    with pytest.raises(KeyboardInterrupt):
        tidy.main([demo()], apply=True)
    log = (paths.ledger_dir() / "tidy.log").read_text(encoding="utf-8")
    assert "main: deleted branch feat/a" in log and f"removed session temp folder {a}" in log and b.is_dir()


@pytest.mark.parametrize("where", ["plan", "apply"])
def test_an_error_in_the_temp_folders_is_said_and_the_repos_plan_still_comes(repo, monkeypatch, capsys,   # noqa: F811
                                                                              tmp_path, where):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    folder(root(tmp_path) / "-a" / SID, OLD)

    def broken(*a, **kw):
        raise FileNotFoundError("No usable temporary directory found")
    monkeypatch.setattr(tempsweep, where, broken)
    assert tidy.main([demo()], as_json=True) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan[0]["name"] == "main" and plan[1]["name"] == "temp folders"
    assert plan[1]["error"].startswith("not planned: FileNotFoundError") is (where == "plan")
    assert tidy.main([demo()], apply=True) == 1
    log = (paths.ledger_dir() / "tidy.log").read_text(encoding="utf-8")
    assert "failed: the temp folders " in log and "nothing to remove" not in log


@pytest.mark.parametrize("how", ["config", "first question", "default branch"])
def test_a_repo_git_does_not_answer_for_is_said_logged_and_fails_the_apply(repo, tmp_path, monkeypatch,   # noqa: F811
                                                                           capsys, how):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    merged(repo, "feat/a")
    if how == "config":
        (repo / ".git" / "config").write_text("[broken\n", encoding="utf-8")
    else:
        real, ask = tidy._git, "--git-common-dir" if how == "first question" else "rev-parse"

        def git(repo_, *args, **kw):
            if ask in args and (how == "first question" or "--verify" in args):
                raise subprocess.TimeoutExpired("git", 60)
            return real(repo_, *args, **kw)
        monkeypatch.setattr(tidy, "_git", git)
    assert tidy.main([demo()], as_json=True) == 0
    assert json.loads(capsys.readouterr().out)[0]["error"].startswith("not planned: ")
    assert tidy.main([demo()], apply=True) == 1
    log = (paths.ledger_dir() / "tidy.log").read_text(encoding="utf-8")
    assert "failed: not planned: " in log and "nothing to remove" not in log


def test_a_project_in_no_repository_is_no_failure(repo, monkeypatch):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    (repo / ".git").rename(repo.parent / "was.git")   # not rmtree: git's objects are read-only on Windows
    assert tidy.plan([demo()]) == [] and tidy.main([demo()], apply=True) == 0


def test_a_record_is_forgotten_before_the_last_worktree_beside_it_goes(repo, tmp_path):   # noqa: F811
    gone, last = add_worktree(repo, tmp_path, "gone"), add_worktree(repo, tmp_path, "last")
    app(tmp_path, sessions={"local_e": (last, True)})
    shutil.rmtree(gone)
    assert tidy.apply_repo(one()) == [f"pruned {gone}, whose folder is gone", f"removed worktree {last}"]
