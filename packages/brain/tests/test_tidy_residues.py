"""What brain tidy left behind (wi-brain-tidy-residues): the worktree folders git no longer knows, the session folders of
Windows' temp folder, the loose objects no session packs. A removal here takes only what is proven to be nowhere needed:
a folder with no file, or whose every file the default branch's history holds."""

import json
import os
import shutil
import subprocess
import sys
import time

import pytest
from conftest import run_git
from test_tempsweep import OLD, SID, SID2, folder, root
from test_tidy import app, commit, demo, one, repo  # noqa: F401 (the fixture)

from brain import keeps, keepsheld, tempsweep, tidy, tidyorphans

WINDOWS = pytest.mark.skipif(os.name != "nt", reason="Windows' own")


@pytest.fixture(autouse=True)
def nobody(monkeypatch):
    """No process of this machine holds the made-up folders, unless a test says so."""
    monkeypatch.setattr(tempsweep, "holds", lambda: tempsweep.Holds(readable=True))
    monkeypatch.setattr(tidy, "closed_pr", lambda repo: None)


def age(top, when=OLD):
    for d, _, files in os.walk(top, topdown=False):
        for f in files:
            os.utime(os.path.join(d, f), (when, when))
        os.utime(d, (when, when))


def link(at, to):
    """A link to a folder: a junction on Windows, where a symbolic link needs a privilege."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        os.symlink(to, at, target_is_directory=True)


def beside(main):
    """The folder of ``main``'s worktrees, made."""
    d = main.parent / f"{main.name}-worktrees"
    d.mkdir(exist_ok=True)
    return d


def orphan(main, name="lot", at=None):
    """A worktree whose record git lost while its folder stayed, as a removal that failed leaves it."""
    wt = (at or beside(main)) / name
    run_git(main, "worktree", "add", "-q", "--detach", str(wt), "main")
    admin = main / ".git" / "worktrees" / name
    assert admin.is_dir()
    shutil.rmtree(admin)
    age(wt)
    return wt


def steps(kind="orphan", **kw):
    return {os.path.basename(s.target): s for s in one(prs=True, **kw).of(kind)}


def apply():
    return tidy.apply_repo(one(prs=True))


# --- the folders git no longer knows -----------------------------------------------------------------------------------

def test_a_folder_with_no_file_goes_and_what_its_links_name_stays(repo, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tidy, "RECENT_HOURS", -1)   # a junction's own date is not one a test can set
    store = tmp_path / "store"
    kept = store / "kept.txt"
    store.mkdir()
    kept.write_text("x", encoding="utf-8")
    left = beside(repo) / "left"
    (left / "a" / "node_modules").mkdir(parents=True)
    link(left / "a" / "node_modules" / "dep", store)
    s = steps()["left"]
    assert s.remove and "no file" in s.why and len(s.links) == 1
    lines = apply()
    assert any(x.startswith("removed orphan folder") for x in lines), lines
    assert not left.exists() and kept.read_text(encoding="utf-8") == "x"


def test_a_folder_whose_every_file_is_merged_goes(repo):  # noqa: F811
    commit(repo, ".gitignore", "__pycache__/")
    wt = orphan(repo)
    (wt / "__pycache__").mkdir()
    (wt / "__pycache__" / "a.pyc").write_bytes(b"x")
    (wt / ".claude").mkdir()
    (wt / ".claude" / "settings.local.json").write_text("{}", encoding="utf-8")
    age(wt)
    assert steps()["lot"].remove
    apply()
    assert not wt.exists()


def test_line_endings_are_no_change(repo):  # noqa: F811
    wt = orphan(repo)
    (wt / "a.txt").write_bytes(b"a\r\n")
    age(wt)
    assert steps()["lot"].remove


@pytest.mark.parametrize("name, text", [("a.txt", "changed\n"), ("new.txt", "mine\n"), (".env", "K=1\n"),
                                        ("sub/notes.md", "mine\n"), ("data.db", "x")])
def test_a_file_the_history_does_not_hold_keeps_the_folder(repo, name, text):  # noqa: F811
    wt = orphan(repo)
    (wt / name).parent.mkdir(exist_ok=True)
    (wt / name).write_text(text, encoding="utf-8")
    age(wt)
    s = steps()["lot"]
    assert not s.remove and name in s.why
    apply()
    assert (wt / name).read_text(encoding="utf-8") == text


