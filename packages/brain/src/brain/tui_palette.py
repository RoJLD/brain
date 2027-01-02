"""The cockpit's command palette and column chooser (``brain tui``, wi-brain-tui-layout; spec 2026-11-02 cockpit-ux §4.4):
ctrl+p reaches every tab, view, project, sort and filter without learning a key (brain.cockpit's ``palette``, data tested
without Textual), and ``C`` chooses a table's columns: shown or hidden, their order, the longest a title may be. A mixin of
brain.tui's CockpitApp.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import partial

from rich.text import Text
from textual.app import SystemCommand
from textual.screen import ModalScreen, Screen
from textual.widgets import DataTable, Select

from . import agendatab, cockpit, cockpitviews, graphtab
from . import settings as settings_
from .cockpitwords import column, t
from .tui_boards import BoardTree
from .tui_screens import AskScreen, ColumnsScreen


STYLES = {"sessions": {"asking": "bold magenta", "running": "green", "stale": "yellow", "idle": "cyan", "waiting": "blue", "drain": "dark_orange",
                       "ended": "dim"},
          "alerts": {"critical": "bold red", "error": "red", "warn": "yellow", "info": "dim"},
          "agenda": agendatab.STYLES,
          # a graph's state by its level (brain.graphtab): stale in the warning colour; a state it does not know, none
          "graphs": {s: {"ok": "green", "warn": "yellow", "critical": "bold red", "unknown": "dim"}[lv]
                     for s, lv in graphtab.LEVELS.items()}}
STYLES.update({n: dict(cockpit.BOARDS[n].styles) for n in cockpit.TABLE_BOARDS})
STYLE_COLUMN = {"sessions": "State", "alerts": "Level", "agenda": "When", "graphs": "State",
                **{n: cockpit.BOARDS[n].style_column for n in cockpit.TABLE_BOARDS}}  # the column those words are in, wherever it is chosen to be
MASTER_STYLES = {70: "yellow", 80: "bold dark_orange", 90: "bold red"}  # a master's row at each step (ST-4)


def styled(name: str, r: dict, cols: tuple, cells: tuple) -> tuple:
    """A row's cells as text, never markup (« [/docs] »): the state's or level's colour on its word; every other cell of a
    master's row past 70, 80, 90 % of its budget in that step's."""
    word = STYLE_COLUMN.get(name)
    step = MASTER_STYLES.get(r.get("ctx_step"), "") if name == "sessions" else ""
    styles = STYLES.get(name, {})  # a plugin's panel: no colour of its own
    return tuple(Text(str(cell), style=styles.get(cell, "") if c == word else step) for c, cell in zip(cols, cells))


def same_cell(new, old) -> bool:
    """Two cells show the same: a Text's equality leaves out its style, and a master's row changes colour at each step."""
    return new == old and getattr(new, "style", "") == getattr(old, "style", "")


class PaletteAndColumns:
    """The palette's entries and what they do, and the columns each table shows."""

    def get_system_commands(self, screen: Screen) -> Iterable[SystemCommand]:
        yield from super().get_system_commands(screen)
        if isinstance(screen, ModalScreen):  # a dialog is open: the panels' keys are off, and so are their entries
            return
        for entry in cockpit.palette(self.cockpit.choices, self._narrow(), self._views()[0]):
            title = entry["title"].replace("[", "\\[")  # the palette reads it as markup: a title or a project's name is text
            yield SystemCommand(title, entry["help"], partial(self.palette_do, *entry["do"]))

    def palette_do(self, what: str, *args) -> None:
        {"tab": self.action_tab, "view": self._palette_view, "scope": self._palette_scope, "sort": self._palette_sort,
         "filter": self._palette_filter, "columns": self._palette_columns, "reset": self._palette_reset,
         "saved": self.show_view, "save_view": self.action_save_view,
         "theme_import": self.action_import_theme, "lang": self.speak}[what](*args)

    def _views(self) -> tuple[dict, list[str]]:
        try:
            return cockpitviews.load(getattr(self.cockpit, "root", None))
        except Exception as exc:  # noqa: BLE001 - a personal brain that cannot be read: the engine's own views
            return {}, [f"{type(exc).__name__}: {exc}"]

    def _state(self) -> dict:
        """What tui.json keeps of the screen (brain.tui's _save)."""
        tabs = {t: {"view": v} for t, v in self.tab_views.items()}
        if self.plan_axis != cockpit.MODES["plan"]["default"] or "milestones" in tabs:   # the Tree's axis (g)
            tabs.setdefault("milestones", {"view": cockpit.tab_view("milestones")})["axis"] = self.plan_axis
        self._saved_axes(tabs)
        return {"scope": self.scope, "panels": self.views, "settings": self.settings, "tab": self.tab, "tabs": tabs,
                "columns": self.chosen, "queries": self.queries_kept()}

    def speak(self, code: str) -> None:
        """The cockpit in another language, kept as the Settings tab keeps it."""
        s = next(x for x in settings_.cockpit_settings({"settings": self.settings}) if x.key == "lang")
        self.set_setting(s, code)

    def show_view(self, name: str) -> None:
        """A saved view (brain.cockpitviews): what it names is set, the rest stays."""
        views, notes = self._views()
        if name not in views:
            self.notify("; ".join([f"no view {name!r}", *notes]), title="view", severity="error")
            return
        new = cockpitviews.over(self._state(), views[name])
        self.views = {n: cockpit.view_of(n, v) for n, v in new["panels"].items()}
        self.chosen, self.entered, self.queries = dict(new["columns"]), {}, dict(new["queries"])
        for tab, v in (new.get("tabs") or {}).items():
            self.tab_views[tab] = v["view"]
            self._axis_from(tab, v.get("axis"))
        self.action_tab(new["tab"])
        for n in cockpit.COLUMNS:
            self._rebuild_columns(n)
        self._layout()
        self._draw_tables()
        self._focus_body()
        if new["scope"] != self.scope:
            self._show_scope(new["scope"])
        self._save()

    def _axis_from(self, tab: str, axis: str | None) -> None:
        for p in cockpit.tab_panels(tab) if axis else ():
            if p in cockpit.TREE_BOARDS and axis in cockpit.board_axes(p):
                self.board_axes[p] = axis
            elif p == "plan" and axis in cockpit.MODES["plan"]["axes"]:
                self.plan_axis = axis

    def _show_scope(self, scope: str) -> None:
        if scope in [v for _, v in self._scopes()]:
            self.action_pick_node(scope)
        else:
            self.notify(t("{scope}: nothing of it to show on this machine", scope=scope), title="view", severity="warning")

    def action_save_view(self) -> None:
        self.push_screen(AskScreen(t("Save this view"), t("a name: lower-case letters, digits and dashes")), self._save_view)

    def _save_view(self, name: str | None) -> None:
        if not name:
            return
        try:
            v = cockpitviews.of_state(self._state())
            f = "" if self.away else cockpitviews.save_draft(name, v)
        except (cockpitviews.ViewError, OSError) as exc:
            self.notify(str(exc), title="save this view", severity="error")
            return
        self.copy_to_clipboard(cockpitviews.text(name, v))
        if self.away:
            self.notify(t("{name}: its lines are copied, for {file} of the brain at {path}; nothing is kept on this machine",
                          name=name, file=cockpitviews.FILE, path=self.away), title="save this view", timeout=12)
            return
        self.notify(t("{name} is kept on this machine ({path}). To share it, its lines are copied: paste them in {file} beside "
                      "config.json, on a branch.", name=name, path=f, file=cockpitviews.FILE), title="save this view", timeout=12)

    def _palette_view(self, tab: str, view: str) -> None:
        self.action_tab(tab)
        self.action_set_view(view)

    def _palette_scope(self, value: str) -> None:
        self._q("#scope", Select).value = value  # as a pick in the selector: on_select_changed

    def _palette_sort(self, name: str, key: str) -> None:
        self.action_tab(cockpit.panel_tab(name))
        self._set_view(name, {**self.views[name], "sort": key, "reverse": False})

    def _palette_filter(self, name: str, field: str, value: str) -> None:
        self.action_tab(cockpit.panel_tab(name))
        self.entered.pop(name, None)
        self._set_view(name, {**self.views[name], field: value})

    def _palette_columns(self, name: str) -> None:
        self.action_tab(cockpit.panel_tab(name))
        self.action_columns(name)

    def _palette_reset(self) -> None:
        """Every view, sort, filter and column back to its default; the scope, the theme and the timezone stay."""
        self.views = {n: cockpit.view_of(n) for n in cockpit.SORTS}
        self.chosen, self.entered, self.tab_views = {}, {}, {}
        self.plan_axis, self.plan_open = cockpit.MODES["plan"]["default"], None   # the Tree's axis and folds too
        self.plan_urgent = False   # and its P0/P1 filter
        self.board_axes, self.board_tags, self.queries = {}, {}, {}
        for tree in self.query(BoardTree):
            tree.moved.clear()
        self._save()
        for name in cockpit.COLUMNS:
            self._rebuild_columns(name)
        self._layout()
        self._focus_body()

    def action_columns(self, name: str | None = None) -> None:
        """A table's column chooser: the focused table's, or the one the palette names."""
        name = name or self.focused.id
        self.push_screen(ColumnsScreen(name, self.chosen.get(name)), lambda chosen: self._chosen_columns(name, chosen))

    def _chosen_columns(self, name: str, chosen: dict | None) -> None:
        if chosen is None:  # cancelled
            return
        if chosen:
            self.chosen[name] = chosen
        else:  # reset: the defaults
            self.chosen.pop(name, None)
        self._save()
        self._rebuild_columns(name)

    def _rebuild_columns(self, name: str) -> None:
        """A table with its new columns, the cursor on the record it was on."""
        table = self._q(f"#{name}", DataTable)
        key = self._side_row(name)
        self._set_columns(name)
        self.draw({name})
        if key is not None and key in table.rows:
            table.move_cursor(row=table.get_row_index(key))

    def _set_columns(self, name: str) -> None:
        table = self._q(f"#{name}", DataTable)
        table.clear(columns=True)
        table.add_columns(*(column(c) for c in cockpit.columns(name, self.multi is not False, self.chosen.get(name))))
