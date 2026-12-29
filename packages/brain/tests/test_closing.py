"""brain close (brain.closing): an item's definition of done from its merged PR in one command: the plan, then --write
closes the item with the PR and its merge's date, adds the journal's line, sets the features the PR names, checks its
changelog fragment, lists the milestones left with no open item and removes the PR's merged branch through tidy's plan.
Fixtures only: the PR is a dict as gh gives it, the repo built here."""

import json
import os
import shlex
import shutil
import subprocess

import pytest
import yaml
from conftest import GIT_ENV, git_init, run_git

from brain import cli, closing

SCHEMA = ("node_types: [WorkItem, Milestone, Feature]\nedge_types: [part_of, depends_on]\n"
          "statuses: [todo, doing, blocked, done, dropped, pending, reached, have, partial, planned, no]\n")
NODES = """\
- {id: ms-close, type: Milestone, status: pending, title: "Closing", props: {trigger: "every closing step automated"}}
- {id: ms-big, type: Milestone, status: pending, title: "Bigger", props: {trigger: "all of it"}}
- {id: ms-old, type: Milestone, status: reached, title: "Old"}
- {id: wi-close, type: WorkItem, status: doing, title: "Close in one command", props: {pr: "engine #3"}}
- {id: wi-other, type: WorkItem, status: todo, title: "Another"}
- {id: wi-done, type: WorkItem, status: done, title: "Done", props: {pr: "engine #1", done: "2030-01-01 done"}}
"""
FEATURES = """\
- {id: feat-close, type: Feature, status: planned, title: "Close", props: {domain: workflow, repo: engine}}
- {id: feat-private-name, type: Feature, status: planned, title: "Aliased", props: {domain: workflow, repo: engine,
   public_id: feat-neutral}}
- {id: feat-applied, type: Feature, status: have, title: "Applied", props: {domain: workflow, repo: engine,
   status_merged: "2030-02-01T00:00:00Z"}}
"""
EDGES = """\
- {from: wi-close, to: ms-close, type: part_of}
- {from: wi-done, to: ms-close, type: part_of}
- {from: wi-close, to: ms-big, type: part_of}
- {from: wi-other, to: ms-big, type: part_of}
- {from: wi-close, to: ms-old, type: part_of}
"""
JOURNAL = "# Journal\n\n## 2030-01-01 — Start\n\n- began\n"
BODY = "Closes the item.\n\nfeat-close: have\nfeat-neutral: partial\nfeat-applied: have\nfeat-nowhere: have\n"


def _pr(**over) -> dict:
    pr = {"number": 7, "title": "One command closes an item", "body": BODY, "state": "MERGED",
          "mergedAt": "2030-01-05T12:00:00Z", "headRefName": "feat/close",
          "files": [{"path": "src/a.py"}, {"path": "changes/wi-close.md"}, {"path": "changes/wi-x-upgrade.md"}]}
    pr.update(over)
    return pr


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "brain"
    store = r / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8", newline="\n")
    (store / "nodes" / "features.yaml").write_text(FEATURES, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES, encoding="utf-8", newline="\n")
    (r / "notes" / "journal.md").write_text(JOURNAL, encoding="utf-8", newline="\n")
    return r


@pytest.fixture
def gh(monkeypatch):
    """closing.fetch_pr answered from ``seen['pr']``; the calls recorded."""
    seen = {"pr": _pr(), "calls": []}

    def fake(repo_dir, number):
        seen["calls"].append((str(repo_dir), number))
        return dict(seen["pr"])
    monkeypatch.setattr(closing, "fetch_pr", fake)
    return seen


def _nodes(root, name="work.yaml"):
    return {n["id"]: n for n in yaml.safe_load((root / "notes" / "graph" / "nodes" / name).read_text("utf-8"))}


def _base(root, tmp_path, *more):
    return ["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(tmp_path),
            "--no-tidy", *more]


