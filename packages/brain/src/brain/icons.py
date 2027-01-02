"""The cockpit's one-column glyphs and the word of each (UX-13; wi-brain-tui-accessibility): the glyph where the terminal
draws it, the word where it does not (the Linux console, the legacy Windows console) or where ``settings.icons`` in
tui.json says ``words``. Every glyph's word is in its tooltip and the help too.
"""

from __future__ import annotations

import os
import sys

from . import cockpitwords

ICONS = {"list": ("≡", "list"), "tree": ("├", "tree"), "copy": ("⧉", "copy"), "run": ("▶", "run"),
         "terminal": ("⇱", "terminal"), "running": ("…", "running"), "ok": ("✓", "ok"), "failed": ("✗", "failed"),
         "stopped": ("■", "stopped")}
CHOICES = ("auto", "glyphs", "words")
MODERN = ("WT_SESSION", "TERM_PROGRAM", "ConEmuANSI", "ANSICON")   # a Windows terminal that draws them


def poor(env: dict | None = None, windows: bool | None = None, tty: bool | None = None) -> bool:
    """A terminal without the glyphs: ``TERM=linux``, or the legacy Windows console on screen (output that goes to a
    file or a program is not one)."""
    env = os.environ if env is None else env
    if env.get("TERM") == "linux":
        return True
    windows = os.name == "nt" if windows is None else windows
    if not windows or env.get("TERM") or any(env.get(k) for k in MODERN):
        return False
    return bool(sys.__stdout__ and sys.__stdout__.isatty()) if tty is None else tty


def words() -> bool:
    """Whether the views write words in the glyphs' place."""
    from . import cockpit
    chosen = cockpit.settings().get("icons")
    return chosen == "words" if chosen in ("glyphs", "words") else poor()


def word(name: str) -> str:
    return ICONS[name][1]


def icon(name: str) -> str:
    return cockpitwords.t(word(name)) if words() else ICONS[name][0]
