"""brain tidy on temporary repos: an origin, its clone as the main checkout, worktrees, the desktop app's state."""

import json
import os
import shutil
import subprocess
import sys
import time

import pytest
from conftest import GIT_ENV, git_init, run_git

from brain import cli, nightqueue, projects, tidy


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A main checkout on main with an origin (origin/HEAD set), registered as project demo; no desktop app."""
    if not shutil.which("git"):
        pytest.skip("git not available")
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    origin = tmp_path / "origin.git"
    git_init(origin, bare=True)
    main = tmp_path / "main"
    main.mkdir()
    git_init(main)
    run_git(main, "config", "commit.gpgsign", "false")
    (main / "a.txt").write_text("a\n", encoding="utf-8")
    run_git(main, "add", "-A")
    run_git(main, "commit", "-q", "-m", "init")
    run_git(main, "remote", "add", "origin", str(origin))
    run_git(main, "push", "-q", "-u", "origin", "main")
    run_git(main, "remote", "set-head", "origin", "main")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo: {{root: {main.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setattr(tidy, "_open_pr_heads", lambda repo: (set(), ""))
    return main


def commit(repo, name, text="x"):
    (repo / name).write_text(text + "\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", name)


def merged(main, name, push=False):
    """A branch with a commit, merged into main (and main pushed)."""
    run_git(main, "checkout", "-q", "-b", name)
    commit(main, name.replace("/", "-") + ".txt")
    if push:
        run_git(main, "push", "-q", "origin", name)
    run_git(main, "checkout", "-q", "main")
    run_git(main, "merge", "-q", "--no-ff", "-m", f"merge {name}", name)
    run_git(main, "push", "-q", "origin", "main")


def unmerged(main, name, push=False):
    run_git(main, "checkout", "-q", "-b", name)
    commit(main, name.replace("/", "-") + ".txt")
    if push:
        run_git(main, "push", "-q", "origin", name)
    run_git(main, "checkout", "-q", "main")


def branches(main):
    return set(run_git(main, "for-each-ref", "--format=%(refname:short)", "refs/heads").split())


def app(tmp_path, leases=None, sessions=None):
    """The desktop app's state: {worktree path: session id} leases, {session id: (cwd, archived)} session files."""
    base = tmp_path / "appdata" / "Claude-Data" / "claude_x"
    (base / "claude-code-sessions" / "acct" / "org").mkdir(parents=True, exist_ok=True)
    (base / "git-worktrees.json").write_text(json.dumps({"worktrees": {
        os.path.basename(p): {"name": os.path.basename(p), "path": str(p), "leasedBy": sid}
        for p, sid in (leases or {}).items()}}), encoding="utf-8")
    for sid, (cwd, archived) in (sessions or {}).items():
        (base / "claude-code-sessions" / "acct" / "org" / f"{sid}.json").write_text(
            json.dumps({"sessionId": sid, "cwd": str(cwd), "isArchived": archived}), encoding="utf-8")


def demo():
    return projects.get("demo")


def one(**kw):
    (rp,) = tidy.plan([demo()], **kw)
    return rp


# --- branches ----------------------------------------------------------------------------------------------------

def test_merged_branches_are_listed_then_deleted_with_d_only(repo, capsys):
    merged(repo, "feat/a")
    unmerged(repo, "feat/b")
    merged(repo, "master")   # a default branch's name is never deleted
    rp = one()
    assert rp.default == "main"
    assert [s.target for s in rp.of("branch", True)] == ["feat/a"]
    assert tidy.main([demo()]) == 0
    out = capsys.readouterr().out
    assert "delete feat/a" in out and "tidy: dry run, nothing removed" in out
    assert branches(repo) == {"main", "master", "feat/a", "feat/b"}   # the dry run removes nothing
    assert tidy.main([demo()], apply=True) == 0
    assert "deleted branch feat/a" in capsys.readouterr().out
    assert branches(repo) == {"main", "master", "feat/b"}


def test_a_branch_merged_into_origin_only_counts(repo):
    """origin/main holds it while the local main is behind: still merged (git branch -d then checks its upstream)."""
    merged(repo, "feat/a", push=True)
    run_git(repo, "branch", "-u", "origin/feat/a", "feat/a")
    run_git(repo, "reset", "-q", "--hard", "HEAD~1")
    assert [s.target for s in one().of("branch", True)] == ["feat/a"]


def test_a_branch_merged_into_origin_while_the_local_main_lags_is_deleted(repo, capsys):
    """No upstream and a local main behind origin/main: git branch -d refused it; the compare-and-delete does not."""
    merged(repo, "feat/a", push=True)
    run_git(repo, "reset", "-q", "--hard", "HEAD~1")   # the local main lags behind origin/main
    assert tidy.main([demo()], apply=True) == 0
    assert "deleted branch feat/a" in capsys.readouterr().out
    assert "feat/a" not in branches(repo)


def test_a_branch_that_moved_after_the_plan_is_kept(repo):
    merged(repo, "feat/a")
    rp = one()
    run_git(repo, "checkout", "-q", "feat/a")
    run_git(repo, "commit", "-q", "--allow-empty", "-m", "moved")
    run_git(repo, "checkout", "-q", "main")
    ok, why = tidy.delete_merged(rp.path, "feat/a", tidy.default_branch(rp.path)[1])
    assert not ok and "not merged" in why and "feat/a" in branches(repo)


def test_a_symbolic_branch_is_never_followed_to_its_target(repo):
    merged(repo, "feat/a")
    run_git(repo, "symbolic-ref", "refs/heads/alias", "refs/heads/main")
    rp = one()
    ok, why = tidy.delete_merged(rp.path, "alias", tidy.default_branch(rp.path)[1])
    assert not ok and "symbolic" in why and "main" in branches(repo)