def test_the_plan_says_each_step_and_writes_nothing(root, gh, tmp_path, capsys):
    assert cli.main(_base(root, tmp_path)) == 0
    out = capsys.readouterr().out
    assert gh["calls"] == [(str(tmp_path.resolve()), 7)]
    assert 'to close: wi-close --pr "engine #3, engine #7" --outcome "One command closes an item" (2030-01-05)' in out
    assert "journal: - wi-close done (engine #3, engine #7): One command closes an item" in out
    assert "feature: feat-close planned -> have" in out
    assert "feature: feat-private-name planned -> partial" in out   # named by its public_id
    assert "feature already applied: feat-applied" in out and "feature named, unknown: feat-nowhere" in out
    assert "fragment: changes/wi-close.md" in out
    assert "milestone ms-close: no open item left; its trigger: « every closing step automated »" in out
    assert "milestone ms-big: 1 open left (wi-other)" in out and "ms-old" not in out   # a reached one is not checked
    assert "not written: --write" in out
    assert _nodes(root)["wi-close"]["status"] == "doing"
    assert (root / "notes" / "journal.md").read_text("utf-8") == JOURNAL


def test_write_closes_journals_and_sets_the_features(root, gh, tmp_path, capsys):
    assert cli.main(_base(root, tmp_path, "--write", "--journal-title", "Closing day")) == 0
    out = capsys.readouterr().out
    assert 'closed: wi-close --pr "engine #3, engine #7" (2030-01-05)' in out and "written; then brain sync" in out
    item = _nodes(root)["wi-close"]
    assert item["status"] == "done" and item["props"]["pr"] == "engine #3, engine #7"
    assert item["props"]["done"] == "2030-01-05 One command closes an item"
    feats = _nodes(root, "features.yaml")
    assert feats["feat-close"]["status"] == "have"
    assert feats["feat-close"]["props"]["status_pr"] == "engine #7"
    assert feats["feat-close"]["props"]["status_merged"] == "2030-01-05T12:00:00Z"
    assert feats["feat-private-name"]["status"] == "partial"
    assert feats["feat-applied"]["props"]["status_merged"] == "2030-02-01T00:00:00Z"   # a later merge stands
    journal = (root / "notes" / "journal.md").read_text("utf-8")
    assert "— Closing day\n\n- wi-close done (engine #3, engine #7): One command closes an item\n" in journal
    assert journal.startswith(JOURNAL)
    # once closed, a second run closes nothing and journals nothing
    assert cli.main(_base(root, tmp_path, "--write")) == 0
    assert "closed:" not in capsys.readouterr().out
    assert (root / "notes" / "journal.md").read_text("utf-8") == journal


def test_the_line_goes_under_today_when_today_has_an_entry(root, gh, tmp_path, monkeypatch):
    today = closing.date.today().isoformat()
    (root / "notes" / "journal.md").write_text(JOURNAL + f"\n## {today} — Today\n\n- a line\n", encoding="utf-8")
    assert cli.main(_base(root, tmp_path, "--write", "--outcome", "done by hand")) == 0
    text = (root / "notes" / "journal.md").read_text("utf-8")
    assert text.endswith("- a line\n- wi-close done (engine #3, engine #7): done by hand\n")
    assert text.count(f"## {today}") == 1


def test_the_line_never_goes_under_another_streams_entry_of_today(root, gh, tmp_path):
    from brain import notes
    git_init(root)
    (root / "notes" / "journal").mkdir()   # one file an entry
    log, today = root / "notes" / "journal.md", closing.date.today().isoformat()
    notes.journal_add(log, ["theirs"], title="Another stream", day=today)
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "journal")
    run_git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    run_git(root, "switch", "-q", "-c", "lot")
    assert cli.main(_base(root, tmp_path, "--write", "--outcome", "done by hand")) == 0
    assert [(s["title"], "done by hand" in s["text"]) for s in notes.log_sections(log, "journal")][-2:] == [
        ("Another stream", False), ("wi-close closed", True)]


def test_a_pr_not_merged_is_refused_and_nothing_written(root, gh, tmp_path, capsys):
    gh["pr"] = _pr(state="OPEN", mergedAt=None)
    assert cli.main(_base(root, tmp_path)) == 1
    assert "refused: engine #7 is not merged (open): close it after the merge" in capsys.readouterr().out
    assert cli.main(_base(root, tmp_path, "--write")) == 2
    assert "nothing written" in capsys.readouterr().out
    assert _nodes(root)["wi-close"]["status"] == "doing"
    assert _nodes(root, "features.yaml")["feat-close"]["status"] == "planned"