def test_work_committed_on_a_branch_not_merged_keeps_the_folder(repo):  # noqa: F811
    wt = beside(repo) / "lot"
    run_git(repo, "worktree", "add", "-q", "-b", "feat", str(wt), "main")
    commit(wt, "work.txt", "work of the branch")
    shutil.rmtree(repo / ".git" / "worktrees" / "lot")
    age(wt)
    s = steps()["lot"]
    assert not s.remove and "work.txt" in s.why


def grown(repo, *steps):  # noqa: F811
    """Commits on main, each {path: text}; what git ignores is added too."""
    for i, files in enumerate(steps):
        for name, text in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8", newline="")
        run_git(repo, "add", "-A", "-f")
        run_git(repo, "commit", "-q", "-m", f"step {i}")
    run_git(repo, "push", "-q", "origin", "main")


def edited(repo, files, gone=()):  # noqa: F811
    wt = orphan(repo)
    for name, text in files.items():
        (wt / name).parent.mkdir(parents=True, exist_ok=True)
        (wt / name).write_text(text, encoding="utf-8", newline="")
    for name in gone:
        (wt / name).unlink()
    age(wt)
    return wt


def kept(wt, *names):
    """The plan keeps the folder and names those files, and an apply leaves them."""
    before = {n: (wt / n).read_text(encoding="utf-8") for n in names}
    s = steps()["lot"]
    assert not s.remove and all(n in s.why for n in names), s.why
    apply()
    assert {n: (wt / n).read_text(encoding="utf-8") for n in names} == before


@pytest.mark.parametrize("name", ["node_modules/dep/i.js", ".turbo/config.json", "__pycache__/x.pyc", ".coverage.x"])
@pytest.mark.parametrize("ignored", ["", "node_modules/\n.turbo/\n__pycache__/\n.coverage*\n"])
def test_a_changed_tracked_file_keeps_the_folder_wherever_it_lies(repo, name, ignored):  # noqa: F811
    """What a command rebuilds is a rule for the files git ignores: one it tracks is work as any other."""
    grown(repo, {name: "v1\n", ".gitignore": ignored})
    kept(edited(repo, {name: "my patch\n"}), name)


LATE = ["node_modules/dep/i.js", ".claude/settings.local.json"]   # what a command rebuilds, the app's own


@pytest.mark.parametrize("name", LATE)
@pytest.mark.parametrize("since", [(), ({"z.txt": "z\n"},)])
def test_a_changed_file_tracked_after_the_commit_that_ignores_it_keeps_the_folder(repo, name, since):  # noqa: F811
    """The older commit ignores the path and does not track it yet: it must not pass the change as rebuilt, committed on
    a detached HEAD or not (the folder is the same). ``since``: the default branch went on, and the removal had already
    deleted what that added."""
    grown(repo, {".gitignore": "node_modules/\n.claude/\n"}, {name: "v1\n"}, *since)
    kept(edited(repo, {name: "my patch\n"}, gone=[n for files in since for n in files]), name)


def test_a_file_tracked_only_by_a_merge_or_a_merged_side_branch_is_tracked(repo):  # noqa: F811
    grown(repo, {".gitignore": "node_modules/\n"})
    names = {"side": "node_modules/side.js", "merge": "node_modules/merge.js"}
    run_git(repo, "checkout", "-q", "-b", "side")
    (repo / "node_modules").mkdir()
    (repo / names["side"]).write_text("1\n", encoding="utf-8")
    run_git(repo, "add", "-f", names["side"])
    run_git(repo, "commit", "-q", "-m", "side")
    run_git(repo, "checkout", "-q", "main")
    run_git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    run_git(repo, "rm", "-q", "-f", names["side"])
    (repo / "node_modules").mkdir(exist_ok=True)
    (repo / names["merge"]).write_text("1\n", encoding="utf-8")
    run_git(repo, "add", "-f", names["merge"])
    run_git(repo, "commit", "-q", "-m", "merge")
    ever = tidyorphans.History(repo, ["refs/heads/main"]).ever()
    assert set(names.values()) <= ever and "node_modules/other.js" not in ever


