"""The characters a terminal acts on or does not show, for a text the owner reads or pastes (docs/owner.md,
wi-brain-owner-commands-security): an escape sequence in one text rewrites on the screen the line above it.

- :func:`odd` names the first one of a text: what refuses it (``brain owner propose``);
- :func:`visible` writes each as ``[U+001B]``: what a view prints of a record any command may have written
  (``brain decision view``, ``batch``, ``pending``, the cockpit). A text without one comes back as it is.

Zero dependency beyond the standard library; it reads no file.
"""

from __future__ import annotations

import re
import unicodedata

# The control characters, the line and paragraph separators, half a character (an argument that is no UTF-8), the
# annotation marks, the hieroglyphs' controls, a blank, the code points that are no character, and what Unicode calls
# default ignorable (the marks that turn a text's direction, the fillers, the variation selectors, the tags)
HIDDEN = ("\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029\\ud800-\\udfff\\ufff9-\\ufffb\\U00013430-\\U0001343f\\u2800"
          "\\ufdd0-\\ufdef" + "".join(f"\\U{plane:04x}fffe\\U{plane:04x}ffff" for plane in range(17)) +
          "\\u00ad\\u034f\\u061c\\u115f\\u1160\\u17b4\\u17b5\\u180b-\\u180f\\u200b-\\u200f\\u202a-\\u202e"
          "\\u2060-\\u206f\\u3164\\ufe00-\\ufe0f\\ufeff\\uffa0"
          "\\ufff0-\\ufff8\\U0001bca0-\\U0001bca3\\U0001d173-\\U0001d17a\\U000e0000-\\U000e0fff")
_LETTER = f"[^\\x00-\\x7f{HIDDEN}]"
# One of them, or (the group) those a text needs, never two of a kind in a row: an emoji's selector after it, a joiner
# beside a character outside ASCII (Persian, an emoji of several), the selector of a digit in its key
_FOUND = re.compile(f"((?<={_LETTER})(?:[\ufe0e\ufe0f][\u200c\u200d]?|[\u200c\u200d])|"
                    f"(?<![{HIDDEN}])[\u200c\u200d](?={_LETTER})|(?<=[0-9#*])\ufe0f(?=\u20e3))|[{HIDDEN}]")
_NAMED = {"\n": "a line break", "\r": "a line break", "\t": "a tab"}   # Unicode names no control character
LAYOUT = "\n\r\t"   # what lays out a text of several lines


def odd(text: str, allowed: str = "") -> str:
    """The first character of ``text`` a terminal acts on or does not show, named (``U+202E (RIGHT-TO-LEFT
    OVERRIDE)``), '' when there is none; those of ``allowed`` pass."""
    c = next((m[0] for m in _FOUND.finditer(text) if not m[1] and m[0] not in allowed), "")
    if not c:
        return ""
    known = "a control character" if unicodedata.category(c) == "Cc" else "no character"
    return f"U+{ord(c):04X} ({_NAMED.get(c) or unicodedata.name(c, known)})"


def visible(text) -> str:
    """``text`` with each such character written as its code (``[U+001B]``); a line break and a tab stay. A value of a
    record that is no text (``label: Yes``, a boolean in YAML) is written as Python says it."""
    return _FOUND.sub(lambda m: m[0] if m[1] or m[0] in "\n\t" else f"[U+{ord(m[0]):04X}]", str(text))


def span(text: str) -> str:
    """``text`` as a Markdown code span: a fence longer than any run of backticks in it, so that no view reads a tag, an
    entity, an emphasis or a comment there, and that its end is seen."""
    fence = "`" * (max(map(len, re.findall("`+", text)), default=0) + 1)
    pad = " " if text[:1] == "`" or text[-1:] == "`" else ""
    return f"{fence}{pad}{text}{pad}{fence}"
