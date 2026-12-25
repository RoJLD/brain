"""wi-brain-tui-layout: the column chooser and the palette (brain.tui_palette, the Textual app; test_tui has the helpers)."""

import time

from test_tui import OVER, PANELS, _run, _session
from textual.command import CommandList, CommandPalette
from textual.widgets import Button, DataTable, Select, SelectionList

from brain import cockpit, tui_palette, tui_screens


def _labels(app, name):
    return [str(c.label) for c in app.query_one(f"#{name}", DataTable).ordered_columns]


def _still(fake):
    fake.refresh = lambda probe=False: set()


async def _until(pilot, ready, bound=15.0):
    """Wait until ``ready()`` holds, at most ``bound`` seconds: a slow runner handles a key or a message late, and a
    fixed pause then reads the state before it. The test asserts the state itself afterwards."""
    end = time.monotonic() + bound
    while not ready() and time.monotonic() < end:
        await pilot.pause(0.02)
    await pilot.pause()


async def _dialog(app, pilot):
    """The column chooser once it is open and laid out, where a click reaches its buttons."""
    await _until(pilot, lambda: isinstance(app.screen, tui_screens.ColumnsScreen)
                 and app.screen.query("#apply") and app.screen.query_one("#apply").region.area)
    assert isinstance(app.screen, tui_screens.ColumnsScreen)
    return app.screen


async def _closed(app, pilot):
    await _until(pilot, lambda: app.screen is app.screen_stack[0])
    assert app.screen is app.screen_stack[0]


async def _palette(app, pilot):
    app.action_command_palette()
    await _until(pilot, lambda: isinstance(app.screen, CommandPalette) and app.screen.query(CommandList))
    assert isinstance(app.screen, CommandPalette)
    return app.screen.query_one(CommandList)


def _command(app, title):
    return next(c for c in app.get_system_commands(app.screen) if c.title == title)


def test_c_chooses_a_tables_columns_and_they_are_remembered():
    async def check(app, pilot, fake):
        _still(fake)
        await pilot.press("3")
        await _until(pilot, lambda: app.check_action("columns", ()))
        assert app.check_action("columns", ())
        before = _labels(app, "frontier")  # one project: its table has no Project column, the chooser has
        await pilot.press("C")
        dialog = await _dialog(app, pilot)
        chooser = dialog.query_one("#column-list", SelectionList)
        every = list(cockpit.columns("frontier"))
        assert list(chooser.selected) == every and "Project" in every and "Project" not in before
        chooser.highlighted = 0
        await pilot.press("space")  # hide the first: P
        await _until(pilot, lambda: every[0] not in chooser.selected)
        await pilot.click("#apply")
        await _closed(app, pilot)
        await _until(pilot, lambda: _labels(app, "frontier") == before[1:])
        assert _labels(app, "frontier") == before[1:] and "P" not in _labels(app, "frontier")
        assert app.query_one("#frontier", DataTable).row_count == 3  # the rows drawn again
        assert cockpit.load_state()["columns"]["frontier"]["shown"] == every[1:]
        await pilot.press("C")  # Escape changes nothing
        await _dialog(app, pilot)
        await pilot.press("escape")
        await _closed(app, pilot)
        assert _labels(app, "frontier") == before[1:]
        await pilot.press("C")  # Reset: the defaults
        await _dialog(app, pilot)
        await pilot.click("#reset")
        await _closed(app, pilot)
        await _until(pilot, lambda: _labels(app, "frontier") == before)
        assert _labels(app, "frontier") == before and "columns" not in cockpit.load_state()
    _run(check, size=OVER)