def test_an_unknown_item_is_refused(root, gh, tmp_path, capsys):
    args = ["--root", str(root), "close", "wi-nowhere", "--pr", "engine #7", "--repo-dir", str(tmp_path), "--no-tidy",
            "--json"]
    assert cli.main(args) == 1
    assert json.loads(capsys.readouterr().out)["problems"] == ["wi-nowhere: unknown node"]


def test_an_item_already_closed_keeps_its_close_and_gets_its_features(root, gh, tmp_path, capsys):
    gh["pr"] = _pr(files=[])
    args = ["--root", str(root), "close", "wi-done", "--pr", "engine #7", "--repo-dir", str(tmp_path), "--no-tidy",
            "--write"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "fragment: none of the PR's names wi-done" in out
    assert _nodes(root)["wi-done"]["props"] == {"pr": "engine #1", "done": "2030-01-01 done"}
    assert _nodes(root, "features.yaml")["feat-close"]["status"] == "have"
    assert (root / "notes" / "journal.md").read_text("utf-8") == JOURNAL


def test_a_records_pr_or_a_lower_status_sets_no_feature(root, gh, tmp_path, capsys):
    """The sibling path of brain sync's rule (brain.features.refusal): a PR of another repo than the feature's sets
    nothing, nor a status below the feature's own."""
    gh["pr"] = _pr(body="feat-close: have\nfeat-applied: partial\n", mergedAt="2030-03-01T00:00:00Z")
    args = ["--root", str(root), "close", "wi-close", "--pr", "planning #9", "--repo-dir", str(tmp_path), "--no-tidy"]
    assert cli.main(args + ["--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["features"] == []
    assert got["features_left"] == [
        {"id": "feat-close", "why": "a PR of planning, the feature is delivered by engine"},
        {"id": "feat-applied", "why": "a PR of planning, the feature is delivered by engine"}]
    gh["pr"] = _pr(body="feat-applied: partial\n", mergedAt="2030-03-01T00:00:00Z")
    assert cli.main(_base(root, tmp_path, "--write")) == 0
    assert "feature left: feat-applied (partial is below its status have)" in capsys.readouterr().out
    assert _nodes(root, "features.yaml")["feat-applied"]["status"] == "have"


def test_a_feature_with_no_delivering_repo_known_is_left(root, gh, tmp_path, capsys):
    """No CodeRef and no repo prop: brain close sets nothing; the store's repo stands for the missing prop."""
    path = root / "notes" / "graph" / "nodes" / "features.yaml"
    path.write_text(FEATURES.replace("props: {domain: workflow, repo: engine}}", "props: {domain: workflow}}"),
                    encoding="utf-8")
    got = closing.plan(root / "notes" / "graph", "wi-close", closing.read_pr("engine", tmp_path, 7), None,
                       do_tidy=False)
    assert ("feat-close", "no delivering repo known (no CodeRef, no repo prop)") in got.features_left
    got = closing.plan(root / "notes" / "graph", "wi-close", closing.read_pr("engine", tmp_path, 7), None,
                       do_tidy=False, default_repo="engine")
    assert ("feat-close", "planned", "have") in got.features
    assert cli.main(_base(root, tmp_path)) == 0   # the command passes the root's repo (brain/), not engine
    assert "feature left: feat-close (a PR of engine, the feature is delivered by brain)" in capsys.readouterr().out


def test_parse_ref_reads_the_forms_of_a_pr():
    assert closing.parse_ref("engine #12") == ("engine", 12)
    assert closing.parse_ref("#12", "engine") == ("engine", 12)
    assert closing.parse_ref(" 12 ", "") == ("", 12)
    with pytest.raises(closing.CloseError):
        closing.parse_ref("engine twelve")


def test_a_repo_the_project_does_not_have_is_refused(root, gh, capsys):
    assert cli.main(["--root", str(root), "close", "wi-close", "--pr", "nowhere #7"]) == 2
    assert "nowhere: no repo of that name in the project" in capsys.readouterr().err
    assert gh["calls"] == []


def test_fetch_pr_says_why_gh_failed(monkeypatch, tmp_path):
    def run(*a, **k):
        return subprocess.CompletedProcess(a, 1, "", "no pull requests found")
    monkeypatch.setattr(closing.subprocess, "run", run)
    with pytest.raises(closing.CloseError, match="no pull requests found"):
        closing.fetch_pr(tmp_path, 7)
    monkeypatch.setattr(closing.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "[]", ""))
    with pytest.raises(closing.CloseError, match="not a PR"):
        closing.fetch_pr(tmp_path, 7)


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_tidy_removes_the_prs_merged_branch_and_no_other(root, gh, tmp_path, monkeypatch, capsys):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = git_init(tmp_path / "engine")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "base")
    for branch in ("feat/close", "feat/other"):
        run_git(repo, "branch", branch)
    monkeypatch.setattr(closing.tidy, "_open_pr_heads", lambda r: (set(), ""), raising=False)
    monkeypatch.chdir(tmp_path)
    args = ["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "tidy: remove branch feat/close (merged)" in out and "feat/other" not in out
    assert cli.main(args + ["--write"]) == 0
    assert "tidy: deleted branch feat/close" in capsys.readouterr().out
    branches = subprocess.run(["git", "-C", str(repo), "branch", "--format=%(refname:short)"], capture_output=True,
                              text=True, check=True, env=dict(os.environ, **GIT_ENV), timeout=60).stdout.split()
    assert sorted(branches) == ["feat/other", "main"]
    assert cli.main(args) == 0   # gone now: nothing left to tidy
    assert "no local branch feat/close nor worktree on it: nothing to tidy" in capsys.readouterr().out


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_tidy_keeps_a_head_branch_git_does_not_see_merged(root, gh, tmp_path, monkeypatch, capsys):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = git_init(tmp_path / "engine")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "base")
    run_git(repo, "checkout", "-q", "-b", "feat/close")
    (repo / "b.txt").write_text("b\n", encoding="utf-8")   # a squash merge leaves the branch unmerged in git's eyes
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "work")
    run_git(repo, "checkout", "-q", "main")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--root", str(root), "close", "wi-close", "--pr", "ENGINE #7", "--repo-dir", str(repo)]) == 0
    out = capsys.readouterr().out
    assert "feat/close is not merged into main as git sees it here" in out and "tidy: remove" not in out


