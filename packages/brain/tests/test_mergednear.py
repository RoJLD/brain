"""After a run of the merger, the open items close to a merged pull request that it does not name (brain.mergednear,
wi-brain-train-closes-items). Invented repos: the project lab plans in its own repo and builds in motor."""

import sys
from argparse import Namespace

import pytest

from brain import agenda, graph, mergednear, projects, scopes, ship
from brain.commands import ship as command


@pytest.fixture
def world(tmp_path, make_repo, monkeypatch):
    """A planning repo with its store, and an engine repo whose last squash (#7) adds the fragment of wi-wheel."""
    lab = make_repo("lab", {
        "notes/graph/schema.yaml": "node_types: [WorkItem]\n",
        "notes/graph/nodes/work.yaml":
            "- {id: wi-wheel, type: WorkItem, status: todo, title: \"The wheel of the cart turns freely\"}\n"
            "- {id: wi-squeak, type: WorkItem, status: todo, title: \"The cart's wheel squeaks when it turns\"}\n"
            "- {id: wi-roof, type: WorkItem, status: todo, title: \"Mend the roof before winter\"}\n"
            "- {id: wi-old, type: WorkItem, status: done, title: \"The wheel of the cart turns\"}\n"})
    motor = make_repo("motor", {"a": "1\n"})
    sha = make_repo.commit(motor, {"changes/wi-wheel.md": "section: Fixes\n\n- x\n"},
                           msg="fix: the cart's wheel turns (#7)")
    (tmp_path / "projects.yaml").write_text(
        "lab:\n  root: lab\n  stores: [notes/graph]\n  repos: [., ../motor]\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    queue = [{"repo": "acme/motor", "pr": 7, "dir": str(motor), "title": "fix: the cart's wheel turns", "merged": sha,
              "status": "merged"},
             {"repo": "acme/lab", "pr": 9, "dir": str(lab), "title": "the cart's wheel turns", "merged": "",
              "status": "merged"},
             {"repo": "acme/motor", "pr": 8, "dir": str(motor), "title": "the cart's wheel turns", "status": "failed"}]
    monkeypatch.setattr(ship, "entries", lambda repo="": queue)
    return queue


def done(*prs, status="merged", repo="acme/motor"):
    return [{"repo": repo, "pr": n, "status": status, "reason": ""} for n in prs]


def test_the_open_items_the_pull_request_does_not_name(world):
    out = mergednear.lines(done(7))
    assert out[0].startswith("acme/motor#7: open items close to it that it does not name")
    assert out[1:] == ["  wi-squeak [todo] The cart's wheel squeaks when it turns"]   # not wi-wheel, its fragment's


def test_a_merge_commit_git_does_not_hold_leaves_the_title_to_name_the_items(world):
    world[0]["merged"] = "0" * 40
    assert {x.split()[0] for x in mergednear.lines(done(7))[1:]} == {"wi-wheel", "wi-squeak"}
    world[0]["title"] = "fix(wi-wheel): the cart's wheel turns"
    assert [x.split()[0] for x in mergednear.lines(done(7))[1:]] == ["wi-squeak"]


def test_a_project_without_a_store_is_read_in_the_brain_that_registers_it(world, tmp_path, make_repo, monkeypatch):
    make_repo("shop", {"a": "1\n"})
    (tmp_path / "lab" / "projects.yaml").write_text("lab:\n  root: .\nshop:\n  root: ../shop\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "lab" / "projects.yaml"))
    world[0] |= {"repo": "acme/shop", "dir": str(tmp_path / "shop"), "merged": ""}
    assert "wi-squeak" in " ".join(mergednear.lines(done(7, repo="acme/shop")))


def test_what_did_not_merge_or_has_no_planning_store_is_silent(world, monkeypatch):
    assert mergednear.lines([]) == [] and mergednear.lines(done(8, status="failed")) == []
    assert mergednear.lines(done(9, repo="acme/lab")) == []                   # the planning repo's own records
    monkeypatch.setattr(projects, "load", lambda root=None: {})
    assert mergednear.lines(done(7)) == []


def test_a_failure_is_silent_and_the_run_keeps_its_answer(world, monkeypatch, capsys):
    monkeypatch.setattr(ship, "merge_queue", lambda *a, **k: ship.Report(done=done(7)))
    args = Namespace(dry_run=False, json=False, batch=5, force=False, train=0, no_wait=False)
    assert command._run(args) == 0 and "wi-squeak" in capsys.readouterr().out

    def broken(*a, **k):
        raise RuntimeError("no store")
    monkeypatch.setattr(graph, "node_index", broken)
    assert mergednear.lines(done(7)) == []
    assert command._run(args) == 0 and "wi-squeak" not in capsys.readouterr().out
    monkeypatch.setitem(sys.modules, "brain.mergednear", None)   # its import refused
    monkeypatch.delattr("brain.mergednear")
    assert command._run(args) == 0


def test_an_agents_session_is_shown_no_title_of_the_personal_sphere(world, tmp_path, make_repo, monkeypatch):
    make_repo("garden", {
        "notes/graph/schema.yaml": "node_types: [WorkItem]\n",
        "notes/graph/nodes/work.yaml":
            "- {id: wi-ill, type: WorkItem, status: todo, title: \"My doctor says the cart's wheel turns my back\"}\n"})
    make_repo("fence", {"a": "1\n"})
    work = tmp_path / "lab" / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8") + "- {id: wi-sad, type: WorkItem, status: todo, title: \"The "
                    "cart's wheel turns and I cry\", props: {repo: diary}}\n", encoding="utf-8")
    (tmp_path / "projects.yaml").write_text(
        "lab:\n  root: lab\n  parent: pro\n  stores: [notes/graph]\n  repos: [., ../motor]\n"
        "garden:\n  root: garden\n  parent: personal\n  stores: [notes/graph]\n  repos: [., ../fence]\n"
        "diary:\n  root: diary\n  parent: personal\n  backlog: {in: lab, where: {repo: diary}}\n", encoding="utf-8")
    (tmp_path / "scopes.yaml").write_text("v: 1\nscopes:\n  pro: {type: sphere, title: Work}\n"
                                          "  personal: {type: sphere, title: Personal}\n", encoding="utf-8")
    monkeypatch.setenv(scopes.ENV, str(tmp_path / "scopes.yaml"))
    world[2] |= {"repo": "acme/fence", "dir": str(tmp_path / "fence"), "status": "merged"}
    monkeypatch.chdir(tmp_path / "lab")
    both = [*done(7), *done(8, repo="acme/fence")]
    assert {"wi-squeak", "wi-ill", "wi-sad"} <= set(" ".join(mergednear.lines(both)).split())   # the owner's terminal
    monkeypatch.setenv("CLAUDECODE", "1")
    out = " ".join(mergednear.lines(both))
    assert "wi-squeak" in out and "wi-ill" not in out and "wi-sad" not in out

    def broken(*a, **k):
        raise ValueError("garden cannot be told")
    monkeypatch.setattr(agenda, "unseen", broken)
    assert mergednear.lines(both) == []                                       # in doubt, nothing


def test_a_revert_delivers_nothing(world):
    world[0]["title"] = "Revert \"fix(wi-squeak): the cart's wheel turns\""
    assert mergednear.lines(done(7)) == []
