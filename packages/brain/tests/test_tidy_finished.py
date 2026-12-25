"""brain tidy left to run by itself each hour: what a finished worktree may lose
(wi-brain-worktree-rebuildable-ignored), a review's detached worktree of a merged or closed PR (wi-brain-review-scratch-swept), the temp folders in --json
(wi-brain-tidy-temp-plan-silent), the schedule's entry, its plan and its log (wi-brain-tidy-scheduled)."""

import json
import os
import re
import time
from pathlib import Path

import pytest
from conftest import run_git
from test_tempsweep import OLD, SID, SID2, folder, none_held, root
from test_tidy import add_worktree, app, branches, commit, demo, merged, one
from test_tidy import repo  # noqa: F401 (the fixture)

from brain import cli, paths, projects, schedule, tempsweep, tidy

PKG = Path(__file__).resolve().parents[1]


# --- what a command rebuilds ---------------------------------------------------------------------------------------

IGNORES = ("*.sqlite\n.env\n.venv*/\nvenv/\nnode_modules/\nbuild/\ndist/\ntarget/\nout/\n.mypy_cache/\n.turbo/\n"
           "tools/\ndata/\n*.log\n__pycache__/\n.coverage*\n")


@pytest.fixture
def finished(repo, tmp_path):   # noqa: F811
    """A merged branch's worktree whose session is archived, in a repo that ignores IGNORES."""
    commit(repo, ".gitignore", IGNORES)
    commit(repo, "pyproject.toml", "[project]")
    (repo / "sub").mkdir()
    commit(repo, "sub/keep.txt")
    run_git(repo, "push", "-q", "origin", "main")
    merged(repo, "claude/fin")
    wt = add_worktree(repo, tmp_path, "fin", base="claude/fin")
    run_git(wt, "checkout", "-q", "claude/fin")
    app(tmp_path, sessions={"local_e": (wt, True)})
    return wt


def put(wt, *files) -> None:
    for rel in files:
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text("x\n", encoding="utf-8")


REBUILT = (".venv/pyvenv.cfg", ".venv/lib/certifi/cacert.pem", ".venv-3.13/pyvenv.cfg", ".venv-3.13/lib/a.py",
           "node_modules/a/index.js", "node_modules/a/.env.example",
           ".mypy_cache/3.13/cache.db", ".turbo/x", ".coverage", ".coverage.host.1", "pkg/__pycache__/a.pyc")


def test_a_finished_worktree_whose_ignored_files_can_all_be_rebuilt_goes(repo, finished, tmp_path):   # noqa: F811
    put(finished, *REBUILT)
    assert tidy.lost_ignored(str(finished)) == ([], "")
    (s,) = one().of("worktree")
    assert s.remove and s.ignored == []
    assert f"main: removed worktree {finished}" in tidy.auto(demo())   # brain refresh's part, by the same list
    assert not finished.exists() and "claude/fin" not in branches(repo)


@pytest.mark.parametrize("rel, named", [
    (".env", ".env"), ("app.sqlite", "app.sqlite"), ("run.log", "run.log"),   # not on the list: kept
    ("data/a.txt", "data/"), ("out/a.txt", "out/"),
    (".venv/.env", ".venv/.env"), (".venv-3.13/share/app.db", ".venv-3.13/share/app.db"),   # inside one that is
    ("node_modules/a/state.sqlite3", "node_modules/a/state.sqlite3"),
    (".venv/src/dep/.git/HEAD", ".venv/src/"),   # an editable install's own repository
    (".venv/my_script.py", ".venv/my_script.py"), ("node_modules/a/prod.env", "node_modules/a/prod.env"),
    ("venv/notes.py", "venv/"),   # the name alone, with no pyvenv.cfg, says nothing
    (".venv/lib/dep/.git/HEAD", ".venv/lib/dep/.git"), ("node_modules/a/.git/HEAD", "node_modules/a/.git"),
    ("build/lib/a.py", "build/"), ("dist/customer-data.tar.gz", "dist/"),   # a build folder: hand-made files go there
    ("tools/build/a.o", "tools/"),   # a folder no list names
    ("moved/__pycache__/../notes.log", "moved/"),   # a cache's folder that holds something else too
    ("sub/target/a.o", "sub/target/"),
])
def test_an_ignored_file_nothing_rebuilds_keeps_the_worktree_and_is_named(repo, finished, rel, named):   # noqa: F811
    put(finished, *REBUILT, rel)
    assert tidy.lost_ignored(str(finished)) == ([named], "")
    (s,) = one().of("worktree")
    assert not s.remove and s.why == f"it holds 1 ignored path(s) git would delete with it: {named}"
    assert tidy.auto(demo()) == [] and (finished / rel).exists()
    tidy.main([demo()], apply=True)
    assert (finished / rel).exists()


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")
def test_a_link_inside_an_environment_is_not_followed(finished, tmp_path):
    put(tmp_path / "elsewhere", "app.sqlite")
    put(finished, ".venv/pyvenv.cfg")
    (finished / ".venv" / "lib64").symlink_to(tmp_path / "elsewhere")
    assert tidy.lost_ignored(str(finished)) == ([], "")