@pytest.mark.parametrize("name", ["x.egg-info/notes.md", "htmlcov/report.md", ".coverage.md", "node_modules/mine.js"])
def test_a_file_git_neither_tracks_nor_ignores_keeps_the_folder(repo, name):  # noqa: F811
    kept(edited(repo, {name: "mine\n"}), name)


@pytest.mark.parametrize("ignored", ["", "backend/lib/\nbackend/bin/\nbackend/pyvenv.cfg\n"])
def test_a_venv_made_in_a_source_folder_does_not_take_the_sources_with_it(repo, ignored):  # noqa: F811
    grown(repo, {"backend/lib/x.py": "x\n", ".gitignore": ignored})
    mine = {"backend/lib/pay.py": "unique\n", "backend/bin/deploy.sh": "unique\n"}
    kept(edited(repo, {"backend/pyvenv.cfg": "home=x\n", **mine}), *mine)


def venv(record):
    site = ".venv/Lib/site-packages"
    return {".venv/pyvenv.cfg": "home=x\n", ".venv/Scripts/activate": "x\n", ".venv/.gitignore": "*\n",
            ".venv/Scripts/tool": "run\n", f"{site}/dep/a.py": "dep\n", f"{site}/dep/__pycache__/a.pyc": "x",
            f"{site}/dep-1.dist-info/RECORD": record}


RECORD = "dep/a.py,sha256=x,4\ndep-1.dist-info/RECORD,,\n../../Scripts/tool,sha256=x,4\n"


def test_a_venv_that_is_only_its_own_goes(repo):  # noqa: F811
    grown(repo, {".gitignore": ".venv/\n"})
    wt = edited(repo, venv(RECORD))
    assert steps()["lot"].remove, steps()["lot"].why
    apply()
    assert not wt.exists()


@pytest.mark.parametrize("name, text", [("Lib/site-packages/mine.py", "x"), ("Scripts/deploy.sh", "x"),
                                        ("Scripts/pipeline.sh", "x"), ("Scripts/python_jobs.py", "x"),
                                        ("Scripts/activate_prod.sh", "x"),
                                        ("Lib/site-packages/dep/a.py", "patched by hand\n")])
def test_what_no_package_put_in_a_venv_keeps_the_folder(repo, name, text):  # noqa: F811
    grown(repo, {".gitignore": ".venv/\n"})
    kept(edited(repo, {**venv(RECORD), f".venv/{name}": text}), f".venv/{name}")


def test_the_programs_venv_and_its_kin_write_are_the_environments_own(repo):  # noqa: F811
    grown(repo, {".gitignore": ".venv/\n"})
    names = ["activate", "activate.bat", "activate.fish", "activate.csh", "activate.nu", "Activate.ps1", "activate_this.py",
             "deactivate.bat", "pydoc.bat", "python", "python3", "python3.13", "python.exe", "pythonw.exe", "python_d.exe",
             "python3.13t.exe", "pip", "pip3", "pip3.13", "pip.exe", "pip-3.13.exe"]
    edited(repo, {**venv(RECORD), **{f".venv/Scripts/{n}": "x\n" for n in names}})
    assert steps()["lot"].remove, steps()["lot"].why


def test_a_file_put_back_to_an_older_version_keeps_the_folder(repo):  # noqa: F811
    """Each of its files is in some merged commit, the folder in none."""
    grown(repo, {"a.txt": "old\n", "b.txt": "1\n"}, {"a.txt": "new\n"}, {"b.txt": "2\n"})
    kept(edited(repo, {"a.txt": "old\n"}), "a.txt")


def test_a_renamed_file_keeps_the_folder(repo):  # noqa: F811
    grown(repo, {"b.txt": "b\n"})
    kept(edited(repo, {"c.txt": "a\n"}, gone=["a.txt", "b.txt"]), "c.txt")