def test_a_chosen_column_keeps_the_cursor_on_its_record():
    async def check(app, pilot, fake):
        _still(fake)
        await pilot.press("3")
        table = app.query_one("#frontier", DataTable)
        table.move_cursor(row=2)
        await pilot.pause(0.1)
        app._chosen_columns("frontier", {"shown": ["Id", "P"], "width": 0})
        await _until(pilot, lambda: _labels(app, "frontier") == ["Id", "P"] and table.cursor_row == 2)
        assert _labels(app, "frontier") == ["Id", "P"] and table.cursor_row == 2
        assert str(table.get_row_at(table.cursor_row)[0]) == "wi-two"
    _run(check, size=OVER)


def test_the_chooser_keeps_its_buttons_on_a_short_terminal_and_opens_on_what_is_saved():
    """The sessions have 18 columns: the list scrolls, Apply stays where a click reaches it."""
    async def check(app, pilot, fake):
        _still(fake)
        for wide, high in ((120, 30), (80, 24)):
            await pilot.resize_terminal(wide, high)
            await _until(pilot, lambda w=wide, h=high: tuple(app.screen.size) == (w, h))
            await pilot.press("2", "C")
            dialog = await _dialog(app, pilot)
            apply_ = dialog.query_one("#apply", Button)
            assert 0 <= apply_.region.y and apply_.region.bottom <= high, (wide, high)
            assert dialog.query_one("#title-width", Select).value == 40  # the saved width
            await pilot.press("escape")
            await _closed(app, pilot)
        await pilot.press("C")
        await _dialog(app, pilot)
        await pilot.click("#apply")
        await _closed(app, pilot)
        await _until(pilot, lambda: app.chosen["sessions"]["width"] == 40)
        assert app.chosen["sessions"]["width"] == 40
    _run(check, columns={"sessions": {"shown": [], "width": 40}})


def test_up_and_down_move_a_column_and_its_cursor_with_it():
    async def check(app, pilot, fake):
        _still(fake)
        await pilot.press("3", "C")
        dialog = await _dialog(app, pilot)
        chooser = dialog.query_one("#column-list", SelectionList)
        order = list(dialog.order)
        shown = list(chooser.selected)  # the extra columns (Size, Value, Score) hidden by default
        chooser.highlighted = 1
        await pilot.press("shift+up")
        await _until(pilot, lambda: dialog.order[0] == order[1] and chooser.highlighted == 0)
        assert dialog.order == [order[1], order[0], *order[2:]] and chooser.highlighted == 0
        await pilot.press("shift+up")  # past the top: nothing
        assert dialog.order[0] == order[1]
        await pilot.press("shift+down")
        await _until(pilot, lambda: dialog.order == order and chooser.highlighted == 1)
        assert dialog.order == order and chooser.highlighted == 1
        dialog.query_one("#down", Button).press()
        await _until(pilot, lambda: dialog.order[2] == order[1] and chooser.highlighted == 2)
        assert dialog.order[2] == order[1] and chooser.highlighted == 2
        dialog.query_one("#up", Button).press()
        await _until(pilot, lambda: dialog.order == order and chooser.highlighted == 1)
        assert dialog.order == order and list(chooser.selected) == shown  # what is shown stays shown
        chooser.highlighted = 0
        await pilot.press("space")  # a hidden column stays hidden when it moves
        await _until(pilot, lambda: order[0] not in chooser.selected)
        dialog.query_one("#down", Button).press()
        await _until(pilot, lambda: dialog.order[1] == order[0] and chooser.highlighted == 1)
        assert dialog.order[1] == order[0]
        assert order[0] not in chooser.selected and order[1] in chooser.selected
        dialog.query_one("#up", Button).press()
        await _until(pilot, lambda: dialog.order == order and chooser.highlighted == 0)
        chooser.highlighted = 0
        await pilot.press("space")
        await _until(pilot, lambda: order[0] in chooser.selected)
        chooser.highlighted = len(order) - 1
        await pilot.press("shift+down", "up")  # past the bottom: nothing; the cursor's step says both keys were handled
        await _until(pilot, lambda: chooser.highlighted == len(order) - 2)
        assert dialog.order == order and chooser.highlighted == len(order) - 2
        dialog.query_one("#title-width", Select).value = 40
        chooser.highlighted = 2  # Unblocks, after P and Project
        dialog.query_one("#down", Button).press()
        await _until(pilot, lambda: dialog.order[3] == order[2])
        await pilot.click("#apply")
        await _closed(app, pilot)
        await _until(pilot, lambda: _labels(app, "frontier")[:3] == ["P", order[3], order[2]])
        assert _labels(app, "frontier")[:3] == ["P", order[3], order[2]]
        assert app.chosen["frontier"]["width"] == 40 and app.chosen["frontier"]["shown"][:2] == ["P", "Project"]
    _run(check, size=OVER)