def test_an_untracked_file_keeps_the_worktree_whatever_git_is_told_to_show(finished):
    put(finished, "notes.md")
    run_git(finished, "config", "status.showUntrackedFiles", "no")   # a user's setting for big trees
    assert tidy.clean(str(finished)) == (False, "1 change(s) not committed")


# --- between the plan and the removal ------------------------------------------------------------------------------

def test_a_commit_made_since_the_plan_keeps_a_detached_worktree(repo, tmp_path):   # noqa: F811
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    rp = one()
    assert [s.remove for s in rp.of("worktree")] == [True]
    commit(wt, "late.txt")   # clean again, on a commit no branch holds
    assert tidy.apply_repo(rp) == [f"kept {wt}: its HEAD moved since the plan"] and (wt / "late.txt").is_file()


def test_a_change_made_since_the_plan_keeps_the_worktree(repo, tmp_path):   # noqa: F811
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    rp = one()
    (wt / "a.txt").write_text("late\n", encoding="utf-8")
    assert tidy.apply_repo(rp) == [f"kept {wt}: 1 change(s) not committed"]
    assert (wt / "a.txt").read_text(encoding="utf-8") == "late\n"


def test_a_process_that_came_since_the_plan_keeps_the_worktree(repo, tmp_path, monkeypatch):   # noqa: F811
    wt = add_worktree(repo, tmp_path, "rev")
    app(tmp_path, sessions={"local_e": (wt, True)})
    rp = one()
    monkeypatch.setattr(tempsweep, "holds", lambda: tempsweep.Holds(readable=True, paths=[(str(wt), 9)]))
    assert tidy.apply_repo(rp) == [f"kept {wt}: held by process 9"] and wt.is_dir()


# --- a review's worktree, detached on a PR's head no branch holds any more -------------------------------------------

@pytest.fixture
def review_tree(repo, tmp_path, monkeypatch):   # noqa: F811
    """(worktree, its head, the PR's later head): the first of a PR's two commits, its branch deleted since."""
    run_git(repo, "checkout", "-q", "-b", "pr")
    commit(repo, "one.txt")
    first = run_git(repo, "rev-parse", "HEAD").strip()
    commit(repo, "two.txt")
    last = run_git(repo, "rev-parse", "HEAD").strip()
    run_git(repo, "checkout", "-q", "main")
    wt = add_worktree(repo, tmp_path, "review-7", base=first)
    run_git(repo, "branch", "-q", "-D", "pr")
    app(tmp_path, sessions={"local_e": (wt, True)})
    monkeypatch.setattr(tempsweep, "holds", none_held)
    return wt, first, last


def prs(monkeypatch, rows) -> list:
    asked = []
    monkeypatch.setattr(tidy, "pr_list", lambda repo: asked.append(repo) or rows)
    return asked


@pytest.mark.parametrize("state", ["CLOSED", "MERGED"])
def test_a_review_worktree_goes_once_its_pr_is_merged_or_closed(repo, review_tree, monkeypatch, state,   # noqa: F811
                                                                 capsys):
    wt, first, last = review_tree
    prs(monkeypatch, [{"number": 7, "state": state, "headRefOid": last}])   # reviewed at an earlier head
    assert tidy.main([demo()], apply=True) == 0
    out = capsys.readouterr().out
    assert f"detached on PR 7 ({state.lower()}), clean, session local_e archived" in out
    assert f"removed worktree {wt}" in out and not wt.exists()


