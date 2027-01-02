"""The commands of the cockpit's details as framed blocks, and the drawer where they run (wi-brain-tui-command-blocks,
UX-9, UX-13 to UX-15; brain.commandblocks holds what a block is and what may run).

A block sits under the detail's text: its frame names the folder and the shell, a ``$`` line per command, wrapped on
screen, copied whole. Tab goes from one to the next. On one, or in the detail for its first:

  c   copies it (brain.clipboard), said in one line and never logged
  A   runs it, when its origin allows (the detail's own Apply: the confirmation that shows it, then the drawer)
  T   opens a terminal in its folder, with nothing typed in it (brain.terminals, settings.terminal)

The drawer (``e``) docks under the panels: a tab per run, its output as it comes, secrets dropped. ``x`` stops the one
shown with all it started, ``c`` copies its output, Escape puts the drawer away; the run goes on. Its lines take no typing: a
command with a question runs in a terminal of its own (``t`` in the confirmation), or, with the optional extra, in one the
drawer draws (``c`` there; brain.ptyrun).
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.content import Content
from textual.widgets import ContentSwitcher, RichLog, Static, Tab, Tabs

from . import clipboard, commandblocks, detail, icons, ptyrun, runstream, terminals, termtext
from .cockpitwords import t

KEPT = 8   # finished runs the drawer keeps


class CommandBlock(Static, can_focus=True):
    """One block: its text selects and copies as it is typed."""
    BINDINGS = [Binding("c", "copy", "Copy"), Binding("T", "terminal", "Terminal", key_display="T"),
                Binding("enter", "run", "Run")]
    DEFAULT_CSS = """
    CommandBlock { height: auto; border: round $primary; padding: 0 1; margin-top: 1; }
    CommandBlock:focus { border: round $accent; }
    """

    def __init__(self, block: commandblocks.Block) -> None:
        super().__init__(Text("\n".join(commandblocks.shown(block)), overflow="fold"), classes="block")
        self.block = block
        self.border_title = Content(commandblocks.heading(block))
        words = [("copy", "copy", "c")] + ([("run", "run", "A")] if block.runs else []) \
            + ([("terminal", "terminal", "T")] if block.cwd else [])
        parts = []
        for icon, action, key in words:
            parts += [(f"{icons.icon(icon)} {key}", f"@click={action}"), "  "]
        self.border_subtitle = Content.assemble(*parts[:-1])
        self.tooltip = "; ".join(f"{key}: {t(icons.word(icon))}" for icon, _, key in words) + (
            "" if block.runs else f". {t(commandblocks.WHY_NOT.get(block.origin, ''))}")

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        return self.block.runs if action == "run" else bool(self.block.cwd) if action == "terminal" else True

    def action_copy(self) -> None:
        self.app.copy_text(self.block.text, self.block.title)

    def action_terminal(self) -> None:
        self.app.open_terminal(self.block.cwd)

    def action_run(self) -> None:
        self.app.run_block(self.block)


def widgets(d: dict) -> list[CommandBlock]:
    return [CommandBlock(b) for b in commandblocks.of(d)]


def first_block(holder, what: str) -> CommandBlock | None:
    """The block c or T acts on when none has the focus: the detail's first with something to copy, or a folder."""
    return next((b for b in holder.query(CommandBlock) if what == "copy" or b.block.cwd), None)


@dataclass
class Shown:
    """A run in the drawer."""
    n: int
    title: str
    run: runstream.Run | None = None
    lines: list[str] = field(default_factory=list)
    state: str = "running"   # running, ok, failed, stopped
    screen: object = None   # its TermView, when it runs with a terminal of its own

    @property
    def label(self) -> str:
        return f"{icons.icon(self.state)} {self.title}"


