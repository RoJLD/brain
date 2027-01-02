"""The cockpit's dialogs (``brain tui``, the ``tui`` extra): a panel's filters and sort, its help, a row's detail and its
links, the answer to a decision, the confirmation of a command and what it printed. Each is a modal screen on top of the
panels; the app (``brain.tui``) opens them, runs what they return, and holds the panels' keys off while one is open.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.markup import escape
from textual.widgets import (Button, Checkbox, Footer, Input, Label, OptionList, RadioButton, RadioSet, Select,
                             SelectionList, Static)
from textual.widgets.selection_list import Selection

from . import cockpit, commandblocks, config, detail, termtext, tui_blocks
from .cockpitwords import column, head, t
from .tui_words import Dialog


def detail_lines(d: dict) -> Iterator[Static]:
    """A detail's sections as widgets, one a line (a wrapped line keeps its indent), then its commands as blocks."""
    blocks = tui_blocks.widgets(d)
    for i, (heading, lines) in enumerate(commandblocks.sections(d, [w.block for w in blocks])):
        yield Static(Text(head(heading), style="bold"), classes="heading" + (" first" if not i else ""))
        for line in lines:
            yield Static(Text(line), classes="line")
    yield from blocks


class ViewScreen(Dialog):
    """One panel's filters and sort: Apply keeps them, Reset brings the defaults back, Escape changes nothing."""
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    CSS = """
    ViewScreen { align: center middle; }
    #dialog { width: 64; height: auto; border: round $accent; padding: 1 2; background: $surface; }
    #dialog .field { margin-top: 1; color: $text-muted; }
    #buttons { height: auto; margin-top: 1; }
    #buttons Button { margin-right: 1; }
    """

    def __init__(self, name: str, view: dict | None, panel: dict | None) -> None:
        super().__init__()
        self.panel_name, self.view, self.panel = name, cockpit.view_of(name, view), panel

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(t("{panel}: filters and sort", panel=cockpit.title(self.panel_name)))
            for field in cockpit.FILTERS[self.panel_name]:
                values = cockpit.choices(self.panel_name, field, self.panel)
                if self.view[field] not in values:
                    values = (*values, self.view[field])
                yield Label(t(field.capitalize()), classes="field")
                yield Select([(v, v) for v in values], value=self.view[field], allow_blank=False, id=f"f-{field}")
            yield Label(t("Sort"), classes="field")
            yield Select([(k, k) for k in cockpit.SORTS[self.panel_name]], value=self.view["sort"],
                         allow_blank=False, id="sort")
            yield Checkbox(t("Reversed order"), self.view["reverse"], id="reverse")
            with Horizontal(id="buttons"):
                yield Button(t("Apply"), variant="primary", id="apply")
                yield Button(t("Reset"), id="reset")
                yield Button(t("Cancel"), id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "apply":
            view = {f: self.query_one(f"#f-{f}", Select).value for f in cockpit.FILTERS[self.panel_name]}
            self.dismiss({**view, "sort": self.query_one("#sort", Select).value,
                          "reverse": self.query_one("#reverse", Checkbox).value})
        elif event.button.id == "reset":
            self.dismiss(cockpit.view_of(self.panel_name))
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class SettingScreen(Dialog):
    """One of the cockpit's own settings (brain.settings, the Settings tab's Cockpit page): a choice or a value typed;
    Save keeps it (the text typed or picked), Default removes it, Escape changes nothing. The app checks the value
    (brain.settings.parse) and saves tui.json."""
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    CSS = """
    SettingScreen { align: center middle; }
    #setting { width: 72; max-width: 100%; height: auto; border: round $accent; padding: 1 2; background: $surface; }
    #setting .field { margin-top: 1; color: $text-muted; }
    #setting-buttons { height: auto; margin-top: 1; }
    #setting-buttons Button { margin-right: 1; }
    """

    def __init__(self, setting, current: str) -> None:
        super().__init__()
        self.setting, self.current = setting, current

    def compose(self) -> ComposeResult:
        s = self.setting
        with Vertical(id="setting"):
            yield Label(Text(f"{s.key}: {s.value}", style="bold"))
            yield Label(Text(t("from {source}", source=s.source)), classes="field")
            if s.edit == "choice" and s.choices:
                options = list(s.choices) if self.current in s.choices else [*s.choices, self.current]
                yield Select([(c, c) for c in options], value=self.current, allow_blank=False, id="setting-value")
            else:
                hint = "500ms, 2s, 5m..." if s.edit == "duration" else t("empty: the default")
                yield Input(value=self.current, placeholder=hint, id="setting-value")
            yield Label(Text(t("default: {value}", value=s.default)), classes="field")
            with Horizontal(id="setting-buttons"):
                yield Button(t("Save"), variant="primary", id="save")
                yield Button(t("Default"), id="default")
                yield Button(t("Cancel"), id="cancel")

    def _value(self) -> str:
        widget = self.query_one("#setting-value")
        return str(widget.value) if widget.value not in (None, Select.BLANK) else ""

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.dismiss(("set", self._value()))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self.dismiss(("set", self._value()))
        elif event.button.id == "default":
            self.dismiss(("set", ""))
        else:
            self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ChoiceScreen(Dialog):
    """A wizard's choice (brain.wizards): Enter picks one, Escape none."""
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    CSS = """
    ChoiceScreen { align: center middle; }
    #choice { width: 64; max-width: 100%; height: auto; max-height: 80%; border: round $accent; padding: 1 2;
              background: $surface; }
    """

    def __init__(self, title: str, labels: list[str]) -> None:
        super().__init__()
        self.title_text, self.labels = title, labels

    def compose(self) -> ComposeResult:
        with Vertical(id="choice"):
            yield Label(Text(self.title_text, style="bold"))
            yield OptionList(*(Text(x) for x in self.labels), id="choices")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        self.dismiss(event.option_index)

    def action_cancel(self) -> None:
        self.dismiss(None)


class AskScreen(Dialog):
    """A word a wizard asks before its plan (a folder): Enter keeps it, Escape or an empty one cancels."""
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    CSS = """
    AskScreen { align: center middle; }
    #ask { width: 72; max-width: 100%; height: auto; border: round $accent; padding: 1 2; background: $surface; }
    """

    def __init__(self, title: str, prompt: str) -> None:
        super().__init__()
        self.title_text, self.prompt = title, prompt

    def compose(self) -> ComposeResult:
        with Vertical(id="ask"):
            yield Label(Text(self.title_text, style="bold"))
            yield Label(Text(self.prompt))
            yield Input(id="ask-value")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.dismiss(event.value.strip() or None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ColumnsScreen(Dialog):
    """One table's columns: space shows or hides the one under the cursor, Up and Down (shift+up, shift+down) move it, and
    a limit for its titles; Apply keeps them, Reset brings the defaults back, Escape changes nothing."""
    BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("shift+up", "move(-1)", "Move up"),
                Binding("shift+down", "move(1)", "Move down")]
    CSS = """
    ColumnsScreen { align: center middle; }
    #columns { width: 64; max-width: 100%; max-height: 100%; height: auto; border: round $accent; padding: 1 2;
               background: $surface; }
    #columns .field { margin-top: 1; color: $text-muted; }
    #column-list { height: auto; }
    #columns-buttons { height: auto; margin-top: 1; }
    #columns-buttons Button { margin-right: 1; min-width: 8; }
    """

    def __init__(self, name: str, chosen: dict | None) -> None:
        super().__init__()
        self.panel_name, self.width = name, (chosen or {}).get("width") or 0
        self.on = list(cockpit.columns(name, True, chosen))
        self.order = [*self.on, *(c for c in cockpit.every_column(name) if c not in self.on)]

    def _selections(self, selected) -> list[Selection]:
        return [Selection(column(c), c, c in selected) for c in self.order]

    def _fit(self) -> None:
        """The list scrolls so that the buttons stay on the screen; on a very short terminal the dialog scrolls too."""
        self.query_one("#column-list", SelectionList).styles.max_height = max(5, self.app.size.height - 15)

    def on_mount(self) -> None:
        self._fit()

    def on_resize(self, event: events.Resize) -> None:
        self._fit()

    def compose(self) -> ComposeResult:
        dialog = VerticalScroll(id="columns")
        dialog.can_focus = False  # its fields take the focus, not its scroll
        with dialog:
            yield Label(t("{panel}: columns, in order (space shows or hides)", panel=cockpit.title(self.panel_name)))
            yield SelectionList(*self._selections(self.on), id="column-list")
            yield Label(t("The longest a value of {column} may be", column=column(cockpit.EMPTY_COLUMN[self.panel_name])),
                        classes="field")
            yield Select([(t("no limit") if w == 0 else str(w), w) for w in cockpit.TITLE_WIDTHS], value=self.width,
                         allow_blank=False, compact=True, id="title-width")
            with Horizontal(id="columns-buttons"):
                yield Button(t("Up"), id="up")
                yield Button(t("Down"), id="down")
                yield Button(t("Apply"), variant="primary", id="apply")
                yield Button(t("Reset"), id="reset")
                yield Button(t("Cancel"), id="cancel")

    def action_move(self, step: int) -> None:
        """The column under the cursor one place up or down, the cursor with it."""
        table = self.query_one("#column-list", SelectionList)
        i, selected = table.highlighted, set(table.selected)
        if i is None or not 0 <= i + step < len(self.order):
            return
        self.order[i], self.order[i + step] = self.order[i + step], self.order[i]
        table.clear_options()
        table.add_options(self._selections(selected))
        table.highlighted = i + step

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button = event.button.id
        if button in ("up", "down"):
            self.action_move(-1 if button == "up" else 1)
        elif button == "apply":
            selected = set(self.query_one("#column-list", SelectionList).selected)
            self.dismiss({"shown": [c for c in self.order if c in selected],
                          "width": self.query_one("#title-width", Select).value})
        else:
            self.dismiss({} if button == "reset" else None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class PanelHelp(Dialog):
    """A panel's help (cockpit.HELP): Escape, Enter or i closes it."""
    BINDINGS = [Binding("escape,enter,i", "close", "Close")]
    CSS = """
    PanelHelp { align: center middle; }
    #help { width: 90; max-width: 95%; height: auto; border: round $accent; padding: 1 2; background: $surface; }
    """

    def __init__(self, name: str) -> None:
        super().__init__()
        self.panel_name = name

    def compose(self) -> ComposeResult:
        with Vertical(id="help"):
            yield Label(f"[b]{escape(cockpit.heading(self.panel_name, None).split(' (')[0].split(':')[0])}[/b]")
            yield Static(Text("\n".join(cockpit.help_lines(self.panel_name))))

    def action_close(self) -> None:
        self.dismiss(None)


class ResourcesScreen(Dialog):
    """The resources' detail (``brain resources``, brain.resources' full sample: docker stats and the stores' walks
    take seconds), read in this screen's worker: r reads it again, Escape or 9 closes it."""
    BINDINGS = [Binding("escape,9", "close", "Close"), Binding("r", "read", "Read again")]
    CSS = """
    ResourcesScreen { align: center middle; }
    #resources { width: 95%; height: 90%; border: round $accent; padding: 0 1; background: $surface; }
    #resources-body { width: auto; }
    """

    def __init__(self, sampler) -> None:
        super().__init__()
        self.sampler, self.busy = sampler, False

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="resources"):
            yield Label(Text("Resources (brain resources)", style="bold"))
            yield Static(Text("reading: the processes, docker stats and the stores' sizes...", style="italic"),
                         id="resources-body")
        yield Footer()

    def on_mount(self) -> None:
        self.action_read()

    def action_read(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.run_worker(self._read, thread=True, group="resources", exit_on_error=False)

    def _read(self) -> None:
        from textual.worker import get_current_worker

        from . import resources, resources_containers, resources_view
        worker = get_current_worker()
        try:  # asked between the sample's steps: closing the screen or quitting never waits on the whole read
            lines = resources_view.render(self.sampler.sample(stop=lambda: worker.is_cancelled,
                                                              docker_timeout=resources_containers.TUI_DOCKER_TIMEOUT))
            lines += resources_view.machine_rows(self._machines())
        except resources.Cancelled:
            return
        except Exception as exc:  # said in the screen, never fatal
            lines = [f"the sample failed: {type(exc).__name__}: {exc}"]
        if not worker.is_cancelled:
            self.app.call_from_thread(self._show, lines)

    def _machines(self) -> list[dict]:
        """The Fleet's machines; none where nothing of it can be read: the sample stays."""
        from . import compiled, config, fleet
        try:
            cfg = config.load(getattr(self.sampler, "root", None))
            return fleet.rows(compiled.machines(cfg), fleet.published(cfg, cfg.root)[0], cfg.data)
        except Exception:  # noqa: BLE001 - brain status --machines says why
            return []

    def _show(self, lines: list[str]) -> None:
        self.busy = False
        if self.is_attached:
            self.query_one("#resources-body", Static).update(Text("\n".join(lines)))

    def action_close(self) -> None:
        self.workers.cancel_group(self, "resources")  # the read in flight stops at its next step
        self.dismiss(None)


class DetailScreen(Dialog):
    """A row's detail (brain.detail): o opens a link, a, d and A run its actions after a confirmation; Escape goes
    back."""
    BINDINGS = [Binding("escape", "close", "Back"), Binding("o", "open", "Open"),
                Binding("a", "act('answer')", "Answer"), Binding("d", "act('done')", "Done"),
                Binding("A", "act('apply')", "Apply", key_display="A"), Binding("c", "block('copy')", "Copy"),
                Binding("T", "block('terminal')", "Terminal", key_display="T")]
    CSS = """
    DetailScreen { align: center middle; }
    #detail { width: 96%; height: 92%; border: round $accent; background: $surface; padding: 0 1; }
    #detail-title { text-style: bold; width: 1fr; margin-bottom: 1; }
    #detail-body { height: 1fr; }
    #detail-body .heading { margin-top: 1; }
    #detail-body .heading.first { margin-top: 0; }
    #detail-body .line { padding-left: 2; }
    #detail-foot { height: auto; color: $text-muted; margin-top: 1; }
    """

    def __init__(self, d: dict) -> None:
        super().__init__()
        self.d = d
        self.acts = {a.kind: a for a in d["actions"]}

    def compose(self) -> ComposeResult:
        with Vertical(id="detail"):
            yield Label(Text(self.d["title"]), id="detail-title")
            with VerticalScroll(id="detail-body"):
                yield from detail_lines(self.d)
            yield Static(Text(detail_foot(self.d)), id="detail-foot")
        yield Footer()

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        if action == "open":
            return bool(self.d["links"])
        if action == "act":
            return parameters[0] in self.acts and not commandblocks.why_not(self.acts[parameters[0]])
        if action == "block":
            return tui_blocks.first_block(self, parameters[0]) is not None
        return True

    def action_block(self, what: str) -> None:
        b = tui_blocks.first_block(self, what)
        if b is not None:
            getattr(b, f"action_{what}")()

    def action_close(self) -> None:
        self.dismiss(None)

    def action_open(self) -> None:
        self.app.open_links(self.d["links"])

    def action_act(self, kind: str) -> None:
        self.app.start_action(self.acts[kind])


def detail_foot(d: dict) -> str:
    keys = {"answer": "a", "done": "d", "apply": "A"}
    acts = "; ".join(f"{keys[a.kind]} {a.label}: " + ("; then ".join(detail.shown(s) for s in a.steps) if a.steps
                                                       else "brain decision answer ... --via tui --by "
                                                       + config.owner_of())  # the id --by writes
                     for a in d["actions"] if not commandblocks.why_not(a))   # its block says why, and copies it
    parts = [f"o opens: {termtext.visible(', '.join(x['label'] for x in d['links'][:4]))}"
             + (f" (+{len(d['links']) - 4})" if len(d["links"]) > 4 else "")] if d["links"] else []
    if acts:
        parts.append(("Actions, refused here: " + d["refused"] + ". " if d.get("refused") else "Actions: ") + acts)
    return "\n".join(parts)


class LinkScreen(Dialog):
    """The links of a detail: Enter opens the one picked, Escape none."""
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    CSS = """
    LinkScreen { align: center middle; }
    #links { width: 90%; max-height: 80%; border: round $accent; background: $surface; }
    """

    def __init__(self, links: list[dict]) -> None:
        super().__init__()
        self.links = links

    def compose(self) -> ComposeResult:
        yield OptionList(*(Text(detail.link_text(x)) for x in self.links), id="links")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option_index)

    def action_cancel(self) -> None:
        self.dismiss(None)


class AnswerScreen(Dialog):
    """Answer a decision: one option (or several when it is multiple choice), an other answer, notes; Answer goes
    to the confirmation, Escape changes nothing."""
    BINDINGS = [Binding("escape", "cancel", "Cancel")]
    CSS = """
    AnswerScreen { align: center middle; }
    #answer { width: 90%; height: auto; max-height: 92%; border: round $accent; padding: 1 2; background: $surface; }
    #answer .field { margin-top: 1; color: $text-muted; }
    #answer Input { margin-top: 1; }
    #answer-buttons { height: auto; margin-top: 1; }
    #answer-buttons Button { margin-right: 1; }
    """

    def __init__(self, a, title: str) -> None:
        super().__init__()
        self.a, self.title_text = a, title

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="answer"):
            yield Label(Text(self.title_text, style="bold"))
            yield Label(t("Pick one or more options") if self.a.multi else t("Pick one option"), classes="field")
            labels = [Text(detail.option_text(o)) for o in self.a.options]
            if self.a.multi:
                for i, label in enumerate(labels):
                    yield Checkbox(label, id=f"opt-{i}")
            else:
                yield RadioSet(*(RadioButton(label) for label in labels), id="options")
            yield Input(placeholder=t("Other: {owner}'s own answer, free text", owner=config.name_of()), id="other")
            yield Input(placeholder=t("Notes (optional)"), id="notes")
            with Horizontal(id="answer-buttons"):
                yield Button(t("Answer"), variant="primary", id="ok")
                yield Button(t("Cancel"), id="cancel")

    def picked(self) -> list[str]:
        labels = [o["label"] for o in self.a.options]
        if self.a.multi:
            return [lab for i, lab in enumerate(labels) if self.query_one(f"#opt-{i}", Checkbox).value]
        i = self.query_one("#options", RadioSet).pressed_index
        return [labels[i]] if i >= 0 else []

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id != "ok":
            self.dismiss(None)
            return
        try:
            steps = detail.answer_steps(self.a, self.picked(), self.query_one("#other", Input).value,
                                        self.query_one("#notes", Input).value)
        except ValueError as exc:
            self.notify(str(exc), severity="warning")
            return
        self.dismiss(steps)

    def action_cancel(self) -> None:
        self.dismiss(None)