def test_a_title_is_cut_and_a_hidden_columns_line_finds_a_place():
    long = {"id": "wi-long", "priority": "P1", "milestone": "", "unblocks": 0, "age_days": 1, "since": "",
            "title": "A title much longer than the width the owner chose for it"}

    async def check(app, pilot, fake):
        _still(fake)
        panels = {**PANELS, "frontier": {"projects": [{"project": "demo", "items": [long]}]}}
        fake.snapshot = lambda: {"scope": "demo", "read_at": None, "probed_at": None, "panels": panels}
        app.draw({"frontier"})
        await pilot.press("3")
        table = app.query_one("#frontier", DataTable)
        title = _labels(app, "frontier").index("Title")
        assert str(table.get_row_at(0)[title]).endswith("…") and len(str(table.get_row_at(0)[title])) == 20
        panels = {**PANELS, "frontier": {"projects": [{"project": "demo", "items": []}]}}
        app.draw({"frontier"})
        await _until(pilot, lambda: "No startable item" in str(table.get_row_at(0)[title]))
        row = [str(c) for c in table.get_row_at(0)]
        assert "No startable item" in row[title]  # a line that says why is never cut
        app.chosen["frontier"] = {"shown": ["P", "Id"], "width": 0}
        app._set_columns("frontier")
        app.draw({"frontier"})
        await _until(pilot, lambda: str(table.get_row_at(0)[0]).startswith("No startable item"))
        assert [str(c) for c in table.get_row_at(0)][0].startswith("No startable item")  # its column hidden: the first
    _run(check, size=OVER, columns={"frontier": {"shown": [], "width": 20}})


def test_the_chosen_columns_and_the_state_colour_follow_a_new_order():
    rows = [{**_session("abcdef123456", "asking"), "cost_usd": 3.0, "ctx_step": 80}]

    async def check(app, pilot, fake):
        _still(fake)
        panels = {**PANELS, "sessions": {"hours": 24, "rows": rows}}
        fake.snapshot = lambda: {"scope": "demo", "read_at": None, "probed_at": None, "panels": panels}
        app.draw({"sessions"})
        await pilot.press("2")
        table = app.query_one("#sessions", DataTable)
        assert _labels(app, "sessions") == ["Title", "State", "Cost"]
        title, state, cost = table.get_row_at(0)
        assert (str(title), str(state), str(cost)) == ("Task abcdef123456", "asking", "$3.00")
        assert state.style == "bold magenta" and title.style == tui_palette.MASTER_STYLES[80]  # its word's colour, wherever it is
        panels = {**PANELS, "alerts": {"projects": [{"project": "demo", "alerts": [
            {"level": "warn", "key": "k", "message": "m", "since": ""}]}]}}
        app.chosen["alerts"] = {"shown": ["Message", "Level"], "width": 0}
        app._set_columns("alerts")
        app.draw({"alerts"})
        message, level = app.query_one("#alerts", DataTable).get_row_at(0)
        assert level.style == "yellow" and message.style == ""
        cost_column = next(c for c in table.ordered_columns if str(c.label) == "Cost")
        # a title sorts: the message is queued (lost, this says so), then handled when the runner comes to it
        assert table.post_message(DataTable.HeaderSelected(table, cost_column.key, 2, cost_column.label))
        await _until(pilot, lambda: app.views["sessions"]["sort"] == "cost")
        assert app.views["sessions"]["sort"] == "cost"
    _run(check, size=OVER, columns={"sessions": {"shown": ["Title", "State", "Cost"], "width": 0}})