def test_a_missing_journal_refuses_before_anything_is_written(root, gh, tmp_path, capsys):
    (root / "notes" / "journal.md").unlink()
    assert cli.main(_base(root, tmp_path, "--write")) == 1
    assert "no journal here: nothing written" in capsys.readouterr().err
    assert _nodes(root)["wi-close"]["status"] == "doing"
    assert _nodes(root, "features.yaml")["feat-close"]["status"] == "planned"


def test_a_repo_named_in_another_case_takes_the_projects_spelling(root, gh, capsys):
    # the project at a bare root has one repo, named after its folder
    assert cli.main(["--root", str(root), "close", "wi-close", "--pr", "BRAIN #7", "--no-tidy"]) == 0
    assert 'to close: wi-close --pr "engine #3, brain #7"' in capsys.readouterr().out


def _engine_with_worktree(tmp_path, monkeypatch):
    """The engine's repo on main and a worktree on the PR's head branch feat/close (merged: it adds no commit), made a
    minute ago with git worktree add: no session of the desktop app knows it."""
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = git_init(tmp_path / "engine")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "base")
    wt = tmp_path / "wts" / "close"
    run_git(repo, "worktree", "add", "-q", "-b", "feat/close", str(wt), "main")
    monkeypatch.setattr(closing.tidy, "_open_pr_heads", lambda r: (set(), ""), raising=False)
    return repo, wt


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_close_removes_the_prs_fresh_worktree_then_its_branch(root, gh, tmp_path, monkeypatch, capsys):
    """wi-brain-tidy-at-close: the PR's merge stands for tidy's idle rule; brain tidy alone keeps it for 24 hours."""
    repo, wt = _engine_with_worktree(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    args = ["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert f"tidy: remove worktree {wt} (on feat/close (merged), clean, no session known, its PR merged)" in out
    assert "tidy: remove branch feat/close (after its worktree)" in out
    assert cli.main(args + ["--write"]) == 0
    out = capsys.readouterr().out
    assert f"tidy: removed worktree {wt}" in out and "tidy: deleted branch feat/close" in out
    assert not wt.exists() and "feat/close" not in run_git(repo, "branch", "--format=%(refname:short)").split()


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_close_keeps_the_worktree_the_shell_stands_in_and_says_how_out(root, gh, tmp_path, monkeypatch, capsys):
    repo, wt = _engine_with_worktree(tmp_path, monkeypatch)
    monkeypatch.chdir(wt)
    args = ["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo), "--write"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert f"tidy: kept worktree {wt} (the current folder)" in out
    assert (f"tidy: the shell stands in it: cd {repo.as_posix()} (out of it), then brain close again removes it; a "
            "session started in it holds it until it is closed: then from another one") in out
    assert wt.is_dir() and "feat/close" in run_git(repo, "branch", "--format=%(refname:short)").split()
    monkeypatch.chdir(repo)   # out of it: the same command removes it now (the item stays closed)
    assert cli.main(args) == 0
    assert f"tidy: removed worktree {wt}" in capsys.readouterr().out and not wt.exists()


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
@pytest.mark.parametrize("why", ["dirty", "leased", "locked"])
def test_close_never_removes_a_dirty_leased_or_locked_worktree(root, gh, tmp_path, monkeypatch, capsys, why):
    repo, wt = _engine_with_worktree(tmp_path, monkeypatch)
    if why == "dirty":
        (wt / "new.txt").write_text("work\n", encoding="utf-8")
    elif why == "locked":
        run_git(repo, "worktree", "lock", str(wt))
    else:
        base = tmp_path / "appdata" / "Claude-Data" / "claude_x"
        (base / "claude-code-sessions" / "a" / "o").mkdir(parents=True)
        (base / "git-worktrees.json").write_text(json.dumps({"worktrees": {"close": {
            "path": str(wt), "leasedBy": "local_open"}}}), encoding="utf-8")
        (base / "claude-code-sessions" / "a" / "o" / "local_open.json").write_text(json.dumps(
            {"sessionId": "local_open", "cwd": str(wt), "isArchived": False}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo),
                     "--write"]) == 0
    out = capsys.readouterr().out
    expected = {"dirty": "1 change(s) not committed", "leased": "session local_open is open", "locked": "locked"}[why]
    assert f"tidy: kept worktree {wt} ({expected})" in out and wt.is_dir()
    assert "feat/close" in run_git(repo, "branch", "--format=%(refname:short)").split()


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_close_never_removes_an_unmerged_head_nor_its_worktree(root, gh, tmp_path, monkeypatch, capsys):
    repo, wt = _engine_with_worktree(tmp_path, monkeypatch)
    (wt / "b.txt").write_text("b\n", encoding="utf-8")
    run_git(wt, "add", "-A")
    run_git(wt, "commit", "-q", "-m", "not in main")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo),
                     "--write"]) == 0
    out = capsys.readouterr().out
    assert f"tidy: kept worktree {wt} (feat/close is not merged)" in out and wt.is_dir()