def test_a_worktree_left_on_an_older_merged_commit_goes(repo):  # noqa: F811
    """Half removed, as git leaves it: what stays is found in the commit it was on, its .gitignore too."""
    grown(repo, {".gitignore": "out.pyc\n", "x.txt": "1\n", "y.txt": "1\n"})
    wt = edited(repo, {"out.pyc": "x"}, gone=[".gitignore", "y.txt"])
    grown(repo, {"x.txt": "2\n", ".gitignore": ""}, {"a.txt": "2\n"}, {"x.txt": "3\n"})
    assert steps()["lot"].remove, steps()["lot"].why
    apply()
    assert not wt.exists()


def test_a_rebuilt_file_that_changes_before_it_goes_stays(repo):  # noqa: F811
    grown(repo, {".gitignore": "node_modules/\n"})
    wt = edited(repo, {"node_modules/dep/i.js": "1\n"})
    found = tidyorphans.walk(str(wt), tidyorphans.History(repo, ["refs/heads/main"]))
    assert not found.why
    (wt / "node_modules" / "dep" / "late.js").write_text("late", encoding="utf-8")
    assert tidyorphans.clear(str(wt), found)
    assert (wt / "node_modules" / "dep" / "late.js").exists()


def test_a_recent_folder_stays(repo):  # noqa: F811
    wt = orphan(repo)
    os.utime(wt / "a.txt")
    assert not steps()["lot"].remove
    (beside(repo) / "new").mkdir()   # a worktree git is making right now
    assert not steps()["new"].remove


@pytest.mark.parametrize("inside", ["", "deep"])
def test_a_repository_or_a_worktree_in_it_keeps_the_folder(repo, inside):  # noqa: F811
    d = beside(repo) / "own"
    (d / inside / ".git").mkdir(parents=True)
    age(d)
    got = steps().get("own")
    assert got is None or not got.remove


def test_a_worktree_of_another_repository_is_not_ours_to_judge(repo, tmp_path):  # noqa: F811
    d = beside(repo) / "theirs"
    d.mkdir()
    (d / ".git").write_text(f"gitdir: {(tmp_path / 'other' / '.git' / 'worktrees' / 'theirs').as_posix()}\n",
                            encoding="utf-8")
    age(d)
    assert "theirs" not in steps()


def test_a_worktree_git_knows_is_no_orphan(repo):  # noqa: F811
    run_git(repo, "worktree", "add", "-q", "--detach", str(beside(repo) / "known"), "main")
    assert "known" not in steps()


def test_a_folder_beside_the_checkout_is_judged_only_with_our_stamp(repo):  # noqa: F811
    """The folder above a checkout holds every other project: only one whose .git names this repository is looked at."""
    (repo.parent / "someones").mkdir()
    age(repo.parent / "someones")
    orphan(repo, "rb-lot", at=repo.parent)
    got = steps()
    assert got["rb-lot"].remove and "someones" not in got


def test_an_open_session_or_a_process_keeps_the_folder(repo, tmp_path, monkeypatch):  # noqa: F811
    wt = orphan(repo)
    app(tmp_path, sessions={"local_1": (wt, False)})
    assert "local_1" in steps()["lot"].why and not steps()["lot"].remove
    app(tmp_path, sessions={"local_1": (wt, True)})
    assert steps()["lot"].remove
    monkeypatch.setattr(tempsweep, "holds", lambda: tempsweep.Holds(readable=True, paths=[(str(wt / "x"), 77)]))
    assert "77" in steps()["lot"].why and not steps()["lot"].remove


def test_what_was_written_since_the_plan_keeps_the_folder(repo):  # noqa: F811
    wt = orphan(repo)
    rp = one(prs=True)
    (wt / "late.txt").write_text("late", encoding="utf-8")
    lines = tidy.apply_repo(rp)
    assert any(x.startswith("kept") and "lot" in x for x in lines), lines
    assert (wt / "late.txt").exists() and (wt / "a.txt").exists()


def test_a_file_changed_after_it_was_judged_is_not_removed(repo):  # noqa: F811
    wt = orphan(repo)
    found = tidyorphans.walk(str(wt), tidyorphans.History(repo, ["refs/heads/main"]))
    assert not found.why
    (wt / "a.txt").write_text("changed under its feet\n", encoding="utf-8")
    assert tidyorphans.clear(str(wt), found)
    assert (wt / "a.txt").read_text(encoding="utf-8") == "changed under its feet\n"


