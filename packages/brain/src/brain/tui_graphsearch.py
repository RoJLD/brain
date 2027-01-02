"""The Graphs tab's query line (PREM-8, spec decision premises §8.4; wi-brain-graphs-search): one input over a table
of hits, in the cockpit's table style. Its words go to ``brain graphs search`` for the cockpit's scope (brain.graphtab
``hits``, brain.graphsearch: its local index, zero token), run off the screen's thread; a row's line under the table
says its store, snippet and the command that opens it. Opened on the Graphs tab with ``n``, or with Enter in the bar's
search (its words then run at once); Escape closes it."""

from __future__ import annotations

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import DataTable, Input, Label, Static

from . import graphtab
from .cockpitwords import t
from .tui_words import Dialog


class GraphSearchScreen(Dialog):
    """The query line and its hits. ``run`` is ``graphtab.hits`` bound to the cockpit's scope: words -> the v 1
    document."""
    BINDINGS = [Binding("escape", "close", "Close")]
    CSS = """
    GraphSearchScreen { align: center middle; }
    #gs { width: 95%; height: 90%; border: round $accent; padding: 0 1; background: $surface; }
    #gs-title { text-style: bold; width: 1fr; }
    #gs-query { margin: 1 0 0 0; }
    #gs-hits { height: 1fr; }
    #gs-line { height: auto; max-height: 4; color: $text-muted; }
    """

    def __init__(self, run, words: str = "", scope: str = "") -> None:
        super().__init__()
        self.run_query, self.words, self.scope = run, words, scope
        self.doc: dict | None = None
        self.hits: list[dict] = []
        self.seq = 0   # the last query asked

    def compose(self) -> ComposeResult:
        with Vertical(id="gs"):
            yield Label(graphtab.hits_heading(None), id="gs-title")
            yield Input(value=self.words, placeholder=t("words to search in every graph's nodes (ids, titles, text)"),
                        id="gs-query")
            yield DataTable(id="gs-hits", zebra_stripes=True, cursor_type="row")
            yield Static(id="gs-line")

    def on_mount(self) -> None:
        table = self.query_one("#gs-hits", DataTable)
        table.add_columns(*graphtab.HIT_COLUMNS)
        self.query_one("#gs-query", Input).focus()
        if self.words.strip():
            self.search(self.words)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()   # the cockpit's own search handler is not this input's
        if event.input.id == "gs-query":
            self.search(event.value)

    def search(self, words: str) -> None:
        """The query run off the screen's thread: the index may be rebuilt for a store that changed."""
        self.words = words
        if not words.strip():
            return
        self.query_one("#gs-line", Static).update(Text(f"searching « {words.strip()} » in {self.scope}..."
                                                       if self.scope else f"searching « {words.strip()} »..."))
        self.seq += 1   # a thread cannot be cancelled: an older query's answer is dropped when it comes (show)
        seq = self.seq
        self.run_worker(lambda: self._query(words, seq), thread=True, group="graph-search")

    def _query(self, words: str, seq: int) -> None:
        from .graphsearch import Busy
        try:
            doc, error = self.run_query(words), ""
        except Busy as exc:  # another search holds the index past the cockpit's short wait: a row says try again
            doc, error = None, f"{graphtab.BUSY_ROW} ({exc})"
        except Exception as exc:  # whatever the search raises: shown on the line, the screen stays
            doc, error = None, str(exc) or type(exc).__name__
        try:
            self.app.call_from_thread(self.show, doc, error, seq)
        except RuntimeError:  # call_from_thread once the app has stopped (closed under the thread): nothing to draw on
            return

    def show(self, doc: dict | None, error: str = "", seq: int | None = None) -> None:
        """The hits in the table, the first selected; an error or the scan's notice on the line under it. An answer to
        an older query than the last one asked (``seq``), or one that comes once the screen is closed, is dropped."""
        if (seq is not None and seq != self.seq) or not self.is_attached:
            return
        table, line = self.query_one("#gs-hits", DataTable), self.query_one("#gs-line", Static)
        table.clear()
        self.doc, self.hits = doc, list((doc or {}).get("hits") or [])
        self.query_one("#gs-title", Label).update(graphtab.hits_heading(doc) if doc else graphtab.hits_heading(None))
        if error:
            self._failed(table, line, error)
            return
        for i, h in enumerate(self.hits):
            table.add_row(*graphtab.hit_cells(h), key=str(i))
        notice = (doc or {}).get("notice") or ""
        if not self.hits:
            line.update(Text(notice or "no hit (every word must match, each a prefix)", style="italic"))
            return
        table.move_cursor(row=0)
        self._line(0, notice)

    @staticmethod
    def _failed(table: DataTable, line: Static, error: str) -> None:
        """One row that says it: « busy, try again » when another search held the index, else the search failed."""
        busy = error.startswith(graphtab.BUSY_ROW)
        table.add_row("-", "", "", "", "", graphtab.BUSY_ROW if busy else "search failed", key="~error")
        line.update(Text(error if busy else f"search failed: {error}", style="yellow" if busy else "bold red"))

    def _line(self, row: int, notice: str = "") -> None:
        if 0 <= row < len(self.hits):
            text = "\n".join(graphtab.hit_detail(self.hits[row]) + ([notice] if notice else []))
            self.query_one("#gs-line", Static).update(Text(text))

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        self._line(event.cursor_row, (self.doc or {}).get("notice") or "")

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()   # the cockpit's detail is the graphs' rows', not a hit's: the line says the hit

    def action_close(self) -> None:
        self.dismiss(None)
