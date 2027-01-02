"""The cockpit's boards: panels declared as data and read when they are shown (spec cockpit-ux2; docs/cockpit-boards.md).

A board is a panel of ``brain tui`` that one module describes whole, so that adding one touches neither brain.cockpit's
tables nor the Textual app. Three forms:

  :class:`Table`  rows with columns, sorts, filters and a search, drawn as every table of the cockpit;
  :class:`Tree`   nested nodes along one or several axes (``g``), a filter (``f``), folded and unfolded with the arrows;
  :class:`Page`   lines of text at the panel's width (a curve, a network).

Each has a ``read``: a function of the cockpit (its projects, its root, its panels) that returns a JSON document and
draws nothing, so the text view, ``brain tui --json --tab NAME``, the Textual app and any other reader show the same
facts. ``group`` says when it is read again: ``graph`` (a graph file changed), ``tick`` (with the sessions) or ``probe``.

**A board is read only while it is shown** (``Cockpit.want``): a cockpit whose owner never opens the Tests view never
pays for it, and the first paint pays for none of them.

A table's document is ``{"projects": [{"project": P, "rows": [...]}], ...}``; a tree's ``{"projects": [{"project": P,
"trees": {axis: [node, ...]}}], ...}``, a node being ``{"key", "kind", "label", "children"}`` with, when it has them,
``id`` and ``project``, ``fold`` (closed at first), ``tags`` (what the filter keeps it by), ``style`` (a word of
``STYLES``), ``open`` (``{"panel", "row"}``: another panel's detail) and ``detail`` (``[[heading, [line]]]``). A document
may hold ``heading`` (what its title adds) and ``notes`` (what could not be read, said under it).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from . import planviews

ALL = "all"
V = 1   # of the trees a command prints (brain queue --tree --json)
GROUPS = ("graph", "tick", "probe")
STYLES = {"bad": "bold red", "warn": "yellow", "good": "green", "ask": "bold magenta", "dim": "dim", "head": "bold"}


@dataclass(frozen=True)
class Table:
    """A table: ``cells`` gives a row's cells in the order of ``columns`` then ``extra``; ``filters`` its fields' values,
    the default first; a field of ``opened`` also takes any value its rows hold; ``keep`` a field whose value is not
    simply the row's."""
    name: str
    title: dict
    read: Callable
    group: str
    columns: tuple
    cells: Callable[[dict], tuple]
    sorts: dict
    help: dict
    nothing: str
    wide: str                                   # the column that holds the title, and the line that says why it is empty
    extra: tuple = ()
    filters: dict = field(default_factory=dict)
    opened: tuple = ()
    keep: dict = field(default_factory=dict)    # {field: f(row, value)}
    sort_columns: dict = field(default_factory=dict)
    heading: Callable[[dict], str] | None = None
    detail: Callable[[dict], list] | None = None   # a row's [[heading, [line]]]
    opens: Callable[[dict], dict | None] | None = None   # {"panel", "row"}: another panel's detail instead
    styles: dict = field(default_factory=dict)  # {word of style_column: style}
    style_column: str = ""


@dataclass(frozen=True)
class Tree:
    """A tree: ``axes`` ({axis: what it nests}, the default first), ``only`` the filter's values after « all »."""
    name: str
    title: dict
    read: Callable
    group: str
    help: dict
    nothing: str
    axes: dict = field(default_factory=lambda: {"tree": ""})
    only: tuple = ()
    heading: Callable[[dict], str] | None = None


@dataclass(frozen=True)
class Page:
    """Lines of text: ``lines(document, width)``, its title's line left out."""
    name: str
    title: dict
    read: Callable
    group: str
    help: dict
    nothing: str
    lines: Callable[[dict, int], list[str]]
    heading: Callable[[dict], str] | None = None


def cell(value) -> str:
    return "-" if value in (None, "", [], ()) else ", ".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value)


def keep(b: Table, r: dict, view: dict) -> bool:
    """Whether a view's filters keep a row."""
    return all(view[f] == ALL or (b.keep[f](r, view[f]) if f in b.keep else str(r.get(f) or "") == view[f])
               for f in b.filters)