def test_a_scope_with_several_projects_keeps_the_chosen_columns():
    async def check(app, pilot, fake):
        _still(fake)
        assert _labels(app, "frontier") == ["Id", "Title"]  # one project: Project left out
        app.query_one("#scope", Select).value = cockpit.ALL
        await _until(pilot, lambda: app.multi and _labels(app, "frontier") == ["Id", "Project", "Title"])
        await app.workers.wait_for_complete()
        assert _labels(app, "frontier") == ["Id", "Project", "Title"] and app.multi
    _run(check, size=OVER, columns={"frontier": {"shown": ["Id", "Project", "Title"], "width": 0}})


def test_no_table_no_columns_key_and_a_panel_without_a_view_has_one():
    async def check(app, pilot, fake):
        _still(fake)
        assert not app.check_action("columns", ())  # the cards
        await pilot.press("C")
        await pilot.pause(0.1)  # nothing to wait for: the key does nothing
        assert app.screen is app.screen_stack[0]
        await pilot.press("8")  # the alerts: a table without a view
        await _until(pilot, lambda: app.focused is app.query_one("#alerts"))
        assert app.focused is app.query_one("#alerts") and app.check_action("columns", ())
        await pilot.press("C")
        assert (await _dialog(app, pilot)).panel_name == "alerts"
        assert not app.check_action("columns", ())  # the panels' keys are off under a dialog
        await pilot.press("escape")
        await _closed(app, pilot)
        app.query_one("#audit").focus()
        await _until(pilot, lambda: app.focused is app.query_one("#audit"))
        assert app.focused is app.query_one("#audit")
        assert not app.check_action("columns", ())  # a frame of text
    _run(check, size=OVER)


def test_the_palette_goes_to_a_tab_for_real():
    async def check(app, pilot, fake):
        _still(fake)
        found = await _palette(app, pilot)
        await pilot.press(*"go to frontier")
        def alone():   # the search of the whole text, neither its first letters' nor « no matches »
            return found.option_count == 1 and "Frontier" in str(found.options[0].prompt)
        await _until(pilot, alone)
        assert alone()
        await pilot.press("down", "enter")
        await _until(pilot, lambda: app.screen is app.screen_stack[0] and app.tab == "frontier")
        assert app.screen is app.screen_stack[0] and app.tab == "frontier"
    _run(check, size=OVER)


def test_a_title_with_brackets_does_not_break_the_palette():
    """The palette reads its titles as markup: a free title or a project's name is text."""
    async def check(app, pilot, fake):
        _still(fake)
        cockpit.save_state({"settings": {"titles": {"frontier": "[/x] file [prod]"}}})
        assert any(c.title.startswith("Go to \\[/x] file \\[prod]") for c in app.get_system_commands(app.screen))
        found = await _palette(app, pilot)
        await pilot.press(*"file")
        await _until(pilot, lambda: any("file [prod]" in str(o.prompt) for o in found.options))
        assert any("file [prod]" in str(o.prompt) for o in found.options)  # drawn, its brackets kept
        assert app.is_running and isinstance(app.screen, CommandPalette)
    _run(check, size=OVER)


