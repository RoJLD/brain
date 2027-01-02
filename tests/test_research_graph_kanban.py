"""Generated kanban view of the work layer (`research_graph kanban`): frontier first, milestones with trigger,
progress and critical path, items by status with blockers and external blockers, never overwriting a
hand-written board, and a staleness advisory in `check`."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from research_graph.cli import main
from research_graph.kanban import (
    DEFAULT_OUT,
    MARKER,
    kanban_stale,
    render_kanban,
    write_kanban,
)
from research_graph.loader import load_store, read_foreign
from research_graph.roadmap import render_roadmap
from tests.two_stores import two_stores

STORE = Path(__file__).parent / "fixtures" / "layered_graph"


def _copy_store(tmp_path: Path) -> Path:
    dst = tmp_path / "store"
    shutil.copytree(STORE, dst)
    return dst


def _section(text: str, heading: str) -> list[str]:
    """Lines of a ``## heading`` section, up to the next ``## ``."""
    lines = text.splitlines()
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    return [ln for ln in lines[start:end] if ln]


def test_frontier_comes_first_and_names_milestones():
    text = render_kanban(load_store(STORE))
    assert text.startswith(MARKER) and text.splitlines()[0].endswith("then regenerate. -->")
    assert "7 work items: todo 5, blocked 1, done 1. Startable now: 1. Cannot proceed: 5." in text
    headings = [ln for ln in text.splitlines() if ln.startswith("## ")]
    assert headings == [
        "## Startable now",
        "## ms-1 — m1 [pending]",
        "## ms-sub — sub [pending]",
        "## No milestone",
    ]
    assert _section(text, "## Startable now") == [
        "- [ ] wi-a — a: needs done + validated spec (ms-sub)"
    ]


def test_milestone_sections_show_trigger_progress_critical_path_and_blockers():
    text = render_kanban(load_store(STORE))
    assert _section(text, "## ms-1 — m1 [pending]") == [
        "Trigger: t",
        "Items: 4 (done 1, todo 3). Critical path: wi-a → wi-b → wi-c.",
        "Sub-milestones: ms-sub [pending].",
        "- [ ] wi-c — c: needs b  ← blocked by wi-b [todo]",
        "- [x] wi-done — done",
    ]
    assert _section(text, "## ms-sub — sub [pending]") == [
        "Items: 2 (todo 2). Critical path: wi-a → wi-b.",
        "Part of: ms-1.",
        "- [ ] wi-a — a: needs done + validated spec  ← startable",
        "- [ ] wi-b — b: needs a  ← blocked by wi-a [todo]",
    ]
    assert _section(text, "## No milestone") == [
        "- [ ] wi-d — d: needs draft spec  ← blocked by spec-draft [proposed]",
        "- [ ] wi-gated — gated by an open verdict  ← blocked by v-open [open]",
        "- [ ] wi-ext — external blocker  ← external blocker",
    ]


def test_status_order_external_reason_doing_and_dropped(tmp_path):
    store = _copy_store(tmp_path)
    (store / "nodes" / "more.yaml").write_text(
        "- {id: wi-doing, type: WorkItem, status: doing, title: in progress}\n"
        "- {id: wi-drop, type: WorkItem, status: dropped, title: abandoned}\n"
        "- {id: wi-wait, type: WorkItem, status: blocked, title: waits,"
        " props: {external_blocker: 'keys are Ada''s step'}}\n",
        encoding="utf-8",
    )
    (store / "edges" / "more.yaml").write_text(
        "- {from: wi-wait, to: wi-b, type: depends_on}\n", encoding="utf-8"
    )
    loose = _section(render_kanban(load_store(store)), "## No milestone")
    assert loose[0] == "- [ ] wi-doing — in progress  ← doing"
    assert loose[-1] == "- [ ] ~~wi-drop — abandoned~~"
    assert (
        "- [ ] wi-wait — waits  ← blocked by wi-b [todo]; external: keys are Ada's step" in loose
    )
    statuses = [ln.split(" — ")[0].split()[-1] for ln in loose]
    assert statuses.index("wi-doing") < statuses.index("wi-d") < statuses.index("wi-wait")


