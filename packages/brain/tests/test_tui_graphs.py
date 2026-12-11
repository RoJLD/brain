"""wi-brain-tui-graphs-tab: the Graphs tab in the Textual app (its rows, states and detail are brain.graphtab's, tested
in test_graphtab; the app's helpers are test_tui's)."""

from test_graphtab import _tolerant
from test_tui import PANELS, _run  # skipped with it, without Textual
from test_tui_side import _rest, _side_text
from textual.widgets import DataTable

from brain import cockpit, graphtab


def _state_cells(app) -> list[tuple[str, str]]:
    """Each row's graph and the style of its State cell, in the table's order (one project in scope: no Project
    column)."""
    table = app.query_one("#graphs", DataTable)
    cols = [str(c.label) for c in table.ordered_columns]
    rows = [table.get_row_at(i) for i in range(table.row_count)]
    return [(str(r[cols.index("Graph")]), str(r[cols.index("State")].style)) for r in rows]


def test_g_opens_the_graphs_tab_a_stale_one_in_the_warning_colour_and_its_detail_beside(monkeypatch):
    monkeypatch.setitem(PANELS, "graphs", graphtab.panel(_tolerant()))

    async def check(app, pilot, fake):
        app.draw({"graphs"})
        await pilot.press("G")
        await _rest(pilot, app)
        assert app.tab == "graphs" and app.focused is app.query_one("#graphs")
        assert f"G {graphtab.heading(PANELS['graphs'])}" in app.query_one("#graphs").border_title
        cells = _state_cells(app)
        assert len(cells) == len(cockpit.entries("graphs", PANELS["graphs"]))
        assert cells[0] == ("notes/graph · code", "yellow")   # alpha's first layer, stale: the warning colour
        styles = dict(reversed(cells))   # each graph's first row: alpha's
        assert styles["alpha-notes · gitnexus"] == "yellow"   # STALE, as brain index says it
        assert styles["gamma-lab · gitnexus"] == "bold red"
        assert styles["alpha-engine · gitnexus"] == ""   # QUEUED, unknown here: as it is, no colour
        assert styles["notes/graph · work"] == "green"
        assert app.side_at == ("graphs", "alpha/notes/graph#code")   # 160 columns: the detail beside the list
        text = _side_text(app)
        assert "Freshness" in text and "stale: describes x, 3 commit(s) behind" in text and "Read by" in text
        await pilot.press("f")   # its filters, as every table's
        await pilot.pause(0.1)
        assert app.screen is not app.screen_stack[0]
    _run(check)
