"""A feature's status_pr and status_merged belong to the default branch's one writer (wi-brain-sync-branch-feature-
stamps): brain sync and brain features sync on another branch leave them as main has them, brain views writes them."""

import pytest
from conftest import git_init, run_git

from brain import cli, features, graph

SCHEMA = ("node_types: [WorkItem, Milestone, Feature]\nedge_types: [depends_on, part_of]\n"
          "statuses: [todo, doing, done, pending, have, partial, planned, \"no\"]\n"
          "status_by_type:\n  WorkItem: [todo, doing, done]\n  Feature: [have, partial, planned, \"no\"]\n")
NODES = '- {id: wi-a, type: WorkItem, status: todo, title: "A"}\n'
FEATURES = ('- {id: feat-lab-x, type: Feature, status: planned, title: "X", props: {domain: tools, repo: lab, '
            "value: medium}}\n")
PR = {"number": 7, "title": "X", "body": "feat-lab-x: have", "mergedAt": "2026-11-20T10:00:00Z"}


@pytest.fixture
def lab(make_repo, monkeypatch):
    """A brain on main whose merged PR #7 names a feature's status; ``lab.asked`` counts the readings of the PRs."""
    repo = make_repo("lab", {"notes/graph/schema.yaml": SCHEMA, "notes/graph/nodes/work.yaml": NODES,
                             "notes/graph/nodes/features.yaml": FEATURES, "notes/graph/edges.yaml": "[]\n",
                             "README.md": "# lab\n"})
    asked = []
    monkeypatch.setattr(features, "fetch_prs", lambda folder: asked.append(folder) or [PR])
    real = features.sync_prs
    monkeypatch.setattr(features, "sync_prs", lambda store, repos, **kw: real(store, repos, fetch=features.fetch_prs,
                                                                             **kw))
    return repo, asked


def _node(repo):
    n = graph.node_index(repo / "notes" / "graph")["feat-lab-x"][1]
    return n["status"], n["props"].get("status_pr"), n["props"].get("status_merged")


LEFT, WRITTEN = ("planned", None, None), ("have", "lab #7", "2026-11-20T10:00:00Z")


@pytest.mark.parametrize("cmd", [["sync"], ["features", "sync"]])
def test_a_branch_leaves_the_stamps_to_the_default_branchs_writer(lab, capsys, cmd):
    repo, asked = lab
    run_git(repo, "checkout", "-q", "-b", "feat")
    assert cli.main(["--root", str(repo), *cmd]) == 0
    assert _node(repo) == LEFT and asked == []   # and the PRs are not even read
    out = capsys.readouterr().out
    assert "features: on branch feat: the statuses that merged PRs name are left as they are; brain views --pr" in out
    assert (repo / "FEATURES.md").is_file()      # the rest of the sync is done
    run_git(repo, "checkout", "-q", "main")
    assert cli.main(["--root", str(repo), *cmd]) == 0
    assert _node(repo) == WRITTEN and len(asked) == 1


def test_the_views_writer_stamps_from_its_own_branch(lab, capsys):
    """brain views --write runs in a worktree on a chore/views- branch at main's tip: it is main's writer."""
    repo, _ = lab
    run_git(repo, "checkout", "-q", "-b", "chore/views-1")
    assert cli.main(["--root", str(repo), "views", "--write", "--no-audit"]) == 0
    assert _node(repo) == WRITTEN and "left as they are" not in capsys.readouterr().out


def test_the_views_writer_at_the_remotes_tip_stamps_though_main_here_is_behind(lab, tmp_path):
    """brain views --pr starts at origin/main's tip; the main of this clone is often behind it."""
    repo, _ = lab
    run_git(repo, "remote", "add", "origin", str(git_init(tmp_path / "origin.git", bare=True)))
    run_git(repo, "checkout", "-q", "-b", "chore/views-1")
    run_git(repo, "commit", "-q", "--allow-empty", "-m", "Merged on the remote")
    run_git(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
    run_git(repo, "fetch", "-q", "origin")
    head, there, here = (run_git(repo, "rev-parse", ref) for ref in ("HEAD", "origin/main", "main"))
    assert head == there != here
    assert cli.main(["--root", str(repo), "views", "--write", "--no-audit"]) == 0
    assert _node(repo) == WRITTEN


def test_the_views_writer_on_a_branch_of_its_own_work_stamps_nothing(lab, capsys):
    """brain views --write runs on any branch: only at the default branch's tip is it main's writer."""
    repo, _ = lab
    run_git(repo, "checkout", "-q", "-b", "feat")
    run_git(repo, "commit", "-q", "--allow-empty", "-m", "Work of its own")
    cli.main(["--root", str(repo), "views", "--write", "--no-audit"])
    assert _node(repo) == LEFT and "on branch feat: the statuses that merged PRs name" in capsys.readouterr().out


def test_a_detached_head_is_no_default_branch(lab, capsys):
    repo, asked = lab
    run_git(repo, "checkout", "-q", "--detach")
    assert cli.main(["--root", str(repo), "sync"]) == 0
    assert _node(repo) == LEFT and asked == [] and "features: on a detached HEAD: " in capsys.readouterr().out


def test_with_no_default_branch_to_wait_for_the_stamps_are_written(lab, tmp_path):
    """No remote says which branch is the default one and there is no main nor master: nobody else would write them.
    With origin/HEAD, its branch is the one, whatever its name."""
    repo, _ = lab
    store = repo / "notes" / "graph"
    assert features.stamps_held(store) == ""                      # main, no remote
    run_git(repo, "branch", "-q", "-m", "trunk")
    assert features.stamps_held(store) == ""
    run_git(repo, "update-ref", "refs/remotes/origin/trunk", "HEAD")
    run_git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    assert features.stamps_held(store) == ""
    run_git(repo, "checkout", "-q", "-b", "feat")
    assert "brain sync on trunk" in features.stamps_held(store) and features.stamps_held(store, writer=True) == ""
    outside = tmp_path / "plain"
    outside.mkdir()
    assert features.stamps_held(outside) == ""                    # not a git checkout: as before