def test_the_palettes_entries_do_what_they_say():
    async def check(app, pilot, fake):
        _still(fake)
        await pilot.press("1")
        await _until(pilot, lambda: app.tab == "queue")
        assert app.tab == "queue"
        _command(app, "Overview: the Grid view").callback()  # from another tab: there first
        await _until(pilot, lambda: app.tab == "overview" and app._view() == "grid")
        assert app.tab == "overview" and app._view() == "grid"
        _command(app, "Go to Health").callback()
        await _until(pilot, lambda: app.tab == "health")
        assert app.tab == "health"
        app.views["frontier"] = {**app.views["frontier"], "reverse": True}
        _command(app, "Frontier: sort by unblocks").callback()  # its tab, its sort, in its own order
        await _until(pilot, lambda: app.tab == "frontier" and app.views["frontier"]["sort"] == "unblocks")
        assert app.tab == "frontier" and app.views["frontier"]["sort"] == "unblocks" and not app.views["frontier"]["reverse"]
        await pilot.press("1")
        await _until(pilot, lambda: app.tab == "queue")
        app.entered = {"queue": {"band": "now"}}  # a card's filter: the entry's is the owner's and takes its place
        _command(app, f"{cockpit.title('queue')}: kind decision").callback()
        await _until(pilot, lambda: app.tab == "queue" and app.views["queue"]["kind"] == "decision")
        assert app.tab == "queue" and app.views["queue"]["kind"] == "decision" and app.entered == {}
        assert cockpit.load_state()["panels"]["queue"]["kind"] == "decision"
        _command(app, "Sessions: choose its columns").callback()
        dialog = await _dialog(app, pilot)
        assert app.tab == "sessions" and dialog.panel_name == "sessions"
        assert not any(c.title == "Go to Health" for c in app.get_system_commands(app.screen))  # none under a dialog
        await pilot.press("escape")
        await _closed(app, pilot)
        _command(app, "Project: global: every project").callback()
        await _until(pilot, lambda: fake.selected == ["all"])
        await app.workers.wait_for_complete()
        assert fake.selected == ["all"]
    _run(check, size=OVER)


def test_the_palette_offers_no_grid_on_a_narrow_terminal():
    async def check(app, pilot, fake):
        titles = [c.title for c in app.get_system_commands(app.screen)]
        assert "Overview: the Digest view" in titles and "Overview: the Grid view" not in titles
    _run(check, size=(100, 28))


def test_reset_the_views_lays_the_overview_out_again():
    async def check(app, pilot, fake):
        _still(fake)
        assert app._view() == "grid" and _labels(app, "frontier") == ["Id"]
        _command(app, "Reset the views").callback()
        await _until(pilot, lambda: app._view() == "cards" and app.focused is app.query_one("#card-queue"))
        assert app._view() == "cards" and app.query_one("#cards").display and not app.query_one("#grid").display
        assert app.focused is app.query_one("#card-queue")
        assert _labels(app, "frontier")[0] == "P" and app.query_one("#frontier", DataTable).row_count == 3
    _run(check, size=OVER, tabs={"overview": {"view": "grid"}}, columns={"frontier": {"shown": ["Id"], "width": 0}})


def test_reset_the_views_keeps_the_project_and_the_theme():
    async def check(app, pilot, fake):
        _still(fake)
        app.entered = {"queue": {"band": "now"}}
        _command(app, "Reset the views").callback()
        await _until(pilot, lambda: app.chosen == {} and _labels(app, "frontier")[0] == "P"
                     and app.focused is app.query_one("#frontier"))
        assert app.views == {n: cockpit.view_of(n) for n in cockpit.SORTS} and app.entered == {} and app.chosen == {}
        assert app.tab_views == {} and app._view() == "list"  # the frontier stays on screen
        assert app.focused is app.query_one("#frontier")
        assert _labels(app, "frontier")[0] == "P" and app.settings["theme"] == "nord" and app.scope == "demo"
        state = cockpit.load_state()
        assert state["panels"]["frontier"]["sort"] == "priority" and "columns" not in state and state["tabs"] == {}
        assert state["settings"]["theme"] == "nord"
    _run(check, size=OVER, tab="frontier", views={"frontier": {"sort": "age"}}, settings={"theme": "nord"},
         tabs={"overview": {"view": "grid"}}, columns={"frontier": {"shown": ["Id"], "width": 0}})