@pytest.mark.parametrize("rows, why", [
    (lambda first, last: [{"number": 7, "state": "OPEN", "headRefOid": last}], "detached on PR 7, still open"),
    (lambda first, last: [{"number": 6, "state": "CLOSED", "headRefOid": first},   # a stacked PR still holds it
                          {"number": 7, "state": "OPEN", "headRefOid": last}], "detached on PR 7, still open"),
    (lambda first, last: [{"number": 7, "state": "CLOSED", "headRefOid": "f" * 40}],
     "detached on a commit no branch holds"),   # another PR's: a commit made here, that nothing else holds
    (lambda first, last: [], "detached on a commit no branch holds"),
    (lambda first, last: None, "detached on a commit no branch holds (gh did not list the PRs)"),
])
def test_a_review_worktree_stays_while_its_pr_is_open_or_not_known(repo, review_tree, monkeypatch, rows,   # noqa: F811
                                                                    why):
    wt, first, last = review_tree
    prs(monkeypatch, rows(first, last))
    (s,) = one(prs=True).of("worktree")
    assert not s.remove and s.why == why
    tidy.main([demo()], apply=True)
    assert wt.is_dir()


def test_a_dirty_review_worktree_stays_and_a_check_never_asks_gh(repo, review_tree, monkeypatch):   # noqa: F811
    wt, first, last = review_tree
    asked = prs(monkeypatch, [{"number": 7, "state": "CLOSED", "headRefOid": last}])
    (wt / "a.txt").write_text("a mutant\n", encoding="utf-8")
    (s,) = one(prs=True).of("worktree")
    assert not s.remove and s.why == "1 change(s) not committed" and asked == []   # kept anyway: gh not asked
    run_git(wt, "checkout", "-q", "--", "a.txt")
    tidy.hygiene(demo(), fresh=True)   # brain check --hygiene, brain refresh: local only
    tidy.auto(demo())
    assert asked == [] and wt.is_dir()


# --- brain tidy --json ----------------------------------------------------------------------------------------------

def test_the_json_plan_names_the_temp_folders_apply_removes(repo, tmp_path, monkeypatch, capsys):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    old, new = folder(root(tmp_path) / "-a" / SID, OLD), folder(root(tmp_path) / "-a" / SID2)
    lot = folder(tmp_path / "xdg-cache" / "brain-tmp" / "lot-a", OLD)
    assert cli.main(["--project", "demo", "tidy", "--json"]) == 0
    plans = json.loads(capsys.readouterr().out)
    assert [p["name"] for p in plans] == ["main", "temp folders"]
    assert set(plans[0]) == set(plans[1])   # one shape: a reader of the list reads it as any other entry
    got = {s["target"]: (s["kind"], s["remove"]) for s in plans[1]["steps"]}
    assert got == {str(old): ("session", True), str(new): ("session", False), str(lot): ("lot", True)}
    assert plans[1]["steps"][0]["why"] == "idle 3 days, no process holds it"
    assert old.is_dir() and lot.is_dir()   # the plan alone
    assert cli.main(["--project", "demo", "tidy", "--apply"]) == 0
    assert not old.exists() and not lot.exists() and new.is_dir()   # what it named, no more


# --- each hour -------------------------------------------------------------------------------------------------------

