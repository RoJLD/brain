"""wi-brain-wave-plan-merged: brain wave plan and brain next count an item whose PR merged (not closed yet) as done,
with brain wave close-merged's mapping (brain.closemerged.overlay: the PRs merged since the last tag, by the changelog
fragment they add or an item id in their title, git only): out of the lots, the rounds and the quick-win slot, a
satisfied prerequisite, listed apart in the plan's head; --include-merged keeps them in the lots, --no-merged reads
no PR. A repo that cannot be read (not a repo, git missing, git hanging) maps nothing: its items stay open, said.
Fixtures only: a repo built here, the tests' Ada."""

import json
import os
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from conftest import GIT_ENV, git_init, run_git
from test_wave_plan import EDGES, NODES, SCHEMA

from brain import cli, closemerged, config, governor, graph, lots, quota, typologies, waves
from brain.commands import next as next_cmd
from brain.commands import wave as wave_cmd

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not available")


@pytest.fixture
def root(tmp_path, monkeypatch):
    store = tmp_path / "root" / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES, encoding="utf-8", newline="\n")
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 40.0, "available_gb": 30.0})
    monkeypatch.setattr(quota, "load_status", lambda: {})
    return tmp_path / "root"


def _commit(repo, files: dict, message: str, day: str) -> None:
    for path, text in files.items():
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    run_git(repo, "add", "-A")
    env = dict(os.environ, **GIT_ENV, GIT_AUTHOR_DATE=f"{day}T10:00:00", GIT_COMMITTER_DATE=f"{day}T10:00:00")
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", message], check=True, env=env, timeout=60)


def _pr(repo, n: int, title: str, files: dict, day: str) -> None:
    """A PR merged as GitHub merges one: a merge commit whose body's first line is the PR's title."""
    run_git(repo, "checkout", "-q", "-b", f"pr{n}", "main")
    _commit(repo, files, title, day)
    run_git(repo, "checkout", "-q", "main")
    env = dict(os.environ, **GIT_ENV, GIT_AUTHOR_DATE=f"{day}T12:00:00", GIT_COMMITTER_DATE=f"{day}T12:00:00")
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-ff", "-m",
                    f"Merge pull request #{n} from demo/pr{n}\n\n{title}", f"pr{n}"], check=True, env=env, timeout=60)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = git_init(tmp_path / "engine")
    _commit(repo, {"README.md": "engine\n", "changes/wi-lots.md": "section: Added\n\n- before the tag\n"}, "base",
            "2030-01-01")
    run_git(repo, "tag", "v1.0.0")
    _pr(repo, 1, "The views", {"changes/wi-views.md": "section: Added\n\n- views\n"}, "2030-01-03")
    _pr(repo, 2, "Fix wi-outside", {"src/other.py": "x = 1\n"}, "2030-01-04")
    _pr(repo, 3, "The lots' fragment reworded", {"changes/wi-lots.md": "section: Added\n\n- reworded\n"},
        "2030-01-05")   # a fragment modified, not added: it maps nothing
    return repo


def _plan(root, repos, **kw):
    return lots.plan(root / "notes" / "graph", root, wave="1.1.0", repos=repos, **kw)


def test_a_merged_item_leaves_the_lots_and_satisfies_what_waits_on_it(root, engine):
    wp = _plan(root, [("engine", engine)])
    assert "wi-views" not in wp.units and "wi-lots" in wp.units   # wi-lots' fragment came before the tag
    assert wp.units["wi-views-more"].after == []   # its prerequisite merged: satisfied
    assert wp.units["wi-blank"].outside == []      # wi-outside, merged outside the wave: satisfied too
    assert wp.merged["items"] == {"wi-views": ["engine #1"]}
    assert wp.merged["outside"] == {"wi-outside": ["engine #2"]}
    assert wp.merged["counted"] == "done" and wp.merged["ranges"]["engine"].startswith("v1.0.0 (2030-01-01)..")
    assert all("wi-views" not in lot.items for lot in wp.lots)
    text = "\n".join(lots.render(wp))
    assert ("Merged, to close (1): wi-views (engine #1); out of the lots, counted done; "
            "brain wave close-merged 1.1.0 --write") in text
    assert "merged outside the wave, satisfied as prerequisites (1): wi-outside" in text
    assert "  a title alone names, close-merged leaves open (1): wi-outside" in text and wp.merged["titled"] == ["wi-outside"]   # close-merged does not close it
    assert wp.as_dict()["merged"]["items"] == {"wi-views": ["engine #1"]}
    assert ", 1 merged to close apart; round 1:" in lots.summary(wp)[0]