def test_an_orphan_shows_the_milestone_proposed_for_it_and_the_roadmap_counts_them(tmp_path):
    """Like a proposed priority: ``ms-x?``, in « No milestone » only, while the item is open and part of none."""
    store = _copy_store(tmp_path)
    before = render_kanban(load_store(store)), render_roadmap(load_store(store))
    (store / "nodes" / "more.yaml").write_text(
        "- {id: wi-p, type: WorkItem, status: todo, title: first, props: {milestone_proposed: ms-1}}\n"
        "- {id: wi-q, type: WorkItem, status: doing, title: second, props: {milestone_proposed: ms-1}}\n"
        "- {id: wi-new, type: WorkItem, status: todo, title: third, props: {milestone_proposed: ms-not-yet}}\n"
        "- {id: wi-note, type: WorkItem, status: todo, title: noted, props: {milestone_proposed: 'ms-1 (a step)'}}\n"
        "- {id: wi-over, type: WorkItem, status: done, title: closed, props: {milestone_proposed: ms-1}}\n"
        "- {id: wi-in, type: WorkItem, status: todo, title: placed, props: {milestone_proposed: ms-1}}\n",
        encoding="utf-8")
    (store / "edges" / "more.yaml").write_text("- {from: wi-in, to: ms-sub, type: part_of}\n", encoding="utf-8")
    g = load_store(store)
    loose = _section(render_kanban(g), "## No milestone")
    assert "- [ ] wi-p — first (ms-1?)  ← startable" in loose and "- [ ] wi-q — second (ms-1?)  ← doing" in loose
    assert "- [ ] wi-new — third (ms-not-yet?)  ← startable" in loose and "- [x] wi-over — closed" in loose
    # the whole value: not ms-1, here as in its validation
    assert "- [ ] wi-note — noted (ms-1 (a step)?)  ← startable" in loose
    assert render_kanban(g).count("ms-1?") == 2 and "- [ ] wi-in — placed  ← startable" in render_kanban(g)
    line = "Proposed for 2 open items in no milestone, to validate (`ms-1?` in the kanban)."
    assert line in _section(render_roadmap(g), "## ms-1 — m1 [pending]")
    assert render_roadmap(g).count("Proposed for") == 1
    assert "?)" not in before[0] and "Proposed for" not in before[1]   # without a proposal, the views as they were


@pytest.mark.parametrize("status, kind, guessed, given, counted", [
    ("pending", "", True, True, 2), ("reached", "", False, True, 0), ("dropped", "", False, True, 0),
    ("pending", "wave", False, True, 1), ("pending", "era", False, True, 1), (None, "", False, True, 0)])
def test_a_guess_that_no_longer_stands_is_not_shown_nor_counted(tmp_path, status, kind, guessed, given, counted):
    """A guess of the links waits on the owner only while its milestone is a pending one of the store, neither a wave
    nor an era; one that was given is shown, and counted under a pending milestone only."""
    store = _copy_store(tmp_path)
    milestone = (f"- {{id: ms-r, type: Milestone, status: {status}, title: r, props: {{trigger: t"
                 + (f", kind: {kind}" if kind else "") + "}}\n") if status else ""
    (store / "nodes" / "more.yaml").write_text(
        milestone + "- {id: wi-guess, type: WorkItem, status: todo, title: guess, props: {milestone_proposed: ms-r, "
        "milestone_reason: 'spec spec-x: 3 of 5 item(s) in ms-r'}}\n"
        "- {id: wi-given, type: WorkItem, status: todo, title: given, props: {milestone_proposed: ms-r, "
        "milestone_reason: the owner asked}}\n", encoding="utf-8")
    g = load_store(store)
    loose = "\n".join(_section(render_kanban(g), "## No milestone"))
    assert ("wi-guess — guess (ms-r?)" in loose) is guessed and ("wi-given — given (ms-r?)" in loose) is given
    line = f"Proposed for {counted} open item{'s' if counted > 1 else ''} in no milestone, to validate"
    assert (line in render_roadmap(g)) if counted else ("Proposed for" not in render_roadmap(g))


def test_render_is_deterministic():
    g = load_store(STORE)
    assert render_kanban(g) == render_kanban(load_store(STORE))


def test_write_refuses_to_overwrite_a_hand_written_board(tmp_path):
    g = load_store(STORE)
    hand = tmp_path / "kanban_dev.md"
    hand.write_text("# Kanban — Dev / Tools\n- [ ] hand-written\n", encoding="utf-8")
    with pytest.raises(FileExistsError, match="not a generated view"):
        write_kanban(g, hand)
    assert hand.read_text(encoding="utf-8").startswith("# Kanban — Dev / Tools")
    out = tmp_path / "view.md"
    out.write_text(MARKER + " old -->\n", encoding="utf-8")
    write_kanban(g, out)  # a generated view is regenerated in place
    assert out.read_text(encoding="utf-8") == render_kanban(g)
    assert b"\r\n" not in out.read_bytes()