def test_the_compare_and_delete_drops_the_branch_config(repo):
    """No upstream and a lagging local main: git branch -d refuses, the compare-and-delete runs and drops the config."""
    merged(repo, "feat/a", push=True)
    run_git(repo, "config", "branch.feat/a.description", "stale")
    run_git(repo, "reset", "-q", "--hard", "HEAD~1")
    rp = one()
    assert tidy.delete_merged(rp.path, "feat/a", tidy.default_branch(rp.path)[1])[0]
    assert "feat/a" not in branches(repo)
    left = subprocess.run(["git", "-C", str(repo), "config", "--get", "branch.feat/a.description"],
                          capture_output=True, text=True)
    assert left.returncode == 1 and left.stdout == ""


# --- worktrees ---------------------------------------------------------------------------------------------------

def add_worktree(main, tmp_path, name, branch=None, base="main"):
    wt = tmp_path / "wts" / name
    args = ["worktree", "add", "-q"] + (["-b", branch] if branch else ["--detach"]) + [str(wt), base]
    run_git(main, *args)
    return wt


def test_a_worktree_whose_session_is_archived_is_removed_then_its_branch(repo, tmp_path, capsys):
    merged(repo, "claude/done")
    run_git(repo, "branch", "-q", "claude/live", "main")
    done = add_worktree(repo, tmp_path, "done", base="claude/done")
    run_git(done, "checkout", "-q", "claude/done")
    live = add_worktree(repo, tmp_path, "live", base="claude/live")
    run_git(live, "checkout", "-q", "claude/live")
    app(tmp_path, leases={done: "local_a", live: "local_b"},
        sessions={"local_a": (done, True), "local_b": (live, False)})
    rp = one()
    steps = {os.path.basename(s.target): s for s in rp.of("worktree")}
    assert steps["done"].remove and "session local_a archived" in steps["done"].why
    assert not steps["live"].remove and "session local_b is open" in steps["live"].why
    br = {s.target: s for s in rp.of("branch")}
    assert br["claude/done"].remove and br["claude/done"].why == "after its worktree"
    assert not br["claude/live"].remove and "checked out in" in br["claude/live"].why
    assert tidy.main([demo()], apply=True) == 0
    out = capsys.readouterr().out
    assert f"removed worktree {done}" in out and "deleted branch claude/done" in out
    assert not done.exists() and live.is_dir()
    assert "claude/done" not in branches(repo) and "claude/live" in branches(repo)


def _night_lot(repo, tmp_path, name="wi-a"):
    """A lot prepared in the evening: its worktree on a branch with no commit yet (so git calls it merged), the
    session that prepared it archived since."""
    run_git(repo, "branch", "-q", f"claude/{name}", "main")
    wt = add_worktree(repo, tmp_path, name, base=f"claude/{name}")
    run_git(wt, "checkout", "-q", f"claude/{name}")
    app(tmp_path, leases={wt: "local_a"}, sessions={"local_a": (wt, True)})
    return wt, nightqueue.make_lot(name, str(wt), str(tmp_path / "brief.md"))


def test_a_worktree_the_night_queue_names_is_kept_with_its_branch(repo, tmp_path, capsys):
    wt, lot = _night_lot(repo, tmp_path)
    nightqueue.add(lot)
    rp = one()
    (s,) = rp.of("worktree")
    assert not s.remove and s.why == "the night queue's lot wi-a runs in it"
    assert not {b.target: b for b in rp.of("branch")}["claude/wi-a"].remove
    assert tidy.main([demo()], apply=True) == 0 and wt.is_dir() and "claude/wi-a" in branches(repo)
    nightqueue.remove("wi-a")   # the lot ran, or was taken out
    assert one().of("worktree")[0].remove


def test_a_lot_whose_folder_is_named_through_a_link_keeps_its_worktree(repo, tmp_path):
    wt, lot = _night_lot(repo, tmp_path)
    link = tmp_path / "short"
    _link(wt, link)
    nightqueue.add({**lot, "cwd": str(link)})
    assert one().of("worktree")[0].why == "the night queue's lot wi-a runs in it"


def test_a_lot_queued_after_the_plan_keeps_its_worktree(repo, tmp_path):
    wt, lot = _night_lot(repo, tmp_path)
    rp = one()
    assert rp.of("worktree")[0].remove
    nightqueue.add({**lot, "cwd": str(wt / "sub")})   # a folder of it counts
    assert f"kept {wt}: the night queue's lot wi-a runs in it" in tidy.apply_repo(rp) and wt.is_dir()


def test_a_night_queue_that_cannot_be_read_removes_no_worktree(repo, tmp_path):
    wt, lot = _night_lot(repo, tmp_path)
    f = nightqueue.queue_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"v": nightqueue.V + 1, "lots": []}), encoding="utf-8")   # a newer brain's
    (s,) = one().of("worktree")
    assert not s.remove and "the night queue cannot be read here (newer)" in s.why
    f.write_text("{", encoding="utf-8")
    assert not one().of("worktree")[0].remove and f.read_text(encoding="utf-8") == "{"   # nothing set aside by a plan


def test_a_lease_to_a_session_without_a_file_is_gone(repo, tmp_path):
    wt = add_worktree(repo, tmp_path, "w")
    app(tmp_path, leases={wt: "local_zz"})
    (s,) = one().of("worktree")
    assert s.remove and "session local_zz gone" in s.why and "detached" in s.why


def test_a_dirty_worktree_an_unmerged_one_a_locked_one_and_the_current_folder_stay(repo, tmp_path, monkeypatch):
    dirty = add_worktree(repo, tmp_path, "dirty")
    (dirty / "new.txt").write_text("work\n", encoding="utf-8")   # untracked counts
    unmerged(repo, "feat/wip")
    wip = add_worktree(repo, tmp_path, "wip", base="feat/wip")
    run_git(wip, "checkout", "-q", "feat/wip")
    locked = add_worktree(repo, tmp_path, "locked")
    run_git(repo, "worktree", "lock", str(locked))
    here = add_worktree(repo, tmp_path, "here")
    orphan = add_worktree(repo, tmp_path, "orphan")
    commit(orphan, "only-here.txt")   # detached on a commit no branch holds
    app(tmp_path, sessions={f"local_{n}": (tmp_path / "wts" / n, True)
                            for n in ("dirty", "wip", "locked", "here", "orphan")})
    monkeypatch.chdir(here)
    whys = {os.path.basename(s.target): (s.remove, s.why) for s in one().of("worktree")}
    assert whys == {"dirty": (False, "1 change(s) not committed"), "wip": (False, "feat/wip is not merged"),
                    "locked": (False, "locked"), "here": (False, "the current folder"),
                    "orphan": (False, "detached on a commit no branch holds")}