class Drawer(Vertical):
    """The runs under the panels."""
    BINDINGS = [Binding("escape", "app.drawer_hide", "Hide"), Binding("x", "app.drawer_stop", "Stop"),
                Binding("c", "app.drawer_copy", "Copy output"), Binding("left", "app.drawer_step(-1)", show=False),
                Binding("right", "app.drawer_step(1)", show=False)]
    DEFAULT_CSS = """
    Drawer { height: 40%; min-height: 8; display: none; border: round $primary; }
    Drawer:focus-within { border: round $accent; }
    Drawer Tabs { height: 1; }
    Drawer Tabs Underline { display: none; }
    Drawer Tab.-active { text-style: bold; }
    Drawer ContentSwitcher { height: 1fr; }
    Drawer RichLog { height: 1fr; background: $surface; }
    """

    def compose(self) -> ComposeResult:
        tabs = Tabs(id="runs")
        tabs.can_focus = False
        yield tabs
        yield ContentSwitcher(id="outputs")


class BlocksApp:
    """What the app does for its blocks and its drawer. A mixin of brain.tui's CockpitApp."""

    def _blocks_init(self) -> None:
        self.runs: dict[int, Shown] = {}
        self.run_shown: int | None = None

    # --- copy, terminal ---

    def copy_text(self, text: str, title: str) -> None:
        """To the clipboard, by the terminal and by the desktop's tool (in a worker: it is a program)."""
        self.copy_to_clipboard(text)
        self.run_worker(lambda: clipboard.copy(text), thread=True, group="copy", exit_on_error=False)
        n = text.count("\n") + 1
        self.notify(t("copied: {n} line(s)", n=n), title=title, timeout=3)

    def open_terminal(self, cwd: str, command: list[str] | None = None, title: str = "terminal") -> None:
        why = detail.refused()
        if why:
            self.notify(why, title=title, severity="error")
            return
        try:
            how, words = terminals.opened(cwd, command, self.settings.get("terminal") or "auto")
            if how == terminals.SUSPEND:
                with self.suspend():
                    terminals.inside(cwd, words, command=bool(command))
                if command:
                    self._acted()
        except Exception as exc:  # no such program, a folder gone, a driver that cannot suspend: said, never fatal
            self.notify(f"{type(exc).__name__}: {exc}", title=title, severity="error", timeout=10)
            return
        if how != terminals.SUSPEND:
            self.notify(t("opened in {folder}", folder=termtext.visible(cwd)), title=title, timeout=4)

    def run_block(self, b: commandblocks.Block) -> None:
        """A block's run: its detail's own action, with that action's confirmation."""
        d = next((s.d for s in self.screen_stack if isinstance(getattr(s, "d", None), dict)), self.side_d)
        a = next((a for a in (d or {}).get("actions") or [] if a.kind == b.action), None)
        if a is not None:
            self.start_action(a)

    def apply_command(self, a) -> list[str] | None:
        """``brain queue apply ID --tty``: the action run in a terminal of its own, when it is a pending DDR's."""
        given = next((s for s in a.steps if s[3:5] == ["queue", "done"] and s[5] == a.ref), None) if a.kind == "apply" else None
        if given is None or a.handover:
            return None
        return [sys.executable, "-m", "brain", *given[1:3], "queue", "apply", a.ref, "--tty"]

    # --- the drawer ---

    def drawer_open(self, title: str, tty: bool = False) -> runstream.Run:
        """A new run's tab, shown; ``tty``: with a terminal of its own (brain.ptyrun)."""
        n = max(self.runs, default=0) + 1
        for old in [k for k, r in self.runs.items() if r.state != "running"][:max(0, len(self.runs) - KEPT + 1)]:
            self._drawer_drop(old)
        shown = self.runs[n] = Shown(n, termtext.visible(title))
        def say(line: str) -> None:
            self.call_from_thread(self._drawer_line, n, line)
        outputs = self._q("#outputs", ContentSwitcher)
        if tty:
            from .tui_terminal import TermView
            shown.run = ptyrun.PtyRun(say, lambda data: self.call_from_thread(self._drawer_bytes, n, data))
            shown.screen = TermView(shown.run, typing=self.settings.get("typing", "on") == "on", id=f"out-{n}")
            outputs.mount(shown.screen)
            self.call_after_refresh(self._drawer_focus)
        else:
            shown.run = runstream.Run(say)
            outputs.mount(RichLog(id=f"out-{n}", wrap=True, max_lines=5000, markup=False))
        self._q("#runs", Tabs).add_tab(Tab(Content(shown.label), id=f"run-{n}"))
        self._drawer_show(n)
        return shown.run

    def _drawer_drop(self, n: int) -> None:
        self.runs.pop(n, None)
        self._q("#runs", Tabs).remove_tab(f"run-{n}")
        for w in self._q("#outputs").query(f"#out-{n}"):
            w.remove()

    def _drawer_show(self, n: int) -> None:
        self.run_shown = n
        self._q("#drawer").display = True
        self.call_after_refresh(self._drawer_switch, n)
        self.refresh_bindings()

    def _drawer_switch(self, n: int) -> None:
        if n in self.runs and self._q("#outputs").query(f"#out-{n}"):
            self._q("#outputs", ContentSwitcher).current = f"out-{n}"
            self._q("#runs", Tabs).active = f"run-{n}"

    def _drawer_bytes(self, n: int, data: bytes) -> None:
        shown = self.runs.get(n)
        if shown is not None and shown.screen is not None and shown.screen.is_attached:
            shown.screen.feed(data)

    def _drawer_line(self, n: int, line: str) -> None:
        shown = self.runs.get(n)
        if shown is None or not self.screen_stack:
            return
        line = termtext.visible(line)
        shown.lines.append(line)
        if shown.screen is not None:
            self._drawer_bytes(n, f"\r\n{line}".encode())
            return
        for log in self._q("#outputs").query(f"#out-{n}"):
            log.write(Text(line))

    def drawer_done(self, n: int, results: list[dict], ok: bool, error: str = "") -> None:
        """A run's end: each command's exit, and the output of what was not streamed."""
        shown = self.runs.get(n)
        if shown is None:
            return
        streamed = bool(shown.lines) or shown.screen is not None
        for r in results:
            if not streamed:
                for line in (r["output"] or "(no output)").splitlines():
                    self._drawer_line(n, line)
            self._drawer_line(n, f"{'ok' if r['exit'] == 0 else 'failed, exit ' + str(r['exit'])} in {r['seconds']} s: "
                                 f"{r['command']}")
        if error:
            self._drawer_line(n, error)
        shown.state = "ok" if ok else "stopped" if shown.run and shown.run.stopped else "failed"
        if shown.screen is not None:
            shown.screen.typing = False   # its keys are the drawer's again
        if tab := self._q("#runs").query(f"#run-{n}"):
            tab.first(Tab).label = Content(shown.label)
        self.refresh_bindings()

    def action_drawer(self) -> None:
        """e: the drawer shown with its focus, or put away."""
        if self._q("#drawer").display:
            self.action_drawer_hide()
        elif self.runs:
            self._drawer_show(self.run_shown if self.run_shown in self.runs else max(self.runs))
            self.call_after_refresh(self._drawer_focus)

    def _drawer_focus(self) -> None:
        for log in self._q("#outputs").query(f"#out-{self.run_shown}"):
            log.focus()

    def action_drawer_hide(self) -> None:
        self._q("#drawer").display = False
        self._focus_body()

    def action_drawer_step(self, step: int) -> None:
        ids = sorted(self.runs)
        if ids:
            at = ids.index(self.run_shown) if self.run_shown in ids else 0
            self._drawer_show(ids[(at + step) % len(ids)])
            self.call_after_refresh(self._drawer_focus)

    def action_drawer_stop(self) -> None:
        shown = self.runs.get(self.run_shown or 0)
        if shown and shown.run and shown.state == "running":
            self.notify(t("stopping it and all it started"), title=shown.title, severity="warning")
            self.run_worker(shown.run.stop, thread=True, group="stop", exit_on_error=False)

    def action_drawer_copy(self) -> None:
        shown = self.runs.get(self.run_shown or 0)
        text = shown.screen.text() if shown and shown.screen is not None else "\n".join(shown.lines) if shown else ""
        if text:
            self.copy_text(text, shown.title)

    def _drawer_tab(self, event: Tabs.TabActivated) -> None:
        """A click on a run's tab."""
        if event.tab is not None and event.tab.id:
            n = int(event.tab.id.removeprefix("run-"))
            if n != self.run_shown and n in self.runs:
                self._drawer_show(n)
