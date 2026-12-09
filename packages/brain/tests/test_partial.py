"""A partial machine, with only some of the registry's projects (brain.partial): wi-brain-check-partial-machine,
wi-brain-sync-partial-machine and wi-brain-refresh-missing-repo. brain check and sync say once which projects are not
on this machine; check sets aside an edge to an absent project's id, never a typo or an alias of the store's own node
(check --all stays strict); sync never rewrites a graph's view from a store that does not load, and still writes the
others; the links graph keeps the previous links of a repo whose checkout is not here, and says a repo whose main is
behind origin's. Run with the real research_graph engine."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import run_git
from research_graph.cli import main as research_graph
from test_links import CODED, CODED_EDGES, ENGINE, SCHEMA

from brain import cli, graph, links, partial

HOME_NODES = ("- {id: wi-a, type: WorkItem, status: todo, title: Home step}\n"
              "- {id: ms-home, type: Milestone, status: pending, title: Home milestone}\n")


def _home(tmp_path, monkeypatch, edges: str, *, other: bool = True):
    """Project home (its store at home/notes/graph, its board written), and, with ``other``, project other registered
    with a root that is not on this machine."""
    root = tmp_path / "home"
    store = root / "notes" / "graph"
    assert research_graph(["--store", str(store), "--repo-root", str(root), "init", "--owner", "Ada"]) == 0
    (store / "nodes" / "work.yaml").write_text(HOME_NODES, encoding="utf-8")
    (store / "edges" / "work.yaml").write_text(edges, encoding="utf-8")
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir(exist_ok=True)
    reg.write_text(f"home:\n  root: {root.as_posix()}\n"
                   + (f"other:\n  root: {(tmp_path / 'other').as_posix()}\n" if other else ""), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return root, store


def _board(root, store) -> str:
    """The board as main holds it: written while the store loaded (its edge to the other project's id then held by
    a store of this machine), the text sync must not overwrite."""
    edges = (store / "edges" / "work.yaml").read_text(encoding="utf-8")
    (store / "edges" / "work.yaml").write_text("- {from: wi-a, to: ms-home, type: part_of}\n", encoding="utf-8")
    assert research_graph(["--store", str(store), "--repo-root", str(root), "kanban", "--write"]) == 0
    (store / "edges" / "work.yaml").write_text(edges, encoding="utf-8")
    board = (root / "notes" / "kanban_graph.md").read_text(encoding="utf-8")
    assert "GENERATED" in board
    return board


TO_OTHER = "- {from: wi-a, to: wi-other-step, type: depends_on}\n- {from: wi-a, to: ms-home, type: part_of}\n"


def test_check_says_an_edge_to_an_absent_projects_id_is_not_on_this_machine(tmp_path, monkeypatch, capsys):
    _home(tmp_path, monkeypatch, TO_OTHER)
    assert cli.main(["--project", "home", "check"]) == 0
    out = capsys.readouterr().out
    assert out.count("not on this machine: 1 project(s) of the registry, other (") == 1   # said once
    assert ("not on this machine: 1 edge(s) name 1 id(s) of the project(s) not on this machine (other: wi-other-step), "
            "set aside, not counted as errors") in out
    assert "graph-check OK" in out
    # every other check of the store still runs: a real error is still one
    with (tmp_path / "home" / "notes" / "graph" / "edges" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {from: wi-a, to: ms-home, type: no_such_type}\n")
    assert cli.main(["--project", "home", "check"]) == 1
    assert "unknown type 'no_such_type'" in capsys.readouterr().err


TYPO = TO_OTHER + "- {from: wi-a, to: wi-typo-step, type: depends_on}\n"   # an id that bears no absent project


def test_check_still_refuses_a_typo_while_a_project_is_absent(tmp_path, monkeypatch, capsys):
    _home(tmp_path, monkeypatch, TYPO)
    assert cli.main(["--project", "home", "check"]) == 1
    cap = capsys.readouterr()
    assert "name 1 id(s) of the project(s) not on this machine (other: wi-other-step), set aside" in cap.out
    assert "unknown target 'wi-typo-step'" in cap.err and "unknown target 'wi-other-step'" not in cap.err


def test_check_still_refuses_an_alias_of_the_stores_own_node(tmp_path, monkeypatch, capsys):
    root, store = _home(tmp_path, monkeypatch, "- {from: wi-a, to: wi-other-old, type: part_of}\n")
    # ms-home answers to wi-other-old: research_graph's error goes on with its hint, and that id bears « other »
    (store / "nodes" / "work.yaml").write_text(HOME_NODES.replace("title: Home milestone}",
                                                                  "title: Home milestone, props: {aliases: "
                                                                  "[wi-other-old]}}"), encoding="utf-8")
    assert cli.main(["--project", "home", "check"]) == 1
    cap = capsys.readouterr()
    assert "unknown target 'wi-other-old' (an alias of 'ms-home'" in cap.err
    assert "set aside" not in cap.out
    rep = partial.load(None, store)
    assert rep.unknown == [] and not rep.only_absent   # never read as an absent project's id
    # a store error, not an absent project's id: synced as before, and research_graph's run of it fails
    assert cli.main(["--project", "home", "sync", "--offline"]) == 1
    assert "its graph does not load" not in capsys.readouterr().out


def test_a_typo_of_a_present_project_that_holds_an_absent_ones_name_still_fails(tmp_path, monkeypatch, capsys):
    root, store = _home(tmp_path, monkeypatch, TO_OTHER.replace("wi-other-step", "wi-lab-tools-tpyo"))
    (tmp_path / "lab-tools").mkdir()
    reg = tmp_path / "brain" / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8").replace("other:", "lab:")
                   + f"lab-tools:\n  root: {(tmp_path / 'lab-tools').as_posix()}\n", encoding="utf-8")
    assert partial.load(None, store).owners == {}   # lab is absent, but the id is lab-tools', which is here
    assert cli.main(["--project", "home", "check"]) == 1
    cap = capsys.readouterr()
    assert "unknown target 'wi-lab-tools-tpyo'" in cap.err and "set aside" not in cap.out


def test_bearer_reads_an_absent_projects_name_in_an_id():
    gone = ["data-studio", "lab", "atlas"]
    assert partial.bearer("wi-lab-datastudio-packaging", ["data-studio"]) == "data-studio"
    assert partial.bearer("wi-data-studio-x", gone) == "data-studio"
    assert partial.bearer("wi-lab-settings-app", gone) == "lab"
    assert partial.bearer("les-atlas_2", gone) == "atlas"
    assert partial.bearer("wi-datastudios", gone) == ""   # a whole segment, never a part of one
    assert partial.bearer("wi-home-typo", gone) == "" and partial.bearer("wi-x", []) == ""
    # a present project's name that spans more of the id over the absent one's wins
    assert partial.bearer("wi-lab-tools-tpyo", ["lab"], ["lab-tools"]) == ""
    assert partial.bearer("wi-lab-tools-tpyo", ["lab"]) == "lab"
    assert partial.bearer("wi-labtools-lab-x", ["lab"], ["lab-tools"]) == "lab"   # its own segment, elsewhere
    assert partial.bearer("wi-home-datastudio-x", ["data-studio"], ["home"]) == "data-studio"


def test_the_registry_check_sets_aside_only_an_absent_projects_ends(tmp_path, monkeypatch, capsys):
    from brain import projects
    from brain.commands import _stores
    _home(tmp_path, monkeypatch, TYPO)
    assert _stores._cross_store(list(projects.load(None).values()), False) == []
    out = capsys.readouterr().out
    assert ("not on this machine: 1 cross-store edge(s) name an id of the project(s) not on this machine, set aside "
            "(e.g. home:notes/graph: wi-a -> wi-other-step") in out
    assert "warning: edge home:notes/graph: wi-a -> wi-typo-step: wi-typo-step is in no store" in out
    assert len(_stores._cross_store(list(projects.load(None).values()), True)) == 2   # --all: both errors


def test_check_all_stays_strict_on_the_mergers_machine(tmp_path, monkeypatch, capsys):
    _home(tmp_path, monkeypatch, TO_OTHER)
    assert cli.main(["check", "--all"]) == 1
    cap = capsys.readouterr()
    assert "error: edge home:notes/graph: wi-a -> wi-other-step: wi-other-step is in no store" in cap.out
    assert "set aside" not in cap.out and "unknown target 'wi-other-step'" in cap.err


def test_with_every_project_here_an_edge_to_no_store_is_refused_as_before(tmp_path, monkeypatch, capsys):
    _home(tmp_path, monkeypatch, TO_OTHER, other=False)
    assert cli.main(["--project", "home", "check"]) == 1
    cap = capsys.readouterr()
    assert "not on this machine" not in cap.out and "unknown target 'wi-other-step'" in cap.err


def test_sync_leaves_the_views_of_a_store_that_does_not_load_for_an_absent_project(tmp_path, monkeypatch, capsys):
    root, store = _home(tmp_path, monkeypatch, TO_OTHER)
    board = _board(root, store)
    assert cli.main(["--project", "home", "sync", "--offline"]) == 0   # not a failure: the store is not wrong here
    out = capsys.readouterr().out
    assert ("notes/graph: its graph does not load here: 1 edge(s) name 1 id(s) of the project(s) not on this machine "
            "(other: wi-other-step): its views are left as they are, not a failure") in out
    assert "kanban --write" not in out
    assert (root / "notes" / "kanban_graph.md").read_text(encoding="utf-8") == board   # never « not derived »


def test_sync_still_writes_the_views_that_do_not_read_the_graph(tmp_path, monkeypatch, capsys):
    from brain.commands import _stores
    root, store = _home(tmp_path, monkeypatch, TO_OTHER)
    board = _board(root, store)
    kept = []
    monkeypatch.setattr(_stores.render, "keep_current",
                        lambda r, name, fix: kept.append((name, fix)) or ["AGENTS.md written"])
    assert cli.main(["--project", "home", "sync", "--offline"]) == 0
    assert kept == [("home", True)] and "AGENTS.md written" in capsys.readouterr().out   # the render's step ran
    assert (root / "notes" / "kanban_graph.md").read_text(encoding="utf-8") == board   # the graph's view held


def test_sync_fails_on_a_typo_while_a_project_is_absent(tmp_path, monkeypatch, capsys):
    root, store = _home(tmp_path, monkeypatch, TYPO)
    board = _board(root, store)
    assert cli.main(["--project", "home", "sync", "--offline"]) == 1
    assert "notes/graph: its graph does not load (2 error(s):" in capsys.readouterr().out
    assert (root / "notes" / "kanban_graph.md").read_text(encoding="utf-8") == board


def test_sync_leaves_the_views_of_a_store_that_does_not_load_and_fails(tmp_path, monkeypatch, capsys):
    root, store = _home(tmp_path, monkeypatch, TO_OTHER, other=False)   # every project here: the edge is wrong
    board = _board(root, store)
    assert cli.main(["--project", "home", "sync", "--offline"]) == 1
    out = capsys.readouterr().out
    assert "notes/graph: its graph does not load (1 error(s): edge wi-a->wi-other-step: unknown target" in out
    assert (root / "notes" / "kanban_graph.md").read_text(encoding="utf-8") == board
    # once the store loads, its views are written again
    (root / "notes" / "graph" / "edges" / "work.yaml").write_text("- {from: wi-a, to: ms-home, type: part_of}\n",
                                                                   encoding="utf-8")
    (root / "notes" / "kanban_graph.md").write_text(board.replace("Home step", "Old title"), encoding="utf-8")
    assert cli.main(["--project", "home", "sync", "--offline"]) == 0
    assert (root / "notes" / "kanban_graph.md").read_text(encoding="utf-8") == board


def _demo(tmp_path, monkeypatch, make_repo):
    """Project demo whose store's CodeRef names the repo engine (../engine), engine cloned from an upstream."""
    schema = SCHEMA.replace("[specified_by,", "[implemented_by, specified_by,")   # a store that loads
    demo = make_repo("demo", {"notes/graph/schema.yaml": schema, "notes/graph/nodes/work.yaml": CODED,
                              "notes/graph/edges.yaml": CODED_EDGES, "README.md": "# demo\n\nAbout wi-b.\n"})
    upstream = make_repo("upstream", ENGINE)
    subprocess.run(["git", "clone", "-q", str(upstream), str(tmp_path / "engine")], check=True, capture_output=True,
                   timeout=60)
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"demo: {{root: {demo.as_posix()}, repos: [., ../engine]}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setattr(graph, "research_graph", lambda root, store, *a: 0)
    return demo, upstream