def test_a_file_that_appears_during_the_removal_is_not_removed(repo):  # noqa: F811
    wt = orphan(repo)
    found = tidyorphans.walk(str(wt), tidyorphans.History(repo, ["refs/heads/main"]))
    (wt / "late.txt").write_text("late", encoding="utf-8")
    assert tidyorphans.clear(str(wt), found)
    assert (wt / "late.txt").exists()


def test_git_that_does_not_answer_keeps_every_file(repo, monkeypatch):  # noqa: F811
    orphan(repo)
    ask = tidyorphans.History._git
    for what in ("rev-list", "ls-tree"):
        def silent(self, *args, **kw):
            if args[0] == what:
                raise tidy.NoAnswer("timed out")
            return ask(self, *args, **kw)
        monkeypatch.setattr(tidyorphans.History, "_git", silent)
        assert not steps()["lot"].remove and steps()["lot"].why == tidy.SILENT


def test_only_brain_tidy_looks_for_them_and_never_beside_production(repo):  # noqa: F811
    """brain check, brain refresh and brain close plan without them; a production checkout is not touched."""
    wt = orphan(repo)
    assert not one().of("orphan") and wt.exists()
    rp = tidy.plan_repo("demo", "demo", repo, True, prs=True)
    assert not rp.of("orphan") and not rp.of("maintenance")


# --- who holds a folder, on Windows ------------------------------------------------------------------------------------

@pytest.fixture
def standing(tmp_path):
    """A process whose working folder is ``<it>/sub``."""
    top = tmp_path / "held"
    (top / "sub").mkdir(parents=True)
    p = subprocess.Popen([sys.executable, "-c", "print(1, flush=True); import time; time.sleep(60)"], cwd=top / "sub",
                         stdout=subprocess.PIPE)
    p.stdout.readline()
    yield top
    p.kill()
    p.wait()
    p.stdout.close()


@WINDOWS
def test_a_process_standing_in_a_folder_holds_it(standing):
    assert "sub" in keepsheld.busy(str(standing))


@WINDOWS
def test_an_open_file_holds_its_folder_and_its_process_is_named(tmp_path):
    f = tmp_path / "x" / "a.txt"
    f.parent.mkdir()
    f.write_text("x", encoding="utf-8")
    assert keepsheld.busy(str(f.parent)) == ""
    with open(f, encoding="utf-8"):
        said = keepsheld.busy(str(f.parent))
    assert "a.txt" in said and f"process {os.getpid()}" in said
    assert f.exists() and keepsheld.busy(str(f.parent)) == ""


@WINDOWS
def test_a_read_only_file_holds_nothing(tmp_path):
    f = tmp_path / "a.exe"
    f.write_text("x", encoding="utf-8")
    os.chmod(f, 0o444)
    assert keepsheld.busy(str(tmp_path)) == ""


@WINDOWS
@pytest.mark.parametrize("mode", [0o666, 0o444])
def test_a_program_that_runs_holds_its_folder_read_only_or_not(tmp_path, mode):
    exe = tmp_path / "x" / "p.exe"
    exe.parent.mkdir()
    shutil.copyfile(os.path.join(os.environ["SYSTEMROOT"], "System32", "PING.EXE"), exe)
    p = subprocess.Popen([str(exe), "-n", "60", "127.0.0.1"], cwd=tmp_path, stdout=subprocess.DEVNULL)
    try:
        os.chmod(exe, mode)
        end = time.monotonic() + 15   # it takes a moment to start
        while not (said := keepsheld.busy(str(exe.parent))) and time.monotonic() < end:
            time.sleep(0.2)
        assert "p.exe" in said and p.poll() is None
    finally:
        p.kill()
        p.wait()
        os.chmod(exe, 0o666)


@WINDOWS
def test_a_held_worktree_is_kept_whole(repo, monkeypatch):  # noqa: F811
    """git deletes what it can, then its record, and leaves the rest: asked first, it is not begun."""
    wt = beside(repo) / "gone"
    run_git(repo, "worktree", "add", "-q", "--detach", str(wt), "main")
    monkeypatch.setattr(tidy, "RECENT_HOURS", 0)
    (wt / "sub").mkdir()
    p = subprocess.Popen([sys.executable, "-c", "print(1, flush=True); import time; time.sleep(60)"], cwd=wt / "sub",
                         stdout=subprocess.PIPE)
    try:
        p.stdout.readline()
        lines = apply()
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    assert any(x.startswith("kept") and "gone" in x and "sub" in x for x in lines), lines
    assert (wt / "a.txt").exists() and (repo / ".git" / "worktrees" / "gone").is_dir()


