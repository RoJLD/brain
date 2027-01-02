"""A run's terminal in the drawer (brain.ptyrun; wi-brain-tui-embedded-terminal): pyte keeps the screen the command draws,
this widget shows it. Its keys go to the command while it runs and typing is on, all but ``ctrl+]``, which gives them back to the
drawer (``x`` stops the run there, Enter types again); off, they are the drawer's. A command that ends while its keys are
being typed keeps them until Enter, Escape or ``ctrl+]``: the rest of an answer is not a key of the cockpit's."""

from __future__ import annotations

from functools import lru_cache

from rich.color import Color, ColorParseError
from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.binding import Binding
from textual.geometry import Size
from textual.scroll_view import ScrollView
from textual.strip import Strip

from . import ptyrun

LEAVE = "ctrl+right_square_bracket"
NAMES = {"brown": "yellow", "brightbrown": "bright_yellow",
         "bfightmagenta": "bright_magenta"}   # pyte's names for what rich calls otherwise


@lru_cache(maxsize=512)
def _colour(name: str) -> str | None:
    """Rich's word for a colour of pyte's; None, the terminal's own, for one it does not know."""
    try:
        if got := _named(name):
            Color.parse(got)
        return got
    except ColorParseError:
        return None


def _named(name: str) -> str | None:
    if name == "default":
        return None
    if len(name) == 6 and all(c in "0123456789abcdef" for c in name.lower()):
        return f"#{name}"
    return NAMES.get(name) or (f"bright_{name[6:]}" if name.startswith("bright") else name)


def _screen():
    import pyte

    class Page(pyte.HistoryScreen):
        def select_graphic_rendition(self, *attrs: int, **kw) -> None:
            if not kw.get("private"):   # CSI ? ... m: another function, which pyte's own does not take
                super().select_graphic_rendition(*attrs)

        def resize(self, lines: int | None = None, columns: int | None = None) -> None:
            """Fewer rows: pyte's own drops the first ones, where a command's first words are. Those the cursor no longer
            leaves room for go to the history, and the empty ones under it are dropped."""
            lines = lines or self.lines
            if lines < self.lines:
                up = max(0, self.cursor.y + 1 - lines)
                rows = [self.buffer.pop(y) if y in self.buffer else None for y in range(self.lines)]
                self.history.top.extend(r if r is not None else self.buffer.default_factory() for r in rows[:up])
                self.buffer.update({y: r for y, r in enumerate(rows[up:up + lines]) if r is not None})
                self.cursor.y -= up
                self.lines = lines
                self.set_margins()
                self.dirty.update(range(lines))
            super().resize(lines, columns)
    return Page(ptyrun.COLUMNS, ptyrun.ROWS, history=ptyrun.HISTORY)


class TermView(ScrollView, can_focus=True):
    BINDINGS = [Binding(LEAVE, "app.drawer_keys", "Keys back", key_display="ctrl+]")]
    DEFAULT_CSS = "TermView { height: 1fr; background: $surface; }"

    def __init__(self, run: ptyrun.PtyRun, typing: bool, **kw) -> None:
        import pyte
        super().__init__(**kw)
        self.pty, self.typing = run, typing   # typing: until its run has ended (the drawer says when)
        self.held = False   # the command ended under someone's fingers: its keys go nowhere until they see it
        self.page = _screen()
        self.stream = pyte.ByteStream(self.page)
        self.page.write_process_input = run.write   # the answers a program asks its terminal (where is the cursor?)

    @property
    def takes_keys(self) -> bool:
        return self.has_focus and (self.typing or self.held)

    def ended(self) -> bool:
        """Its run is over; True when its keys are held."""
        self.held = self.takes_keys
        self.typing = False
        return self.held

    def on_focus(self) -> None:
        self.app.refresh_bindings()

    def on_blur(self) -> None:
        self.app.refresh_bindings()

    def feed(self, data: bytes) -> None:
        import pyte
        try:
            self.stream.feed(data)
        except Exception:  # noqa: BLE001 - a sequence pyte cannot take: the rest of this read is not drawn, the next is
            self.stream = pyte.ByteStream(self.page)
        if not self.is_attached:   # the command was faster than the screen: kept, drawn with the first size
            return
        self._follow()

    def _follow(self) -> None:
        """The view on the last rows of what was printed."""
        self.virtual_size = Size(self.page.columns, len(self.page.history.top) + self.page.lines)
        self.scroll_end(animate=False)
        self.refresh()

    def on_resize(self, event: events.Resize) -> None:
        rows, columns = max(2, self.size.height), max(20, self.size.width)
        self.page.resize(rows, columns)
        self._follow()   # what came before this size is drawn now, not at the next output
        self.pty.resize(rows, columns)

    def render_line(self, y: int) -> Strip:
        y += self.scroll_offset.y
        top = self.page.history.top
        live = y - len(top)
        if live >= self.page.lines:
            return Strip.blank(self.size.width)
        row = top[y] if live < 0 else self.page.buffer[live]
        cursor = self.page.cursor.x if live == self.page.cursor.y and self.has_focus and not self.page.cursor.hidden else -1
        cells = []
        for x in range(self.page.columns):
            c = row[x]
            cells.append(Segment(c.data, Style(color=_colour(c.fg), bgcolor=_colour(c.bg), bold=c.bold, italic=c.italics,
                                               underline=c.underscore, reverse=c.reverse != (x == cursor))))
        return Strip(Segment.simplify(cells)).adjust_cell_length(self.size.width)

    def text(self) -> str:
        """What is on its screen, for a copy."""
        return "\n".join(line.rstrip() for line in self.page.display).rstrip()

    async def on_key(self, event: events.Key) -> None:
        if event.key == LEAVE or self.held:
            event.stop()
            event.prevent_default()
            if event.key in (LEAVE, "enter", "escape"):
                self.held = False
                self.app.action_drawer_keys()
        elif self.typing and (sent := ptyrun.key_bytes(event.key, event.character)):
            event.stop()
            event.prevent_default()
            self.pty.write(sent)

    def on_paste(self, event: events.Paste) -> None:
        if self.typing or self.held:
            event.stop()
        if self.typing:
            self.pty.write(event.text.replace("\r\n", "\n").replace("\n", "\r"))