def test_item_close_with_a_pr_names_the_brain_close_that_removes_its_worktree(root, capsys):
    assert cli.main(["--root", str(root), "item", "close", "wi-other", "--pr", "engine #3, engine #9"]) == 0
    out = capsys.readouterr().out
    assert ('worktree: brain close wi-other --pr "engine #9" --write removes the PR\'s merged worktree and branch'
            in out)
    assert cli.main(["--root", str(root), "item", "close", "wi-close", "--evidence", "a memo",
                     "--status", "dropped"]) == 0
    assert "worktree:" not in capsys.readouterr().out


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_close_removes_a_squash_merged_head_by_the_prs_head_commit(root, gh, tmp_path, monkeypatch, capsys):
    """A squash or rebase merge leaves the head branch unmerged in git's eyes: its tip on the PR's head commit
    (gh's headRefOid) says it was merged; brain tidy alone never removes it."""
    repo, wt = _engine_with_worktree(tmp_path, monkeypatch)
    (wt / "b.txt").write_text("b\n", encoding="utf-8")
    run_git(wt, "add", "-A")
    run_git(wt, "commit", "-q", "-m", "squashed into main")
    gh["pr"] = _pr(headRefOid=run_git(wt, "rev-parse", "HEAD").strip())
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo),
                     "--write"]) == 0
    out = capsys.readouterr().out
    assert f"tidy: removed worktree {wt}" in out and "tidy: deleted branch feat/close" in out
    assert not wt.exists() and "feat/close" not in run_git(repo, "branch", "--format=%(refname:short)").split()


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_close_keeps_a_head_with_commits_its_pr_did_not_merge(root, gh, tmp_path, monkeypatch, capsys):
    repo, wt = _engine_with_worktree(tmp_path, monkeypatch)
    gh["pr"] = _pr(headRefOid=run_git(wt, "rev-parse", "HEAD").strip())
    (wt / "b.txt").write_text("b\n", encoding="utf-8")
    run_git(wt, "add", "-A")
    run_git(wt, "commit", "-q", "-m", "after the merge")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo),
                     "--write"]) == 0
    out = capsys.readouterr().out
    assert f"tidy: kept worktree {wt} (feat/close holds commits its PR did not merge" in out and wt.is_dir()
    assert "feat/close" in run_git(repo, "branch", "--format=%(refname:short)").split()