def _generated(demo):
    return tuple((f.read_text(encoding="utf-8")) for f in links.files(demo / "notes" / "graph"))


def test_refresh_keeps_a_missing_repos_previous_links_and_says_so(tmp_path, monkeypatch, make_repo, capsys):
    demo, _ = _demo(tmp_path, monkeypatch, make_repo)
    assert cli.main(["--project", "demo", "sync", "--offline"]) == 0
    before = _generated(demo)
    assert "test:engine:tests/test_core.py" in before[0] and "test:engine:tests/test_core.py" in before[1]
    capsys.readouterr()
    shutil.move(str(tmp_path / "engine"), str(tmp_path / "engine.elsewhere"))   # a machine without ../engine
    assert cli.main(["--project", "demo", "sync", "--offline"]) == 0
    out = capsys.readouterr().out
    assert "; not on this machine: engine, its previous links kept (" in out
    assert _generated(demo) == before   # nothing of engine's dropped
    capsys.readouterr()
    assert cli.main(["--project", "demo", "check"]) == 0
    assert "_generated_links.yaml is stale" not in capsys.readouterr().out   # check derives the same
    assert cli.main(["--project", "demo", "projects", "--absent"]) == 0
    assert "clone    ../engine (repo engine of project demo: not on this machine)" in capsys.readouterr().out