def test_without_the_app_a_recent_worktree_is_live_an_idle_one_stale(repo, tmp_path):
    wt = add_worktree(repo, tmp_path, "w")
    (rp,) = tidy.plan([demo()])
    assert not rp.of("worktree")[0].remove and "active" in rp.of("worktree")[0].why
    later = time.time() + (tidy.RECENT_HOURS + 2) * 3600
    rp = tidy.plan_repo("demo", "main", repo, False, now=later)
    (s,) = rp.of("worktree")
    assert s.remove and "no session known, idle" in s.why and s.target == str(wt)


def _link(target, link):
    """A junction on Windows, a symbolic link elsewhere; False when the system refuses."""
    try:
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, AttributeError):
        return False


def test_junctions_into_production_are_unlinked_before_the_worktree_goes(repo, tmp_path, monkeypatch, capsys):
    prod = tmp_path / "prod"
    (prod / ".git").mkdir(parents=True)
    (prod / "data").mkdir()
    (prod / "data" / "keep.csv").write_text("1\n", encoding="utf-8")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo: {{root: {repo.as_posix()}}}\nlive: {{root: {prod.as_posix()}, production: [.]}}\n",
                   encoding="utf-8")
    wt = add_worktree(repo, tmp_path, "w")
    (repo / ".git" / "info" / "exclude").write_text("data\n", encoding="utf-8")   # ignored: the worktree stays clean
    if not _link(prod / "data", wt / "data"):
        pytest.skip("no junction or symbolic link here")
    app(tmp_path, sessions={"local_a": (wt, True)})
    assert tidy.lost_ignored(str(wt)) == ([], "")   # an ignored junction is unlinked, never followed: nothing lost
    (s,) = one().of("worktree")
    assert s.remove and s.links == [str(wt / "data")] and s.into_production == [str(wt / "data")]
    assert "a junction into production" in "\n".join(tidy.render(one()))
    assert tidy.main([demo()], apply=True) == 0
    out = capsys.readouterr().out
    assert f"unlinked {wt / 'data'} (into production)" in out and f"removed worktree {wt}" in out
    assert (prod / "data" / "keep.csv").read_text(encoding="utf-8") == "1\n"   # never followed


def test_a_worktree_whose_folder_is_gone_is_pruned_except_in_production(repo, tmp_path, capsys):
    wt = add_worktree(repo, tmp_path, "gone")
    (wt.parent / "another").mkdir()   # the folder above holds something: no empty mount point
    shutil.rmtree(wt)
    (s,) = one().of("prune")
    assert s.remove and s.why == "its folder is gone"
    rp = tidy.plan_repo("demo", "main", repo, True)
    (s,) = rp.of("prune")
    assert not s.remove and "production" in s.why
    assert tidy.apply_repo(rp) == []   # production: git worktree remove and git branch -d only
    assert "gone" in run_git(repo, "worktree", "list")
    assert tidy.main([demo()], apply=True) == 0
    assert "pruned" in capsys.readouterr().out and "gone" not in run_git(repo, "worktree", "list")


# --- the desktop app's state -------------------------------------------------------------------------------------