@pytest.mark.skipif(not shutil.which("git"), reason="git not available")
def test_close_keeps_a_worktree_holding_what_git_ignores(root, gh, tmp_path, monkeypatch, capsys):
    """git status and git worktree remove both skip ignored files: a hand-placed .env would go without a word."""
    repo, wt = _engine_with_worktree(tmp_path, monkeypatch)
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text(".env\n", encoding="utf-8")   # every worktree's
    (wt / ".env").write_text("KEY=local\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    args = ["--root", str(root), "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(repo), "--write"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert f"tidy: kept worktree {wt} (it holds 1 ignored path(s) git would delete with it: .env)" in out
    assert (wt / ".env").is_file() and "feat/close" in run_git(repo, "branch", "--format=%(refname:short)").split()


# --- the checkout a close is recorded in (wi-brain-close-write-stale-checkout) ---

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git not available")


@pytest.fixture
def records(root, gh, tmp_path, monkeypatch):
    """The planning repo as a clone of a bare origin whose main moved on by one commit since the clone last fetched:
    its main checkout, one commit behind and not knowing it."""
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    origin = git_init(tmp_path / "origin.git", bare=True)
    git_init(root)
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "store")
    run_git(root, "remote", "add", "origin", str(origin))
    run_git(root, "push", "-q", "-u", "origin", "main")
    other = tmp_path / "other"
    run_git(tmp_path, "clone", "-q", str(origin), str(other))
    (other / "later.txt").write_text("x\n", encoding="utf-8")
    run_git(other, "add", "-A")
    run_git(other, "commit", "-q", "-m", "later")
    run_git(other, "push", "-q", "origin", "main")
    monkeypatch.chdir(tmp_path)
    return root


def _commands(out: str) -> list[str]:
    """The commands the warning prints, in their order."""
    return [line.strip() for line in out.splitlines() if line.startswith("    ")]


def _run(tmp_path, commands: list[str]) -> int:
    """The commands run as printed, as a shell reads them: git's, then brain's; brain's exit code."""
    rc = 0
    for cmd in commands:
        words = shlex.split(cmd)
        if words[0] == "git":
            run_git(tmp_path, *words[1:])
        else:
            rc = cli.main(words[1:])
    return rc


