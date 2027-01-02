"""The cockpit as a Textual app: ``brain tui`` with the ``tui`` extra (``pip install brain[tui]``; spec 2026-10-30
§3.6, Q7; spec 2026-11-02 cockpit-ux). brain.cockpit holds every read, row, filter and sort; this module only
lays the panels out and maps the keys.

The tabs (wi-brain-tui-layout, UX-18; brain.cockpit's ``TABS``): one per question, on a bar that says each one's state
(the queue's band now, the sessions asking, the open alerts). There is one widget per panel, in one grid: a tab or a view
is a layout of them, so a panel keeps its cursor and its scroll from one tab to another. Under 120 columns or 30 rows the
bar is reduced to its numbers, the cards go to one column and the grid is not offered (UX-2). The last tab and each tab's
view are remembered. The overview shows one card per tab (UX-19, brain.cockpit's ``cards``), its grid and its digest
being its other views; a card opens its tab already filtered, by a filter never saved and gone when the tab is left.

Keys (the footer shows those of the focused panel, ? lists them all):
  0-9, ,   go to a tab: 0 overview, 1 queue, 2 sessions, 3 frontier, 4 milestones, 8 health (the number in a panel's
           title), the comma settings, T agenda (the owner's tasks by sphere: overdue, due, scheduled, the next
           actions by area, as brain today; brain.agendatab), G graphs (every graph layer and external graph, brain.graphtab: a stale one in
           yellow, Enter its counts, freshness, writers and readers); 6 lessons, P projects, 9 resources (the
           machine's day; 9 again, the detail of brain resources: the projects, the sessions' processes, the containers, the
           stores); 5 ideas and 7 features wait for their items
  The band at the top right (wi-brain-resources-view, RES-1): CPU, committed memory, the fullest Brain drive, the
           network's throughput up and down, the tokens today and the quota with its pace (brain.resources), read by a
           worker every 3 s, no program started; a measure at WARN (85 %) in yellow, at CRITICAL (95 %) in red; under
           120 columns CPU, RAM and the quota only; a click on it opens the detail, as 9 does
  Settings its pages on the left (Cockpit, Identity, Brain, Permissions, Setup; brain.settings), each setting on the
           right with its value, where it comes from and how it changes; Enter on a Cockpit setting edits it (tui.json:
           theme, timezone, language, refresh and probe intervals, a panel's free title), on a brain setting says the
           command that changes it: nothing else is written from there; on a Setup wizard (brain.wizards) it asks its
           choice, shows its plan run, then applies on y, each command logged as the owner's
  ctrl+pageup, ctrl+pagedown    the previous and the next tab (a click on the bar too, its tooltips name each tab)
  v        the tab's next view (the overview: its cards, its grid, its digest; 4 milestones: its list, its Tree, its
           Trajectories, its Path); a click on its word in the toolbar too
  g        in the Milestones Tree (brain.tui_plan): the next axis, era > milestone > item or era > wave > lot > item;
           there f the P0 and P1 items alone, ←/→ fold and unfold, Enter opens an item's detail or a milestone's row in
           Trajectories
  [ ]      in the Milestones Trajectories (the Gantt as bands): a finer or a coarser scale; ←/→ pan a week
  z Z      there z (or Enter) on a milestone's, an era's or a wave's row: its items as Gantt lanes (a wave's by lot),
           each with its past bar, its start-to-finish band, est. h and crit. (its criticality index); c marks the
           critical chain with ◆, Enter an item's detail (on the heading, the milestone's), Z or Escape back
  ←/→      in the Milestones Path (brain.tui_path, the order of the milestones in lanes by rank): the milestone of the
           row; Enter its detail, a knot's pairs and how to settle it (a tree under 120 columns)
  Enter    on a card, its tab, already filtered as the card says (a click too); the arrows move between the cards
  p        the project selector: global (every registered project) or one project, each with its tasks overdue or due
           today
  /        search every table (each word, case ignored); Enter keeps it, Escape clears it; on the Graphs tab Enter also
           searches inside the graphs' nodes with those words (the query line below)
  n        on the Graphs tab, the query line (PREM-8, brain.tui_graphsearch): words searched in every graph layer's
           nodes of the scope (brain graphs search: ids, types, titles and props' text, ranked by bm25), the hits in
           a table, a row's store, snippet and open command under it; Escape closes it
  s, o     the focused panel's next sort, and its order reversed (sessions, queue, frontier); a column title too
  f        the focused panel's filters and sort, in a dialog
  C        the focused table's columns: shown or hidden, their order, the longest a title may be (brain.tui_palette)
  ctrl+p   the palette: every tab, view, project, sort, filter and table's columns, and reset the views
  i        what the focused panel shows, where it comes from and the command for the detail (a click on a
           panel's frame too: the [i] in its title, or the toolbar's)
  m        where a tab shows several panels, the focused one's full view, its breadcrumb in its title; Escape (or m)
           comes back
  Escape   back, one step at a time: the search cleared, a full view closed, then the overview
  space    pause the automatic refresh, and resume it (r still reads now)
  r        read everything again now, the probes too; + and - check the files more or less often (500 ms to 10 s)
  u        when the installed engine lags the brain's pin and the brain declares its installer (the title bar says
           « brain 0.2.1 · pin v0.2.3: -Apply »): the installer's plan, then -Apply on the owner's yes; else, when a
           newer engine is out (« 0.2.4 available »): brain update's plan, run on the owner's yes. Either way the
           cockpit closes and a window installs, then relaunches it (brain.handover)
  t        the times in this machine's timezone or in UTC
  Enter    the row's detail (brain.detail; a second click on a row too): a DDR's options, an item's spec, ADRs and
           PR, a session's plan... From 140 columns on a tab of one list it sits right of the list and follows the
           cursor (brain.tui_side, UX-20): Enter gives it the focus, Escape gives it back, and a, d, A work from the list
           too; else it opens over the panels. In it, o opens a link (the file at its line in the editor, the PR in the
           browser, another item's detail), a answers a decision, d marks an action or a permission done, A applies
           an action's command: each after a confirmation that shows the exact brain command, run as the owner's and
           logged; Escape goes back
  c, T     on a detail's command block (brain.tui_blocks): copy it, open a terminal in its folder; Enter runs it, after
           the confirmation, where t runs it in that terminal and c in the cockpit's own (brain.tui_terminal)
  e        the drawer of what ran from here, each run its tab, its lines as they come; there x stops it, c copies it
  F6 F7 F8 the favourite themes (brain.tui_themes), chosen in the Settings tab
  q        quit
The states (brain.cockpit's ``why_empty``, ``probe_wait``): a table with no row says why in its one line (a filter or
the search hides N rows, and the key that changes it; nothing in the scope; a project not on this machine), a panel
not probed yet shows the probe's countdown, then its progress per project, and a project of the registry missing on
this machine is greyed in the selector (no registry: the tooltip says the selector holds this folder's project only).
The reads run in one worker thread at a time (the detail beside the list has its own), so the screen never waits on them, and an error is shown as a
notification, never a crash: the panels of a read that fails keep their last content, the error and the time of the
data in their frame; an action's commands run in another, and the panels are read again after them. A refresh keeps
the view still: a table's cells are updated in place when its rows are the same, else it is rebuilt with its scroll where it was and its cursor on its record. The scope, the views and the
settings (the theme picked in the command palette, the timezone, those of the Settings tab) are saved to
<BRAIN_HOME>/tui.json at each change.
The chosen columns are kept there too. The title bar shows the installed version; once the screen is drawn, a worker reads whether a newer one is out
(brain.update.check: the engine's tags, cached 24 h, silent offline; the pin of config.json and the installer it
declares) and adds it there (« brain 0.2.2 · 0.2.3 available », « brain 0.2.1 · pin v0.2.3: -Apply »), so the first
paint never waits on it.
"""

from __future__ import annotations

import time
from pathlib import Path

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, VerticalScroll
from textual.content import Content
from textual.markup import escape
from textual.widgets import DataTable, Footer, Header, Input, Label, Select, Static, Tab, Tabs

