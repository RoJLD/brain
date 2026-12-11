"""One run of the views writer is a fixed point (wi-brain-views-pr-refuses-stale-main): brain sync writes the links
graph from the docs, then rewrites docs (docs/reference/) the links graph reads; the derived views are written again
until the links graph stands still (brain.commands._stores.PASSES at most), so the writer's own check never calls
stale a file it wrote, and a second run changes nothing."""

import shutil
from pathlib import Path

from brain import cli, links, views
from conftest import git_init, run_git

FIXTURE = Path(__file__).parent / "fixtures" / "reference"
K1 = "docs/reference/modules/K1.md"
NODES = "notes/graph/nodes/_generated_links.yaml"


def _brain(tmp_path, monkeypatch):
    """The reference fixture as a git brain on main, its schema with the Doc type (the links graph applies), opted in
    to docs/reference/, its views written and committed."""
    root = tmp_path / "lab"
    git_init(root)
    shutil.copytree(FIXTURE, root, dirs_exist_ok=True)
    shutil.rmtree(root / "records")   # its DDRs predate the record schema: brain check would fail on them alone
    schema = root / "notes" / "graph" / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace("Rule, DDR]", "Rule, DDR, Doc]"), encoding="utf-8")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"lab:\n  root: {root.as_posix()}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.chdir(root)
    (root / "docs" / "reference").mkdir(parents=True)
    assert cli.main(["reference", "--write"]) == 0
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "the fixture")
    assert cli.main(["sync", "--offline"]) == 0
    run_git(root, "add", "-A")
    run_git(root, "commit", "-q", "-m", "lab")
    return root


def _close_pour(root) -> None:
    """A merged PR: wi-pour done, so K1's page says « Items: 2 done, 0 open », a heading the links graph cites."""
    work = root / "notes" / "graph" / "nodes" / "work.yaml"
    work.write_text(work.read_text(encoding="utf-8").replace(
        "{id: wi-pour, type: WorkItem, status: todo", "{id: wi-pour, type: WorkItem, status: done"), encoding="utf-8")
    run_git(root, "commit", "-q", "-am", "wi-pour done")


def test_one_pass_is_not_enough_here_and_the_cap_says_what_still_moves(tmp_path, monkeypatch, capsys):
    """With one pass, as the writer was before: the links graph still cites K1's old heading, the warning names it
    and the writer's strict check calls it stale."""
    from brain.commands import _stores
    root = _brain(tmp_path, monkeypatch)
    assert "items-1-done-1-open" in (root / NODES).read_text(encoding="utf-8")
    _close_pour(root)
    run_git(root, "checkout", "-q", "-b", "chore/views")
    monkeypatch.setattr(_stores, "PASSES", 1)
    capsys.readouterr()
    assert cli.main(["views", "--write", "--offline"]) == 1
    out = capsys.readouterr().out
    assert "warning: derived views: no fixed point after 1 passes: nodes/_generated_links.yaml" in out
    assert f"error: {NODES} is stale on main" in out
    assert "items-1-done-1-open" in (root / NODES).read_text(encoding="utf-8")


def test_one_views_write_is_a_fixed_point_and_a_second_changes_nothing(tmp_path, monkeypatch, capsys):
    root = _brain(tmp_path, monkeypatch)
    _close_pour(root)
    run_git(root, "checkout", "-q", "-b", "chore/views")
    capsys.readouterr()
    assert cli.main(["views", "--write", "--offline"]) == 0   # its check finds nothing stale it wrote
    out = capsys.readouterr().out
    assert "is stale" not in out and "views: 0 project(s) failed" in out
    assert "## Items: 2 done, 0 open" in (root / K1).read_text(encoding="utf-8")
    nodes = (root / NODES).read_text(encoding="utf-8")
    assert "items-2-done-0-open" in nodes and "items-1-done-1-open" not in nodes
    assert "fixed point in 2 pass(es)" in out
    assert links.stale(root, root / "notes" / "graph", "lab") == []
    written = views.dirty(root)
    assert {K1, NODES} <= written
    before = {p: (root / p).read_bytes() for p in written}
    assert cli.main(["views", "--write", "--offline"]) == 0   # the second run
    out = capsys.readouterr().out
    assert "fixed point in 1 pass(es)" in out and "is stale" not in out
    assert views.dirty(root) == written and {p: (root / p).read_bytes() for p in written} == before


def _count_links_writes(monkeypatch) -> list[int]:
    calls = [0]
    real = links.write

    def counted(*a, **k):
        calls[0] += 1
        return real(*a, **k)
    monkeypatch.setattr(links, "write", counted)
    return calls


def test_a_sync_that_changes_no_doc_derives_the_links_graph_once(tmp_path, monkeypatch, capsys):
    """The loop costs nothing when no doc the links graph reads moved (review of RoJLD/brain#435): one derivation;
    a sync that rewrote K1's page derives it twice, the second pass the fixed point's proof."""
    root = _brain(tmp_path, monkeypatch)
    calls = _count_links_writes(monkeypatch)
    capsys.readouterr()
    assert cli.main(["sync", "--offline"]) == 0
    assert calls[0] == 1 and "derived views: a fixed point in 1 pass(es)" in capsys.readouterr().out
    _close_pour(root)
    assert cli.main(["sync", "--offline"]) == 0
    assert calls[0] == 3 and "derived views: a fixed point in 2 pass(es)" in capsys.readouterr().out