def test_a_view_written_under_another_module_path_is_still_generated(tmp_path):
    """Views written before the engine was its own package name it ``python -m <pkg>.research_graph``."""
    g = load_store(STORE)
    old = tmp_path / "kanban_graph.md"
    old.write_text("<!-- GENERATED by `python -m some_lab.research_graph kanban --write` from ... -->\n",
                   encoding="utf-8")
    write_kanban(g, old)
    assert old.read_text(encoding="utf-8") == render_kanban(g)
    other = tmp_path / "other.md"
    other.write_text("<!-- GENERATED by `another_tool kanban --write` -->\n", encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_kanban(g, other)


def test_cli_kanban_prints_writes_and_refuses(tmp_path, capsys):
    store = str(STORE)
    assert main(["--store", store, "kanban"]) == 0
    assert capsys.readouterr().out == render_kanban(load_store(STORE))
    assert main(["--store", store, "--repo-root", str(tmp_path), "kanban", "--write"]) == 0
    assert (tmp_path / DEFAULT_OUT).read_text(encoding="utf-8").startswith(MARKER)
    hand = tmp_path / "notes" / "kanban_dev.md"
    hand.write_text("hand-written\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["--store", store, "kanban", "--write", "--out", str(hand)]) == 1
    assert "refusing to overwrite" in capsys.readouterr().err
    assert hand.read_text(encoding="utf-8") == "hand-written\n"


def test_stale_view_is_an_advisory_in_check(tmp_path, capsys):
    store = _copy_store(tmp_path)
    repo = tmp_path / "repo"
    assert kanban_stale(load_store(store), repo) == []  # no view yet: nothing to say
    write_kanban(load_store(store), repo / DEFAULT_OUT)
    assert kanban_stale(load_store(store), repo) == []
    (store / "nodes" / "more.yaml").write_text(
        "- {id: wi-new, type: WorkItem, status: todo, title: new}\n", encoding="utf-8"
    )
    stale = kanban_stale(load_store(store), repo)
    assert stale == [
        f"{DEFAULT_OUT} is stale: run `research_graph kanban --write`"
    ]
    main(
        ["--store", str(store), "--repo-root", str(repo), "check"]
    )  # the fixture fails wiring rules
    assert f"advisory: {stale[0]}" in capsys.readouterr().out


def test_views_puts_the_board_and_the_roadmap_in_another_folder(tmp_path, capsys):
    store = _copy_store(tmp_path)
    repo = tmp_path / "repo"
    args = ["--store", str(store), "--repo-root", str(repo)]
    assert main(args + ["--views", "lab", "kanban", "--write"]) == 0
    assert (repo / "lab" / "kanban_graph.md").read_text(encoding="utf-8") == render_kanban(load_store(store))
    assert (repo / "lab" / "roadmap_graph.md").exists() and not (repo / "notes").exists()
    graph = load_store(store)
    assert kanban_stale(graph, repo, views="lab") == [] and kanban_stale(graph, repo) == []
    (store / "nodes" / "more.yaml").write_text("- {id: wi-new, type: WorkItem, status: todo, title: new}\n",
                                               encoding="utf-8")
    assert kanban_stale(load_store(store), repo, views="lab") == [
        "lab/kanban_graph.md is stale: run `research_graph kanban --write`"]
    capsys.readouterr()
    main(args + ["--views", "lab", "check"])  # the fixture fails wiring rules
    out = capsys.readouterr().out
    assert "advisory: lab/kanban_graph.md is stale" in out and "advisory: lab/roadmap_graph.md is stale" not in out
    main(args + ["check"])  # without --views: notes/, where there is no view
    assert "is stale" not in capsys.readouterr().out
    assert main(args + ["--views", str(tmp_path / "boards"), "kanban", "--write"]) == 0  # outside the root: no anchor
    assert (tmp_path / "boards" / "kanban_graph.md").exists()


def test_another_stores_nodes_are_shown_by_id_and_store_never_counted(tmp_path):
    """wi-brain-cross-store-edges: a blocker, a milestone and a milestone's item or sub-milestone held by another
    store are shown by their id and that store's label; the board counts the store's own items only."""
    home, parent = two_stores(tmp_path)
    board = render_kanban(load_store(home, foreign=read_foreign([("parent:graph", parent)])))
    assert "2 work items: todo 2. Startable now: 1. Cannot proceed: 1." in board
    assert _section(board, "## ms-home — Home milestone [pending]") == [
        "Items: 1 (todo 1). Critical path: wi-a.",
        "- [ ] wi-a — Home step  ← blocked by wi-s (parent:graph) [todo]"]
    assert _section(board, "## Part of another store's milestone") == [
        "- [ ] wi-b — Home extra (ms-parent (parent:graph))  ← startable"]
    assert "## ms-parent" not in board and "## No milestone" not in board
    board = render_kanban(load_store(parent, foreign=read_foreign([("home:graph", home)])))
    assert "1 work items: todo 1." in board
    section = _section(board, "## ms-parent — Parent milestone [pending]")
    assert section[0].startswith("Items: 2 (todo 2).")   # its own item and home's wi-a: a rollup across stores
    assert section[1:] == ["Sub-milestones: ms-home (home:graph) [pending].", "- [ ] wi-a (home:graph) — Home step",
                           "- [ ] wi-s — Parent step  ← startable"]