def test_an_apply_leaves_its_log_a_dry_run_none(repo, tmp_path, monkeypatch, capsys):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    merged(repo, "feat/a")
    old = folder(root(tmp_path) / "-a" / SID, OLD)
    log = paths.ledger_dir() / "tidy.log"
    assert tidy.main([demo()]) == 0 and not log.exists()
    assert tidy.main([demo()], apply=True) == 0
    lines = log.read_text(encoding="utf-8").splitlines()
    assert [ln.split(" ", 1)[1] for ln in lines] == ["main: deleted branch feat/a",
                                                     f"removed session temp folder {old} (0 MB)"]
    assert all(re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ ", ln) for ln in lines)
    assert tidy.main([demo()], apply=True) == 0   # an hour with nothing to do says it ran
    assert log.read_text(encoding="utf-8").splitlines()[2:][0].endswith("Z nothing to remove")
    log.unlink()
    log.mkdir()   # it cannot be written: said, the apply goes on
    capsys.readouterr()
    assert tidy.main([demo()], apply=True) == 0 and "tidy.log not written" in capsys.readouterr().out


def _documented() -> str:
    """The schedule's entry as README.md gives it."""
    text = (PKG / "README.md").read_text(encoding="utf-8")
    (line,) = re.findall(r"^ +(tidy-hourly: \{.*\})$", text, re.M)
    return line


def test_the_documented_entry_plans_an_hourly_tidy_that_asks_for_nothing_more(tmp_path, monkeypatch, capsys):
    (tmp_path / "demo").mkdir()
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo:\n  root: {(tmp_path / 'demo').as_posix()}\n  schedules:\n    {_documented()}\n",
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    registry = projects.load()
    (s,) = schedule.declared(registry)
    # never --remote (the owner's), never --include-ignored (a .env goes with the worktree); every machine
    assert s.command == ["tidy", "--all", "--apply"] and s.every == 3600 and s.timeout == 1800
    assert s.enabled and s.machines == [] and not s.visible
    args = cli.build_parser().parse_args(s.command)
    assert args.all and args.apply and not args.remote and not args.include_ignored
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        return schedule.subprocess.CompletedProcess(argv, 1, "", "")
    monkeypatch.setattr(schedule, "system", lambda run_=None: schedule.Systemd(run, folder=tmp_path / "units"))
    assert schedule.install(registry, here="ada-desktop") == 0
    assert capsys.readouterr().out.startswith("create   schedule tidy-hourly: brain tidy --all --apply, every 1h (")
    assert not (tmp_path / "units").exists() and not any("enable" in a for a in calls)   # a plan installs nothing
    monkeypatch.setenv("CLAUDECODE", "1")   # the apply is the owner's, never a session's
    assert schedule.install(registry, apply=True, here="ada-desktop") == 2 and not (tmp_path / "units").exists()


def test_the_review_stamp_sweeps_the_prs_scratch(make_repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tempsweep, "holds", none_held)
    repo_ = make_repo("eng", {"a.txt": "a\n"})
    scratch = folder(tmp_path / "xdg-cache" / "brain-tmp" / "review-7" / "eng")
    argv = ["review", "stamp", "HEAD", "--findings", "0", "--fixed", "0", "--repo", str(repo_)]
    assert cli.main(argv) == 0 and scratch.is_dir()   # no --pr: no PR's folder to name
    (repo_ / "fix.py").write_text("x\n", encoding="utf-8")
    assert cli.main([*argv, "--pr", "7"]) == 1 and scratch.is_dir()   # refused: nothing recorded, nothing swept
    (repo_ / "fix.py").unlink()
    capsys.readouterr()
    assert cli.main([*argv, "--pr", "7"]) == 0
    assert f"review: removed review temp folder {scratch} (0 MB)" in capsys.readouterr().out and not scratch.exists()

    run_git(repo_, "worktree", "add", "-q", "--detach", str(folder(scratch) / "wt"), "HEAD")
    assert cli.main([*argv, "--pr", "7"]) == 0   # a worktree of the repository stamped, known by the stamp's --repo
    assert f"removed worktree {scratch / 'wt'}" in capsys.readouterr().out and not scratch.exists()

    def broken(*a, **kw):
        raise OSError("disk gone")
    monkeypatch.setattr(tempsweep, "sweep_review", broken)
    assert cli.main([*argv, "--pr", "7"]) == 0   # an optional step never undoes a stamp
    assert "the review's scratch folder was not swept: disk gone" in capsys.readouterr().err


def test_an_idle_review_worktree_the_app_does_not_know_waits_a_day(repo, tmp_path, monkeypatch):   # noqa: F811
    monkeypatch.setattr(tempsweep, "holds", none_held)
    wt = add_worktree(repo, tmp_path, "rev")
    assert not one().of("worktree")[0].remove
    monkeypatch.setattr(tidy, "last_activity", lambda path: time.time() - 25 * 3600)
    assert one().of("worktree")[0].remove and wt.is_dir()