def test_keep_previous_drops_an_edge_whose_other_end_is_gone():
    previous = ([{"id": "test:engine:t.py", "type": "Test"}, {"id": "doc:demo:README.md", "type": "Doc"}],
                [{"from": "feat-run", "to": "test:engine:t.py", "type": "tested_by"},
                 {"from": "feat-gone", "to": "test:engine:t.py", "type": "tested_by"},
                 {"from": "feat-run", "to": "doc:demo:README.md", "type": "documented_in"}])
    nodes, edges = partial.keep_previous(previous, ["engine"], {"doc:demo:README.md"}, {"feat-run"})
    assert [n["id"] for n in nodes] == ["test:engine:t.py"]   # the present repo's are derived, not kept
    assert edges == [{"from": "feat-run", "to": "test:engine:t.py", "type": "tested_by"}]


def test_a_repo_behind_origins_main_is_said(tmp_path, monkeypatch, make_repo, capsys):
    demo, upstream = _demo(tmp_path, monkeypatch, make_repo)
    make_repo.commit(upstream, {"tests/test_late.py": "from eng.core import run\n\n\ndef test_late():\n    run()\n"})
    run_git(tmp_path / "engine", "fetch", "-q")   # fetched, not pulled: its main is one commit behind origin's
    assert cli.main(["--project", "demo", "sync", "--offline"]) == 0
    assert ("; engine: its main here is 1 commit(s) behind origin/main: its links are derived from it and may drop "
            "what main holds since (git pull in engine, then brain sync)") in capsys.readouterr().out
    assert "test:engine:tests/test_late.py" not in _generated(demo)[0]   # its checkout, where check reads anchors
    run_git(tmp_path / "engine", "merge", "-q", "--ff-only", "origin/main")   # pulled: derived again, nothing said
    assert cli.main(["--project", "demo", "sync", "--offline"]) == 0
    assert "behind" not in capsys.readouterr().out
    assert "test:engine:tests/test_late.py" in _generated(demo)[0]


