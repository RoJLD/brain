"""A run's terminal in the drawer (brain.ptyrun; wi-brain-tui-embedded-terminal): pyte keeps the screen the command draws,
this widget shows it. Its keys go to the command while it runs and typing is on, all but ``ctrl+]``, which gives the focus back to the
drawer; off, they are the drawer's."""

from __future__ import annotations

from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.geometry import Size
from textual.scroll_view import ScrollView
from textual.strip import Strip

from . import ptyrun

LEAVE = "ctrl+right_square_bracket"
NAMES = {"brown": "yellow", "brightbrown": "bright_yellow"}   # pyte's names for what rich calls otherwise


def _colour(name: str) -> str | None:
    if name == "default":
        return None
    if len(name) == 6 and all(c in "0123456789abcdef" for c in name.lower()):
        return f"#{name}"
    return NAMES.get(name) or (f"bright_{name[6:]}" if name.startswith("bright") else name)


class TermView(ScrollView, can_focus=True):
    DEFAULT_CSS = "TermView { height: 1fr; background: $surface; }"

    def __init__(self, run: ptyrun.PtyRun, typing: bool, **kw) -> None:
        import pyte
        super().__init__(**kw)
        self.pty, self.typing = run, typing   # typing: until its run has ended (the drawer says when)
        self.page = pyte.HistoryScreen(ptyrun.COLUMNS, ptyrun.ROWS, history=ptyrun.HISTORY)
        self.stream = pyte.ByteStream(self.page)
        self.page.write_process_input = run.write   # the answers a program asks its terminal (where is the cursor?)

    def feed(self, data: bytes) -> None:
        self.stream.feed(data)
        self.virtual_size = Size(self.page.columns, len(self.page.history.top) + self.page.lines)
        self.scroll_end(animate=False)
        self.refresh()

    def on_resize(self, event: events.Resize) -> None:
        rows, columns = max(2, self.size.height), max(20, self.size.width)
        self.page.resize(rows, columns)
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
        if event.key == LEAVE:
            event.stop()
            self.app.action_drawer_hide()
        elif self.typing and (sent := ptyrun.key_bytes(event.key, event.character)):
            event.stop()
            event.prevent_default()
            self.pty.write(sent)

    def on_paste(self, event: events.Paste) -> None:
        if self.typing:
            event.stop()
            self.pty.write(event.text.replace("\n", "\r"))