def test_without_repos_the_plan_is_as_before(root, engine):
    wp = _plan(root, None)
    assert "wi-views" in wp.units and wp.units["wi-views-more"].after == ["wi-views"] and wp.merged == {}
    assert not any(line.startswith("Merged, to close") for line in lots.render(wp))


def test_include_merged_keeps_them_in_the_lots_said_merged(root, engine):
    wp = _plan(root, [("engine", engine)], include_merged=True)
    assert wp.units["wi-views"].merged == ["engine #1"] and wp.units["wi-views-more"].after == ["wi-views"]
    assert wp.units["wi-blank"].outside == ["wi-outside"]
    text = "\n".join(lots.render(wp))
    assert "wi-views [P2, merged: engine #1] -> wi-views-more [P3, after wi-views]" in text
    assert "still in the lots (--include-merged)" in text and "merged outside the wave, counted open (1)" in text
    assert "merged to close apart" not in lots.summary(wp)[0]


@pytest.mark.parametrize("fault", ["not a repo", "git missing", "git hangs"])
def test_a_repo_that_cannot_be_read_leaves_its_items_open_and_says_so(root, engine, tmp_path, monkeypatch, fault):
    repo = engine
    if fault == "not a repo":
        repo = tmp_path / "plain"
        repo.mkdir()
    else:
        exc = FileNotFoundError("git") if fault == "git missing" else subprocess.TimeoutExpired("git", 120)

        def boom(*a, **kw):
            raise exc
        monkeypatch.setattr(closemerged.subprocess, "run", boom)
    wp = _plan(root, [("engine", repo)])
    assert "wi-views" in wp.units and wp.merged["items"] == {} and "engine" in wp.merged["skipped"]
    assert any(line.startswith("  merged PRs not read in engine: ") and line.endswith("(its items stay open)")
               for line in lots.render(wp))


def test_no_tag_before_the_release_reads_nothing(root, engine):
    run_git(engine, "tag", "-d", "v1.0.0")
    wp = _plan(root, [("engine", engine)])
    assert "wi-views" in wp.units and "no release tag before 1.1.0" in wp.merged["skipped"]["engine"]


@pytest.fixture
def registry(engine, monkeypatch):
    """The project's repos, as brain.projects names them: the engine built here."""
    repos = [SimpleNamespace(name="engine", path=engine)]
    monkeypatch.setattr(wave_cmd, "_project_repos", lambda args, root: repos)
    monkeypatch.setattr(next_cmd, "_repos", lambda args, root, pl, errors: repos)
    return repos