IN_TERMINAL = "terminal"   # the confirmation's other answers: run it in a terminal of its own
IN_COCKPIT = "cockpit"     # or in one the drawer draws (brain.ptyrun)


class ConfirmScreen(Dialog):
    """The exact commands an action runs, in their folder, before they run: Run (y) or Cancel (n, Escape). An action
    marked done takes an optional note."""
    BINDINGS = [Binding("escape,n", "cancel", "Cancel"), Binding("y", "run", "Run"),
                Binding("t", "terminal", "Run in a terminal"), Binding("d", "cockpit", "Run in the cockpit's terminal"),
                Binding("c", "copy", "Copy")]
    CSS = """
    ConfirmScreen { align: center middle; }
    #confirm { width: 90%; height: auto; max-height: 92%; border: thick $warning; padding: 1 2; background: $surface; }
    #confirm .field { margin-top: 1; color: $text-muted; }
    #confirm-buttons { height: auto; margin-top: 1; }
    #confirm-buttons Button { margin-right: 1; }
    """

    def __init__(self, a, steps: list[list[str]], terminal: bool = False, cockpit_terminal: bool = False) -> None:
        super().__init__()
        self.a, self.steps = a, steps
        self.ways = {"terminal": terminal, "cockpit": cockpit_terminal}   # a terminal of its own, or one the drawer draws

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="confirm"):
            yield Label(Text(t("{action}: run as {owner}, logged as their action?",
                               action=f"{t(self.a.label)} {self.a.ref}", owner=config.name_of()), style="bold"))
            yield Label(Text(termtext.visible(f"in {self.a.cwd}")), classes="field")
            yield Static(Text("\n".join(f"$ {detail.shown(s)}" for s in self.steps)), id="commands")
            yield Static(Text("\n".join(self.a.plan)), classes="field")
            if self.a.preview:
                yield Static(Text(t("The plan: running {command}...", command=detail.shown(self.a.preview))), id="plan")
            if self.a.note:
                yield Input(placeholder=t("Note: what was done (granted by an allow rule, done once...), optional"),
                            id="note")
            with Horizontal(id="confirm-buttons"):
                yield Button(t("Run (y)"), variant="warning", id="run")
                if self.ways["terminal"]:
                    yield Button(t("In a terminal (t)"), id="terminal", disabled=bool(self.a.preview),
                                 tooltip=t("for a question or a password: the terminal asks again, then runs it"))
                if self.ways["cockpit"]:
                    yield Button(t("In the cockpit's terminal (d)"), id="cockpit", disabled=bool(self.a.preview),
                                 tooltip=t("drawn in the drawer; what it prints is neither kept nor logged"))
                yield Button(t("Cancel (n)"), id="cancel")

    def on_mount(self) -> None:
        run = self.query_one("#run", Button)
        run.focus()
        if self.a.preview:  # an apply's plan first (install.ps1 without -Apply): Run waits for it
            run.disabled = True
            self.run_worker(self._plan, thread=True, exit_on_error=False)

    def _plan(self) -> None:
        plan = replace(self.a, kind="plan", label="Plan", steps=[self.a.preview], preview=None)
        try:
            res = detail.run(plan, plan.steps)
        except Exception as exc:  # refused, or the runner failed: shown in the dialog
            res = [{"command": detail.shown(self.a.preview), "exit": None, "seconds": 0,
                    "output": f"{type(exc).__name__}: {exc}"}]
        self.app.call_from_thread(self._planned, res)

    def _planned(self, res: list[dict]) -> None:
        r = res[0]
        head = f"The plan ({r['command']}): " + ("" if r["exit"] == 0 else f"failed, exit {r['exit']}; ")
        self.query_one("#plan", Static).update(Text(head + "\n" + (r["output"] or "(no output)"),
                                                     style="" if r["exit"] == 0 else "red"))
        run = self.query_one("#run", Button)
        if self.a.gated and r["exit"] != 0:  # a wizard's apply waits for a plan that passes: Cancel only
            self.query_one("#cancel", Button).focus()
            return
        for b in self.query("#run, #terminal, #cockpit").results(Button):
            b.disabled = False
        run.focus()

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        if action == "run":  # y waits for the plan as the button does
            return not self.query_one("#run", Button).disabled
        return self._ready() and self.ways[action] if action in self.ways else True

    def _ready(self) -> bool:
        """Every way to run waits for the plan, as Run does."""
        return not self.query_one("#run", Button).disabled

    def action_copy(self) -> None:
        a = replace(self.a, steps=self.steps)
        self.app.copy_command(commandblocks.line_for(a), a.label, commandblocks.altered_by(a))

    def action_cockpit(self) -> None:
        self.dismiss(IN_COCKPIT)

    def action_terminal(self) -> None:
        self.dismiss(IN_TERMINAL)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "run":
            self.action_run()
        elif event.button.id in self.ways:
            if not self._ready():   # never an apply before its plan passed
                return
            self.dismiss({"terminal": IN_TERMINAL, "cockpit": IN_COCKPIT}[event.button.id])
        else:
            self.dismiss(None)

    def action_run(self) -> None:
        note = self.query_one("#note", Input).value if self.a.note else ""
        self.dismiss(detail.done_steps(self.a, note) if self.a.kind == "done" else self.steps)

    def action_cancel(self) -> None:
        self.dismiss(None)


class ResultScreen(Dialog):
    """What an action's commands printed: Escape or Enter closes it."""
    BINDINGS = [Binding("escape,enter", "close", "Close")]
    CSS = """
    ResultScreen { align: center middle; }
    #result { width: 90%; height: auto; max-height: 90%; border: round $accent; padding: 1 2; background: $surface; }
    """

    def __init__(self, title: str, results: list[dict]) -> None:
        super().__init__()
        self.title_text, self.results = title, results

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="result"):
            yield Label(Text(self.title_text, style="bold"))
            for r in self.results:
                ok = r["exit"] == 0
                yield Label(Text(f"{'ok' if ok else 'failed, exit ' + str(r['exit'])} in {r['seconds']} s: "
                                 f"{r['command']}", style="green" if ok else "bold red"))
                yield Static(Text(r["output"] or "(no output)"))

    def action_close(self) -> None:
        self.dismiss(None)