@needs_git
def test_the_plan_warns_in_a_stale_main_checkout_and_its_commands_give_a_clean_one(records, tmp_path, monkeypatch,
                                                                                   capsys):
    """The commands are run as printed, whatever $BRAIN_ROOT says: the close they lead to is recorded in a worktree of a
    fresh origin/main, and says nothing of its checkout."""
    outcome = "it's `done` $(now)"   # what a shell would act on stays one word
    assert cli.main(_base(records, tmp_path, "--outcome", outcome)) == 0   # told, never refused
    out = capsys.readouterr().out
    warned = [line for line in out.splitlines() if line.startswith("WARNING: ")]
    assert len(warned) == 1 and "--write would record this close in" in warned[0]
    assert "the main checkout, 1 commit(s) behind origin/main" in warned[0]   # fetched: the clone did not know it
    assert out.splitlines().index(warned[0]) == 1   # under the head line, before the plan it is about
    monkeypatch.setenv("BRAIN_ROOT", str(records))
    assert len(_commands(out)) == 3 and _run(tmp_path, _commands(out)) == 0
    fresh = tmp_path / "brain-close-close"
    out = capsys.readouterr().out
    assert "closed: wi-close" in out and "WARNING" not in out and (fresh / "later.txt").is_file()
    assert _nodes(fresh)["wi-close"]["props"]["done"] == f"2030-01-05 {outcome}"
    assert _nodes(records)["wi-close"]["status"] == "doing"


@needs_git
@pytest.mark.parametrize("given", [[], ["--store"]])
def test_the_commands_close_an_item_of_a_project_in_a_subfolder(records, tmp_path, monkeypatch, capsys, given):
    """Its root is not the repo's top, and one close names its store: both at their places in the fresh worktree."""
    lab = records / "projects" / "lab"
    shutil.copytree(records / "notes", lab / "notes")
    run_git(records, "pull", "-q", "--ff-only")
    run_git(records, "add", "-A")
    run_git(records, "commit", "-q", "-m", "lab")
    run_git(records, "push", "-q", "origin", "main")
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {lab.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    store = [given[0], str(lab / "notes" / "graph")] if given else []
    assert cli.main(["--project", "lab", *store, "close", "wi-close", "--pr", "engine #7", "--repo-dir", str(tmp_path),
                     "--no-tidy"]) == 0
    commands = _commands(capsys.readouterr().out)
    assert " --project lab " in commands[-1] and _run(tmp_path, commands) == 0
    fresh = tmp_path / "brain-close-close" / "projects" / "lab"
    assert _nodes(fresh)["wi-close"]["status"] == "done" and _nodes(lab)["wi-close"]["status"] == "doing"
    assert "WARNING" not in capsys.readouterr().out


@needs_git
def test_a_linked_worktree_of_a_bare_repo_is_no_main_checkout(records, tmp_path, capsys):
    hub, wt = tmp_path / "hub.git", tmp_path / "hub-wt"
    run_git(tmp_path, "clone", "-q", "--bare", str(tmp_path / "origin.git"), str(hub))
    run_git(hub, "config", "remote.origin.fetch", "+refs/heads/*:refs/remotes/origin/*")
    run_git(hub, "fetch", "-q", "origin")
    run_git(hub, "worktree", "add", "-q", "-b", "claude/records", str(wt), "origin/main")
    assert cli.main(_base(wt, tmp_path)) == 0
    assert "WARNING" not in capsys.readouterr().out   # before: its own commands led to the same warning, for ever


@needs_git
def test_an_item_the_base_does_not_hold_yet_has_no_fresh_worktree_to_go_to(records, tmp_path, capsys):
    work = records / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text("utf-8") + '- {id: wi-close-2, type: WorkItem, status: todo, title: "New"}\n',
                    encoding="utf-8")
    args = _base(records, tmp_path)
    args[args.index("wi-close")] = "wi-close-2"   # an id main's « wi-close » only starts like
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "origin/main does not hold the item yet" in out and _commands(out) == []


