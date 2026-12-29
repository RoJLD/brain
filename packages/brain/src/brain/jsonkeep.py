"""A JSON text rewritten to new data, the layout of what did not change kept (wi-brain-release-pin-json-reflow).

``json.dumps(indent=...)`` knows one layout for the whole file: it writes a one-line array back one item per line, so
a change of one value shows lines nobody changed. :func:`rewrite` reads where each value stands in the old text and
copies it as it is written (its spaces, ``1.50``, an escaped letter) while the data still says the same; only a value
that changed is written again. A member added to an object or an array takes that container's own layout: on the line
of a one-line one, on a line of its own otherwise. An array's items are matched by what they say, so one taken out or
put in moves no other. An object that gives a key twice is written whole once it changes: its text says more than its
data.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from json.decoder import scanstring

_SPACE = re.compile(r"[ \t\r\n]*")
_DECODER = json.JSONDecoder()


@dataclass
class _Node:
    """A value of the old text: ``text[start:end]``; ``at``, where its member starts (its key, in an object)."""
    start: int
    end: int = 0
    at: int = 0
    kind: type | None = None                      # dict, list, or None for a scalar
    members: dict = field(default_factory=dict)   # by key, or by index for an array
    order: int = 0                                # its place among its container's members
    twice: bool = False                           # an object that gives a key twice


def _skip(text: str, i: int) -> int:
    return _SPACE.match(text, i).end()


def _read(text: str, i: int) -> _Node:
    """The value that starts at ``i`` (the text is JSON: json.loads read it first)."""
    node = _Node(i)
    if text[i] not in "{[":
        node.end = _DECODER.raw_decode(text, i)[1]
        return node
    node.kind = dict if text[i] == "{" else list
    i, n = _skip(text, i + 1), 0
    while text[i] not in "}]":
        at, key = i, n
        if node.kind is dict:
            key, i = scanstring(text, i + 1)
            i = _skip(text, _skip(text, i) + 1)   # past the colon
        child = _read(text, i)
        child.at, child.order = at, n
        node.twice = node.twice or key in node.members
        node.members[key] = child   # a key given twice: the last one, as json.loads
        n += 1
        i = _skip(text, child.end)
        if text[i] == ",":
            i = _skip(text, i + 1)
    node.end = i + 1
    return node


def _same(a, b) -> bool:
    """The same JSON: ``1`` is not ``true``, nor ``1.0``; the order of the keys counts."""
    return json.dumps(a) == json.dumps(b)


def _aligned(old: list, new: list) -> dict[int, int]:
    """The old item each new item is (the same JSON), or stands for (as many replaced by as many): new index -> old."""
    out = {}
    was, now = [json.dumps(x) for x in old], [json.dumps(x) for x in new]
    for what, i, j, k, n in SequenceMatcher(None, was, now, autojunk=False).get_opcodes():
        if what in ("equal", "replace"):
            out.update(zip(range(k, n), range(i, j), strict=False))
    return out


class _Writer:
    def __init__(self, text: str):
        self.text = text
        self.nl = "\r\n" if "\r\n" in text else "\n"
        m = re.search(r"\n([ \t]+)\S", text)
        self.indent = m.group(1) if m else None

    def fresh(self, value, margin: str, one_line: bool) -> str:
        """A value the old text does not hold; ``margin``: the indent of the line it starts on."""
        if one_line or self.indent is None:
            return json.dumps(value, ensure_ascii=False)
        return json.dumps(value, ensure_ascii=False, indent=self.indent).replace("\n", self.nl + margin)

    def margin(self, at: int) -> str:
        """The indent of the line that holds ``at``."""
        return re.match(r"[ \t]*", self.text[self.text.rfind("\n", 0, at) + 1:at]).group()

    def value(self, node: _Node, old, new) -> str:
        text = self.text
        if _same(old, new):
            return text[node.start:node.end]
        margin = self.margin(node.at)
        if node.kind is None or not isinstance(new, node.kind) or not new or not node.members:
            return self.fresh(new, margin, self.indent is None)
        if node.twice:
            return self.fresh(new, margin, "\n" not in text[node.start:node.end])
        return self.container(node, old, new, margin)

    def container(self, node: _Node, old, new, margin: str) -> str:
        """An object or an array that changed: its members that stay where they were, with what stands between them."""
        text, kept = self.text, sorted(node.members.values(), key=lambda c: c.order)
        first, last = kept[0], kept[-1]
        head, tail = text[node.start:first.at], text[last.end:node.end]
        one_line = "\n" not in head
        if len(kept) > 1:
            gap = text[kept[-2].end:last.at]
        else:
            gap = ", " if one_line else "," + head[1:]
        place = {k: k for k in new} if node.kind is dict else _aligned(old, new)
        out, before = [head], None
        for key, value in new.items() if node.kind is dict else enumerate(new):
            child = node.members.get(place.get(key))
            if before is not None:
                follows = child is not None and before.order + 1 == child.order
                out.append(text[before.end:child.at] if follows else gap)
            elif len(out) > 1:
                out.append(gap)
            if child is None:
                name = json.dumps(key, ensure_ascii=False) + ": " if node.kind is dict else ""
                out.append(name + self.fresh(value, margin + (self.indent or ""), one_line))
            else:
                out.append(text[child.at:child.start] + self.value(child, old[place[key]], value))
            before = child
        return "".join(out) + tail


def rewrite(text: str, data) -> str:
    """``text`` (JSON, without a byte order mark) saying ``data``: each value that did not change as it is written
    there. ValueError when ``text`` is not JSON."""
    old = json.loads(text)
    data = json.loads(json.dumps(data))   # as it will be read back: a key that is not a string, a tuple
    start = _skip(text, 0)
    root = _read(text, start)
    return text[:start] + _Writer(text).value(root, old, data) + text[root.end:]