def haystack(b: Table, r: dict) -> str:
    return " ".join([str(r.get("project") or ""), str(r.get("id") or ""), *b.cells(r)]).lower()


def heading(b, data: dict | None, title: str) -> str:
    """A board's title: what it counts (its rows, by default), then what its document adds."""
    if data is None:
        return f"{title}: not read yet"
    if b.heading:
        said = b.heading(data)
    elif isinstance(b, Table):
        said = str(sum(len(g.get("rows") or []) for g in data.get("projects") or []))
    else:
        said = ""
    return title + (f" ({said})" if said else "")


def notes(data: dict | None) -> list[str]:
    return [str(x) for x in (data or {}).get("notes") or []]


# --- trees ---

def node(key: str, kind: str, label: str, children: list | None = None, **more) -> dict:
    """A node of a tree board; a key left empty in ``more`` is not written."""
    return {"key": key, "kind": kind, "label": " ".join(str(label).splitlines()), "children": children or [],
            **{k: v for k, v in more.items() if v not in (None, "", [], ())}}


def trees(data: dict | None, axis: str) -> list[tuple[str, list[dict]]]:
    """(project, its nodes along ``axis``) of a tree's document."""
    return [(g["project"], (g.get("trees") or {}).get(axis) or []) for g in (data or {}).get("projects") or []]


def walk(nodes: list[dict], depth: int = 0) -> Iterator[tuple[dict, int]]:
    for n in nodes:
        yield n, depth
        yield from walk(n["children"], depth + 1)


def only(nodes: list[dict], tag: str = "", words: str = "") -> list[dict]:
    """The nodes that hold ``tag`` and every word of ``words``, and what holds them: a parent of a kept node stays; a node
    the words name keeps all it holds."""
    asked = words.lower().split()
    if not tag and not asked:
        return nodes

    def cut(ns: list[dict], named: bool) -> list[dict]:
        out = []
        for n in ns:
            text = f"{n['label']} {n.get('id', '')}".lower()
            said = named or all(w in text for w in asked)
            kids = cut(n["children"], said)
            if kids or (said and (not tag or tag in n.get("tags", ()))):
                out.append({**n, "children": kids, "fold": False if asked and not named and kids else n.get("fold")})
        return out
    return cut(nodes, False)


def lines(data: dict | None, axis: str, width: int, tag: str = "", words: str = "") -> list[str]:
    """A tree in text, its branches drawn; a folded node's children are counted, not listed (the app unfolds them)."""
    plain, out = planviews.words(), []
    groups = [(p, only(ns, tag, words)) for p, ns in trees(data, axis)]
    tee, end, bar, gap = ("|- ", "`- ", "|  ", "   ") if plain else ("├─ ", "└─ ", "│  ", "   ")

    def draw(ns: list[dict], prefix: str) -> None:
        for i, n in enumerate(ns):
            last = i == len(ns) - 1
            closed = n.get("fold") and n["children"]
            more = f"  ({len(n['children'])} folded)" if closed else ""
            out.append((prefix + (end if last else tee) + n["label"] + more)[:width])
            if not closed:
                draw(n["children"], prefix + (gap if last else bar))
    for project, ns in groups:
        if not ns:
            continue
        if len(groups) > 1:
            out.append(project)
        draw(ns, "  ")
    return out


def spark(values: list[float], plain: bool | None = None) -> str:
    """A curve in one line, its highest value a full block; '' without values."""
    if not values:
        return ""
    steps = ".:-=+*#@" if (planviews.words() if plain is None else plain) else "▁▂▃▄▅▆▇█"
    top = max(values) or 1
    return "".join(steps[min(len(steps) - 1, int(v / top * len(steps)))] for v in values)


# --- the registry: every board, by name ---

def load() -> dict:
    """{name: board}, in the order the cockpit draws them. Each module declares its own (``BOARDS``)."""
    from . import board_access, board_learn, board_machine, board_plan, board_projects, board_sessions
    return {b.name: b for m in (board_sessions, board_plan, board_learn, board_projects, board_machine, board_access)
            for b in m.BOARDS}