def test_elsewhere_than_on_windows_the_process_table_alone_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(keepsheld, "WINDOWS", False)
    assert keepsheld.busy(str(tmp_path)) == ""


# --- the temp folder of Windows' sessions ------------------------------------------------------------------------------

@pytest.fixture
def no_table(monkeypatch):
    monkeypatch.setattr(keepsheld, "WINDOWS", True)
    monkeypatch.setattr(keepsheld, "busy", lambda path: "")
    return tempsweep.Holds()


def state(archived=None):
    st = tidy.AppState(seen=True)
    for sid, done in (archived or {}).items():
        st.cli[sid] = f"local_{sid[:4]}"
        st.sessions[f"local_{sid[:4]}"] = {"cwd": "", "archived": done}
    return st


def swept(h, st):
    return {os.path.basename(s.target): s for s in tempsweep.plan(h=h, state=st)}


def test_without_a_process_table_an_archived_sessions_idle_folder_goes(tmp_path, no_table):
    r = root(tmp_path)
    folder(r / "0ed1677e676bf559" / SID, OLD)
    folder(r / "0ed1677e676bf559" / SID2, OLD)
    got = swept(no_table, state({SID: True, SID2: False}))
    assert got[SID].remove and not got[SID2].remove
    got = swept(no_table, state({SID: True}))
    assert not got[SID2].remove and "not known to be closed" in got[SID2].why


def test_without_a_process_table_a_running_or_recent_session_keeps_its_folder(tmp_path, no_table):
    r = root(tmp_path)
    folder(r / "a" / SID, OLD)
    folder(r / "a" / SID2)
    no_table.sessions.append((SID, 9))
    got = swept(no_table, state({SID: True, SID2: True}))
    assert "process 9" in got[SID].why and not got[SID].remove and not got[SID2].remove


def test_without_a_process_table_data_keeps_the_folder(tmp_path, no_table):
    d = folder(root(tmp_path) / "a" / SID, OLD)
    (d / ".env").write_text("K=1", encoding="utf-8")
    age(d)
    got = swept(no_table, state({SID: True}))[SID]
    assert not got.remove and ".env" in got.why


def test_a_folder_found_held_just_before_its_removal_stays(tmp_path, no_table, monkeypatch):
    d = folder(root(tmp_path) / "a" / SID, OLD)
    plan = tempsweep.plan(h=no_table, state=state({SID: True}))
    monkeypatch.setattr(keepsheld, "busy", lambda path: "held: out.txt is open")
    (line,) = tempsweep.apply(plan, no_table)
    assert line.startswith("kept") and "out.txt" in line and d.exists()


def test_a_short_scratch_folder_is_not_looked_at(tmp_path, no_table):
    """``s/<12 digits>``: nothing says whose it is, and a live session may be about to write in it."""
    d = root(tmp_path) / "s" / "002349141555" / "scratchpad"
    d.mkdir(parents=True)
    age(d.parent)
    assert not tempsweep.plan(h=no_table, state=state())


def test_a_session_open_in_one_account_is_open(tmp_path, no_table, monkeypatch):
    """Two accounts' folders may each hold the session, archived in one alone."""
    folder(root(tmp_path) / "a" / SID, OLD)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    for names in (("a", "b"), ("b", "a")):
        for name, archived in zip(names, (False, True)):
            f = tmp_path / "appdata" / "Claude-Data" / name / "claude-code-sessions" / "o" / f"local_{archived}.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"sessionId": f"local_{archived}", "cliSessionId": SID, "isArchived": archived,
                                     "cwd": ""}), encoding="utf-8")
        assert not swept(no_table, tidy.app_state())[SID].remove
        shutil.rmtree(tmp_path / "appdata")


