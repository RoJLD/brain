"""The boards in the Textual cockpit, and the what-if dialog (brain.tui_boards)."""

import asyncio

import pytest

pytest.importorskip("textual")

from textual.widgets import DataTable, Input, Static  # noqa: E402

from brain import boards, cockpit, tui_boards, whatif  # noqa: E402
from test_cockpit import _cockpit  # noqa: E402
from test_tui import HeldApp  # noqa: E402
from test_whatif import _model  # noqa: E402


@pytest.fixture
def cp(tmp_path, monkeypatch, store):
    (store / "nodes" / "questions.yaml").write_text(
        "- {id: les-a, type: Lesson, status: open, title: \"Look before\", props: {severity: high}}\n"
        "- {id: wi-after, type: WorkItem, status: todo, title: \"After [a] thing\", props: {priority: P1}}\n", encoding="utf-8")
    (store / "edges" / "more.yaml").write_text("- {from: wi-after, to: wi-one, type: depends_on}\n"
                                               "- {from: wi-after, to: ms-x, type: part_of}\n", encoding="utf-8")
    return _cockpit(tmp_path, monkeypatch, store)


def _run(cp, test, size=(160, 48), **kw):
    async def main():
        app = HeldApp(cp, refresh=2.0, probe=300, **kw)
        async with app.run_test(size=size) as pilot:
            await _still(app, pilot)
            await test(app, pilot)
    asyncio.run(main())


async def _still(app, pilot):
    for _ in range(4):
        await pilot.pause(0.05)
        await app.workers.wait_for_complete()
    await pilot.pause(0.1)


def _labels(tree):
    return [str(n.label) for n in _nodes(tree.root)]


def _nodes(node):
    for c in node.children:
        yield c
        yield from _nodes(c)


def test_a_tree_board_is_read_when_shown_and_keeps_its_folds_and_cursor(cp):
    async def check(app, pilot):
        assert "ftree" not in cp.snapshot()["panels"]
        app.action_tab("frontier")
        app._palette_view("frontier", "tree")
        await _still(app, pilot)
        tree = app.query_one("#ftree", tui_boards.BoardTree)
        assert app.focused is tree and "ftree" in cp.snapshot()["panels"]
        one = next(n for n in _nodes(tree.root) if (n.data or {}).get("id") == "wi-one")
        assert any("After [a] thing" in str(c.label) for c in one.children)
        tree.move_cursor(one)
        await pilot.press("right" if not one.is_expanded else "left")
        was = one.is_expanded
        await pilot.pause()
        app.draw({"ftree"})   # a refresh with the same nodes: not built again
        await pilot.pause(0.1)
        assert next(n for n in _nodes(tree.root) if (n.data or {}).get("id") == "wi-one") is one
        assert one.is_expanded is was
        tree.shape = None     # one that changed is, and its folds and its cursor are kept
        app.draw({"ftree"})
        await pilot.pause(0.1)
        again = next(n for n in _nodes(tree.root) if (n.data or {}).get("id") == "wi-one")
        assert again is not one and again.is_expanded is was
        assert tree.cursor_node.data["id"] == "wi-one"
    _run(cp, check)


def test_a_tree_s_axis_filter_search_and_detail(cp):
    async def check(app, pilot):
        app.action_tab("queue")
        app._palette_view("queue", "tree")
        await _still(app, pilot)
        tree = app.query_one("#qtree", tui_boards.BoardTree)

        await pilot.press("g")
        assert app.board_axes == {"qtree": "project"} and cockpit.load_state()["tabs"]["queue"]["axis"] == "project"
        await pilot.press("f")
        assert app.board_tags["qtree"] == cockpit.BOARDS["qtree"].only[0]
        for _ in cockpit.BOARDS["qtree"].only:
            await pilot.press("f")
        assert not app.board_tags["qtree"]
        app.search = "nothing like it"
        app.draw({"qtree"})
        assert _labels(tree) == ["every row hidden by search 'nothing like it'"]
        app.search = ""
        app.draw({"qtree"})
        await pilot.pause(0.1)
        entry = next(n for n in _nodes(tree.root) if (n.data or {}).get("open"))
        tree.move_cursor(entry)
        await pilot.press("enter")
        await pilot.pause(0.1)
        assert len(app.screen_stack) > 1
        await pilot.press("escape")
        app._palette_reset()
        await _still(app, pilot)
        assert app.board_axes == {} and tree.moved == {}
    _run(cp, check)


def test_a_table_board_sorts_filters_and_opens_its_detail(cp):
    async def check(app, pilot):
        await pilot.press("6")
        await _still(app, pilot)
        table = app.query_one("#lessons", DataTable)
        assert app.tab == "lessons" and app.focused is table and table.row_count == 1
        assert "high" in [str(c) for c in table.get_row_at(0)]
        await pilot.press("s")
        assert app.views["lessons"]["sort"] == cockpit.SORTS["lessons"][1]
    _run(cp, check)