from . import cockpit, cockpit_probes, cockpitroots, commandblocks, detail, graphtab, handover, paths, ptyrun, resources, resources_view, update
from . import settings as settings_
from .cockpitwords import column, t
from .tui_palette import PaletteAndColumns, same_cell, styled
from .tui_screens import (
    IN_COCKPIT,
    IN_TERMINAL,
    AnswerScreen,
    ConfirmScreen,
    DetailScreen,
    LinkScreen,
    PanelHelp,
    ResourcesScreen,
    ViewScreen,
)
from .tui_blocks import BlocksApp, Drawer
from .tui_boards import BoardApp, BoardPage, BoardTree
from .tui_graphsearch import GraphSearchScreen
from .tui_path import PathApp, PathView
from .tui_plan import PlanTree, PlanTreeApp, TrajView
from .tui_scopes import ScopeApp
from .tui_search import EVERY, Finder, FinderApp, Records
from .tui_settings import SETTING_ACTIONS, SettingsFrame, SettingsTab
from .tui_side import DetailBeside, DetailPane
from .tui_words import Base
from .tui_themes import KEYS as FAVOURITE_KEYS, ThemesApp

INTERVALS = (0.5, 1.0, 2.0, 5.0, 10.0)
TEXTS = {"audit": cockpit.audit_lines, "health": cockpit.health_lines, "exec": cockpit.exec_lines,
         "impact": cockpit.impact_lines,
         "digest": lambda panel: cockpit.digest_lines(panel, width=1000, lines_max=0, titled=False)}  # it scrolls: all of it
PANEL_ACTIONS = ("tab", "next_tab", "prev_tab", "next_view", "set_view", "back", "toggle_max", "pick_scope", "search",
                 "next_sort", "reverse", "filters", "panel_help", "toggle_tz", "update", "side_act", "side_open",
                 "columns", "plan_axis", "plan_urgent", "graph_search", "board_axis", "board_only", "board_do",
                 "what_if")  # the panels' keys, off while a dialog or a detail is on top
# every panel and frame, as the grid places them (open alerts: a whole row, L11); the plugged projects' panels after them
EVERY_FRAME = ("sessions", "alerts", "queue", "milestones", "frontier", "audit", "health", "digest", "exec", "impact",
               "plan", "traj", "path", "agenda", "graphs", *cockpit.BOARDS, "settings")
CARD_COLUMNS = 3
STATUS_COLUMNS = 100  # narrower, the global bar keeps its width for the search: the subtitle has the times


def _seconds(s: float) -> str:
    return f"{s * 1000:.0f} ms" if s < 1 else f"{s:g} s" if s < 60 else f"{s / 60:g} min"


class ViewTable(DataTable):
    """A table panel with a view (sessions, queue, frontier): its keys show in the footer while it has the focus."""
    BINDINGS = [Binding("s", "app.next_sort", "Sort"), Binding("o", "app.reverse", "Order"),
                Binding("f", "app.filters", "Filter")]


class Card(Static, can_focus=True):
    """A tab's card in the overview (brain.cockpit's ``cards``): Enter or a click opens its tab, already filtered; the
    arrows move between the cards."""
    BINDINGS = [Binding("enter", "open", "Open tab"), Binding("left", "app.card_move(-1, 0)", show=False),
                Binding("right", "app.card_move(1, 0)", show=False), Binding("up", "app.card_move(0, -1)", show=False),
                Binding("down", "app.card_move(0, 1)", show=False)]

    def __init__(self, tab: str) -> None:
        super().__init__(id=f"card-{tab}", classes="card")
        self.tab_name = tab

    def action_open(self) -> None:
        self.app.open_card(self.tab_name)

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.app.open_card(self.tab_name)


class Band(Static):
    """The resources band at the header's right (RES-1): a click opens the detail."""

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self.app.action_resources()


class BandHeader(Header):
    """Textual's header with the resources band docked at its right."""

    def compose(self) -> ComposeResult:
        yield from super().compose()
        band = Band(id="band")
        band.tooltip = t("the machine's resources (brain resources): a click opens the detail, as 9 does on the Resources tab")
        yield band


LEVEL_STYLES = {"warn": "bold yellow", "critical": "bold red", "unknown": "dim"}