def test_a_close_leaves_the_fresh_folder_of_a_session_not_known_to_be_closed(tmp_path, no_table):
    (root(tmp_path) / "a" / SID / "scratchpad").mkdir(parents=True)
    (s,) = tempsweep.plan(h=no_table, state=state(), slugs={"a"}, lots=set(), idle=False)
    assert not s.remove


def test_a_file_put_in_an_empty_folder_since_the_plan_is_not_removed(tmp_path, no_table):
    d = root(tmp_path) / "a" / SID / "scratchpad"
    d.mkdir(parents=True)
    age(d.parent)
    plan = tempsweep.plan(h=no_table, state=state())
    (d / "late.txt").write_text("late", encoding="utf-8")
    age(d.parent)   # its dates say nothing
    tempsweep.apply(plan, no_table)
    assert (d / "late.txt").exists()


def test_a_folders_files_are_counted(tmp_path):
    (tmp_path / "x" / "y").mkdir(parents=True)
    assert keeps.look(str(tmp_path / "x"), time.time()).files == 0
    (tmp_path / "x" / "y" / "empty").touch()
    assert keeps.look(str(tmp_path / "x"), time.time()).files == 1


def test_a_junction_is_a_link_never_entered(tmp_path):
    """Python before 3.12 walks into one: what lies behind it is another folder's."""
    away = tmp_path / "away"
    (away / "deep").mkdir(parents=True)
    (away / ".env").write_text("K=1", encoding="utf-8")
    top = tmp_path / "top"
    (top / "a").mkdir(parents=True)
    link(top / "a" / "dep", away)
    seen = keeps.look(str(top), time.time())
    assert seen.files == 1 and not seen.data and not seen.bytes > 1000
    with pytest.raises(OSError):
        keeps.remove_folders(str(top))
    assert (away / "deep").is_dir() and (top / "a" / "dep").exists()


def test_folders_go_all_or_none(tmp_path):
    top = tmp_path / "top"
    (top / "a" / "b").mkdir(parents=True)
    (top / "z").mkdir()
    (top / "z" / "late").touch()
    with pytest.raises(OSError):
        keeps.remove_folders(str(top))
    assert (top / "a" / "b").is_dir()
    (top / "z" / "late").unlink()
    keeps.remove_folders(str(top))
    assert not top.exists()


def test_the_folders_without_a_file_are_counted_not_listed(tmp_path, no_table):
    """A machine had 20 000 of them."""
    for i in range(3):
        d = root(tmp_path) / "a" / f"{SID[:-1]}{i}"
        (d / "scratchpad").mkdir(parents=True)
        age(d)
    plan = tempsweep.plan(h=no_table, state=state())
    said = tempsweep.render(plan)
    assert not any(SID[:-1] in x for x in said) and any("3 folder(s) without a file" in x for x in said)
    assert tempsweep.apply(plan, no_table) == ["removed 3 session temp folder(s) without a file"]


# --- git's loose objects -----------------------------------------------------------------------------------------------

def loose(main):
    out = run_git(main, "count-objects", "-v")
    return int(out.split("count: ")[1].split()[0])


def test_many_loose_objects_are_packed_and_none_is_lost(repo, monkeypatch):  # noqa: F811
    assert not steps("maintenance")
    monkeypatch.setattr(tidy, "LOOSE", 3)
    left = subprocess.run(["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input="reached by nothing",
                          capture_output=True, text=True, check=True).stdout.strip()
    reflog = run_git(repo, "reflog")
    n = loose(repo)
    (s,) = steps("maintenance").values()
    assert s.remove and str(n) in s.why
    assert any(x.startswith("packed") for x in apply())
    apply()   # git leaves the loose copies to the next run: a process may be reading them
    assert loose(repo) == 0 and run_git(repo, "cat-file", "-p", left).strip() == "reached by nothing"
    assert run_git(repo, "reflog") == reflog


def test_the_plan_says_the_residues(repo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tidy, "LOOSE", 1)
    orphan(repo)
    said = "\n".join(tidy.render(one(prs=True)))
    assert "folders git no longer knows: 1, 1 to remove" in said and "loose objects" in said


def test_the_total_counts_the_orphans(repo, capsys):  # noqa: F811
    orphan(repo)
    assert tidy.main([demo()]) == 0
    assert "1 folder(s) git no longer knows" in capsys.readouterr().out.splitlines()[-1]