def test_projects_absent_lists_the_roots_not_here(tmp_path, monkeypatch, capsys):
    _home(tmp_path, monkeypatch, TO_OTHER)
    capsys.readouterr()
    assert cli.main(["projects", "--absent", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)["absent"]
    assert [(a["project"], a["kind"], a["shown"]) for a in got] == [("other", "root", "../other")]
    _home_only = tmp_path / "brain" / "projects.yaml"
    _home_only.write_text(f"home:\n  root: {(tmp_path / 'home').as_posix()}\n", encoding="utf-8")
    assert cli.main(["projects", "--absent"]) == 0
    assert "every project's root and repo of the registry is on this machine" in capsys.readouterr().out
    assert partial.summary(None) == ""


INSTALLER = Path(cli.__file__).parents[2] / "installer" / "install.ps1"
PWSH = shutil.which("pwsh") or shutil.which("powershell.exe")


@pytest.mark.skipif(not PWSH, reason="no PowerShell to run install.ps1")
@pytest.mark.parametrize("python", ["venv", "none"])
def test_the_installers_plan_lists_the_clones_this_machine_lacks(tmp_path, monkeypatch, python):
    _home(tmp_path, monkeypatch, TO_OTHER)
    brain = tmp_path / "brain"
    (brain / "projects.yaml").write_text(f"home:\n  root: {(tmp_path / 'home').as_posix()}\nother:\n  root: ../other\n",
                                         encoding="utf-8")
    text = INSTALLER.read_text(encoding="utf-8-sig")
    block = text[text.index("# --- the clones step"):text.index("# --- end of the clones step")] + "Show-Clones\n"
    exe = Path(sys.executable) if python == "venv" else tmp_path / "absent"
    script = tmp_path / "clones.ps1"
    script.write_text(f"$ErrorActionPreference = 'Stop'\n$repo = '{brain}'\n$venv_python = '{exe}'\n" + block,
                      encoding="utf-8")
    monkeypatch.delenv("BRAIN_PROJECTS")   # the registry of --root, as the installer reads it
    res = subprocess.run([PWSH, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                         capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr
    if python == "none":
        assert "once the command is installed (-Apply)" in res.stdout
    else:
        assert "clone    ../other (project other's root: not on this machine)" in res.stdout, res.stdout


@pytest.mark.skipif(not PWSH or sys.platform == "win32", reason="a POSIX shell script stands for the command")
@pytest.mark.parametrize(("code", "said", "shown"), [
    (2, "brain: error: unrecognized arguments: --absent", "has no projects --absent yet (an older engine)"),
    (1, "error: projects.yaml: not a mapping", "clones   brain projects --absent failed (exit 1), the clones not listed:"),
])
def test_the_installers_clones_step_tells_an_older_engine_from_a_failure(tmp_path, code, said, shown):
    fake = tmp_path / "python"
    fake.write_text(f"#!/bin/sh\necho '{said}' >&2\nexit {code}\n", encoding="utf-8")
    fake.chmod(0o755)
    text = INSTALLER.read_text(encoding="utf-8-sig")
    block = text[text.index("# --- the clones step"):text.index("# --- end of the clones step")] + "Show-Clones\n"
    script = tmp_path / "clones.ps1"
    script.write_text(f"$ErrorActionPreference = 'Stop'\n$repo = '{tmp_path}'\n$venv_python = '{fake}'\n" + block,
                      encoding="utf-8")
    res = subprocess.run([PWSH, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                         capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr   # never an install failure
    assert shown in res.stdout, res.stdout
    assert (said in res.stdout) == (code != 2)   # a failure shows the command's output