def test_session_state_reads_leases_and_session_cwds(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    w1, w2, w3 = (tmp_path / n for n in ("w1", "w2", "w3"))
    app(tmp_path, leases={w1: "local_1"}, sessions={"local_1": (w1, False), "local_2": (w2 / "sub", True),
                                                     "local_3": (w2, False)})
    st = tidy.app_state()
    assert st.seen and tidy.session_state(str(w1), st) == ("live", "local_1")
    assert tidy.session_state(str(w2), st) == ("live", "local_3")   # one open session keeps it
    assert tidy.session_state(str(w3), st) == ("unknown", "")
    monkeypatch.delenv("LOCALAPPDATA")
    assert not tidy.app_state().seen


# --- remote branches ---------------------------------------------------------------------------------------------

def remote_heads(repo):
    return {ln.split("refs/heads/")[1] for ln in run_git(repo, "ls-remote", "--heads", "origin").splitlines()}


def test_remote_merged_branches_are_the_owners_to_delete(repo, tmp_path, monkeypatch, capsys):
    merged(repo, "feat/a", push=True)
    merged(repo, "feat/pr", push=True)
    merged(repo, "claude/live", push=True)
    unmerged(repo, "feat/b", push=True)
    live = add_worktree(repo, tmp_path, "live", base="claude/live")
    run_git(live, "checkout", "-q", "claude/live")
    app(tmp_path, sessions={"local_l": (live, False)})
    monkeypatch.setattr(tidy, "_open_pr_heads", lambda r: ({"feat/pr"}, ""))
    rp = one(remote=True)
    assert rp.remote == ["feat/a"]
    assert "kept, checked out in a worktree that stays: claude/live" in rp.remote_note
    assert "kept, the head of an open PR: feat/pr" in rp.remote_note
    monkeypatch.setenv("CLAUDECODE", "1")   # a session's shell: the exact command goes to the owner's queue
    assert tidy.main([demo()], remote=True, apply=True) == 0
    out = capsys.readouterr().out
    assert "brain queue add --kind action" in out and "--command 'brain tidy --project demo --remote --apply'" in out
    assert "feat/a" in remote_heads(repo)
    monkeypatch.delenv("CLAUDECODE")   # the owner's terminal
    assert tidy.main([demo()], remote=True, apply=True) == 0
    out = capsys.readouterr().out
    assert "archived first: refs/archive/" in out   # the plan says what the archive step keeps (brain.branches)
    assert "and deleted 1 branch(es) of origin" in out
    assert remote_heads(repo) == {"main", "feat/pr", "claude/live", "feat/b"}
    assert any(ln.endswith("/feat/a") and "refs/archive/" in ln
               for ln in run_git(repo, "ls-remote", "origin", "refs/archive/*").splitlines())


def test_without_remote_nothing_is_read_from_origin(repo, monkeypatch):
    monkeypatch.setattr(tidy, "remote_merged", lambda *a: pytest.fail("origin read without --remote"))
    assert one().remote is None


# --- the hygiene line, the command -------------------------------------------------------------------------------

def test_the_hygiene_line(repo, tmp_path):
    assert tidy.hygiene(demo(), fresh=True) is None
    merged(repo, "feat/a")
    assert tidy.hygiene(demo(), fresh=True) == ("warning: tidy: 1 merged branch(es) to remove: brain tidy (the "
                                                "list), then --apply")
    assert tidy.hygiene(projects.Project("x", tmp_path / "nowhere")) is None
    assert tidy.hygiene(projects.Project("x", tmp_path / "nowhere"), fresh=True) is None


# --- the hygiene line, cached (wi-brain-check-hygiene-cache) -----------------------------------------------------

def _no_scan(monkeypatch):
    """Any git scan of tidy's fails the test (pytest.fail is not an Exception: no except swallows it)."""
    monkeypatch.setattr(tidy, "plan", lambda *a, **k: pytest.fail("the hygiene line scanned the worktrees"))
    monkeypatch.setattr(tidy, "_git", lambda *a, **k: pytest.fail("the hygiene line ran git"))


def test_without_a_measure_the_line_says_so_and_runs_no_git(repo, monkeypatch):
    _no_scan(monkeypatch)
    assert tidy.hygiene(demo()) == ("tidy: the worktree hygiene is not measured on this machine yet: brain check "
                                    "--hygiene (or brain tidy)")


def test_a_measure_is_cached_and_read_with_its_age_without_git(repo, monkeypatch):
    merged(repo, "feat/a")
    t0 = time.time()
    assert tidy.hygiene(demo(), fresh=True).startswith("warning: tidy: 1 merged branch(es)")
    rec = json.loads(tidy.hygiene_file("demo").read_text(encoding="utf-8"))
    assert rec["v"] == 1 and rec["project"] == "demo" and (rec["worktrees"], rec["branches"], rec["pruned"]) == (0, 1, 0)
    assert rec["root"] == tidy.hygiene_root(demo()) == os.path.normcase(os.path.abspath(str(repo.resolve())))
    assert t0 <= rec["at"] <= time.time()
    _no_scan(monkeypatch)
    assert tidy.hygiene(demo(), now=rec["at"] + 2 * 3600) == (
        "warning: tidy: 1 merged branch(es) to remove: brain tidy (the list), then --apply (measured 2 h ago)")
    assert tidy.hygiene(demo(), now=rec["at"] + 600).endswith("(measured 10 min ago)")


def test_a_cached_line_older_than_a_day_says_it_is_stale(repo, monkeypatch):
    _no_scan(monkeypatch)
    now = time.time()
    root = tidy.hygiene_root(demo())
    tidy.hygiene_write("demo", {"worktrees": 3, "branches": 0, "pruned": 1}, now=now - 3 * 86400, root=root)
    assert tidy.hygiene(demo(), now=now) == (
        "warning: tidy: 3 stale worktree(s), 1 worktree(s) to prune to remove: brain tidy (the list), then --apply "
        "(measured 3 days ago, stale: brain check --hygiene measures it again)")
    tidy.hygiene_write("demo", {"worktrees": 0, "branches": 0, "pruned": 0}, now=now - 30 * 3600, root=root)
    assert tidy.hygiene(demo(), now=now) == ("tidy: nothing to remove (measured 30 h ago, stale: brain check "
                                             "--hygiene measures it again)")
    tidy.hygiene_write("demo", {"worktrees": 0, "branches": 0, "pruned": 0}, now=now - 23 * 3600, root=root)
    assert tidy.hygiene(demo(), now=now) is None   # fresh, nothing to remove: no line, as before


@pytest.mark.parametrize("rec", [
    "not json",
    '["a list"]',
    '{"v": 2, "project": "demo", "at": 1, "worktrees": 0, "branches": 0, "pruned": 0}',
    '{"v": 1, "project": "other", "at": 1, "worktrees": 0, "branches": 0, "pruned": 0}',
    '{"v": 1, "project": "demo", "at": "yesterday", "worktrees": 0, "branches": 0, "pruned": 0}',
    '{"v": 1, "project": "demo", "at": 1, "worktrees": -1, "branches": 0, "pruned": 0}',
    '{"v": 1, "project": "demo", "at": 1, "worktrees": true, "branches": 0, "pruned": 0}',
    '{"v": 1, "project": "demo", "at": 1, "branches": 0, "pruned": 0}',
    '{"v": true, "project": "demo", "at": 1, "worktrees": 0, "branches": 0, "pruned": 0}',
    '{"v": 1, "project": "demo", "at": NaN, "worktrees": 0, "branches": 0, "pruned": 0}',
    '{"v": 1, "project": "demo", "at": -Infinity, "worktrees": 0, "branches": 0, "pruned": 0}',
])
def test_a_cache_this_engine_cannot_trust_reads_as_not_measured(repo, monkeypatch, rec):
    _no_scan(monkeypatch)
    f = tidy.hygiene_file("demo")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(rec, encoding="utf-8")
    assert tidy.hygiene_read("demo") is None
    assert tidy.hygiene(demo()).startswith("tidy: the worktree hygiene is not measured")


def test_a_line_measured_for_another_checkout_of_the_same_name_is_not_read(repo, monkeypatch):
    """Two brains sharing a BRAIN_HOME, each with a project named demo: each keeps its own line."""
    _no_scan(monkeypatch)
    tidy.hygiene_write("demo", {"worktrees": 9}, root=os.path.normcase(os.path.abspath("/elsewhere/demo")))
    assert tidy.hygiene_read("demo") is not None   # no root asked: the name alone
    assert tidy.hygiene_read("demo", root=tidy.hygiene_root(demo())) is None
    assert tidy.hygiene(demo()).startswith("tidy: the worktree hygiene is not measured")


def test_a_line_dated_in_the_future_is_not_trusted_beyond_the_skew(repo):
    now = time.time()
    tidy.hygiene_write("demo", {"worktrees": 1}, now=now + 60)
    assert tidy.hygiene_read("demo", now=now) == ({"worktrees": 1, "branches": 0, "pruned": 0}, 0.0)
    tidy.hygiene_write("demo", {"worktrees": 1}, now=now + tidy.HYGIENE_SKEW_S + 60)
    assert tidy.hygiene_read("demo", now=now) is None


def test_the_cache_file_name_is_safe_for_any_project_name(brain_home):
    assert tidy.hygiene_file("a/b\\..c").name == "a_b_..c.json"
    assert tidy.hygiene_file("..").name == "_.json"
    assert tidy.hygiene_file("demo").parent == brain_home / "cache" / "hygiene"


def test_brain_tidy_caches_what_is_left_to_remove(repo, capsys):
    merged(repo, "feat/a")
    assert cli.main(["--project", "demo", "tidy"]) == 0   # the dry run: the plan's counts
    assert tidy.hygiene_read("demo")[0] == {"worktrees": 0, "branches": 1, "pruned": 0}
    tidy.hygiene_drop("demo")
    assert cli.main(["--project", "demo", "tidy", "--json"]) == 0
    assert tidy.hygiene_read("demo")[0]["branches"] == 1
    assert cli.main(["--project", "demo", "tidy", "--apply"]) == 0   # removed: nothing is left
    assert tidy.hygiene_read("demo")[0] == {"worktrees": 0, "branches": 0, "pruned": 0}


def test_brain_tidy_include_ignored_leaves_the_cache_alone(repo, capsys):
    tidy.hygiene_write("demo", {"worktrees": 7})
    assert cli.main(["--project", "demo", "tidy", "--include-ignored"]) == 0
    assert tidy.hygiene_read("demo")[0]["worktrees"] == 7


def test_an_apply_that_fails_forgets_the_cached_line(repo, monkeypatch, capsys):
    merged(repo, "feat/a")
    tidy.hygiene_write("demo", {"branches": 1})
    monkeypatch.setattr(tidy, "apply_repo", lambda rp, lines, **k: lines.append("failed  delete feat/a: no"))
    assert cli.main(["--project", "demo", "tidy", "--apply"]) == 1
    assert not tidy.hygiene_file("demo").exists()


def test_an_apply_whose_recheck_kept_a_step_forgets_the_cached_line(repo, monkeypatch, capsys):
    """apply_repo checks each step again just before removing it: a « kept » line leaves it there, so the counts
    left are not known (both skeptics of the review: the cache said nothing was left)."""
    merged(repo, "feat/a")
    tidy.hygiene_write("demo", {"branches": 1})

    def kept(rp, lines=None, **k):
        lines = [] if lines is None else lines
        lines.append("kept feat/a: its worktree stays")
        return lines
    monkeypatch.setattr(tidy, "apply_repo", kept)
    assert cli.main(["--project", "demo", "tidy", "--apply"]) == 0
    assert not tidy.hygiene_file("demo").exists()
    tidy.hygiene_write("demo", {"branches": 1})
    monkeypatch.setattr(tidy, "merged_part", lambda rp: tidy.replace(rp, steps=list(rp.steps), remote=None))
    assert tidy.auto(demo()) == ["main: kept feat/a: its worktree stays"]
    assert not tidy.hygiene_file("demo").exists()


def test_refreshs_tidy_caches_what_it_left(repo, monkeypatch):
    merged(repo, "feat/a")
    monkeypatch.setattr(tidy, "merged_part", lambda rp: tidy.replace(rp, steps=[]))   # applies nothing
    assert tidy.auto(demo()) == []
    assert tidy.hygiene_read("demo")[0]["branches"] == 1
    monkeypatch.setattr(tidy, "merged_part", lambda rp: tidy.replace(rp, steps=list(rp.steps), remote=None))
    assert tidy.auto(demo()) and tidy.hygiene_read("demo")[0] == {"worktrees": 0, "branches": 0, "pruned": 0}


def test_the_alerts_pass_measures_a_line_six_hours_old_or_missing(repo, tmp_path, monkeypatch):
    now = time.time()
    calls = []
    monkeypatch.setattr(tidy, "hygiene_measure", lambda p: calls.append(p.name) or {})
    gone = projects.Project("gone", tmp_path / "nowhere")
    root = tidy.hygiene_root(demo())
    tidy.hygiene_write("demo", {}, now=now - 5 * 3600, root=root)
    assert tidy.hygiene_refresh([demo(), gone], now=now) == [] and calls == []   # fresh enough; gone: not here
    tidy.hygiene_write("demo", {}, now=now - 7 * 3600, root=root)
    assert tidy.hygiene_refresh([demo(), gone], now=now) == [] and calls == ["demo"]
    tidy.hygiene_drop("demo")
    monkeypatch.setattr(tidy, "hygiene_measure", lambda p: (_ for _ in ()).throw(OSError("disk")))
    assert tidy.hygiene_refresh([demo()], now=now) == ["demo: the hygiene line could not be measured: disk"]


def test_the_alerts_pass_measures_one_project_the_missing_then_the_oldest(repo, tmp_path, monkeypatch):
    """The scheduled pass has a time limit (10 min) and a scan of ~99 worktrees takes ~45 s: one project per pass."""
    now = time.time()
    calls = []
    monkeypatch.setattr(tidy, "hygiene_measure", lambda p: calls.append(p.name) or {})
    a, b, c = (projects.Project(n, tmp_path) for n in ("a", "b", "c"))
    root = tidy.hygiene_root(a)
    tidy.hygiene_write("a", {}, now=now - 7 * 3600, root=root)
    tidy.hygiene_write("b", {}, now=now - 9 * 3600, root=root)
    assert tidy.hygiene_refresh([a, b, c], now=now) == [] and calls == ["c"]   # never measured first
    tidy.hygiene_write("c", {}, now=now, root=root)
    assert tidy.hygiene_refresh([a, b, c], now=now) == [] and calls == ["c", "b"]   # then the oldest


def test_the_command_plans_as_json_and_takes_all(repo, capsys):
    merged(repo, "feat/a")
    assert cli.main(["--project", "demo", "tidy", "--json"]) == 0
    (rp,) = json.loads(capsys.readouterr().out)
    assert rp["default"] == "main" and [s["target"] for s in rp["steps"] if s["remove"]] == ["feat/a"]
    assert cli.main(["tidy", "--all"]) == 0
    assert "== demo: main" in capsys.readouterr().out
    assert branches(repo) == {"main", "feat/a"}


def test_a_repo_without_a_default_branch_is_reported(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("git not available")
    bare = tmp_path / "r"
    bare.mkdir()
    git_init(bare, "trunk")
    rp = tidy.plan_repo("x", "r", bare, False)
    assert rp.error.startswith("no default branch") and tidy.render(rp)[0].endswith(rp.error)


# --- applied where work ends (wi-brain-tidy-at-close) ------------------------------------------------------------

def _ends(repo, tmp_path):
    """A merged branch's worktree whose session is archived, one detached on main's tip, one detached on an unmerged
    branch's tip (its session archived too), a dirty one, one an open session leases, and an unmerged branch."""
    merged(repo, "claude/done")
    done = add_worktree(repo, tmp_path, "done", base="claude/done")
    run_git(done, "checkout", "-q", "claude/done")
    det = add_worktree(repo, tmp_path, "det")
    unmerged(repo, "feat/wip")
    wip = add_worktree(repo, tmp_path, "wipdet", base="feat/wip")
    dirty = add_worktree(repo, tmp_path, "dirty")
    (dirty / "new.txt").write_text("work\n", encoding="utf-8")
    leased = add_worktree(repo, tmp_path, "leased")
    app(tmp_path, leases={leased: "local_l"},
        sessions={"local_d": (done, True), "local_t": (det, True), "local_w": (wip, True), "local_x": (dirty, True),
                  "local_l": (leased, False)})
    return {"done": done, "det": det, "wipdet": wip, "dirty": dirty, "leased": leased}


def test_the_merged_part_leaves_out_a_worktree_detached_on_an_unmerged_commit(repo, tmp_path):
    wts = _ends(repo, tmp_path)
    rp = one()
    assert {os.path.basename(s.target) for s in rp.of("worktree", True)} == {"done", "det", "wipdet"}
    part = tidy.merged_part(rp)
    assert {os.path.basename(s.target) for s in part.of("worktree")} == {"done", "det"}
    assert [s.target for s in part.of("branch")] == ["claude/done"] and part.remote is None
    assert all(s.remove for s in part.steps) and str(wts["wipdet"]) not in {s.target for s in part.steps}


def test_refresh_applies_the_merged_and_clean_part_first(repo, tmp_path, monkeypatch, capsys):
    wts = _ends(repo, tmp_path)
    monkeypatch.chdir(tmp_path)
    assert tidy.auto_on() is True   # the default
    assert cli.main(["--root", str(repo), "refresh", "--offline"]) == 0
    out = capsys.readouterr().out
    assert f"tidy: main: removed worktree {wts['done']}" in out and "tidy: main: deleted branch claude/done" in out
    assert not wts["done"].exists() and not wts["det"].exists()
    for kept in ("wipdet", "dirty", "leased"):   # unmerged, dirty, leased: never
        assert wts[kept].is_dir()
    assert branches(repo) == {"main", "feat/wip"}


def test_refresh_leaves_them_under_tidy_auto_false_or_no_tidy(repo, tmp_path, monkeypatch, capsys):
    from conftest import BRAIN
    wts = _ends(repo, tmp_path)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--root", str(repo), "refresh", "--offline", "--no-tidy"]) == 0
    assert "tidy: main:" not in capsys.readouterr().out and wts["done"].is_dir()
    cfg = tmp_path / "off" / "config.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps({**json.loads(BRAIN.read_text(encoding="utf-8")), "tidy": {"auto": False}}),
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    assert tidy.auto_on() is False
    assert cli.main(["--root", str(repo), "refresh", "--offline"]) == 0
    assert "tidy: main:" not in capsys.readouterr().out and wts["done"].is_dir() and "claude/done" in branches(repo)


def test_refresh_keeps_the_worktree_the_shell_stands_in(repo, tmp_path, monkeypatch, capsys):
    wts = _ends(repo, tmp_path)
    monkeypatch.chdir(wts["done"])
    assert cli.main(["--root", str(repo), "refresh", "--offline"]) == 0
    assert wts["done"].is_dir() and "claude/done" in branches(repo) and not wts["det"].exists()


def test_a_tidy_that_fails_never_fails_the_refresh(repo, tmp_path, monkeypatch, capsys):
    def boom(*a, **k):
        raise OSError("git vanished")
    monkeypatch.setattr(tidy, "plan", boom)
    monkeypatch.chdir(tmp_path)
    assert tidy.auto(demo()) == ["warning: tidy (tidy.auto) stopped: git vanished"]
    assert cli.main(["--root", str(repo), "refresh", "--offline"]) == 0
    assert "warning: tidy (tidy.auto) stopped: git vanished" in capsys.readouterr().out


def test_the_idle_rule_off_removes_a_fresh_worktree_no_session_holds(repo, tmp_path):
    merged(repo, "feat/x")
    wt = add_worktree(repo, tmp_path, "x", base="feat/x")
    run_git(wt, "checkout", "-q", "feat/x")
    (s,) = one().of("worktree")
    assert not s.remove and "active" in s.why   # brain tidy and refresh: live for 24 h
    (s,) = tidy.plan_repo("demo", "main", repo, False, recent=False).of("worktree")
    assert s.remove and s.merged and s.why == "on feat/x (merged), clean, no session known, its PR merged"


def _ignoring(repo, tmp_path):
    """A merged branch's worktree whose session is archived, holding a hand-placed .env and a cache git ignores."""
    commit(repo, ".gitignore", ".env\n__pycache__/\n")
    run_git(repo, "push", "-q", "origin", "main")
    merged(repo, "claude/env")
    wt = add_worktree(repo, tmp_path, "env", base="claude/env")
    run_git(wt, "checkout", "-q", "claude/env")
    (wt / ".env").write_text("KEY=local\n", encoding="utf-8")
    (wt / "__pycache__").mkdir()
    (wt / "__pycache__" / "a.pyc").write_bytes(b"x")
    app(tmp_path, sessions={"local_e": (wt, True)})
    return wt


def test_git_status_misses_ignored_files_lost_ignored_names_them(repo, tmp_path):
    wt = _ignoring(repo, tmp_path)
    assert tidy.clean(str(wt)) == (True, "")   # what git worktree remove checks too: it would delete the .env
    assert tidy.lost_ignored(str(wt)) == ([".env"], "")   # the cache aside
    (wt / ".env").unlink()
    assert tidy.lost_ignored(str(wt)) == ([], "") and tidy.ignored_refusal(str(wt)) == ""


def test_refresh_keeps_a_merged_worktree_holding_ignored_files(repo, tmp_path, monkeypatch):
    """wi-brain-tidy-at-close: a removal no one asked for never deletes what git ignores (a .env, data, outputs).
    tidy.auto is what brain refresh runs first (the refresh tests above; a refresh takes minutes here)."""
    wt = _ignoring(repo, tmp_path)
    monkeypatch.chdir(tmp_path)
    (s,) = tidy.plan([demo()], keep_ignored=True)[0].of("worktree")
    assert not s.remove and s.why == "it holds 1 ignored path(s) git would delete with it: .env"
    assert tidy.auto(demo()) == []
    assert (wt / ".env").is_file() and "claude/env" in branches(repo)
    (wt / ".env").unlink()   # the cache alone: it goes
    assert f"main: removed worktree {wt}" in tidy.auto(demo()) and not wt.exists()
    assert "claude/env" not in branches(repo)


def test_brain_tidy_names_the_ignored_files_its_apply_deletes(repo, tmp_path):
    wt = _ignoring(repo, tmp_path)
    rp = one(keep_ignored=False)   # brain tidy --include-ignored's plan
    (s,) = rp.of("worktree", True)
    assert s.ignored == [".env"] and not s.for_ignored
    assert "         and with it what git ignores there: .env" in tidy.render(rp)
    (wt / "data.csv").write_text("1\n", encoding="utf-8")   # untracked, not ignored: dirty for both
    assert not one(keep_ignored=False).of("worktree")[0].remove


def test_brain_tidy_apply_keeps_a_worktree_holding_ignored_files_unless_include_ignored(repo, tmp_path, capsys):
    """wi-brain-tidy-at-close: the explicit --apply (the coordinator's scripted step after an archive) keeps it too;
    --include-ignored removes it with its .env, named in the plan."""
    wt = _ignoring(repo, tmp_path)
    (s,) = one().of("worktree")   # the plan's default
    assert not s.remove and s.for_ignored and s.why == "it holds 1 ignored path(s) git would delete with it: .env"
    assert tidy.hygiene(demo(), fresh=True) is None   # what --apply would remove: nothing
    assert cli.main(["--project", "demo", "tidy", "--apply"]) == 0
    out = capsys.readouterr().out
    assert f"keep   {wt.as_posix()}: it holds 1 ignored path(s) git would delete with it: .env" in out
    assert ("tidy: 1 stale worktree(s) kept for the files git ignores in them (named above): brain tidy --apply "
            "--include-ignored removes them with those files") in out
    assert (wt / ".env").is_file() and "claude/env" in branches(repo)
    assert cli.main(["--project", "demo", "tidy", "--include-ignored"]) == 0   # the dry run names what goes
    out = capsys.readouterr().out
    assert "and with it what git ignores there: .env" in out and (wt / ".env").is_file()
    assert cli.main(["--project", "demo", "tidy", "--apply", "--include-ignored"]) == 0
    out = capsys.readouterr().out
    assert f"removed worktree {wt}" in out and "deleted branch claude/env" in out and not wt.exists()
    assert "kept for the files git ignores" not in out


def test_a_plan_minutes_old_rechecks_the_ignored_files_before_removing(repo, tmp_path):
    wt = _ignoring(repo, tmp_path)
    (wt / ".env").unlink()
    part = tidy.merged_part(tidy.plan([demo()], keep_ignored=True)[0])
    assert part.keep_ignored and [s.target for s in part.of("worktree", True)] == [str(wt)]
    (wt / ".env").write_text("KEY=late\n", encoding="utf-8")
    lines = tidy.apply_repo(part)
    assert f"kept {wt}: it holds 1 ignored path(s) git would delete with it: .env" in lines
    assert (wt / ".env").is_file() and "kept claude/env: its worktree stays" in lines


def test_a_branch_squash_merged_by_its_pr_counts_merged_by_the_prs_head(repo, tmp_path):
    unmerged(repo, "feat/sq")
    head = run_git(repo, "rev-parse", "feat/sq").strip()
    assert not tidy.plan_repo("demo", "main", repo, False).of("branch")   # no ancestry: brain tidy never sees it merged
    rp = tidy.plan_repo("demo", "main", repo, False, pr_heads={"feat/sq": head})
    assert [(s.target, s.remove) for s in rp.of("branch")] == [("feat/sq", True)]
    assert tidy.apply_repo(rp) == ["deleted branch feat/sq"] and "feat/sq" not in branches(repo)


def test_a_tip_with_commits_its_pr_did_not_merge_is_kept(repo, tmp_path):
    unmerged(repo, "feat/more")
    head = run_git(repo, "rev-parse", "feat/more").strip()
    wt = add_worktree(repo, tmp_path, "more", base="feat/more")
    run_git(wt, "checkout", "-q", "feat/more")
    commit(wt, "after.txt")   # pushed after the merge, or never pushed
    rp = tidy.plan_repo("demo", "main", repo, False, recent=False, pr_heads={"feat/more": head})
    (s,) = rp.of("worktree")
    assert not s.remove and s.why.startswith("feat/more holds commits its PR did not merge (its tip ")
    assert not rp.of("branch") and "feat/more" in branches(repo)


# --- wi-brain-auto-cleanup-on-merge ------------------------------------------------------------------------------

def test_the_apps_own_claude_folder_never_keeps_a_stale_worktree(repo, tmp_path):
    """93 stale worktrees were kept on one machine for the app's .claude/settings.local.json alone: it is the app's,
    no work is lost with it; any other ignored file still keeps the worktree, and so do nested worktrees."""
    wt = _ignoring(repo, tmp_path)
    (wt / ".env").unlink()
    (wt / ".claude").mkdir()
    (wt / ".claude" / "settings.local.json").write_text("{}\n", encoding="utf-8")
    run_git(wt, "config", "core.excludesFile", str(tmp_path / "exclude"))
    (tmp_path / "exclude").write_text(".claude/\n", encoding="utf-8")
    assert tidy.lost_ignored(str(wt)) == ([], "")
    (s,) = one().of("worktree")
    assert s.remove and not s.for_ignored
    (wt / ".claude" / "worktrees" / "inner").mkdir(parents=True)
    (wt / ".claude" / "worktrees" / "inner" / "work.py").write_text("x\n", encoding="utf-8")
    assert tidy.lost_ignored(str(wt))[0] in ([".claude/"], [".claude/worktrees/"])
    assert tidy._app_own(str(wt), ".claude\\settings.local.json")   # git's paths on Windows, read either way
    assert not tidy._app_own(str(wt), ".claude/worktrees/inner/") and not tidy._app_own(str(wt), "sub/.claude/")
    assert not tidy._app_own(str(wt), ".claude/plans/next.md")   # a hand-placed file there keeps it


def test_a_hand_placed_file_in_the_claude_folder_keeps_the_worktree(repo, tmp_path):
    wt = _ignoring(repo, tmp_path)
    (wt / ".env").unlink()
    (wt / ".claude" / "commands").mkdir(parents=True)
    (wt / ".claude" / "settings.local.json").write_text("{}\n", encoding="utf-8")
    (wt / ".claude" / "commands" / "mine.md").write_text("x\n", encoding="utf-8")
    run_git(wt, "config", "core.excludesFile", str(tmp_path / "exclude"))
    (tmp_path / "exclude").write_text(".claude/\n", encoding="utf-8")
    assert tidy.lost_ignored(str(wt)) == ([".claude/"], "")
    (s,) = one().of("worktree")
    assert not s.remove and s.for_ignored


def test_a_live_sessions_app_branch_stays_even_merged(repo, tmp_path):
    """The app cut the worktree <folder> on claude/<folder>; its session switched to a branch of its own: that app
    branch, merged (it points at main), stays while the worktree does, and goes after it."""
    run_git(repo, "branch", "-q", "claude/lot-1a2b3c", "main")
    wt = add_worktree(repo, tmp_path, "lot-1a2b3c", base="claude/lot-1a2b3c")
    run_git(wt, "checkout", "-q", "-b", "claude/lot-work")
    commit(wt, "work.txt")
    app(tmp_path, sessions={"local_l": (wt, False)})
    br = {s.target: s for s in one().of("branch")}
    assert not br["claude/lot-1a2b3c"].remove
    assert br["claude/lot-1a2b3c"].why == f"the app's branch of {wt}, which stays"
    run_git(wt, "checkout", "-q", "claude/lot-1a2b3c")
    run_git(repo, "branch", "-q", "-D", "claude/lot-work")
    app(tmp_path, sessions={"local_l": (wt, True)})   # archived: the worktree goes, then its branch
    br = {s.target: s for s in one().of("branch")}
    assert br["claude/lot-1a2b3c"].remove and br["claude/lot-1a2b3c"].after == str(wt)


def test_a_worktree_a_process_works_in_stays_whatever_the_app_says(repo, tmp_path, monkeypatch):
    """No desktop-app files on Linux: a live session is told by its process, whose working folder is its worktree."""
    from brain import tempsweep
    merged(repo, "feat/x")
    wt = add_worktree(repo, tmp_path, "x", base="feat/x")
    run_git(wt, "checkout", "-q", "feat/x")
    monkeypatch.setattr(tempsweep, "holds", lambda: tempsweep.Holds(readable=True, paths=[(str(wt), 4242)]))
    (s,) = tidy.plan_repo("demo", "main", repo, False, recent=False).of("worktree")
    assert not s.remove and s.why == "held by process 4242"
    monkeypatch.setattr(tempsweep, "holds", lambda: tempsweep.Holds(readable=True))
    assert tidy.plan_repo("demo", "main", repo, False, recent=False).of("worktree")[0].remove


def test_brain_tidy_lists_then_applies_the_temp_sweep(repo, tmp_path, monkeypatch, capsys):
    from brain import tempsweep
    uid = f"claude-{os.getuid()}" if hasattr(os, "getuid") else "claude"
    s = tmp_path / "claude-tmp" / uid / "-slug" / "0b7e64f1-0395-4414-9b76-56b0875f800b"
    s.mkdir(parents=True)
    (s / "out.txt").touch()   # a folder without a file is counted, not named
    old = time.time() - 3 * 86400
    os.utime(s / "out.txt", (old, old))
    os.utime(s, (old, old))
    monkeypatch.setattr(tempsweep, "holds", lambda: tempsweep.Holds(readable=True))
    assert tidy.main([demo()]) == 0
    out = capsys.readouterr().out
    assert "== temp folders: 1 session folder(s), lot copies and pytest runs, 1 to remove (0 MB)" in out and s.is_dir()
    assert tidy.main([demo()], apply=True) == 0
    assert f"  removed session temp folder {s} (0 MB)" in capsys.readouterr().out and not s.exists()
    assert tidy.main([demo()]) == 0 and "temp folders" not in capsys.readouterr().out   # nothing left: no section