def test_the_command_reads_the_project_repos_and_its_flags(root, registry, capsys):
    base = ["--root", str(root), "wave", "plan", "1.1.0"]
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert out.startswith("Wave 1.1.0 (wave-1.1.0): 7 open item(s) in ")   # 8 open, one merged
    assert "Merged, to close (1): wi-views (engine #1)" in out
    assert cli.main(base + ["--include-merged"]) == 0
    assert "wi-views [P2, merged: engine #1]" in capsys.readouterr().out
    assert cli.main(base + ["--no-merged"]) == 0
    out = capsys.readouterr().out
    assert "Merged, to close" not in out and "8 open item(s)" in out
    assert cli.main(base + ["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["merged"]["items"] == {"wi-views": ["engine #1"]}
    with pytest.raises(SystemExit):
        cli.main(base + ["--include-merged", "--no-merged"])


def test_next_counts_the_merged_items_done(root, registry, capsys):
    assert cli.main(["--root", str(root), "next"]) == 0
    out = capsys.readouterr().out
    assert ("  merged, to close (1), counted done: wi-views (brain wave close-merged 1.1.0 --write)") in out
    assert "wi-views [" not in out   # neither startable nor open any more
    assert "1 merged to close apart" in out
    assert cli.main(["--root", str(root), "next", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["merged"]["items"] == {"wi-views": ["engine #1"]} and data["lots"]["merged"]["counted"] == "done"
    assert data["errors"] == []


def _hold_work(root, debt_wave: str = "wave-1.1.0") -> None:
    """Three items a merge does not finish: one kept doing for a step after the pin (props.left), one waiting on a
    gesture (props.external_blocker), the repo's standing debt item (props.audit_repo), in ``debt_wave``."""
    store = root / "notes" / "graph"
    text = NODES.replace('{id: wi-cli-help, type: WorkItem, status: todo, title: "A help text in cli.py", '
                         'props: {priority: P2}}',
                         '{id: wi-cli-help, type: WorkItem, status: doing, title: "A help text in cli.py", '
                         'props: {priority: P2, left: "after the pin: the install"}}')
    text = text.replace('{id: wi-blank, type: WorkItem, status: todo, title: "Something with no file named"}',
                        '{id: wi-blank, type: WorkItem, status: todo, title: "Something with no file named", '
                        'props: {external_blocker: "the owner signs the tag"}}')
    assert text.count("left: ") == 1 and text.count("external_blocker") == 1
    text += '- {id: wi-debt, type: WorkItem, status: doing, title: "The debt batch", props: {audit_repo: engine}}\n'
    (store / "nodes" / "work.yaml").write_text(text, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES + f"- {{from: wi-debt, to: {debt_wave}, type: part_of}}\n",
                                               encoding="utf-8", newline="\n")


def test_a_merged_item_that_still_holds_work_stays_open(root, engine, registry, capsys):
    _hold_work(root)
    _pr(engine, 4, "wi-cli-help: the help text", {"changes/wi-cli-help.md": "section: Added\n\n- help\n"},
        "2030-01-06")
    _pr(engine, 5, "wi-blank: the part before the gesture", {"src/blank.py": "x = 1\n"}, "2030-01-07")
    _pr(engine, 6, "wi-debt: batch 1", {"changes/wi-debt-1.md": "section: Changes\n\n- debt\n"}, "2030-01-08")
    wp = _plan(root, [("engine", engine)])
    assert {"wi-cli-help", "wi-blank", "wi-debt"} <= set(wp.units)   # open, in the lots
    assert wp.merged["items"] == {"wi-views": ["engine #1"]}
    assert wp.merged["kept"] == {"wi-cli-help": "left: after the pin: the install",
                                 "wi-blank": "waits on: the owner signs the tag",
                                 "wi-debt": "standing: no merge closes it"}
    text = "\n".join(lots.render(wp))
    assert "  merged, work left, kept open (3): wi-cli-help (left: after the pin: the install), " in text
    assert "out of the lots, counted done; brain wave close-merged 1.1.0 --write" in text   # it leaves the kept open
    assert "wi-blank" in text and "kept ones too" not in text
    assert cli.main(["--root", str(root), "next"]) == 0
    out = capsys.readouterr().out
    assert "  merged, work left, kept open (3): wi-cli-help, wi-blank, wi-debt" in out
    assert "nothing open" not in out
    assert cli.main(["--root", str(root), "next", "--json"]) == 0
    assert set(json.loads(capsys.readouterr().out)["merged"]["kept"]) == {"wi-cli-help", "wi-blank", "wi-debt"}


def test_a_standing_batch_merged_does_not_count_the_next_waves_one_done(root, engine, registry, capsys):
    """The next wave's standing item a merged batch maps stays open, listed apart, and close-merged leaves it open too
    (one test for both, closemerged.kept_open): the advice is its --write."""
    _hold_work(root, debt_wave="wave-1.2.0")
    _pr(engine, 4, "wi-debt: batch 1", {"changes/wi-debt-1.md": "section: Changes\n\n- debt\n"}, "2030-01-06")
    said, found = lots.merged_of(waves.load(root / "notes" / "graph", root), "wave-1.1.0", [("engine", engine)])
    assert "wi-debt" not in found and "wi-debt" not in said["outside"] and said["kept"] == {}
    assert said["kept_outside"] == {"wi-debt": "standing: no merge closes it"}
    cm = closemerged.plan(root / "notes" / "graph", [("engine", engine)], "1.1.0", root=root)
    assert "wi-debt" not in cm.to_close and cm.kept == {"wi-debt": "standing: no merge closes it"}
    text = "\n".join(lots.render(_plan(root, [("engine", engine)])))
    assert "counted done; brain wave close-merged 1.1.0 --write" in text
    assert "  merged, work left, kept open outside the wave (1): wi-debt (standing: no merge closes it)" in text
    assert "  merged, work left, kept open (" not in text
    assert cli.main(["--root", str(root), "next"]) == 0
    out = capsys.readouterr().out
    assert "wi-views (brain wave close-merged 1.1.0 --write)" in out
    assert "  merged, work left, kept open outside the wave (1): wi-debt" in out


def _own_life(root, monkeypatch, kinds: str = "") -> None:
    """wi-views, a prerequisite of wi-views-more, made a life item: by its own typology, or its project's
    (``kinds``, the registry's lifecycle.typologies)."""
    store = root / "notes" / "graph"
    if kinds:
        (root / "projects.yaml").write_text(f"demo:\n  root: .\n  lifecycle: {{typologies: [{kinds}]}}\n",
                                            encoding="utf-8")
        monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
        monkeypatch.delenv("BRAIN_CONFIG", raising=False)
    else:
        graph.set_item(store, "wi-views", ["typology=career"])


@pytest.mark.parametrize("kinds", ["", "life"])
def test_a_merged_life_item_is_left_open_to_its_owner(root, engine, registry, monkeypatch, capsys, kinds):
    """A pull request does not close an item that takes the owner's clause (its own typology, or its project's): the
    plan and brain next keep it open, its dependents waiting, as close-merged does; the closing advice stays
    close-merged's, which leaves it open too."""
    _own_life(root, monkeypatch, kinds)
    base = ["--root", str(root)]
    assert cli.main(base + ["wave", "plan", "1.1.0", "--json"]) == 0
    merged = json.loads(capsys.readouterr().out)["merged"]
    assert "wi-views" not in merged["items"] and merged["kept"] == {}
    assert "brain item close wi-views --evidence owner" in merged["owner"]["wi-views"]
    assert cli.main(base + ["wave", "plan", "1.1.0"]) == 0
    text = capsys.readouterr().out
    assert "  merged, left to its owner, open: wi-views: its life clause" in text and "after wi-views" in text
    assert cli.main(base + ["next"]) == 0
    out = capsys.readouterr().out
    assert "  merged, left to their owner, open (" in out and "wi-views [" in out
    assert cli.main(base + ["wave", "close-merged", "1.1.0", "--repo-dir", str(engine), "--json"]) == 0
    assert set(json.loads(capsys.readouterr().out)["owner"]) == set(merged["owner"])   # the views and the writer agree


def test_an_owners_item_that_still_holds_work_does_not_change_the_closing_advice(root, engine):
    """close-merged leaves a life item to its owner whatever work it holds: it is said ``owner``, never ``kept``. A
    brain's own sub-profile of life counts, given its catalog."""
    graph.set_item(root / "notes" / "graph", "wi-outside", ["typology=health", "left=a call to make"])
    cfg = config.Config(None, root, {"v": 1, "typologies": {"health": {"en": "Health", "parent": "life"}}})
    wp = _plan(root, [("engine", engine)], kinds=typologies.Kinds(None, typologies.load(cfg)))
    assert set(wp.merged["owner"]) == {"wi-outside"} and wp.merged["kept_outside"] == {}
    assert wp.units["wi-blank"].outside == ["wi-outside"]   # a prerequisite outside the wave, still to meet
    text = "\n".join(lots.render(wp))
    assert "wi-views (engine #1); out of the lots, counted done; brain wave close-merged 1.1.0 --write" in text
    assert wp.merged["titled"] == []   # wi-views by its fragment; the owner's item is not one to close
    assert next_cmd._merged_line(wp.merged)[0].endswith("wi-views (brain wave close-merged 1.1.0 --write)")
    wp = _plan(root, [("engine", engine)])   # the engine's catalog alone: an unknown kind, kept for its work left
    assert wp.merged["owner"] == {} and set(wp.merged["kept_outside"]) == {"wi-outside"}


def test_the_commands_read_the_brains_own_catalog(root, engine, registry, monkeypatch, capsys):
    """A sub-profile of life that the brain's config.json declares is the owner's in brain wave plan and brain next."""
    graph.set_item(root / "notes" / "graph", "wi-views", ["typology=health"])
    (root / config.FILE).write_text(json.dumps({"v": 1, "typologies": {"health": {"en": "Health", "parent": "life"}}}),
                                    encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    for command in (["wave", "plan", "1.1.0", "--json"], ["next", "--json"]):
        assert cli.main(["--root", str(root), *command]) == 0
        assert set(json.loads(capsys.readouterr().out)["merged"]["owner"]) == {"wi-views"}


def test_a_projects_lifecycle_counts_for_its_own_stores_only(root, engine, registry, tmp_path, monkeypatch, capsys):
    """A life project that plans another project's store (--store) reads the items' own typologies, as close-merged."""
    life = tmp_path / "life"
    life.mkdir()
    (life / "projects.yaml").write_text("diary:\n  root: .\n  lifecycle: {typologies: [life]}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(life / "projects.yaml"))
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)
    base = ["--root", str(life), "--store", str(root / "notes" / "graph"), "wave"]
    assert cli.main(base + ["plan", "1.1.0", "--json"]) == 0
    merged = json.loads(capsys.readouterr().out)["merged"]
    assert merged["owner"] == {} and set(merged["items"]) == {"wi-views"}
    assert cli.main(base + ["close-merged", "1.1.0", "--repo-dir", str(engine), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["owner"] == {} and "wi-views" in said["close"]


def test_a_broken_catalog_is_said_without_a_traceback(root, registry, monkeypatch, capsys):
    def broken(cfg=None):
        raise typologies.CatalogError("typologies.yaml: not readable")
    monkeypatch.setattr(typologies, "load", broken)
    assert cli.main(["--root", str(root), "wave", "plan", "1.1.0"]) == 1
    assert "brain wave plan: typologies.yaml: not readable" in capsys.readouterr().err
    assert cli.main(["--root", str(root), "next"]) == 0   # a summary goes on: what merged counts open, said
    out, err = capsys.readouterr()
    assert "wi-views [" in out and "merged, to close" not in out
    said = "the merged items could not be read (typologies.yaml: not readable): they count open"
    assert f"brain next: {said}" in err
    assert cli.main(["--root", str(root), "next", "--json"]) == 0   # not read, told from nothing merged
    data = json.loads(capsys.readouterr().out)
    assert data["merged"] is None and data["errors"] == [said]
    # no pull request to read, no catalog: --no-merged, or a project with no repo
    assert cli.main(["--root", str(root), "wave", "plan", "1.1.0", "--no-merged"]) == 0
    registry.clear()
    for command in (["wave", "plan", "1.1.0"], ["wave", "propose"], ["next"]):
        assert cli.main(["--root", str(root), *command]) == 0
    assert "not readable" not in capsys.readouterr().err


def test_next_says_a_bad_repos_entry_in_its_errors(root, monkeypatch, capsys):
    """A malformed ``repos:`` of the registry: no merge is read, told from nothing merged, as brain next --all says."""
    (root / "projects.yaml").write_text("desk:\n  root: .\n  repos: [3]\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    why = "the merged items could not be read (project desk: repos[0]: a path, or a mapping with a path)"
    assert cli.main(["--root", str(root), "next", "--json"]) == 0
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["merged"] is None and data["errors"] == [f"{why}: they count open"]
    assert err.count("repos[0]") == 1 and f"brain next: {why}: they count open" in err
    assert cli.main(["--root", str(root), "next", "--all", "--json"]) == 0
    assert f"desk: {why}" in json.loads(capsys.readouterr().out)["errors"]
    work = root / "notes" / "graph" / "nodes" / "work.yaml"   # no wave pending: no merge to read, nothing to say
    work.write_text(work.read_text(encoding="utf-8").replace("status: pending", "status: reached"), encoding="utf-8")
    assert cli.main(["--root", str(root), "next", "--json"]) == 0
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["current"] is None and data["errors"] == [] and "repos[0]" not in err
    assert cli.main(["--root", str(root), "next", "--all", "--json"]) == 0
    assert not [e for e in json.loads(capsys.readouterr().out)["errors"] if "repos[0]" in e]


def test_next_reads_the_merges_of_the_registrys_repos(root, engine, tmp_path, monkeypatch, capsys):
    """The project's own ``repos:``, from a registry file: each one's merges are read, in the registry's order."""
    shutil.copytree(engine, tmp_path / "addon")
    (root / "projects.yaml").write_text("desk:\n  root: .\n  repos: [../engine, ../addon]\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    assert cli.main(["--root", str(root), "next", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["errors"] == [] and list(data["merged"]["ranges"]) == ["engine", "addon"]
    assert data["merged"]["items"] == {"wi-views": ["engine #1", "addon #1"]}


def test_a_repo_with_no_fragment_folder_maps_nothing_in_the_overlay(root, engine, tmp_path):
    """A planning repo names an item in the title of the PR that files it: the overlay reads none of its PRs;
    close-merged, a step someone reviews, still does."""
    planning = git_init(tmp_path / "planning")
    _commit(planning, {"notes/graph/nodes/work.yaml": "[]\n"}, "base", "2030-01-01")
    run_git(planning, "tag", "v1.0.0")
    _pr(planning, 7, "Idea wi-cli-fix (P1) filed", {"notes/ideas.md": "wi-cli-fix\n"}, "2030-01-03")
    wp = _plan(root, [("engine", engine), ("planning", planning)])
    assert "wi-cli-fix" in wp.units and wp.merged["items"] == {"wi-views": ["engine #1"]}
    assert wp.merged["skipped"]["planning"].startswith("no changelog fragment folder at ")
    assert "engine" in wp.merged["ranges"]
    cm = closemerged.plan(root / "notes" / "graph", [("planning", planning)], "1.1.0", root=root)
    assert cm.to_close == {} and [p.ref for p in cm.named["wi-cli-fix"]] == ["planning #7"]   # said, never closed
