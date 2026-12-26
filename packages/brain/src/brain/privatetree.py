"""A node of the private scope tree or registry copied into a public repo (wi-brain-public-scope-tree-copy): part of the
``graph`` check of ``brain check --public`` and of the public commit guard (brain.public.scan_lines). Zero token.

A test's fixture that copies a line of the owner's ``scopes.yaml`` or ``projects.yaml`` publishes how their life and
work are arranged, though it names nothing the other checks refuse: a node's name alone is often a common word
(``health``, ``apps``), and it stays free. What is refused is the **node**: its id **with** its own title, its parent
or its class floor, written as data (``tools: {parent: shed}``, ``{"title": "The tools", "id": "tools"}``,
``id=...``), whatever the order, the case, the quotes and the spacing; and the same node written as a YAML block, its
keys on the consecutive lines indented under its id. Invent a tree in a fixture.

Left out: the engine's own default spheres (:data:`brain.scopes.DEFAULT_SPHERES`), a node whose name is public
(config.json ``public.repos`` and ``public.public_names``), a parent that is Global, a prose sentence that holds the
same words, and a line that carries ``public-check:allow``. The finding names the id and which key goes with it, never
the value.
"""

from __future__ import annotations

import re

from . import lazyre

KEYS = ("title", "parent", "floor")
_NODE_PAIR = lazyre.compile(r"""(?i)(?<![\w-])["']?(title|parent|floor)["']?\s*[:=]\s*(?:"([^"]*)"|'([^']*)'|([^,{}\[\]#"'()]+))""")
_NODE_QUOTED = lazyre.compile(r"""["']([\w.-]+)["']""")
_NODE_KEY = lazyre.compile(r"""(?<![\w.-])["']?([\w.-]+)["']?\s*[:=]""")
_NODE_ID = lazyre.compile(r"""(?i)(?<![\w-])["']?(?:id|name)["']?\s*[:=]\s*["']?([\w.-]+)""")
_NODE_OPENS = lazyre.compile(r"""^\s*(?:- )?(?:["']?[\w.-]+["']?\s*:|["']?id["']?\s*:\s*["']?[\w.-]+["']?)\s*(?:#.*)?$""")
BLOCK = 12   # the lines read under an id that opens a YAML block

Nodes = dict[str, dict[str, str]]   # id -> {title, parent, floor}, all folded


def _fold(value) -> str:
    return " ".join(str(value).split()).casefold()


def _floor(entry: dict) -> str:
    classes = entry.get("classes")
    return str(classes.get("floor") or "") if isinstance(classes, dict) else str(entry.get("floor") or "")


def nodes(cfg) -> Nodes:
    """The nodes a public repo must not hold: the containers of scopes.yaml, the entries of projects.yaml. A file that
    cannot be read raises as its own reader does (projects.raw), or gives none (config.unexpected names it)."""
    from . import denylist, projects, scopes
    public = denylist.never_derived(cfg)
    out: Nodes = {}
    for nid, entry in [*projects.raw(cfg.root).items(), *scopes.nodes_of(cfg).items()]:
        nid = str(nid)
        if not isinstance(entry, dict) or denylist.key(nid) in public:
            continue
        kept = {"title": _fold(entry.get("title") or ""), "parent": _fold(entry.get("parent") or ""),
                "floor": _fold(_floor(entry))}
        if kept["parent"] == _fold(scopes.GLOBAL):
            kept["parent"] = ""
        if kept["title"] == _fold(scopes.DEFAULT_SPHERES.get(nid, "")):
            kept["title"] = ""
        if any(kept.values()):
            out[nid.casefold()] = kept
    return out


def _held(text: str, tree: Nodes) -> str:
    """What ``text`` copies of ``tree``, '' for nothing."""
    pairs = {(m[1].lower(), _fold(next(g for g in m.groups()[1:] if g is not None))) for m in _NODE_PAIR.finditer(text)}
    if not pairs:
        return ""
    for rx in (_NODE_ID, _NODE_KEY, _NODE_QUOTED):
        for m in rx.finditer(text):
            node = tree.get(m[1].casefold())
            with_ = [k for k in KEYS if node and node[k] and (k, node[k]) in pairs]
            if with_:
                return f"copies the node {m[1]!r} of the private scope tree or registry (its id with its {with_[0]})"
    return ""


def find(lines: list[tuple[int, str]], tree: Nodes) -> list[tuple[int, str]]:
    """(line number, what) of each node of ``tree`` that ``lines`` ((number, text) pairs) copy."""
    out = []
    for i, (n, line) in enumerate(lines):
        what = _held(line, tree) if _NODE_PAIR.search(line) else ""
        if not what and _NODE_OPENS.match(line):
            what = _held("\n".join([line, *_under(lines, i)]), tree)
        if what:
            out.append((n, what))
    return out


def _under(lines: list[tuple[int, str]], i: int) -> list[str]:
    """The consecutive lines after ``lines[i]`` that are indented under it."""
    n, first = lines[i]
    indent = len(first) - len(first.lstrip())
    out: list[str] = []
    for k, (m, line) in enumerate(lines[i + 1:i + 1 + BLOCK], 1):
        if m != n + k or len(line) - len(line.lstrip()) <= indent:
            break
        out.append(line)
    return out
