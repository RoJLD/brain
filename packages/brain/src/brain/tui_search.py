"""The cockpit's filter bar and its search everywhere (wi-brain-tui-panel-search, UX-10; brain.panelquery reads what is
typed). One bar, under the tab's question, for the panel that has the focus: each panel keeps its own query, in tui.json
too, and its chips write in the bar what the bar reads. ``/`` goes to it, Enter back to the rows, Escape clears it then
leaves. On the overview's cards, which show no row, what is typed holds for every panel.

Every record of every panel is in the command palette (ctrl+p): words or tokens, Enter opens the record's detail.
"""

from __future__ import annotations

from functools import partial

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.command import Hit, Hits, Provider
from textual.containers import Horizontal
from textual.screen import ModalScreen
from textual.widgets import Input, Label, Select

from . import cockpit, panelquery
from .cockpitwords import t

EVERY = "*"        # the query of every panel (--search TEXT, the overview's cards)
CHIPS = 4          # a panel's chips at most
HITS = 40          # the palette's records for one query
SAVE_S = 1.0       # what is typed is kept once the typing stops


class SearchInput(Input):
    BINDINGS = [Binding("escape", "app.clear_search", "Clear")]


class Finder(Horizontal):
    """The bar: the query, its chips, and what of it cannot be read."""
    DEFAULT_CSS = """
    Finder { height: 1; padding: 0 1; }
    Finder #search { width: 1fr; }
    Finder Select { width: 20; margin-left: 1; }
    Finder #finder-note { width: auto; color: $warning; margin-left: 1; }
    """

    def compose(self) -> ComposeResult:
        yield SearchInput(compact=True, id="search")
        for i in range(CHIPS):
            chip = Select([], compact=True, id=f"chip-{i}", prompt="")
            chip.display = False
            yield chip
        yield Label(id="finder-note")


class FinderApp:
    """CockpitApp's part for the bar."""

    def _finder_init(self, search: str | dict, queries: dict | None) -> None:
        given = search if isinstance(search, dict) else {EVERY: search} if search else {}
        self.queries: dict[str, str] = {**(queries or {}), **given}   # {panel, or * for every one: its query}
        self.finder_of = EVERY
        self.chip_fields: list[str] = []
        self.save_timer = None

    def _finder_panel(self) -> str:
        """The panel the bar filters: the one that has the focus, or had it last; every one on a view that has no rows."""
        shown = cockpit.tab_panels(self.tab, self._view())
        name = self.last_panel if self.last_panel in shown else shown[0] if len(shown) == 1 else ""
        return name if name in cockpit.COLUMNS or name in cockpit.TREE_BOARDS else EVERY

    @property
    def search(self) -> str:
        """The query the bar shows."""
        return self.queries.get(self._finder_panel(), "")

    @search.setter
    def search(self, text: str) -> None:
        self._set_query(self._finder_panel(), text)

    def query_of(self, name: str) -> str:
        """What a panel's rows must meet: its own query, and every panel's."""
        return panelquery.for_panel(self.queries, name)

    def queries_kept(self) -> dict[str, str]:
        """What tui.json keeps: each panel's query; every panel's goes with the launch."""
        return {n: q for n, q in self.queries.items() if n != EVERY}

    def _set_query(self, name: str, text: str) -> None:
        if text.strip():
            self.queries[name] = text
        else:
            self.queries.pop(name, None)

    def _finder(self) -> None:
        """The bar as the panel it filters has it: its query, its chips."""
        name = self._finder_panel()
        self.finder_of = name
        bar = self._q("#finder")
        bar.display = self.tab != "settings"
        box, text = self._q("#search", Input), self.queries.get(name, "")
        if box.value != text:
            with box.prevent(Input.Changed):
                box.value = text
        everywhere = self.queries.get(EVERY, "") if name != EVERY else ""
        what = t("every panel") if name == EVERY else cockpit.title(name)
        box.placeholder = "/ " + t("filter {what}: words, field:value", what=what) + (
            f" ({t('every panel')}: {everywhere})" if everywhere else "")
        box.tooltip = "\n".join(panelquery.help_lines(name)) or "words every row must hold"
        self._chips(name, text)

    def _chips(self, name: str, text: str) -> None:
        rows = cockpit.entries(name, self.cockpit.snapshot()["panels"].get(name)) if name in cockpit.COLUMNS else []
        offered = [c for c in panelquery.chips(name, rows, text) if len(c["values"]) > 1 or c["value"]][:CHIPS]
        if self._narrow():
            offered = []   # the bar keeps its width: the tokens say the same
        self.chip_fields = [c["field"] for c in offered]
        for i in range(CHIPS):
            chip = self._q(f"#chip-{i}", Select)
            chip.display = i < len(offered)
            if not chip.display or chip.expanded:
                continue
            c = offered[i]
            with chip.prevent(Select.Changed):
                chip.prompt = f"{c['field']}: all"
                chip.set_options([(f"{c['field']}: {v}", v) for v in c["values"]])
                if c["value"]:
                    chip.value = c["value"]
        problems = panelquery.parse(name, text).problems if name in cockpit.COLUMNS else ()
        self._q("#finder-note", Label).update(Text("; ".join(problems)))

    def _filtered(self) -> None:
        """What is typed applied: the panels drawn again, the query kept once the typing stops."""
        self._draw_tables()
        self._chips(self.finder_of, self.queries.get(self.finder_of, ""))
        self.refresh_bindings()  # Escape's step
        if self.save_timer is not None:
            self.save_timer.stop()
        self.save_timer = self.set_timer(SAVE_S, self._save)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search" and event.value != self.queries.get(self.finder_of, ""):
            self._set_query(self.finder_of, event.value)
            self._filtered()

    def chip_changed(self, event: Select.Changed) -> None:
        i = int(event.select.id.removeprefix("chip-"))
        if i >= len(self.chip_fields):
            return
        value = event.value if isinstance(event.value, str) else ""
        text = panelquery.with_value(self.queries.get(self.finder_of, ""), self.chip_fields[i], value)
        if text != self.queries.get(self.finder_of, ""):
            self._set_query(self.finder_of, text)
            self._finder()
            self._filtered()
            self._focus_body()

    def action_search(self) -> None:
        if self.tab != "settings":
            self._q("#search", Input).focus()

    def action_clear_search(self) -> None:
        """Escape: the panel's query, and every panel's with it."""
        for name in (self._finder_panel(), EVERY):
            self.queries.pop(name, None)
        self._finder()
        self._filtered()
        self._focus_body()

    def searched(self) -> bool:
        return bool(self.search or self.queries.get(EVERY))


class Records(Provider):
    """The palette's search everywhere: the records of every panel that hold what is typed."""

    async def search(self, query: str) -> Hits:
        app = self.app
        if isinstance(self.screen, ModalScreen) or not hasattr(app, "cockpit") or len(query.strip()) < 2:
            return
        panels, n = app.cockpit.snapshot()["panels"], 0
        for name in cockpit.COLUMNS:
            q = panelquery.parse(name, query)
            for r in cockpit.entries(name, panels.get(name)) if q else ():
                text = cockpit.haystack(name, r)
                if not panelquery.keeps(name, r, q, text):
                    continue
                n += 1
                if n > HITS:
                    return
                key, said = cockpit.row_key(name, r), str(r.get("title") or r.get("message") or r.get("name") or "")
                whole = query.strip().lower() in f"{key} {said}".lower()
                yield Hit(0.6 if whole else 0.3, Text(f"{cockpit.title(name)}: {key}  {said}"[:160]),
                          partial(app.open_detail, name, r), help=str(r.get("project") or ""))