@needs_git
def test_a_default_branch_named_master_is_compared_too(records, tmp_path, capsys):
    run_git(records, "push", "-q", "origin", "origin/main:refs/heads/master")
    run_git(records, "fetch", "-q", "origin")
    run_git(records, "update-ref", "-d", "refs/remotes/origin/main")
    run_git(tmp_path / "origin.git", "update-ref", "-d", "refs/heads/main")
    assert cli.main(_base(records, tmp_path)) == 0
    assert "WARNING: " in capsys.readouterr().out


@needs_git
def test_a_write_in_the_main_checkout_is_made_and_said(records, tmp_path, capsys):
    """No new refusal before 1.0: --write still writes there, exit 0, and says what it left."""
    assert cli.main(_base(records, tmp_path, "--write")) == 0
    out = capsys.readouterr().out
    assert "WARNING: this close was recorded in" in out and "the main checkout, 1 commit(s) behind origin/main" in out
    assert "closed: wi-close" in out and _nodes(records)["wi-close"]["status"] == "done"
    assert "record it again in a fresh worktree, then drop these edits:" in out and len(_commands(out)) == 3


@needs_git
def test_an_up_to_date_main_checkout_still_warns_and_a_linked_worktree_only_when_behind(records, tmp_path, capsys):
    run_git(records, "pull", "-q", "--ff-only")
    assert cli.main(_base(records, tmp_path)) == 0
    warned = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("WARNING"))
    assert "the main checkout" in warned and "behind" not in warned
    wt = tmp_path / "wt"
    run_git(records, "worktree", "add", "-q", "-b", "claude/records", str(wt), "origin/main~1")
    assert cli.main(_base(wt, tmp_path)) == 0
    out = capsys.readouterr().out
    warned = next(line for line in out.splitlines() if line.startswith("WARNING"))
    assert "1 commit(s) behind origin/main" in warned and "main checkout" not in warned
    assert "merge origin/main into it first:" in out   # it is a place of its own: no other worktree needed
    assert _run(tmp_path, _commands(out)) == 0
    assert "WARNING" not in capsys.readouterr().out and _nodes(wt)["wi-close"]["status"] == "done"


@needs_git
def test_nothing_to_record_or_no_origin_warns_of_no_checkout(records, gh, tmp_path, capsys):
    """Tidying alone is left alone: an item already closed writes nothing in the store."""
    gh["pr"] = _pr(body="")
    args = ["--root", str(records), "close", "wi-done", "--pr", "engine #1", "--repo-dir", str(tmp_path), "--no-tidy"]
    assert cli.main(args) == 0
    assert "WARNING" not in capsys.readouterr().out
    gh["pr"] = _pr(state="OPEN", mergedAt=None)   # refused: nothing would be written either
    assert cli.main(_base(records, tmp_path)) == 1
    assert "WARNING" not in capsys.readouterr().out
    gh["pr"] = _pr()
    run_git(records, "remote", "remove", "origin")
    assert cli.main(_base(records, tmp_path)) == 0
    assert "WARNING" not in capsys.readouterr().out


@needs_git
def test_an_origin_that_does_not_answer_is_said(records, tmp_path, capsys):
    run_git(records, "fetch", "-q", "origin")
    run_git(records, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    assert cli.main(_base(records, tmp_path, "--json")) == 0
    d = json.loads(capsys.readouterr().out)["checkout"]
    assert (d["main"], d["behind"], d["base"]) == (True, 1, "origin/main") and d["unread"]
    wt = tmp_path / "wt"
    run_git(records, "worktree", "add", "-q", "-b", "claude/records", str(wt), "origin/main")
    assert cli.main(_base(wt, tmp_path)) == 0
    out = capsys.readouterr().out
    assert "WARNING" not in out and "whether it is behind origin/main is not known" in out
    run_git(records, "merge", "-q", "--ff-only", "origin/main")   # the main checkout, not behind as last fetched
    assert cli.main(_base(records, tmp_path)) == 0
    out = capsys.readouterr().out
    assert "WARNING" in out and "whether it is behind origin/main is not known" in out


def test_outside_git_the_plan_says_nothing_of_a_checkout(root, gh, tmp_path, capsys):
    assert cli.main(_base(root, tmp_path, "--json")) == 0
    assert json.loads(capsys.readouterr().out)["checkout"] is None