class CockpitApp(BlocksApp, DetailBeside, PaletteAndColumns, SettingsTab, PlanTreeApp, PathApp, BoardApp, ScopeApp, FinderApp, ThemesApp, App):
    TITLE = update.title(None)  # the installed version; the newer one once the background check answers
    COMMANDS = App.COMMANDS | {Records}
    ESCAPE_TO_MINIMIZE = False  # Escape's steps are action_back's: the search before a full view
    CSS = """
    #band { dock: right; width: auto; padding: 0 1; }
    #bar { height: 1; }
    #bar Label { width: auto; padding: 0 1; color: $text-muted; }
    #scope { width: 34; }
    #bar #status { dock: right; }
    #tabs { height: 1; }
    #tabs Underline { display: none; }
    #tabs Tab.-active { background: $primary; color: $text; text-style: bold; }
    #toolbar { height: 1; padding: 0 1; }
    #question { width: 1fr; color: $text-muted; }
    #views { width: auto; }
    #grid.all { grid-size: 2 5; grid-rows: 3fr 3fr 2fr 2fr 2fr; }
    #grid.all #sessions, #grid.all #digest { column-span: 2; }
    #grid.all.alerts-wide { grid-rows: 3fr 2fr 3fr 2fr 2fr; }
    #grid.all.alerts-wide #alerts { column-span: 2; }
    #grid.all.alerts-wide #digest { column-span: 1; }
    #grid.frames { grid-size: 3 2; grid-rows: 1fr 2fr; }
    #grid.frames #alerts { column-span: 3; }
    #grid.frames.stacked { grid-size: 1 4; grid-rows: 2fr 1fr 1fr 1fr; }
    #grid.frames.stacked #alerts { column-span: 1; }
    .panel { border: round $primary; height: 100%; }
    .panel:focus, .panel:focus-within { border: round $accent; }
    .panel.off { display: none; }
    #body { height: 1fr; }
    #grid, #cards { width: 1fr; }
    #side { width: 42%; height: 100%; display: none; border: round $primary; padding: 0 1; background: $surface; }
    #side:focus-within { border: round $accent; }
    #side-title { text-style: bold; width: 1fr; margin-bottom: 1; }
    #side-body { height: 1fr; }
    #side-body .heading { margin-top: 1; }
    #side-body .heading.first { margin-top: 0; }
    #side-body .line { padding-left: 2; }
    #side-foot { height: auto; max-height: 30%; color: $text-muted; margin-top: 1; }
    #cards-grid { grid-size: 3; grid-rows: auto; height: auto; }
    #cards-grid.one { grid-size: 1; }
    .card { border: round $primary; height: auto; min-height: 6; padding: 0 1; text-wrap: nowrap; text-overflow: ellipsis; }
    .card:focus { border: round $accent; }
    """
    BINDINGS = [
        Binding("0", "tab('overview')", "Tabs", key_display="0-9"),  # the footer's word for the keys of every tab
        Binding("escape", "back", "Back"),
        Binding("i", "panel_help", "Info"),
        Binding("p", "pick_scope", "Project"),
        Binding("slash", "search", "Search", key_display="/"),
        Binding("n", "graph_search", "Search nodes"),  # the Graphs tab's query line: shown on that tab only
        Binding("v", "next_view", "View"),
        Binding("w,S", "what_if", "What if", key_display="w"),  # shown on the Milestones tab
        Binding("C", "columns", "Columns", key_display="C"),  # shown on a table
        Binding("m", "toggle_max", "Full view"),
        Binding("r", "read_all", "Refresh"),
        Binding("space", "pause", "Pause"),
        Binding("question_mark", "keys", "Keys", key_display="?"),
        Binding("e", "drawer", "Runs"),  # shown once something ran
        Binding("q", "quit", "Quit"),
        *(Binding(k, f"favourite('{i}')", f"Favourite {i}", show=False) for i, k in enumerate(FAVOURITE_KEYS, 1)),
        Binding("plus", "faster", "Faster", key_display="+", show=False),
        Binding("minus", "slower", "Slower", key_display="-", show=False),
        Binding("t", "toggle_tz", "Timezone", show=False),
        Binding("u", "update", "Update"),  # shown once a newer engine is out
        Binding("a", "side_act('answer')", "Answer"),  # the detail beside the list: shown when its row has them
        Binding("d", "side_act('done')", "Done"),
        Binding("A", "side_act('apply')", "Apply", key_display="A"),
        Binding("ctrl+pageup", "prev_tab", "Previous tab", show=False, priority=True),  # a table's own page left, right
        Binding("ctrl+pagedown", "next_tab", "Next tab", show=False, priority=True),
        *(Binding("comma" if t["key"] == "," else t["key"], f"tab('{name}')", cockpit.TABS[name]["label"]["en"],
                  show=False) for name, t in cockpit.TABS.items() if name != "overview" and t["key"]),  # a plugin's: none
    ]

    def __init__(self, cp, refresh: float = cockpit.REFRESH_S, probe: float = cockpit.PROBE_S,
                 views: dict[str, dict] | None = None, search: str | dict = "", settings: dict | None = None,
                 tab: str | None = None, tabs: dict[str, dict] | None = None,
                 columns: dict[str, dict] | None = None, queries: dict[str, str] | None = None, sampler=None) -> None:
        super().__init__()
        self.cockpit, self.refresh_s, self.probe_s = cp, refresh, probe
        self.sampler = sampler  # brain.resources' sampler, made at mount when none is given (the band's worker)
        self.band_busy = False
        self.band: dict | None = None  # the band's last reading
        self.views = {n: cockpit.view_of(n, (views or {}).get(n)) for n in cockpit.SORTS}
        self.scope = cp.scope
        self.settings = {"tz": "local", **(settings or {})}
        self.paused, self.checked_at = False, None
        self.pending: str | None = None  # a scope picked while a read runs: applied by the next one
        self.multi: bool | None = None  # whether the tables show the project column
        self.tab = tab if tab in cockpit.built_tabs() else "overview"
        self.tab_views = {t: v["view"] for t, v in (tabs or {}).items()}  # the view each tab last showed
        self.chosen = dict(columns or {})  # each table's columns, when chosen (cockpit.columns)
        self.tab_focus: dict[str, str] = {}  # the panel each tab last focused
        self.card_focus: str | None = None  # the card last focused
        self.entered: dict[str, dict] = {}  # the filters a card opened its tab with: never saved, gone with the tab
        self.laid_out: str | None = None  # the view _layout last laid out
        self._side_init()
        self._blocks_init()
        self._themes_init()
        self.away = cockpitroots.away()   # the brain shown instead of one's own ('' it is one's own)
        self.leaving = False   # a probe under way stops at its next project
        self.next_brain: str | None = None   # the brain picked in the selector, shown once this cockpit has left
        self._scope_init()
        self.scope_labels: list[str] | None = None  # the selector's options as last drawn
        self.framed = False  # the frame is mounted: a resize lays it out again
        self.last_panel = cockpit.tab_panels(self.tab)[0]
        self.busy = self.probing = False
        self.want_probe: bool | str = True  # the first probe runs once the files are on screen; "due": what is due alone
        self.next_probe = 0.0
        self.timer = None
        self.records: dict[str, dict[str, dict]] = {}  # each table's rows by key: the detail of the one selected
        self.notified: set[tuple] = set()  # the failed reads already notified: (at, error)
        self.update_info: dict | None = None  # brain.update.check's answer, once the background check has one
        self.handover: dict | None = None  # an install handed over (brain.handover.prepare): brain.tui.run starts it
        if hasattr(cp, "interrupted"):   # a scope picked while a probe runs comes before its next project
            cp.interrupted = lambda: self.pending is not None or self.leaving
        self._settings_init()
        self._plan_init(tabs)
        self._boards_init(tabs)
        self._finder_init(search, queries)

    def get_default_screen(self) -> Base:
        return Base(id="_default")

    def exit(self, *args, **kw) -> None:
        self.leaving = True
        self.stop_runs()
        super().exit(*args, **kw)

    def compose(self) -> ComposeResult:
        yield BandHeader()
        with Horizontal(id="bar"):
            yield Label(t("Project"), id="crumb")
            yield Select(self._scopes(), value=self.scope, allow_blank=False, compact=True, id="scope",
                         tooltip=t("p: global, or one registered project") if getattr(self.cockpit, "registry", True)
                         else t("p: no project registry (projects.yaml): this folder's project only"))
            yield Label(id="status")
        tabs = Tabs(*(Tab(Content(cockpit.tab_label(n, {})), id=f"tab-{n}") for n in cockpit.built_tabs()),
                    active=f"tab-{self.tab}", id="tabs")
        tabs.can_focus = False  # a click leaves the focus on the body, whose keys (s, o, f) go on working
        yield tabs
        with Horizontal(id="toolbar"):
            yield Label(id="question")
            yield Static(id="views")
        yield Finder(id="finder")
        with Horizontal(id="body"):
            with Grid(id="grid"):  # one widget per panel: a tab or a view is a layout of them (_layout)
                for name in (*EVERY_FRAME, *cockpit.PLUGGED):
                    if name == "settings":  # its pages on the left, the page's settings on the right
                        yield SettingsFrame(id=name, classes="panel")
                    elif name == "plan":  # the Milestones tab's Tree (brain.tui_plan)
                        yield PlanTree(id=name, classes="panel")
                    elif name == "traj":  # its Trajectories, the Gantt as bands (brain.tui_plan)
                        yield TrajView(id=name, classes="panel")
                    elif name == "path":  # its Path, the order of the milestones (brain.tui_path)
                        yield PathView(id=name, classes="panel")
                    elif name in cockpit.TREE_BOARDS:  # brain.boards: a tree, or lines at the panel's width
                        yield BoardTree(name, classes="panel")
                    elif name in cockpit.BOARDS and name not in cockpit.TABLE_BOARDS:
                        yield BoardPage(name, classes="panel")
                    elif name in cockpit.COLUMNS:
                        kind = ViewTable if name in cockpit.SORTS else DataTable
                        yield kind(id=name, classes="panel", zebra_stripes=True, cursor_type="row")
                    else:
                        with VerticalScroll(id=name, classes="panel"):
                            yield Static(id=f"{name}-text")
            cards = VerticalScroll(id="cards")
            cards.can_focus = False  # the cards take the focus, not their scroll
            with cards:
                with Grid(id="cards-grid"):
                    for tab in cockpit.card_tabs():
                        yield Card(tab)
            yield DetailPane(id="side")
        yield Drawer(id="drawer")
        yield Footer()

    def _base(self):
        """The cockpit's own screen, even under the filter dialog or the help panel."""
        return self.screen_stack[0] if self.screen_stack else self.screen

    def _q(self, selector: str, kind=None):
        """A widget of the cockpit's own screen."""
        return self._base().query_one(selector, kind) if kind else self._base().query_one(selector)

    def _scopes(self) -> list[tuple]:
        """The selector's options; a project this machine lacks greyed (it can still be picked: its panels say so)."""
        snap = self.cockpit.snapshot()
        rows = [(label if found else Text(label, style="dim"), value)
                for label, value, found in cockpit.scope_choices(self.cockpit.choices, snap.get("due"),
                                                                 snap.get("uncounted") or 0,
                                                                 snap.get("partial") or ())]
        return [rows[0], *self._containers(), *rows[1:]]

    def _scope_counts(self) -> None:
        """The selector's options again when a count changed; its value kept, and no change of scope sent."""
        options = self._scopes()
        said = [str(label) for label, _ in options]
        if said == self.scope_labels:
            return
        self.scope_labels = said
        select = self._q("#scope", Select)
        if select.expanded:  # being picked from: at the next tick
            self.scope_labels = None
            return
        value = select.value   # the widget's own: a pick just made is not handled yet, and stays
        with select.prevent(Select.Changed):
            select.set_options(options)
            select.value = value
            select.mutate_reactive(Select.value)   # global is the first option: the same value, its label drawn again

    def on_mount(self) -> None:
        if self.settings.get("theme") in self.available_themes:
            self.theme = self.settings["theme"]
        self._columns()
        self._crumbs()
        self.framed = True
        self._layout()
        self._subtitle()
        self.timer = self.set_interval(self.refresh_s, self.tick)
        self.watch(self.screen, "maximized", self._maximized, init=False)  # however the full view opens or closes
        self.tick(probe=False)
        self._focus_body()
        self.call_after_refresh(self._check_update)  # after the first paint, never before it (UPD-1)
        self.set_interval(resources.BAND_S, self._band_tick)
        self.call_after_refresh(self._band_tick)
        for text in self.theme_notes:
            self.notify(text, title="theme", severity="warning", timeout=10)
        for text in cockpit.PLUG_NOTES:  # what a plugin's declaration left out or tolerated
            self.notify(text, title="plugin", severity="warning", timeout=10)

    # --- the tabs: one widget per panel, a tab or a view is a layout of them (wi-brain-tui-layout) ---

    def _narrow(self) -> bool:
        return cockpit.narrow(self.size.width, self.size.height)

    def _view(self) -> str:
        """The view the tab shows: the one it last showed, when it is offered at this size."""
        return cockpit.tab_view(self.tab, self.tab_views.get(self.tab), self._narrow())

    def _layout(self) -> None:
        """The tab on screen: its view's panels shown and the others hidden, the grid arranged for them, its toolbar,
        the bar and the titles. The tables stay the same widgets, with their cursors and scrolls."""
        view, shown = self._view(), cockpit.tab_panels(self.tab, self._view())
        if getattr(self._base().maximized, "id", shown[0] if shown else None) not in shown:
            self._base().minimize()  # its panel left the screen: the grid gone on a narrow terminal
        self._q("#status").display = self.size.width >= STATUS_COLUMNS
        grid = self._q("#grid")
        grid.display = view != "cards"
        grid.set_class(view == "grid", "all")
        grid.set_class(view == "frames", "frames")
        grid.set_class(self._narrow(), "stacked")
        self._alerts_row()
        for name in (*EVERY_FRAME, *cockpit.PLUGGED):
            self._q(f"#{name}").set_class(name not in shown, "off")
        self._q("#cards").display = view == "cards"
        self._q("#cards-grid").set_class(self._narrow(), "one")
        self._side_layout(view)
        self.laid_out = view
        self._toolbar(view)
        self._finder()
        self._bar()
        self._titles()
        self._draw_cards()
        self._draw_settings()
        self._want_boards(shown)
        if "plan" in shown:  # once laid out: its rows fit its width (under 120 columns, no bar)
            self.call_after_refresh(self._draw_plan, self.cockpit.snapshot()["panels"].get("plan"))
        if "traj" in shown:  # the same: its chart fits its width
            self.call_after_refresh(self._draw_traj, self.cockpit.snapshot()["panels"].get("plan"))
        if "path" in shown:  # the same: its lanes fit its width (a tree under 120 columns)
            self.call_after_refresh(self._draw_path, self.cockpit.snapshot()["panels"].get("plan"))
        self.refresh_bindings()

    def _alerts_row(self) -> None:
        """In the grid, open alerts get a whole row (L11): their message reads in full."""
        panels = self.cockpit.snapshot()["panels"]
        self._q("#grid").set_class(bool(cockpit.entries("alerts", panels.get("alerts"))), "alerts-wide")

    def _draw_cards(self) -> None:
        if self.tab != "overview" or self._view() != "cards":
            return  # not on screen: drawn when shown
        cards, grid = cockpit.cards(self.cockpit.snapshot(), self._wait()), self._q("#cards-grid")
        for i, card in enumerate(cards):   # the packs' views first
            if grid.children[i].id != f"card-{card['tab']}":
                grid.move_child(self._q(f"#card-{card['tab']}", Card), before=i)
        for card in cards:
            widget = self._q(f"#card-{card['tab']}", Card)
            widget.border_title = escape(card["title"])
            widget.border_subtitle = escape(card["foot"])
            widget.update(Text("\n".join(card["lines"])))

    def _toolbar(self, view: str) -> None:
        """The tab's question, its views (the one shown in brackets and bold; a click or v) and its [i]."""
        self._q("#question", Label).update(Content(cockpit.tab_question(self.tab)))
        lang, parts = cockpit.lang(), []
        views = cockpit.tab_views(self.tab, self._narrow())
        for v in views if len(views) > 1 else ():
            word = cockpit.VIEW_LABELS[v][lang]
            parts += [(f"[{word}]", "bold") if v == view else (word, f"underline @click=app.set_view('{v}')"), "  "]
        views_of = self._q("#views", Static)
        views_of.update(Content.assemble(*parts, ("[i]", "@click=app.panel_help")))
        views_of.tooltip = (t("v: the tab's next view; ") if len(views) > 1 else "") + t("i: what this panel shows")

    def _bar(self) -> None:
        """The tab bar's words: each tab's name and count, its numbers alone when it is narrow or does not fit."""
        labels = cockpit.tab_labels(self.cockpit.snapshot(), self.tab, self.size.width, self.size.height)
        for name, label in labels.items():
            tab = self._q(f"#tab-{name}", Tab)
            if tab.label_text != label:
                tab.label = Content(label)
            key = cockpit.TABS[name]["key"]
            tip = f"{cockpit.tab_title(name)}{f' ({key})' if key else ''}: {cockpit.tab_question(name)}"
            if tab.tooltip != tip:  # its word and its key, whatever the bar shows of it
                tab.tooltip = tip

    def _focus_body(self) -> None:
        """The focus on the panel or card the tab last focused, else its first (once the layout has applied)."""
        shown = cockpit.tab_panels(self.tab, self._view())
        if not shown:  # the cards
            cards = self._base().query(Card)
            target = next((c for c in cards if c.id == self.card_focus), cards.first())
        else:
            last = self.tab_focus.get(self.tab)
            self.last_panel = last if last in shown else shown[0]
            target = self._q("#settings-table" if self.last_panel == "settings" else f"#{self.last_panel}")
        self._base().set_focus(target, scroll_visible=False)  # at once: the next key goes to it, not to what it left
        if not shown:
            self.call_after_refresh(target.scroll_visible, animate=False)  # once laid out: a card may be below the fold

    def _show(self, name: str) -> None:
        self._base().minimize()
        left, self.entered = set(self.entered), {}  # what a card filtered goes with its tab
        self.tab = name
        self._save()
        self._layout()
        self._focus_body()
        if left:
            self.draw(left)

    def open_card(self, tab: str) -> None:
        """A card's tab, already filtered as the card says, its rows all shown: the search cleared, the card's filter over
        the owner's; a filter not saved, gone when the tab is left."""
        card = next(c for c in cockpit.cards(self.cockpit.snapshot()) if c["tab"] == tab)
        for name in (*cockpit.tab_panels(tab), EVERY):  # the card's count, not what a search left of it
            self.queries.pop(name, None)
        self.action_tab(tab)
        self.entered = card["filters"]
        if self.entered:
            self.draw(set(self.entered))

    def action_card_move(self, dx: int, dy: int) -> None:
        """The arrows on a card: the next one on its row, the one above or below (the last, from a shorter row); nothing
        past an edge."""
        cards = list(self._base().query(Card))
        columns = 1 if self._narrow() else CARD_COLUMNS
        row, column = divmod(cards.index(self.focused) if self.focused in cards else 0, columns)
        row, column = row + dy, column + dx
        if 0 <= column < columns and row >= 0 and row * columns < len(cards):
            self._base().set_focus(cards[min(row * columns + column, len(cards) - 1)])

    def on_tabs_tab_activated(self, event: Tabs.TabActivated) -> None:
        """A click on the bar, or on a run's tab in the drawer. A key has shown its tab already (action_tab), and an event of an earlier key is stale:
        the bar's active tab is the one that counts."""
        event.stop()
        if event.tabs.id == "runs":
            self._drawer_tab(event)
            return
        name = event.tabs.active.removeprefix("tab-")
        if name != self.tab:
            self._show(name)

    def on_resize(self, event: events.Resize) -> None:
        if self.framed:
            self.call_after_refresh(self._resized)  # the app's own handler sets the size after this one

    def _resized(self) -> None:
        before = self.laid_out
        self._layout()
        self._draw_band()  # under 120 columns the band keeps CPU, RAM and the quota
        if self.laid_out != before or (not self.beside and self._base().focused is self._q("#side-body")):
            self._focus_body()  # the grid or the pane gone, on a narrower terminal: their focus with them
        elif isinstance(self.focused, Card):  # the cards rearranged: the focused one still in sight
            self.call_after_refresh(self.focused.scroll_visible, animate=False)

    def action_tab(self, name: str) -> None:
        if name == "resources" and name == self.tab:
            self.action_resources()  # 9 again, on its tab: what runs now
        elif not cockpit.TABS[name]["views"]:
            self.notify(cockpit.not_built(name), title=cockpit.tab_title(name), timeout=6)
        elif name == self.tab:  # its key again: the focus back on its body
            self._focus_body()
        else:
            self._q("#tabs", Tabs).active = f"tab-{name}"
            self._show(name)  # at once: the next key starts from this tab

    def _step_tab(self, step: int) -> None:
        built = cockpit.built_tabs()
        self.action_tab(built[(built.index(self.tab) + step) % len(built)])

    def action_next_tab(self) -> None:
        self._step_tab(+1)

    def action_prev_tab(self) -> None:
        self._step_tab(-1)

    def action_set_view(self, view: str) -> None:
        self._base().minimize()
        self.tab_views[self.tab] = view
        self._save()
        self._layout()
        self._focus_body()

    def action_next_view(self) -> None:
        views = cockpit.tab_views(self.tab, self._narrow())
        self.action_set_view(views[(views.index(self._view()) + 1) % len(views)])

    # --- the resources band: brain.resources' sampler in a worker every BAND_S (RES-1) ---

    def _sampler(self):
        if self.sampler is None:
            self.sampler = resources.Sampler(getattr(self.cockpit, "root", None))
        return self.sampler

    def _band_tick(self) -> None:
        if self.band_busy or (self.paused and self.band is not None):
            return
        self.band_busy = True
        self.run_worker(self._band_thread, thread=True, group="band", exit_on_error=False)

    def _band_thread(self) -> None:
        try:
            band = self._sampler().band()
        except Exception as exc:  # shown in the band, never fatal: the next tick reads again
            band = {"error": f"{type(exc).__name__}: {exc}"}
        self.call_from_thread(self._band_done, band)

    def _band_done(self, band: dict) -> None:
        self.band_busy = False
        self.band = band
        self._draw_band()

    def _draw_band(self) -> None:
        if self.band is None or not self.screen_stack:
            return
        parts = resources_view.band_parts(self.band, self.size.width < cockpit.NARROW_COLUMNS)
        text = Text()
        for i, (word, lv) in enumerate(parts):
            if i:
                text.append(" · ", style="dim")
            text.append(word + resources_view.SIGNS.get(lv, ""), style=LEVEL_STYLES.get(lv, ""))
        for band in self.screen_stack[0].query("#band"):
            band.update(text)

    def action_resources(self) -> None:
        """The resources' detail (brain resources' full sample), read in the screen's worker."""
        self.push_screen(ResourcesScreen(self._sampler()))

    # --- the engine's version: a background check, then u ---

    def _check_update(self) -> None:
        self.run_worker(self._update_thread, thread=True, group="update", exit_on_error=False)

    def _update_thread(self) -> None:
        try:
            info = update.check(getattr(self.cockpit, "root", None))
        except Exception:  # silent: the title keeps the installed version
            return
        self.call_from_thread(self._updated, info)

    def _updated(self, info: dict) -> None:
        self.update_info = info
        self.title = update.title(info)
        self.refresh_bindings()
        if update.applies(info):
            self.notify(t("brain {installed} lags the pin {pin}: u shows the installer's plan ({installer} -Apply)",
                          installed=info["installed"], pin=info["pin"], installer=info["installer"]), title="update", timeout=8)
        elif info.get("newer"):
            self.notify(t("brain {latest} is out (this is {installed}): u shows the update's plan", latest=info["latest"],
                          installed=info["installed"]), title="update", timeout=8)

    # --- reading, in a worker thread ---

    def tick(self, probe: bool | None = None, force: bool = False) -> None:
        if self.busy:
            if self.probing:
                self._waits()  # the probe's progress, project by project
            return
        if self.paused and not force and self.pending is None:
            return
        scope, self.pending = self.pending, None
        if scope is not None:
            probe = False  # the files of the new scope first; its probe at the next tick when it never ran
        elif probe is None:
            probe = self.want_probe or (time.monotonic() >= self.next_probe and self._cadence())
        if probe:
            self.want_probe = False
            self.next_probe = time.monotonic() + self._next_probe()
        self.busy, self.probing = True, probe
        self._subtitle()
        self.run_worker(lambda: self._read(probe, scope), thread=True, group="read", exit_on_error=False)

    def _cadence(self) -> bool | str:
        """``due``: only the sources whose turn came (brain.cockpit_probes); True for a cockpit without cadences."""
        return "due" if hasattr(self.cockpit, "due_in") else True

    def _next_probe(self) -> float:
        """Seconds before the next look at what is due: the shortest cadence."""
        if not hasattr(self.cockpit, "due_in"):
            return self.probe_s
        self.cockpit.probe_every = self.probe_s
        return max(1.0, self.probe_s * min(cockpit_probes.SHARES.values()))

    def _read(self, probe: bool | str, scope: str | None = None) -> None:
        want = False
        try:
            if scope is not None:
                self.cockpit.select(scope)
                want = self.cockpit.needs_probe() and self._cadence()   # never measured: all of it is due
            updated, error = self.cockpit.refresh(probe=probe), ""
        except Exception as exc:  # shown, never fatal: the next tick tries again
            updated, error = set(), f"{type(exc).__name__}: {exc}"
        self.call_from_thread(self._done, updated, error, want)

    def _done(self, updated: set[str], error: str, want: bool | str = False) -> None:
        probed, self.busy, self.probing = self.probing, False, False
        self.checked_at = cockpit._iso(time.time())
        self.want_probe = self.want_probe or want
        if error:
            self.notify(error, title="brain tui", severity="error")
        failed: dict[tuple, list[str]] = {}
        for name, e in (self.cockpit.snapshot().get("errors") or {}).items():
            failed.setdefault((e["at"], e["error"]), []).append(name)
        for (at, text), names in failed.items():  # each failed read notified once; its panels keep their content
            if (at, text) not in self.notified:
                self.notified.add((at, text))
                self.notify(f"{text} ({', '.join(names)}: the last content kept)", title="brain tui",
                            severity="error")
        if self._columns():
            updated = {*updated, *cockpit.PANELS}   # the plan and the plugged panels read with them too
        self.draw(updated)
        self._waits()
        self._scope_counts()
        if probed and not self.away and hasattr(self.cockpit, "keep"):   # for the next cockpit's first screen
            self.run_worker(self.cockpit.keep, thread=True, group="keep", exit_on_error=False)
        if self.pending is not None:
            self.tick()

    def _wait(self) -> str:
        """What a panel not probed yet waits for: the probe running, paused, or due in so many seconds."""
        progress = self.cockpit.snapshot().get("probing") or ({"what": "starting", "n": 0} if self.probing else None)
        due = None if self.want_probe else self.next_probe - time.monotonic()
        return cockpit.probe_wait(progress, due, self.paused)

    def _waits(self) -> None:
        """The probed panels not probed yet drawn again (their countdown, the probe's progress), and the subtitle."""
        panels = self.cockpit.snapshot()["panels"]
        waiting = {n for n in (*cockpit.PROBE_PANELS, *cockpit.GRAPHS_READ, *getattr(self.cockpit, "wanted", ()))
                   if panels.get(n) is None}
        if waiting:
            self.draw(waiting)
        self._subtitle()

    # --- drawing ---

    def _title(self, name: str, heading: str) -> str:
        """The key of the tab that opens the panel, its heading and its [i]; alone on the screen (its full view, a tab
        that is this panel), the scope before it (the breadcrumb)."""
        full = (getattr(self._base().maximized, "id", None) == name
                or cockpit.tab_panels(self.tab, self._view()) == (name,))
        crumb = f"{self.scope} > " if full else ""
        key = cockpit.TABS[cockpit.panel_tab(name)]["key"]  # none for a plugin's tab
        return escape(f"{crumb}{key + ' ' if key else ''}{heading} [i]")

    def _maximized(self, widget) -> None:
        self._titles()
        self.refresh_bindings()

    def _titles(self) -> None:
        panels = self.cockpit.snapshot()["panels"]
        for name in (*EVERY_FRAME, *cockpit.PLUGGED):
            panel = panels.get(cockpit.FRAMES.get(name, name))
            self._q(f"#{name}").border_title = self._title(name, cockpit.heading(name, panel))

    def _columns(self) -> bool:
        """The tables' columns for the scope (the project column only with several projects); True when changed."""
        multi = self.cockpit.multi
        if multi == self.multi:
            return False
        self.multi = multi
        for name in cockpit.COLUMNS:
            self._set_columns(name)
        return True

    def draw(self, updated: set[str]) -> None:
        snap = self.cockpit.snapshot()
        panels = snap["panels"]
        for name in (*EVERY_FRAME, *cockpit.PLUGGED):
            source = cockpit.FRAMES.get(name, name)  # a frame is drawn when the panel it reads changes
            if source not in updated or name == "settings":  # the settings are read when shown (_draw_settings)
                continue
            panel = panels.get(source)
            widget = self._q(f"#{name}")
            widget.border_title = self._title(name, cockpit.heading(name, panel))
            if name in ("plan", "traj", "path"):
                {"plan": self._draw_plan, "traj": self._draw_traj, "path": self._draw_path}[name](panel)
                continue
            if name in cockpit.BOARDS and name not in cockpit.TABLE_BOARDS:
                self._draw_board(name, snap)
                continue
            if name in cockpit.COLUMNS:
                self._fill(widget, name, panel, snap)
                continue
            lines = TEXTS[name](panel)
            body = lines[1:] if name != "digest" else lines
            if panel is None:  # not probed yet, or its first probe failed
                error = (snap.get("errors") or {}).get(source)
                body = [f"read failed: {error['error']} (read again at the next probe)" if error else self._wait()]
            self._q(f"#{name}-text", Static).update(Text("\n".join(body)))
            widget.border_subtitle = escape(self._failed_note(source, snap))
        if updated:
            self._bar()
            self._draw_cards()
            self._side_changed(updated)
        if "alerts" in updated:
            self._alerts_row()
        if "sessions" in updated and "plan" not in updated:   # the session on each item of the Tree
            self._plan_sessions(panels)

    def _failed_note(self, name: str, snap: dict) -> str:
        """A panel whose last read failed and that still shows its last content: the error and the data's time; one that
        shows what an earlier cockpit kept: its age."""
        error = (snap.get("errors") or {}).get(name)
        if snap["panels"].get(name) is None:
            return ""
        if not error:
            return cockpit.kept_note(snap) if name in cockpit.PROBE_PANELS else ""
        tz = self.settings["tz"]
        return (f"read failed {cockpit.when(error['at'], tz)}: {error['error']}; data of "
                f"{cockpit.when((snap.get('panel_at') or {}).get(name), tz)}")

    def _fill(self, table: DataTable, name: str, panel: dict | None, snap: dict | None = None) -> None:
        """The table's rows from the view, the view kept still. The same records in the same order: only the cells
        that changed are updated, the scroll and the cursor untouched. Otherwise the rows are rebuilt, the cursor
        on the record it was on (wherever the sort puts it, without scrolling to it), the scroll where it was."""
        view = self._shown_view(name)
        rows: list[tuple[str, tuple]] = []
        seen: set[str] = set()
        self.records[name] = {}
        chosen = self.chosen.get(name)
        cols = cockpit.columns(name, self.multi is not False, chosen)
        for r in cockpit.shown(name, panel, view, self.query_of(name)):
            cells = styled(name, r, cols, cockpit.cells(name, r, self.multi is not False, self.settings["tz"], chosen))
            key = base = cockpit.row_key(name, r)
            while key in seen:
                key = f"{base}#{len(seen)}"
            seen.add(key)
            rows.append((key, cells))
            self.records[name][key] = r
        if not rows:
            rows.append(self._empty_row(name, panel, view, snap))
        keys = [k for k, _ in rows]
        if table.row_count and keys == [k.value for k in table.rows]:
            columns = [c.key for c in table.ordered_columns]
            for key, cells in rows:
                for col, new, old in zip(columns, cells, table.get_row(key)):
                    if not same_cell(new, old):  # the line that says why may grow: its column follows
                        table.update_cell(key, col, new, update_width=key == "~empty")
        else:
            keep, row = None, table.cursor_row
            if table.row_count:
                try:
                    keep = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
                except Exception:  # the cursor out of the rows: keep its index
                    keep = None
            x, y = table.scroll_x, table.scroll_y
            table.clear()
            for key, cells in rows:
                table.add_row(*cells, key=key)
            if table.row_count:
                table.move_cursor(row=keys.index(keep) if keep in keys else min(row, table.row_count - 1),
                                  scroll=False)
            table.scroll_to(x, y, animate=False, immediate=True)
            self.call_after_refresh(table.scroll_to, x, y, animate=False)  # once the new rows have their size
        sub = cockpit.note(name, panel, view, self.query_of(name), sort=view is not None)
        if name == "queue" and (panel or {}).get("defaulted"):   # the defaults to review (brain decision defaulted)
            sub = f"{panel['defaulted']}; {sub}" if sub else panel["defaulted"]
        failed = self._failed_note(name, snap) if snap else ""
        table.border_subtitle = escape(f"{failed}; {sub}" if failed and sub else failed or sub)

    def _shown_view(self, name: str) -> dict | None:
        """A panel's view as shown: its own, and the filters a card opened it with (never saved)."""
        view = self.views.get(name)
        return {**view, **self.entered[name]} if view is not None and name in self.entered else view

    def _empty_row(self, name: str, panel: dict | None, view: dict | None, snap: dict | None) -> tuple[str, tuple]:
        """The one line of an empty table, which says why (no record behind it: Enter opens nothing)."""
        why = cockpit.why_empty(name, snap or {"panels": {name: panel}}, view, self.query_of(name), wait=self._wait())
        cols = cockpit.columns(name, self.multi is not False, self.chosen.get(name))
        at = cockpit.EMPTY_COLUMN[name] if cockpit.EMPTY_COLUMN[name] in cols else cols[0]  # its column may be hidden
        return "~empty", tuple(Text(why, style="italic") if c == at else "" for c in cols)

    def _draw_tables(self) -> None:
        self.draw({*cockpit.COLUMNS, *cockpit.TREE_BOARDS})

    def _subtitle(self) -> None:
        snap, tz = self.cockpit.snapshot(), self.settings["tz"]
        checked, changed = cockpit.when(self.checked_at, tz), cockpit.when(snap.get("read_at"), tz)
        probed = (cockpit.when(snap.get("probed_at"), tz) if snap.get("probed_at") else
                  f"{t('not yet')} ({cockpit.kept_note(snap)})" if snap.get("kept_at") else t("not yet"))
        scope = (f"{snap['scope']} -> {self.pending}" if self.pending and self.pending != snap["scope"]
                 else snap["scope"])
        files = t("files every {every}, checked {checked}, changed {changed}", every=_seconds(self.refresh_s), checked=checked,
                  changed=changed)
        probes = t("probes every {every}, run {at}", every=_seconds(self.probe_s), at=f"{probed}{self._cost(snap)}")
        self.sub_title = (f"{scope} | {files} | {probes} | {'UTC' if tz == 'utc' else 'local'}"
                          + (" | " + t("PAUSED (space resumes)") if self.paused else "")
                          + (f" | {self._wait()}" if self.probing else ""))
        due = None if self.want_probe else self.next_probe - time.monotonic()
        for status in self.screen_stack[0].query("#status") if self.screen_stack else ():  # none while the app closes
            status.update(Content(cockpit.bar_status(snap.get("read_at"), due, self.probing, self.paused, tz)))

    def _cost(self, snap: dict) -> str:
        """What the last read and the last probe took."""
        said = [f"{what} {_seconds(round(s, 1) if s >= 1 else s)}" for what, s in (snap.get("cost") or {}).items() if s]
        return f" ({', '.join(said)})" if said else ""

    # --- the view: scope, search, sort, filters ---

    def _save(self) -> bool:
        return bool(self.away) or cockpit.save_state(self._state())   # another brain's: not remembered

    def watch_theme(self, theme: str) -> None:
        """The theme picked in the command palette becomes the default one (saved with the settings)."""
        if self.is_mounted and theme != self.settings.get("theme", settings_.DEFAULT_THEME):  # its default: unset
            self.settings["theme"] = theme
            self._save()

    def on_select_changed(self, event: Select.Changed) -> None:
        if (event.select.id or "").startswith("chip-"):
            self.chip_changed(event)
            return
        if event.select.id != "scope" or event.value in (Select.BLANK, self.scope):
            return
        self.scope = self.pending = str(event.value)
        self._crumbs()
        self._save()
        self._subtitle()
        self.tick()
        self._focus_body()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "search":
            self._focus_body()
            if self.tab == "graphs" and event.value.strip():  # the words searched inside the graphs too
                self.action_graph_search(event.value)

    def action_graph_search(self, words: str = "") -> None:
        """The Graphs tab's query line (brain.tui_graphsearch): ``words`` run at once when given."""
        cp = self.cockpit
        self.push_screen(GraphSearchScreen(lambda w: graphtab.hits(cp.root, cp.projs, cp.every, w), words,
                                           scope=self.scope))

    def on_descendant_focus(self, event) -> None:
        panel = next((w for w in event.widget.ancestors_with_self if w.has_class("panel")), None)
        if panel is not None:
            self.last_panel = self.tab_focus[self.tab] = panel.id
            if self.framed and self.finder_of != self._finder_panel():
                self._finder()
        elif isinstance(event.widget, Card):
            self.card_focus = event.widget.id

    def on_data_table_header_selected(self, event: DataTable.HeaderSelected) -> None:
        name = event.data_table.id
        key = {column(c): k for c, k in cockpit.SORT_COLUMNS.get(name, {}).items()}.get(str(event.label))
        if key:
            v = self.views[name]
            self._set_view(name, {**v, "sort": key, "reverse": not v["reverse"] if v["sort"] == key else False})

    # --- the detail and its actions (brain.detail) ---

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        name = event.data_table.id
        if name == "settings-table":  # a click on a setting's row
            self.action_edit_setting()
            return
        r = self.records.get(name, {}).get(event.row_key.value)
        if r is None:
            return
        if self.beside:  # its detail is there: Enter goes to it, up to date
            self._side_read()
            self._q("#side-body").focus()
        else:
            self.open_detail(name, r)

    def open_detail(self, name: str, r: dict) -> None:
        try:
            d = detail.of(name, r, self.cockpit)
        except Exception as exc:  # a detail that cannot be read is shown as an error, never a crash
            self.notify(f"{type(exc).__name__}: {exc}", title="detail", severity="error")
            return
        self.push_screen(DetailScreen(d))

    def open_links(self, links: list[dict]) -> None:
        """A detail's links: the one there is, else a list to pick from."""
        if len(links) == 1:
            self.open_link(links[0])
        else:
            self.push_screen(LinkScreen(links), lambda i: self.open_link(links[i]) if i is not None else None)

    def open_link(self, x: dict) -> None:
        """A link of a detail: another item's detail, else the file in the editor or the PR in the browser."""
        if x["kind"] == "item":
            p = (getattr(self.cockpit, "choices", None) or {}).get(x.get("project"))
            self.push_screen(DetailScreen(detail.item(x["id"], p, detail._store(self.cockpit, p))))
            return
        _, terminal = detail.opener(x) if x["kind"] == "file" else (None, False)
        if terminal:  # a terminal editor ($EDITOR=vim): the screen is given back to it while it runs
            try:
                with self.suspend():
                    said = detail.open_link(x)
            except Exception as exc:  # suspending is not supported everywhere
                said = f"could not suspend the screen for $EDITOR: {exc}"
        else:
            said = detail.open_link(x)
        if said:
            self.notify(said, title="open")

    def start_action(self, a) -> None:
        """An action of a detail: its choice (an answer), then the confirmation of its exact commands, then its run."""
        why = cockpitroots.refused(self.away) if self.away else detail.refused()
        if not why and a.kind == "apply" and a.steps:
            why = commandblocks.WHY_NOT.get(commandblocks.policy_of(a), "")   # the block's own rule, whatever the key
        if why:
            self.notify(why, title=a.label, severity="error")
            return
        if a.kind == "answer":
            shown = next((s.d for s in self.screen_stack if isinstance(s, DetailScreen)), self.side_d)
            self.push_screen(AnswerScreen(a, shown["title"] if shown else a.ref),
                             lambda steps: self._confirm(a, steps) if steps else None)
        else:
            self._confirm(a, a.steps)

    def _confirm(self, a, steps: list[list[str]]) -> None:
        self.push_screen(ConfirmScreen(a, steps, terminal=self.apply_command(a) is not None, cockpit_terminal=(
            a.kind == "apply" and not a.handover and not ptyrun.missing())),
                         lambda run: self._run_action(a, run) if run else None)

    def _run_action(self, a, steps: list[list[str]] | str) -> None:
        if steps == IN_TERMINAL:
            self.open_terminal(str(a.cwd), self.apply_command(a), title=f"{a.label} {a.ref}")
            return
        if a.handover:
            self._hand_over(a, steps)
            return
        n, tty = None, steps == IN_COCKPIT
        steps = a.steps if tty else steps
        if a.kind == "apply":   # its output as it comes, in the drawer under the panels
            self._close_details()
            run = self.drawer_open(f"{a.label} {a.ref}", tty)
            n = self.run_shown
        else:
            self.notify(t("running: {command}", command=detail.shown(steps[0])), title=a.label)
            run = None
        self.run_worker(lambda: self._action_thread(a, steps, run, n, tty), thread=True, group="action", exit_on_error=False)

    def _action_thread(self, a, steps: list[list[str]], run=None, n: int | None = None,
                       tty: bool = False) -> None:
        try:
            results, error = detail.run(a, steps, **({"runner": run} if run else {}), **({"tty": True} if tty else {})), ""
        except Exception as exc:  # refused, or the runner itself failed: shown, never fatal
            results, error = [], f"{type(exc).__name__}: {exc}"
        self.call_from_thread(self._action_done, a, steps, results, error, n)

    def _close_details(self) -> None:
        while isinstance(self.screen, DetailScreen):
            self.pop_screen()

    def _action_done(self, a, steps: list[list[str]], results: list[dict], error: str, n: int | None = None) -> None:
        ok = not error and len(results) == len(steps) and all(r["exit"] == 0 for r in results)
        self.notify(error or detail.summary(results), title=f"{a.label} {a.ref}",
                    severity="information" if ok else "error", timeout=12)
        if ok:
            self._close_details()  # the entry changed: back to the panels
        elif n is None and results:   # an answer or a done that failed: what it printed, in the drawer
            self._close_details()
            self.drawer_open(f"{a.label} {a.ref}")
            n = self.run_shown
        if n is not None:
            self.drawer_done(n, results, ok, error)
        self._acted()

    def _acted(self) -> None:
        """Something the owner ran has ended: what it changed is read again."""
        self._side_acted()
        self._draw_settings()  # a module switched, a profile set: the page says it now
        self.tick(force=True)  # the panels read again: the DDR answered, the stamp written

    def _hand_over(self, a, steps: list[list[str]]) -> None:
        """An engine install (INST-2): the cockpit holds the engine's files open (PyYAML's _yaml.pyd on Windows), so
        the steps run in a window once it has exited; it writes the handover, logged as the owner's action, and
        exits, and brain.tui.run starts the window, which relaunches brain tui with the same arguments."""
        if self.running():
            self.notify(t("a command still runs in the drawer: wait for it, or stop it (x)"), title=a.label, severity="error")
            return
        try:
            self.handover = handover.prepare(a, steps)
        except Exception as exc:  # refused, or the script could not be written: shown, the cockpit stays
            self.notify(f"{type(exc).__name__}: {exc}", title=f"{a.label} {a.ref}", severity="error", timeout=12)
            return
        self.exit()

    def _set_view(self, name: str, view: dict | None) -> None:
        if view is None:
            return
        self.views[name] = cockpit.view_of(name, view)
        self._save()
        self.draw({name})

    def _view_panel(self) -> str | None:
        w = self.focused
        return w.id if isinstance(w, DataTable) and w.id in cockpit.SORTS else None

    def action_next_sort(self) -> None:
        name = self._view_panel()
        if name:
            v, keys = self.views[name], cockpit.SORTS[name]
            self._set_view(name, {**v, "sort": keys[(keys.index(v["sort"]) + 1) % len(keys)], "reverse": False})

    def action_reverse(self) -> None:
        name = self._view_panel()
        if name:
            self._set_view(name, {**self.views[name], "reverse": not self.views[name]["reverse"]})

    def action_filters(self) -> None:
        name = self._view_panel()
        if name:
            panel = self.cockpit.snapshot()["panels"].get(name)
            self.push_screen(ViewScreen(name, self._shown_view(name), panel), lambda v: self._chosen_view(name, v))

    def _chosen_view(self, name: str, view: dict | None) -> None:
        """The filters dialog's answer: what it shows is the owner's now, a card's filter with it; Cancel changes nothing."""
        if view is not None:
            self.entered.pop(name, None)
            self._set_view(name, view)

    # --- keys ---

    def action_quit(self) -> None:
        self.leave(self.exit)

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        if self.typing_now() and action in TYPED_OVER:
            return False
        if action in PANEL_ACTIONS and len(self.screen_stack) > 1:  # a dialog or a detail is open: its keys only
            return False
        if action in ("side_act", "side_open"):
            return self._side_allows(action, parameters)
        rule = {  # each key's own rule, else it works
            "back": lambda: self.searched() or self.screen.maximized is not None or self.tab != "overview",
            # a panel's table focused; the palette calls action_columns with its own
            "columns": lambda: isinstance(self.focused, DataTable) and self.focused.id in cockpit.COLUMNS,
            "plan_axis": lambda: isinstance(self.focused, PlanTree),
            "plan_urgent": lambda: isinstance(self.focused, PlanTree),
            "board_axis": lambda: isinstance(self.focused, BoardTree) and bool(cockpit.board_axes(self.focused.id)),
            "board_only": lambda: isinstance(self.focused, BoardTree) and bool(cockpit.BOARDS[self.focused.id].only),
            "board_do": lambda: isinstance(self.focused, BoardTree) and self.focused.action_of() is not None,
            "what_if": lambda: self.tab == "milestones",
            "graph_search": lambda: self.tab == "graphs",  # the Graphs tab's query line
            "drawer": lambda: bool(self.runs),
            "drawer_stop": lambda: getattr(self.runs.get(self.run_shown or 0), "state", "") == "running",
            "next_view": lambda: len(cockpit.tab_views(self.tab, self._narrow())) > 1,  # a tab with several views
            "toggle_max": lambda: len(cockpit.tab_panels(self.tab, self._view())) > 1,  # one panel: full already
            # hidden until a newer one is out, or the installed one lags the pin
            "update": lambda: bool((self.update_info or {}).get("newer") or update.applies(self.update_info)),
            **dict.fromkeys(SETTING_ACTIONS, self._settings_allows)}.get(action)
        return True if rule is None else rule()

    def action_back(self) -> None:
        """Escape, one step at a time (spec cockpit-ux-round2 §4.0.5): the search, a full view, then the overview."""
        if self.searched():
            self.action_clear_search()
        elif self.screen.maximized is not None:
            self.action_toggle_max()
        else:
            self.action_tab("overview")

    def action_panel_help(self, name: str | None = None) -> None:
        own = self.tab if not cockpit.tab_panels(self.tab, self._view()) else self.last_panel  # the cards: the tab's own
        self.push_screen(PanelHelp(name or own))

    def on_click(self, event: events.Click) -> None:
        """A click on a panel's frame, its top line (the [i] in its title): that panel's help."""
        panel = next((w for w in (event.widget.ancestors_with_self if event.widget else ()) if w.has_class("panel")),
                     None)
        if panel is not None and event.screen_y == panel.region.y:
            self.action_panel_help(panel.id)

    def action_update(self) -> None:
        """The engine the brain wants, on the owner's gesture, never the cockpit's own. When the installed engine
        lags the pin and the brain declares its installer (INST-1), the installer's plan (run without -Apply) in the
        confirmation, then -Apply on Run; else, when a newer tag is out (UPD-2), brain update's plan (brain update
        --check), then brain update --yes. Run hands over to a window that installs, then relaunches the cockpit."""
        info = self.update_info or {}
        then = ("Run closes the cockpit: a new window waits for it to exit, runs {cmd} there (its output stays in the "
                "window, a failure says so before anything else), then relaunches brain tui with the same arguments.")
        if update.applies(info):
            inst = info["installer"]
            self.start_action(detail.Action(
                kind="apply", label="Install", project="brain", ref=f"pin {info['pin']}", cwd=Path(info["root"]),
                steps=[[inst, "-Apply"]], preview=[inst], handover=True,
                plan=[f"brain {info['installed']} is installed and config.json engine.pin is {info['pin']}: the "
                      f"brain's installer ({inst}, config.json engine.installer) installs the pinned engine.",
                      then.format(cmd=f"{inst} -Apply")]))
        elif info.get("newer"):
            self.start_action(detail.Action(
                kind="apply", label="Update", project="brain", ref=f"v{info['latest']}", cwd=paths.brain_home(),
                steps=[["brain", "update", "--yes"]], preview=["brain", "update", "--check"], handover=True,
                plan=[f"Installs brain v{info['latest']} into the brain's venv and swaps its launcher; a pinned "
                      "brain's config.json engine.pin is then written, committed and brain sync run when the brain "
                      "declares no installer of its own (COMPAT-5), else left to move by a reviewed PR: the plan "
                      "below says which.",
                      then.format(cmd="brain update --yes")]))

    def action_pause(self) -> None:
        self.paused = not self.paused
        self._waits()

    def action_toggle_tz(self) -> None:
        self.settings["tz"] = "utc" if self.settings["tz"] == "local" else "local"
        self._save()
        self._subtitle()
        self.draw({"alerts"})

    def action_keys(self) -> None:
        if self.screen.query("HelpPanel"):
            self.action_hide_help_panel()
        else:
            self.action_show_help_panel()

    def action_read_all(self) -> None:
        self.want_probe = True
        self.tick(force=True)
        self._draw_settings()

    def _interval(self, step: int) -> None:
        i = min(range(len(INTERVALS)), key=lambda k: abs(INTERVALS[k] - self.refresh_s))
        self.refresh_s = INTERVALS[max(0, min(len(INTERVALS) - 1, i + step))]
        self._restart_timer()
        self._subtitle()

    def action_faster(self) -> None:
        self._interval(-1)

    def action_slower(self) -> None:
        self._interval(+1)

    def action_toggle_max(self) -> None:
        if self.screen.maximized is not None:
            self.screen.minimize()
        else:
            self.screen.maximize(self._q(f"#{self.last_panel}"))


# what the cockpit's own keys do, off while a command's terminal has them (brain.tui_terminal)
TYPED_OVER = frozenset(b.action.removeprefix("app.").partition("(")[0] for cls in (*CockpitApp.__mro__, Drawer)
                       for b in vars(cls).get("BINDINGS", ()) if isinstance(b, Binding)) - {"drawer_keys"}


def run(cp, refresh: float = cockpit.REFRESH_S, probe: float = cockpit.PROBE_S, views: dict[str, dict] | None = None,
        search: str | dict = "", settings: dict | None = None, tab: str | None = None,
        tabs: dict[str, dict] | None = None, columns: dict[str, dict] | None = None,
        queries: dict[str, str] | None = None) -> int | str:
    """The cockpit until it is left: its exit code, or the other brain picked (brain.cockpitroots)."""
    app = CockpitApp(cp, refresh, probe, views, search, settings, tab, tabs, columns, queries)
    app.run()
    if app.handover:  # an install handed over: the window starts once the app is gone (brain.handover)
        return handover.start(app.handover)
    return 0 if app.next_brain is None else app.next_brain