def test_a_page_board_is_drawn_at_the_panel_s_width(cp):
    async def check(app, pilot):
        app.action_tab("milestones")
        app._palette_view("milestones", "pert")
        await _still(app, pilot)
        said = str(app.query_one("#pert-text", Static).render())
        assert "ms-x" in said and "after" in said
        page = app.query_one("#pert", tui_boards.BoardPage)
        assert page.drawn == page.room()
    _run(cp, check)


def test_what_if_runs_says_a_mistake_and_keeps_a_scenario(cp, monkeypatch):
    monkeypatch.setattr(tui_boards, "model_of", lambda cp, project: _model(project=project))
    monkeypatch.setattr(whatif, "RUNS", 20)

    async def check(app, pilot):
        await pilot.press("4")
        await _still(app, pilot)
        await pilot.press("w")
        await pilot.pause(0.1)
        screen = app.screen
        assert isinstance(screen, tui_boards.WhatIfScreen)
        said = lambda: str(screen.query_one("#whatif-text", Static).render())   # noqa: E731
        box = screen.query_one("#whatif-changes", Input)
        box.value = "nonsense"
        await pilot.press("enter")
        assert "one of ITEM=P0" in said() and not screen.running
        box.value = "capacity*2; drop ms-b"
        await pilot.press("enter")
        await _still(app, pilot)
        assert "ms-a" in said() and "sooner" in said()
        screen.query_one("#whatif-name", Input).value = "fast"
        await pilot.click("#whatif-save")
        await pilot.pause()
        assert cockpit.load_state()["settings"]["scenarios"] == {"demo": {"fast": ["capacity*2", "drop ms-b"]}}
        assert app.search == ""   # what is typed here is not the cockpit's search
        await pilot.press("escape")
        assert not isinstance(app.screen, tui_boards.WhatIfScreen)
        await pilot.press("S")   # the scenarios' own key: the same dialog
        assert isinstance(app.screen, tui_boards.WhatIfScreen)
    _run(cp, check)


def test_a_node_s_action_runs_in_its_project(cp):
    a = tui_boards.node_action({"label": "stop", "steps": [["brain", "msg"]], "project": "demo", "ref": "r"}, cp)
    assert a.cwd == cp.choices["demo"].root and a.steps == [["brain", "msg"]] and "action" not in boards.node("a", "x", "l")


def test_a_tree_stays_where_it_was_scrolled_when_its_rows_change(cp):
    async def check(app, pilot):
        app.action_tab("frontier")
        app._palette_view("frontier", "tree")
        await _still(app, pilot)
        tree = app.query_one("#ftree", tui_boards.BoardTree)

        def rows(n, said):
            return [("demo", [boards.node(f"k{i}", "item", f"row {i} {said}", id=f"wi-{i}") for i in range(n)])]
        tree.show(rows(120, "1 s"), "tree")
        await pilot.pause(0.1)
        tree.move_cursor(tree.root.children[2])
        tree.scroll_to(y=50, animate=False, force=True)
        await pilot.pause(0.1)
        first = tree.root.children[2]
        tree.show(rows(120, "2 s"), "tree")     # the labels alone
        await pilot.pause(0.1)
        assert tree.root.children[2] is first and str(first.label) == "row 2 2 s" and tree.scroll_offset.y == 50
        tree.show(rows(121, "3 s"), "tree")     # one more: built again
        await pilot.pause(0.1)
        assert tree.scroll_offset.y == 50 and tree.cursor_node.data["id"] == "wi-2"
    _run(cp, check)


def test_a_view_opened_during_a_probe_is_read_before_it_ends(cp, monkeypatch):
    import threading
    gate, held = threading.Event(), threading.Event()
    real = cockpit.status.audit_of

    def slow(p, **kw):
        held.set()
        gate.wait(20)
        return real(p, **kw)

    async def check(app, pilot):
        monkeypatch.setattr(cockpit.status, "audit_of", slow)
        monkeypatch.setattr(type(cp), "found", property(lambda self: self.projs * 2))   # two projects to go through
        app.tick(probe=True, force=True)
        while not held.is_set():
            await pilot.pause(0.05)
        app.action_tab("frontier")
        app._palette_view("frontier", "tree")
        await pilot.pause(0.3)
        app._waits()
        await pilot.pause(0.1)
        tree = app.query_one("#ftree", tui_boards.BoardTree)
        assert any("not read yet; probing: demo 1/2" in x for x in _labels(tree))
        held.clear()
        gate.set()
        gate.clear()
        for _ in range(100):
            await pilot.pause(0.05)
            if held.is_set():
                break
        await pilot.pause(0.3)
        assert app.probing and any((n.data or {}).get("id") == "wi-one" for n in _nodes(tree.root))
        gate.set()
        await _still(app, pilot)
    _run(cp, check)
